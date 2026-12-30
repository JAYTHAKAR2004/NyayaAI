"""Unit & RRF-integration tests for BnsDenseVectorRetrieverAdapter (M2-05.6)."""

from __future__ import annotations

import math
import pytest

from app.rag.citations.citation_resolver import CitationResolver
from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION, V1_PROTECTED_COLLECTION
from app.rag.indexing.bns_v2_adapter import (
    DEFAULT_BNS_V2_COLLECTION,
    build_bns_v2_provenance,
)
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
)
from app.rag.retrieval.bns_vector_retriever import (
    BnsDenseVectorRetrieverAdapter,
    BnsVectorRetrievalError,
)
from app.rag.retrieval.rrf_fusion import reciprocal_rank_fuse
from app.rag.retrieval.v2_vector_retriever import ChromaV2VectorRetrieverAdapter


def _unit_vec(idx: int = 0, dim: int = DEFAULT_V2_DIMENSION) -> list[float]:
    v = [0.0] * dim
    v[idx] = 1.0
    return v


def _bns_meta(
    source_chunk_id: str = "bns_2023_s103_c00_4be2cdee723d88ba",
    section_number: str = "103",
    **overrides,
) -> dict:
    base = {
        "document_id": "bns_2023",
        "document_type": "statute",
        "act_name": "THE BHARATIYA NYAYA SANHITA, 2023",
        "act_number": "No. 45 of 2023",
        "year": 2023,
        "chapter_number": "VI",
        "chapter_title": "OF OFFENCES AFFECTING THE HUMAN BODY",
        "section_number": section_number,
        "section_title": "Punishment for murder.",
        "subsection_number": "",
        "clause_number": "",
        "source_chunk_id": source_chunk_id,
        "chunk_index": 0,
        "chunk_type": "section_full",
        "extraction_method": "pypdf_coordinate_layout_v1",
        "gazette_identifier": "CG-DL-E-25122023-250883",
        "source_file": "bns_2023_official_gazette_original.pdf",
        "source_page_start": 31,
        "source_page_end": 31,
        "source_sha256": "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b",
        "source_version": "official_gazette_enacted_2023_12_25",
        "corpus_collection": DEFAULT_BNS_V2_COLLECTION,
        "effective_from": "2024-07-01",
        "is_synthetic": False,
    }
    base.update(overrides)
    return base


class _FakeCollection:
    def __init__(self, *, rows=None, total=None, raise_on_query=None):
        self._rows = rows or {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}
        self._total = total if total is not None else len(self._rows["ids"][0])
        self._raise_on_query = raise_on_query
        self.last_query_kwargs = None

    def count(self):
        return self._total

    def query(self, **kwargs):
        self.last_query_kwargs = kwargs
        if self._raise_on_query is not None:
            raise self._raise_on_query
        return self._rows


class _FakeBnsAdapter:
    def __init__(self, collection=None, *, raise_exc=None):
        self._collection = collection
        self._raise_exc = raise_exc
        self.requested_names: list[str] = []

    def get_collection(self, name, *, validate_provenance=True, check_sample_dimension=False):
        self.requested_names.append(name)
        if self._raise_exc is not None:
            raise self._raise_exc
        return self._collection


class _FakeEmbedder:
    def __init__(self, vector=None, *, raise_exc=None):
        self._vector = vector if vector is not None else _unit_vec(0)
        self._raise_exc = raise_exc
        self.queries: list[str] = []

    def embed_query(self, query: str):
        self.queries.append(query)
        if self._raise_exc is not None:
            raise self._raise_exc
        return self._vector


def test_bns_collection_selection_and_isolation():
    for bad in (V1_PROTECTED_COLLECTION, DEFAULT_V2_COLLECTION, "other_col"):
        with pytest.raises(UnsafeTargetCollectionError):
            BnsDenseVectorRetrieverAdapter(collection_name=bad)

    adapter = _FakeBnsAdapter(collection=_FakeCollection())
    retriever = BnsDenseVectorRetrieverAdapter(chroma_adapter=adapter, enabled=True)
    assert retriever.collection_name == DEFAULT_BNS_V2_COLLECTION
    hits, cov = retriever.search_by_embedding(_unit_vec(0))
    assert hits == []
    assert adapter.requested_names == [DEFAULT_BNS_V2_COLLECTION]
    assert cov.indexed_chunks == 0
    assert cov.is_partial is True


