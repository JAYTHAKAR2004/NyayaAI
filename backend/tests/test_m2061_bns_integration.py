"""M2-06.1 tests: BNS dense integration in UnifiedHybridRAGEngine & index_bns_v2 CLI wrapper."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import pytest

from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION, V1_PROTECTED_COLLECTION
from app.rag.indexing.bns_v2_adapter import (
    DEFAULT_BNS_V2_COLLECTION,
    build_bns_v2_provenance,
    convert_bns_chunks_to_v2,
    load_bns_chunks_jsonl,
)
from app.rag.indexing.chroma_v2_adapter import ChromaCollectionNotFoundError
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    LIVE_INDEXING_ENV_VAR,
)
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.bns_vector_retriever import BnsDenseVectorRetrieverAdapter
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine
from app.rag.retrieval.v2_vector_retriever import VectorCoverageInfo

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts import index_bns_v2  # noqa: E402

BNS_JSONL = BACKEND_ROOT / "data/legal_corpus/bns/bns_chunks.jsonl"
BNS_SOURCE_SHA = "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"


def _unit_vec(idx: int = 0, dim: int = DEFAULT_V2_DIMENSION) -> list[float]:
    v = [0.0] * dim
    v[idx] = 1.0
    return v


def _bns_hit(
    source_chunk_id: str,
    section_number: str = "103",
    content: str = "103. (1) Whoever commits murder shall be punished with death or imprisonment for life.",
    score: float = 0.12,
    **meta_overrides,
) -> dict:
    meta = {
        "document_id": "bns_2023",
        "document_type": "bns",
        "act_name": "THE BHARATIYA NYAYA SANHITA, 2023",
        "act_number": "No. 45 of 2023",
        "section_number": section_number,
        "section_title": "Punishment for murder.",
        "chapter_number": "VI",
        "source_chunk_id": source_chunk_id,
        "source_file": "bns_2023_official_gazette_original.pdf",
        "source_sha256": BNS_SOURCE_SHA,
        "source_version": "official_gazette_enacted_2023_12_25",
        "source_authority": "Ministry of Law and Justice (Legislative Department), Government of India",
        "source_reference": "bns_2023_official_gazette_original.pdf",
        "source_checksum": BNS_SOURCE_SHA,
        "effective_from": "2024-07-01",
        "language": "en",
        "is_synthetic": False,
        "vector_id": "bns_v1_000011112222333344445555",
    }
    if section_number == "106":
        meta["commencement_status"] = "not_in_force"
    meta.update(meta_overrides)
    return {
        "chunk_id": source_chunk_id,
        "id": source_chunk_id,
        "content": content,
        "metadata": meta,
        "vector_score": score,
    }


def _const_hit(
    chunk_id: str,
    article_number: str = "21",
    content: str = "21. Protection of life and personal liberty.",
    score: float = 0.15,
    **meta_overrides,
) -> dict:
    meta = {
        "document_id": "constitution_of_india_v2",
        "document_type": "constitution",
        "act_name": "Constitution of India",
        "article_number": article_number,
        "source": "constitution.pdf",
        "source_text_hash": "a" * 64,
        "corpus_version": "constitution_2026_pocket_6th_ed",
        "language": "en",
        "is_synthetic": False,
    }
    meta.update(meta_overrides)
    return {
        "chunk_id": chunk_id,
        "id": chunk_id,
        "content": content,
        "metadata": meta,
        "vector_score": score,
    }


class _CountingEmbedder:
    provider = "gemini"
    model_name = "gemini-embedding-001"

    def __init__(self, vec: list[float] | None = None, raise_exc: Exception | None = None):
        self._vec = vec if vec is not None else _unit_vec(0)
        self._raise_exc = raise_exc
        self.calls: list[str] = []

    def embed_query(self, query: str) -> list[float]:
        self.calls.append(query)
        if self._raise_exc is not None:
            raise self._raise_exc
        return self._vec


class _StubVectorAdapter:
    def __init__(
        self,
        *,
        collection_name: str,
        hits: list[dict] | None = None,
        enabled: bool = True,
        total_corpus_chunks: int = 450,
        indexed_chunks: int = 50,
        raise_exc: Exception | None = None,
    ):
        self.collection_name = collection_name
        self.enabled = enabled
        self.total_corpus_chunks = total_corpus_chunks
        self._hits = hits or []
        self._indexed_chunks = indexed_chunks
        self._raise_exc = raise_exc
        self.call_count = 0
        self.last_kwargs: dict = {}

    def search_by_embedding(self, _vec, **kwargs):
        self.call_count += 1
        self.last_kwargs = dict(kwargs)
        if self._raise_exc is not None:
            raise self._raise_exc
        ratio = round(min(1.0, self._indexed_chunks / float(self.total_corpus_chunks)), 4)
        cov = VectorCoverageInfo(
            enabled=self.enabled,
            collection_name=self.collection_name,
            indexed_chunks=self._indexed_chunks,
            total_corpus_chunks=self.total_corpus_chunks,
            is_partial=self._indexed_chunks < self.total_corpus_chunks,
            coverage_ratio=ratio,
            note=f"{self._indexed_chunks}/{self.total_corpus_chunks} indexed",
        )
        return list(self._hits), cov


class _StubConstBm25:
    def __init__(self, hits: list[dict]):
        self._hits = hits

    def search(self, _q: str, k: int = 5):
        return list(self._hits)[:k]


class _StubBnsBm25:
    def __init__(self, hits: list[dict]):
        self._hits = hits

    def retrieve(self, _q: str, top_k: int = 5):
        return list(self._hits)[:top_k]


# ---------------------------------------------------------------------------
# 1. UnifiedHybridRAGEngine: BNS dense, Constitution regression, RRF, attribution
# ---------------------------------------------------------------------------


def test_bns_dense_hybrid_rrf_dedup_and_source_attribution():
    bns_103_id = "bns_2023_s103_c00_4be2cdee723d88ba"
    bns_106_id = "bns_2023_s106_c00_0eb0b03de9b98f43"

    bns_vec = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        hits=[
            _bns_hit(bns_103_id, "103", score=0.10),
            _bns_hit(bns_106_id, "106", content="106. Causing death by negligence.", score=0.22),
        ],
        total_corpus_chunks=450,
        indexed_chunks=50,
    )
    const_vec = _StubVectorAdapter(
        collection_name=DEFAULT_V2_COLLECTION,
        hits=[_const_hit("const_v2_21")],
        total_corpus_chunks=801,
        indexed_chunks=50,
    )
    bns_bm25 = _StubBnsBm25([
        {"chunk_id": bns_103_id, "content": "103. Punishment for murder.", "score": 11.2, "metadata": {"section_number": "103", "source_file": "bns_2023_official_gazette_original.pdf", "source_sha256": BNS_SOURCE_SHA}},
    ])
    embedder = _CountingEmbedder()

    engine = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([]),
        bns_retriever=bns_bm25,
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
    )

    res = engine.search(
        "Section 103 BNS punishment for murder",
        top_k=5,
        filters={"document_type": "bns"},
    )
    assert res.retrieval_mode == "hybrid"
    assert res.diagnostics.degraded_mode is False
    assert res.diagnostics.bm25_status == "ok"
    assert res.diagnostics.vector_status == "ok"
    assert const_vec.call_count == 0  # isolated: Constitution not called on BNS filter
    assert bns_vec.call_count == 1
    assert len(embedder.calls) == 1

    top = res.candidates[0]
    assert top.chunk_id == bns_103_id
    assert set(top.matched_channels) == {"bm25", "vector"}
    assert top.citation.document_type == "bns"
    assert top.citation.provision_number == "103"
    assert top.citation.source_sha256 == BNS_SOURCE_SHA
    assert top.citation.effective_from == "2024-07-01"
    assert top.citation.verified is True

    sec106 = next(c for c in res.candidates if c.chunk_id == bns_106_id)
    assert sec106.matched_channels == ("vector",)
    assert sec106.citation.commencement_status == "not_in_force"
    assert "[NOT IN FORCE]" in sec106.citation.to_label()
    assert sec106.citation.verified is True


def test_constitution_retrieval_does_not_call_bns_vector_adapter():
    const_vec = _StubVectorAdapter(
        collection_name=DEFAULT_V2_COLLECTION,
        hits=[_const_hit("const_v2_21", "21")],
        total_corpus_chunks=801,
        indexed_chunks=50,
    )
    bns_vec = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        hits=[_bns_hit("bns_leak_1", "103")],
    )
    embedder = _CountingEmbedder()
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([_const_hit("const_v2_21", "21")]),
        bns_retriever=_StubBnsBm25([]),
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
    )

    # Unfiltered Constitution query ("Article 21") must isolate BNS vector adapter.
    res_unfiltered = engine.search("What does Article 21 protect?", top_k=5)
    assert res_unfiltered.retrieval_mode == "hybrid"
    assert const_vec.call_count == 1
    assert bns_vec.call_count == 0
    assert res_unfiltered.candidates[0].citation.document_type == "constitution"
    assert res_unfiltered.candidates[0].citation.provision_number == "21"

    # Filtered Constitution query must also keep BNS silent.
    res_filtered = engine.search("Article 21", top_k=5, filters={"document_type": "constitution"})
    assert res_filtered.retrieval_mode == "hybrid"
    assert const_vec.call_count == 2
    assert bns_vec.call_count == 0


def test_unfiltered_general_query_embeds_once_and_interleaves_both_corpora():
    const_vec = _StubVectorAdapter(
        collection_name=DEFAULT_V2_COLLECTION,
        hits=[_const_hit("const_a", "14", score=0.50), _const_hit("const_b", "15", score=0.60)],
        total_corpus_chunks=801,
        indexed_chunks=50,
    )
    bns_vec = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        hits=[_bns_hit("bns_a", "103", score=0.10), _bns_hit("bns_b", "104", score=0.11)],
        total_corpus_chunks=450,
        indexed_chunks=50,
    )
    embedder = _CountingEmbedder()
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([]),
        bns_retriever=_StubBnsBm25([]),
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
    )

    res = engine.search("criminal justice rights", top_k=2)
    assert res.retrieval_mode == "hybrid"
    assert len(embedder.calls) == 1  # single shared embedding call
    assert const_vec.call_count == 1
    assert bns_vec.call_count == 1
    # Interleaved candidate_k=2 preserves both corpora (one from each) before RRF.
    engine_tight = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([]),
        bns_retriever=_StubBnsBm25([]),
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
        candidate_k=2,
    )
    res_tight = engine_tight.search("criminal justice rights", top_k=2)
    doc_types = {c.citation.document_type for c in res_tight.candidates}
    assert doc_types == {"constitution", "bns"}


def test_ipc_abstention_blocks_both_bm25_and_vector_without_bns_substitution():
    const_vec = _StubVectorAdapter(
        collection_name=DEFAULT_V2_COLLECTION,
        raise_exc=AssertionError("Constitution vector must not run on IPC query"),
    )
    bns_vec = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        raise_exc=AssertionError("BNS vector must not run on IPC query"),
    )
    embedder = _CountingEmbedder(raise_exc=AssertionError("Embedder must not run on IPC query"))
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
    )

    r1 = engine.search("Section 302 IPC punishment", top_k=5)
    assert r1.law_framework == "ipc"
    assert r1.candidates == ()
    assert r1.temporal_warning is not None
    assert any("SOURCE NOT AVAILABLE" in w for w in r1.warnings)
    assert const_vec.call_count == 0 and bns_vec.call_count == 0 and embedder.calls == []

    r2 = engine.search("murder punishment", top_k=5, filters={"document_type": "ipc"})
    assert r2.candidates == ()
    assert const_vec.call_count == 0 and bns_vec.call_count == 0 and embedder.calls == []


def test_missing_bns_collection_and_partial_vector_degradation():
    const_vec = _StubVectorAdapter(
        collection_name=DEFAULT_V2_COLLECTION,
        hits=[_const_hit("const_v2_1", "14")],
        total_corpus_chunks=801,
        indexed_chunks=50,
    )
    missing_bns = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        raise_exc=ChromaCollectionNotFoundError("nyayaai_bns_2023_v1 not found"),
    )
    embedder = _CountingEmbedder()

    # Case A: BNS-only query fails gracefully to honest bm25_only_degraded.
    engine_bns = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([]),
        bns_retriever=_StubBnsBm25([{"chunk_id": "bns_1", "content": "103. Murder.", "score": 5.0, "metadata": {"section_number": "103"}}]),
        bns_vector_adapter=missing_bns,
        query_embedder=embedder,
    )
    res_bns = engine_bns.search("Section 103 BNS", filters={"document_type": "bns"})
    assert res_bns.retrieval_mode == "bm25_only_degraded"
    assert res_bns.diagnostics.vector_status == "error"
    assert res_bns.diagnostics.degraded_mode is True
    assert res_bns.candidates[0].chunk_id == "bns_1"

    # Case B: Unfiltered query where Constitution succeeds and BNS collection is missing.
    engine_both = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([_const_hit("const_v2_1", "14")]),
        bns_retriever=_StubBnsBm25([]),
        vector_adapter=const_vec,
        bns_vector_adapter=missing_bns,
        query_embedder=embedder,
    )
    res_both = engine_both.search("legal rights and criminal remedies")
    assert res_both.law_framework != "constitution"
    assert res_both.diagnostics.degraded_mode is True
    assert any("BNS vector retrieval failed" in n for n in res_both.diagnostics.notes)
    assert any(c.chunk_id == "const_v2_1" for c in res_both.candidates)


def test_cross_corpus_records_are_dropped_by_engine_defense_in_depth():
    rogue_bns = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        hits=[
            _bns_hit("rogue_const", "21", document_id="constitution_of_india_v2", document_type="constitution"),
            _bns_hit("rogue_ipc", "302", document_id="ipc_1860", document_type="ipc"),
            _bns_hit("valid_bns", "103"),
        ],
    )
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([]),
        bns_retriever=_StubBnsBm25([]),
        bns_vector_adapter=rogue_bns,
        query_embedder=_CountingEmbedder(),
    )
    res = engine.search("Section 103 BNS", filters={"document_type": "bns"})
    assert [c.chunk_id for c in res.candidates] == ["valid_bns"]


def test_health_snapshot_and_independent_bns_version_mismatch():
    const_vec = _StubVectorAdapter(
        collection_name=DEFAULT_V2_COLLECTION,
        hits=[_const_hit("const_1", "14")],
        total_corpus_chunks=801,
        indexed_chunks=50,
    )
    bns_vec = _StubVectorAdapter(
        collection_name=DEFAULT_BNS_V2_COLLECTION,
        hits=[_bns_hit("bns_1", "103")],
        total_corpus_chunks=450,
        indexed_chunks=50,
    )
    embedder = _CountingEmbedder()
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([]),
        bns_retriever=_StubBnsBm25([]),
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
    )

    # Pre-search snapshot performs zero I/O and reports indexed_chunks=None honestly.
    pre = engine.health_snapshot()
    assert pre["vector_enabled"] is True
    assert pre["constitution_vector_enabled"] is True
    assert pre["bns_vector_enabled"] is True
    assert pre["bns_vector_collection"] == DEFAULT_BNS_V2_COLLECTION
    assert pre["index_versions"]["bns_vector"] == "official_gazette_enacted_2023_12_25"
    assert pre["vector_coverage"]["bns"]["indexed_chunks"] is None
    assert pre["vector_coverage"]["bns"]["total_corpus_chunks"] == 450
    assert const_vec.call_count == 0 and bns_vec.call_count == 0

    engine.search("Section 103 BNS", filters={"document_type": "bns"})
    post = engine.health_snapshot()
    assert post["vector_coverage"]["bns"]["indexed_chunks"] == 50
    assert post["vector_coverage"]["bns"]["is_partial"] is True
    assert post["vector_coverage"]["constitution"]["indexed_chunks"] is None

    # BNS version mismatch disables ONLY BNS vector without disabling Constitution vector.
    mm_engine = UnifiedHybridRAGEngine(
        constitution_retriever=_StubConstBm25([_const_hit("const_1", "14")]),
        bns_retriever=_StubBnsBm25([]),
        vector_adapter=const_vec,
        bns_vector_adapter=bns_vec,
        query_embedder=embedder,
        bns_vector_corpus_version="stale_bns_v0",
    )
    bns_vec.call_count = 0
    const_vec.call_count = 0
    res_mm = mm_engine.search("legal rights and offences")
    assert res_mm.diagnostics.degraded_mode is True
    assert const_vec.call_count == 1
    assert bns_vec.call_count == 0
    assert any("BNS vector index skipped" in n for n in res_mm.diagnostics.notes)


# ---------------------------------------------------------------------------
# 2. Dedicated BNS indexing wrapper (`scripts/index_bns_v2.py`) — strictly offline
# ---------------------------------------------------------------------------


class _InMemoryBnsCollection:
    def __init__(self, name: str, metadata: dict):
        self.name = name
        self.metadata = dict(metadata)
        self.configuration_json = {"hnsw": {"space": "l2"}}
        self._docs: dict[str, dict] = {}

    def count(self) -> int:
        return len(self._docs)

    def get(self, ids=None, limit=None, include=None):
        if ids is not None:
            matched = [i for i in ids if i in self._docs]
            return {"ids": matched}
        keys = list(self._docs.keys())
        if limit is not None:
            keys = keys[:limit]
        out = {"ids": keys}
        if include and "embeddings" in include:
            out["embeddings"] = [self._docs[k]["embedding"] for k in keys]
        return out

    def add(self, *, ids, documents, metadatas, embeddings):
        for i, doc, meta, emb in zip(ids, documents, metadatas, embeddings):
            if i in self._docs:
                raise ValueError(f"Duplicate ID written: {i}")
            self._docs[i] = {"document": doc, "metadata": dict(meta), "embedding": list(emb)}


class _InMemoryBnsClient:
    def __init__(self, existing: _InMemoryBnsCollection | None = None):
        self._cols: dict[str, _InMemoryBnsCollection] = {}
        if existing is not None:
            self._cols[existing.name] = existing

    def list_collections(self):
        return list(self._cols.keys())

    def get_collection(self, name: str, **_kwargs):
        if name not in self._cols:
            raise ChromaCollectionNotFoundError(name)
        return self._cols[name]

    def create_collection(self, name: str, metadata=None, **_kwargs):
        col = _InMemoryBnsCollection(name, metadata or {})
        self._cols[name] = col
        return col


class _FakeBatchEmbedder:
    provider = "gemini"
    model_name = "gemini-embedding-001"

    def __init__(self):
        self.batch_sizes: list[int] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.batch_sizes.append(len(texts))
        return [_unit_vec(idx % DEFAULT_V2_DIMENSION) for idx in range(len(texts))]


def test_index_bns_v2_dry_run_and_security_gates(capsys):
    assert index_bns_v2.BNS_CLI_LIVE_CLIENT_WIRING_ENABLED is False

    rc = index_bns_v2.main([
        "--chunks-jsonl", str(BNS_JSONL),
        "--already-indexed-count", "50",
        "--dry-run",
    ])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["mode"] == "dry_run"
    assert payload["live_execution_gates"]["phase_2b_live_execution_enabled"] is False
    assert payload["live_execution_gates"]["bns_cli_live_client_wiring_enabled"] is False
    assert payload["planning"]["estimated_remaining_chunks"] == 400
    assert payload["planning"]["estimated_remaining_batches"] == 8
    assert payload["planning"]["batch_size"] == 50
    report = payload["dry_run_report"]
    assert report["target_collection"] == DEFAULT_BNS_V2_COLLECTION
    assert report["input_chunk_count"] == 450
    assert report["unique_chunk_id_count"] == 450
    assert report["duplicate_id_validation_passed"] is True
    assert report["scalar_metadata_valid"] is True
    assert report["validation_errors"] == []

    # Refuse protected v1, Constitution v2, and locked --execute.
    for bad_col in (V1_PROTECTED_COLLECTION, DEFAULT_V2_COLLECTION, "arbitrary_col"):
        assert index_bns_v2.main(["--target-collection", bad_col, "--dry-run"]) == 2
        capsys.readouterr()

    assert index_bns_v2.main(["--chunks-jsonl", str(BNS_JSONL), "--execute"]) == 2
    assert "locked internally" in capsys.readouterr().err


def test_index_bns_v2_skips_50_canary_duplicates_and_indexes_400_in_8_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys,
):
    prov = build_bns_v2_provenance()
    all_converted = convert_bns_chunks_to_v2(
        load_bns_chunks_jsonl(BNS_JSONL),
        expected_source_sha256=BNS_SOURCE_SHA,
    )
    assert len(all_converted) == 450

    col = _InMemoryBnsCollection(DEFAULT_BNS_V2_COLLECTION, prov.to_collection_metadata())
    # Pre-seed 50 simulated canary chunks.
    canary = all_converted[:50]
    col.add(
        ids=[r["id"] for r in canary],
        documents=[r["content"] for r in canary],
        metadatas=[dict(r["metadata"]) for r in canary],
        embeddings=[_unit_vec(0) for _ in canary],
    )
    client = _InMemoryBnsClient(existing=col)
    embedder = _FakeBatchEmbedder()
    lock_file = tmp_path / "bns_test.lock"

    monkeypatch.setattr("app.rag.indexing.v2_vector_indexer.PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setattr(index_bns_v2, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")

    # First run: skips 50 pre-existing, indexes remaining 400 in 8 batches of 50.
    rc1 = index_bns_v2.main(
        [
            "--chunks-jsonl", str(BNS_JSONL),
            "--batch-size", "50",
            "--pace-seconds", "0",
            "--lock-file", str(lock_file),
            "--execute",
        ],
        chroma_client=client,
        embedding_service=embedder,
    )
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)["result"]
    assert out1["skipped_existing_count"] == 50
    assert out1["indexed_count"] == 400
    assert out1["batches_executed"] == 8
    assert out1["remaining_chunks_count"] == 0
    assert embedder.batch_sizes == [50] * 8
    assert col.count() == 450
    assert not lock_file.exists()

    # Second run (idempotency): skips all 450, zero new embeddings!
    rc2 = index_bns_v2.main(
        [
            "--chunks-jsonl", str(BNS_JSONL),
            "--batch-size", "50",
            "--pace-seconds", "0",
            "--lock-file", str(lock_file),
            "--execute",
        ],
        chroma_client=client,
        embedding_service=embedder,
    )
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)["result"]
    assert out2["skipped_existing_count"] == 450
    assert out2["indexed_count"] == 0
    assert out2["batches_executed"] == 0
    assert len(embedder.batch_sizes) == 8  # no additional embedding calls

    # Lock contention blocks concurrent execution cleanly.
    lock_file.write_text("pid=99999\n", encoding="utf-8")
    rc_lock = index_bns_v2.main(
        [
            "--chunks-jsonl", str(BNS_JSONL),
            "--lock-file", str(lock_file),
            "--execute",
        ],
        chroma_client=client,
        embedding_service=embedder,
    )
    assert rc_lock == 2
    assert "lockfile already active" in capsys.readouterr().err