def test_disabled_by_default_performs_zero_io():
    adapter = _FakeBnsAdapter(raise_exc=RuntimeError("must not be called"))
    embedder = _FakeEmbedder(raise_exc=RuntimeError("must not be called"))
    r = BnsDenseVectorRetrieverAdapter(chroma_adapter=adapter, query_embedder=embedder)
    assert r.enabled is False
    hits, cov = r.search("Section 103 BNS murder")
    assert hits == []
    assert cov.enabled is False
    assert adapter.requested_names == []
    assert embedder.queries == []


def test_query_embedding_flow_metadata_preservation_and_source_id_mapping():
    src_id = "bns_2023_s103_c00_4be2cdee723d88ba"
    vec_id = "bns_v1_abcdef012345678901234567"
    text = "103. (1) Whoever commits murder shall be punished with death or imprisonment for life."
    col = _FakeCollection(
        rows={
            "ids": [[vec_id]],
            "documents": [[text]],
            "metadatas": [[_bns_meta(source_chunk_id=src_id)]],
            "distances": [[0.12]],
        },
        total=50,
    )
    adapter = _FakeBnsAdapter(collection=col)
    embedder = _FakeEmbedder(_unit_vec(3))
    r = BnsDenseVectorRetrieverAdapter(chroma_adapter=adapter, query_embedder=embedder, enabled=True)

    hits, cov = r.search("Section 103 BNS murder", k=5)
    assert embedder.queries == ["Section 103 BNS murder"]
    assert len(hits) == 1
    hit = hits[0]
    assert hit["chunk_id"] == src_id  # mapped from source_chunk_id for RRF
    assert hit["id"] == src_id
    assert hit["vector_id"] == vec_id
    assert hit["content"] == text
    assert hit["retrieval_channel"] == "bns_vector_v1"
    assert hit["metadata"]["section_number"] == "103"
    assert hit["metadata"]["document_type"] == "bns"
    assert cov.indexed_chunks == 50
    assert cov.total_corpus_chunks == 450
    assert cov.is_partial is True

    cit = CitationResolver().resolve(hit)
    assert cit.provision_number == "103"
    assert cit.document_type == "bns"
    assert cit.verified is True


def test_section_106_preserves_not_in_force_status():
    col = _FakeCollection(
        rows={
            "ids": [["bns_v1_106000000000000000000000"]],
            "documents": [["106. Causing death by negligence."]],
            "metadatas": [[_bns_meta(source_chunk_id="bns_2023_s106_c00_0eb0b03de9b98f43", section_number="106")]],
            "distances": [[0.2]],
        },
        total=50,
    )
    r = BnsDenseVectorRetrieverAdapter(chroma_adapter=_FakeBnsAdapter(col), enabled=True)
    hits, _ = r.search_by_embedding(_unit_vec(0))
    assert hits[0]["metadata"]["commencement_status"] == "not_in_force"
    cit = CitationResolver().resolve(hits[0])
    assert "[NOT IN FORCE]" in cit.to_label()


def test_dimension_validation_and_nan_rejection():
    r = BnsDenseVectorRetrieverAdapter(chroma_adapter=_FakeBnsAdapter(_FakeCollection()), enabled=True)
    with pytest.raises(BnsVectorRetrievalError, match="dimension mismatch"):
        r.search_by_embedding(_unit_vec(0, dim=1536))

    bad_vec = _unit_vec(0)
    bad_vec[5] = math.nan
    with pytest.raises(BnsVectorRetrievalError, match="finite"):
        r.search_by_embedding(bad_vec)


def test_failure_handling_unavailable_and_bad_provenance():
    r_down = BnsDenseVectorRetrieverAdapter(
        chroma_adapter=_FakeBnsAdapter(raise_exc=RuntimeError("connection refused")),
        enabled=True,
    )
    with pytest.raises(BnsVectorRetrievalError, match="connection refused"):
        r_down.search_by_embedding(_unit_vec(0))

    r_prov = BnsDenseVectorRetrieverAdapter(
        chroma_adapter=_FakeBnsAdapter(raise_exc=ProvenanceValidationError("metadata mismatch")),
        enabled=True,
    )
    with pytest.raises(BnsVectorRetrievalError, match="metadata mismatch"):
        r_prov.search_by_embedding(_unit_vec(0))


def test_rejects_missing_source_chunk_id_and_cross_corpus_records():
    missing_id_col = _FakeCollection(
        rows={
            "ids": [["bns_v1_missing"]],
            "documents": [["text"]],
            "metadatas": [[_bns_meta(source_chunk_id="")]],
            "distances": [[0.1]],
        }
    )
    r1 = BnsDenseVectorRetrieverAdapter(chroma_adapter=_FakeBnsAdapter(missing_id_col), enabled=True)
    with pytest.raises(BnsVectorRetrievalError, match="source_chunk_id"):
        r1.search_by_embedding(_unit_vec(0))

    cross_col = _FakeCollection(
        rows={
            "ids": [["const_v2_leak"]],
            "documents": [["Article 21"]],
            "metadatas": [[_bns_meta(document_id="constitution_of_india_v2", document_type="constitution")]],
            "distances": [[0.1]],
        }
    )
    r2 = BnsDenseVectorRetrieverAdapter(chroma_adapter=_FakeBnsAdapter(cross_col), enabled=True)
    with pytest.raises(BnsVectorRetrievalError, match="Cross-corpus record rejected"):
        r2.search_by_embedding(_unit_vec(0))


def test_ipc_abstention_returns_empty_without_calling_chroma():
    adapter = _FakeBnsAdapter(raise_exc=RuntimeError("must not query Chroma for IPC"))
    embedder = _FakeEmbedder(raise_exc=RuntimeError("must not embed IPC"))
    r = BnsDenseVectorRetrieverAdapter(chroma_adapter=adapter, query_embedder=embedder, enabled=True)
    hits1, cov1 = r.search("Section 302 IPC punishment", law_framework="ipc")
    hits2, cov2 = r.search_by_embedding(_unit_vec(0), where={"document_type": "ipc"})
    assert hits1 == [] and hits2 == []
    assert cov1.enabled is False and cov2.enabled is False
    assert adapter.requested_names == [] and embedder.queries == []


def test_rrf_deduplication_merges_bns_bm25_and_dense_and_isolates_constitution():
    shared_bns_id = "bns_2023_s103_c00_4be2cdee723d88ba"
    other_bns_id = "bns_2023_s104_c00_9999999999999999"
    const_id = "const_v2_e3062f6f1011bdc6ea1a8db5"

    col = _FakeCollection(
        rows={
            "ids": [["bns_v1_aaaa", "bns_v1_bbbb"]],
            "documents": [["BNS 103 murder", "BNS 104 punishment"]],
            "metadatas": [[
                _bns_meta(source_chunk_id=shared_bns_id, section_number="103"),
                _bns_meta(source_chunk_id=other_bns_id, section_number="104"),
            ]],
            "distances": [[0.10, 0.35]],
        },
        total=50,
    )
    r = BnsDenseVectorRetrieverAdapter(chroma_adapter=_FakeBnsAdapter(col), enabled=True)
    vec_hits, _ = r.search_by_embedding(_unit_vec(0), k=5)

    bm25_hits = [
        {"chunk_id": shared_bns_id, "content": "BNS 103 murder", "metadata": {"document_type": "bns", "section_number": "103"}, "score": 9.5},
        {"chunk_id": const_id, "content": "Article 21 protection", "metadata": {"document_type": "constitution", "article_number": "21"}, "score": 4.2},
    ]

    fused = reciprocal_rank_fuse(bm25_results=bm25_hits, vector_results=vec_hits, rrf_constant=60)
    ids = [f["chunk_id"] for f in fused]
    assert len(ids) == 3  # shared_bns_id deduplicated; other_bns_id & const_id kept distinct
    shared_entry = next(f for f in fused if f["chunk_id"] == shared_bns_id)
    assert shared_entry["matched_channels"] == ["bm25", "vector"]
    # BM25 metadata is preserved on fused entry when BM25 inserts first (zero change to rrf_fusion.py).
    assert shared_entry["metadata"]["document_type"] == "bns"
    assert shared_entry["metadata"]["section_number"] == "103"
    # Vector-only hit preserves full vector provenance & source_sha256.
    vec_only_entry = next(f for f in fused if f["chunk_id"] == other_bns_id)
    assert vec_only_entry["matched_channels"] == ["vector"]
    assert vec_only_entry["metadata"]["vector_id"] == "bns_v1_bbbb"
    assert vec_only_entry["metadata"]["source_sha256"] == "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
    assert fused[0]["chunk_id"] == shared_bns_id


def test_constitution_retriever_unaffected():
    const_r = ChromaV2VectorRetrieverAdapter(enabled=False)
    assert const_r.collection_name == DEFAULT_V2_COLLECTION
    hits, cov = const_r.search_by_embedding(_unit_vec(0))
    assert hits == [] and cov.enabled is False
