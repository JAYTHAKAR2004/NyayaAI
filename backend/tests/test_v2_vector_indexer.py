"""Offline unit and security-hardening tests for Phase 2B / 2B.2 v2 vector indexer.

All tests run strictly offline using in-memory mocks and synthetic vectors:
no Docker, network access, Gemini API calls, or live ChromaDB connections.
"""

from __future__ import annotations

import ast
import copy
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import app.rag.indexing.v2_vector_indexer as v2_mod
from app.rag.indexing import (
    DEFAULT_CHROMA_HOST,
    DEFAULT_CHROMA_PORT,
    DEFAULT_V2_COLLECTION,
    DEFAULT_V2_DIMENSION,
    LIVE_INDEXING_ENV_VAR,
    MAX_CANARY_BATCHES,
    PHASE_2B_LIVE_EXECUTION_ENABLED,
    V1_PROTECTED_COLLECTION,
    ChromaCollectionNotFoundError,
    ChromaConnectionError,
    ChromaV2ClientAdapter,
    ChunkValidationError,
    ConcurrentIndexingError,
    EmbeddingValidationError,
    LiveIndexingDisabledError,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
    V2CollectionCreationResult,
    V2EmbeddingProvenance,
    V2VectorIndexer,
    validate_collection_provenance,
    validate_embedding_vectors,
    validate_target_collection_name,
)
from app.rag.indexing.v2_vector_indexer import _ProcessFileLock

CHUNKS_V2_PATH = BACKEND_ROOT / "reports" / "constitution_chunks_v2" / "chunks.jsonl"
CHROMA_ADAPTER_PATH = BACKEND_ROOT / "app" / "rag" / "indexing" / "chroma_v2_adapter.py"
VECTOR_RETRIEVER_PATH = BACKEND_ROOT / "app" / "rag" / "retrieval" / "vector_retriever.py"
V2_INDEXER_MODULE_PATH = BACKEND_ROOT / "app" / "rag" / "indexing" / "v2_vector_indexer.py"
CLI_SCRIPT_PATH = BACKEND_ROOT / "scripts" / "index_constitution_v2.py"


def _make_sample_chunks(*, count: int = 3, include_synthetic: bool = True) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    target_source = count - 1 if include_synthetic and count >= 1 else count
    for idx in range(1, target_source + 1):
        chunks.append(
            {
                "id": f"const_v2_art{idx:03d}",
                "content": f"{idx}. Sample constitutional provision text #{idx}.",
                "metadata": {
                    "corpus_version": "constitution_2026_pocket_6th_ed",
                    "unit_type": "article",
                    "article_number": str(idx),
                    "is_synthetic": False,
                    "pdf_start_page": 32 + idx,
                },
            }
        )
    if include_synthetic and count >= 1:
        chunks.append(
            {
                "id": "const_v2_art238_synth",
                "content": "[Synthetic Explanatory Record] Article 238 was repealed by the Seventh Amendment Act, 1956.",
                "metadata": {
                    "corpus_version": "constitution_2026_pocket_6th_ed",
                    "unit_type": "synthetic_explanatory_record",
                    "article_number": "238",
                    "is_synthetic": True,
                    "pdf_start_page": 0,
                },
            }
        )
    return chunks


def _unlock_mock_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Enable mock execution gates in-process only; never used with real ChromaDB/Gemini."""
    monkeypatch.setattr(v2_mod, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")


class FakeEmbeddingService:
    """In-memory mock embedding service producing deterministic synthetic vectors."""

    def __init__(
        self,
        *,
        provider: str = "gemini",
        model_name: str = "gemini-embedding-001",
        dimension: int = DEFAULT_V2_DIMENSION,
        override_vectors: Any = None,
        failures_by_call: dict[int, list[Exception]] | None = None,
    ) -> None:
        self.provider = provider
        self.model_name = model_name
        self.dimension = dimension
        self.override_vectors = override_vectors
        self.failures_by_call = {k: list(v) for k, v in (failures_by_call or {}).items()}
        self.calls: list[list[str]] = []
        self._call_counter = 0

    def embed_documents(self, texts: list[str]) -> Any:
        self._call_counter += 1
        self.calls.append(list(texts))
        queued = self.failures_by_call.get(self._call_counter)
        if queued:
            raise queued.pop(0)
        if self.override_vectors is not None:
            return self.override_vectors
        return [[0.01 * (idx + 1)] * self.dimension for idx in range(len(texts))]


class FakeChromaCollection:
    """In-memory mock ChromaDB collection handle with cached metadata snapshot behavior."""

    def __init__(
        self,
        name: str,
        metadata: dict[str, Any] | None = None,
        *,
        configuration_json: dict[str, Any] | None = None,
        return_numpy_embeddings: bool = False,
        _records: dict[str, dict[str, Any]] | None = None,
        _get_calls: list[dict[str, Any]] | None = None,
        _add_calls: list[dict[str, Any]] | None = None,
        _on_add: Any = None,
    ) -> None:
        self.name = name
        self.metadata = copy.deepcopy(metadata)
        self.configuration_json = copy.deepcopy(configuration_json) if configuration_json is not None else None
        self.return_numpy_embeddings = return_numpy_embeddings
        self.records: dict[str, dict[str, Any]] = _records if _records is not None else {}
        self.get_calls: list[dict[str, Any]] = _get_calls if _get_calls is not None else []
        self.add_calls: list[dict[str, Any]] = _add_calls if _add_calls is not None else []
        self._on_add = _on_add

    def count(self) -> int:
        return len(self.records)

    def get(
        self,
        ids: list[str] | None = None,
        limit: int | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        self.get_calls.append({"ids": ids, "limit": limit, "include": include})
        inc = set(include or [])
        if ids is not None:
            matched = [cid for cid in ids if cid in self.records]
        else:
            matched = list(self.records.keys())
            if limit is not None:
                matched = matched[:limit]

        out: dict[str, Any] = {"ids": matched}
        if "embeddings" in inc:
            embs = [self.records[cid]["embedding"] for cid in matched]
            out["embeddings"] = np.array(embs, dtype=np.float32) if self.return_numpy_embeddings and embs else embs
        if "metadatas" in inc:
            out["metadatas"] = [self.records[cid]["metadata"] for cid in matched]
        if "documents" in inc:
            out["documents"] = [self.records[cid]["document"] for cid in matched]
        return out

    def add(
        self,
        *,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict[str, Any]],
        embeddings: list[list[float]],
    ) -> None:
        self.add_calls.append(
            {
                "ids": list(ids),
                "documents": list(documents),
                "metadatas": list(metadatas),
                "embeddings_count": len(embeddings),
            }
        )
        for cid, doc, meta, emb in zip(ids, documents, metadatas, embeddings):
            self.records[cid] = {
                "document": doc,
                "metadata": dict(meta),
                "embedding": list(emb),
            }
        if self._on_add is not None:
            self._on_add(self, ids)


class FakeChromaClient:
    """In-memory mock ChromaDB client returning fresh metadata snapshots per `get_collection`."""

    def __init__(
        self,
        initial_collections: list[FakeChromaCollection] | None = None,
        *,
        drop_created_metadata: bool = False,
        return_wrong_handle_name: str | None = None,
        simulate_create_race_collection: FakeChromaCollection | None = None,
        mutate_server_metadata_on_get_count: tuple[int, dict[str, Any] | None] | None = None,
    ) -> None:
        self.collections: dict[str, FakeChromaCollection] = {
            c.name: c for c in (initial_collections or [])
        }
        self.created_calls: list[dict[str, Any]] = []
        self.get_collection_calls: list[str] = []
        self.list_calls = 0
        self.drop_created_metadata = drop_created_metadata
        self.return_wrong_handle_name = return_wrong_handle_name
        self.simulate_create_race_collection = simulate_create_race_collection
        self.mutate_server_metadata_on_get_count = mutate_server_metadata_on_get_count

    def list_collections(self) -> list[FakeChromaCollection]:
        self.list_calls += 1
        return list(self.collections.values())

    def get_collection(self, name: str) -> FakeChromaCollection:
        self.get_collection_calls.append(name)
        if (
            self.mutate_server_metadata_on_get_count is not None
            and len(self.get_collection_calls) == self.mutate_server_metadata_on_get_count[0]
            and name in self.collections
        ):
            self.collections[name].metadata = copy.deepcopy(self.mutate_server_metadata_on_get_count[1])

        if name not in self.collections:
            raise KeyError(f"Collection '{name}' does not exist")
        server_col = self.collections[name]
        handle_name = self.return_wrong_handle_name or server_col.name
        return FakeChromaCollection(
            name=handle_name,
            metadata=server_col.metadata,
            configuration_json=server_col.configuration_json,
            return_numpy_embeddings=server_col.return_numpy_embeddings,
            _records=server_col.records,
            _get_calls=server_col.get_calls,
            _add_calls=server_col.add_calls,
            _on_add=server_col._on_add,
        )

    def create_collection(
        self,
        name: str,
        metadata: dict[str, Any] | None = None,
    ) -> FakeChromaCollection:
        self.created_calls.append({"name": name, "metadata": dict(metadata or {})})
        if self.simulate_create_race_collection is not None:
            race_col = self.simulate_create_race_collection
            self.collections[name] = race_col
            self.simulate_create_race_collection = None
            raise RuntimeError(f"Collection {name} already exists")
        stored_meta = None if self.drop_created_metadata else (dict(metadata) if metadata else None)
        col = FakeChromaCollection(
            name=self.return_wrong_handle_name or name,
            metadata=stored_meta,
            configuration_json={"hnsw": {"space": stored_meta["hnsw:space"]}} if stored_meta and "hnsw:space" in stored_meta else None,
        )
        self.collections[name] = col
        return FakeChromaCollection(
            name=col.name,
            metadata=col.metadata,
            configuration_json=col.configuration_json,
            return_numpy_embeddings=col.return_numpy_embeddings,
            _records=col.records,
            _get_calls=col.get_calls,
            _add_calls=col.add_calls,
            _on_add=col._on_add,
        )


def test_1_default_target_and_immutable_properties():
    assert PHASE_2B_LIVE_EXECUTION_ENABLED is False
    indexer = V2VectorIndexer()
    assert indexer.target_collection == DEFAULT_V2_COLLECTION == "nyayaai_constitution_v2"
    assert indexer.provenance.embedding_provider == "gemini"
    assert indexer.provenance.embedding_model == "gemini-embedding-001"
    assert indexer.provenance.embedding_dimension == 3072
    assert indexer.provenance.to_collection_metadata()["hnsw:space"] == "l2"

    with pytest.raises(AttributeError):
        indexer.target_collection = V1_PROTECTED_COLLECTION  # type: ignore[misc]
    with pytest.raises(AttributeError):
        indexer.provenance = V2EmbeddingProvenance(embedding_model="other")  # type: ignore[misc]


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"embedding_provider": ""},
        {"embedding_model": "   "},
        {"corpus_version": ""},
        {"chunker_version": " "},
        {"source": ""},
        {"distance_metric": ""},
        {"distance_metric": "euclidean"},
        {"embedding_dimension": 0},
        {"embedding_dimension": -1},
        {"embedding_dimension": True},
    ],
)
def test_1b_invalid_provenance_rejected_at_construction_before_dry_run(bad_kwargs: dict[str, Any]):
    with pytest.raises(ProvenanceValidationError):
        V2EmbeddingProvenance(**bad_kwargs)


@pytest.mark.parametrize(
    "bad_name",
    [
        V1_PROTECTED_COLLECTION,
        "NYAYAAI_LEGAL_DOCUMENTS",
        "NyayaAI_Legal_Documents",
        "  nyayaai_legal_documents  ",
        "",
        "   ",
        "ab",
        "bad..name",
        "invalid space name",
        None,
    ],
)
def test_2_3_4_rejects_v1_case_insensitive_empty_and_invalid_targets(bad_name: Any):
    with pytest.raises(UnsafeTargetCollectionError):
        validate_target_collection_name(bad_name)
    with pytest.raises(UnsafeTargetCollectionError):
        V2VectorIndexer(target_collection=bad_name)


def test_5_all_seven_provenance_fields_plus_mandatory_hnsw_space_and_configuration_json(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    expected = V2EmbeddingProvenance()
    full_meta = expected.to_collection_metadata()
    validate_collection_provenance(
        full_meta,
        expected,
        collection_configuration={"hnsw": {"space": "l2"}},
    )

    # Missing ANY required field (including hnsw:space) or None/empty metadata is rejected
    for missing_key in (
        "embedding_provider",
        "embedding_model",
        "embedding_dimension",
        "corpus_version",
        "chunker_version",
        "source",
        "distance_metric",
        "hnsw:space",
    ):
        incomplete = {k: v for k, v in full_meta.items() if k != missing_key}
        with pytest.raises(ProvenanceValidationError):
            validate_collection_provenance(incomplete, expected)

    for empty_meta in (None, {}):
        with pytest.raises(ProvenanceValidationError):
            validate_collection_provenance(empty_meta, expected)

    # Mismatch in any of the 7 fields + hnsw:space is rejected
    for key, wrong_val in (
        ("embedding_provider", "bge"),
        ("embedding_model", "text-embedding-004"),
        ("embedding_dimension", 1024),
        ("embedding_dimension", True),
        ("corpus_version", "Constitution v1"),
        ("chunker_version", "v1"),
        ("source", "other.pdf"),
        ("distance_metric", "cosine"),
        ("hnsw:space", "cosine"),
    ):
        altered = dict(full_meta)
        altered[key] = wrong_val
        with pytest.raises(ProvenanceValidationError):
            validate_collection_provenance(altered, expected)

    # Conflicting ChromaDB 1.5.9 configuration_json HNSW space is rejected
    with pytest.raises(ProvenanceValidationError, match="configuration_json HNSW space mismatch"):
        validate_collection_provenance(
            full_meta,
            expected,
            collection_configuration={"hnsw": {"space": "cosine"}},
        )

    # Stored sample vector dimension mismatch rejected
    with pytest.raises(ProvenanceValidationError, match="Stored vector dimension mismatch"):
        validate_collection_provenance(full_meta, expected, existing_vector_dimension=1024)

    # Missing metadata on existing collection rejected before embedding/write
    v2_null_meta = FakeChromaCollection(name=DEFAULT_V2_COLLECTION, metadata=None)
    client = FakeChromaClient([v2_null_meta])
    emb = FakeEmbeddingService()
    indexer = V2VectorIndexer(
        embedding_service=emb,
        chroma_client=client,
        pace_seconds=0,
        lock_file=tmp_path / "lock",
    )
    with pytest.raises(ProvenanceValidationError, match="lacks explicit embedding provenance"):
        indexer.index_chunks(_make_sample_chunks(), execute=True)
    assert emb.calls == []
    assert v2_null_meta.add_calls == []


def test_6_missing_metadata_after_collection_creation_fails_safely(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    client = FakeChromaClient(drop_created_metadata=True)
    emb = FakeEmbeddingService()
    indexer = V2VectorIndexer(
        embedding_service=emb,
        chroma_client=client,
        pace_seconds=0,
        lock_file=tmp_path / "lock",
    )
    with pytest.raises(ProvenanceValidationError, match="lacks explicit embedding provenance"):
        indexer.index_chunks(_make_sample_chunks(), execute=True)
    assert emb.calls == []
    assert client.collections[DEFAULT_V2_COLLECTION].add_calls == []
    assert client.get_collection_calls == [DEFAULT_V2_COLLECTION]


def test_7_numpy_vector_compatibility_overflow_and_finiteness_checks():
    np_vecs = np.full((2, 3072), 0.25, dtype=np.float32)
    validate_embedding_vectors(np_vecs, expected_count=2, expected_dimension=3072)

    with pytest.raises(EmbeddingValidationError, match="must not be empty"):
        validate_embedding_vectors([], expected_count=1, expected_dimension=3072)
    with pytest.raises(EmbeddingValidationError, match="count mismatch"):
        validate_embedding_vectors([[0.1] * 3072], expected_count=2, expected_dimension=3072)
    with pytest.raises(EmbeddingValidationError, match="wrong dimension"):
        validate_embedding_vectors([[0.1] * 768], expected_count=1, expected_dimension=3072)

    for bad_val in (math.nan, math.inf, -math.inf):
        bad_vec = np.zeros(3072, dtype=np.float32)
        bad_vec[-1] = bad_val
        with pytest.raises(EmbeddingValidationError, match="non-finite"):
            validate_embedding_vectors([bad_vec], expected_count=1, expected_dimension=3072)

    with pytest.raises(EmbeddingValidationError, match="non-numeric"):
        validate_embedding_vectors([[True] * 3072], expected_count=1, expected_dimension=3072)
    with pytest.raises(EmbeddingValidationError, match="non-numeric"):
        validate_embedding_vectors(np.array([[True] * 3072]), expected_count=1, expected_dimension=3072)
    with pytest.raises(EmbeddingValidationError, match="overflows float64"):
        validate_embedding_vectors([[10**400] + [0.0] * 3071], expected_count=1, expected_dimension=3072)


def test_8_numpy_ndarray_chromadb_resume_and_partial_batch_failure_recovery(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    chunks = _make_sample_chunks(count=4, include_synthetic=True)

    client = FakeChromaClient()
    failing_emb = FakeEmbeddingService(
        failures_by_call={2: [RuntimeError("401 invalid_api_key")]}
    )
    sleeps: list[float] = []
    indexer1 = V2VectorIndexer(
        embedding_service=failing_emb,
        chroma_client=client,
        batch_size=2,
        pace_seconds=5.0,
        sleep_fn=sleeps.append,
        lock_file=tmp_path / "lock",
    )
    with pytest.raises(RuntimeError, match="401"):
        indexer1.index_chunks(chunks, execute=True)

    server_col = client.collections[DEFAULT_V2_COLLECTION]
    assert server_col.count() == 2
    assert len(server_col.add_calls) == 1
    assert len(failing_emb.calls) == 2
    assert sleeps == [5.0]

    server_col.return_numpy_embeddings = True
    server_col.add_calls.clear()
    resume_sleeps: list[float] = []
    resume_emb = FakeEmbeddingService()
    indexer2 = V2VectorIndexer(
        embedding_service=resume_emb,
        chroma_client=client,
        batch_size=2,
        pace_seconds=5.0,
        sleep_fn=resume_sleeps.append,
        lock_file=tmp_path / "lock",
    )
    res = indexer2.index_chunks(chunks, execute=True)
    assert res.skipped_existing_count == 2
    assert res.indexed_count == 2
    assert res.synthetic_indexed_count == 1
    assert res.batches_executed == 1
    assert len(resume_emb.calls) == 1
    assert len(resume_emb.calls[0]) == 2
    assert server_col.count() == 4
    assert server_col.records["const_v2_art238_synth"]["metadata"]["is_synthetic"] is True


@pytest.mark.parametrize(
    "retryable_msg",
    [
        "429 RESOURCE_EXHAUSTED (request_id=req_940412, quota=400)",
        "503 Service Unavailable (trace=tx_8401, shard=403, req=req_400)",
        "429 Too Many Requests: upstream port 8403 busy, limit 400 exceeded (id=404)",
    ],
)
def test_9_retry_with_400_digits_in_429_503_and_retry_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    retryable_msg: str,
):
    _unlock_mock_execution(monkeypatch)
    chunks = _make_sample_chunks(count=2, include_synthetic=False)

    # First call fails transiently (with 400/401/403/404 digits embedded) then succeeds
    client_ok = FakeChromaClient()
    sleeps_ok: list[float] = []
    emb_ok = FakeEmbeddingService(failures_by_call={1: [RuntimeError(retryable_msg)]})
    res = V2VectorIndexer(
        embedding_service=emb_ok,
        chroma_client=client_ok,
        batch_size=2,
        pace_seconds=0,
        max_retries=3,
        base_backoff_seconds=2.0,
        max_backoff_seconds=10.0,
        sleep_fn=sleeps_ok.append,
        lock_file=tmp_path / "lock_ok",
    ).index_chunks(chunks, execute=True)
    assert res.indexed_count == 2
    assert len(emb_ok.calls) == 2
    assert sleeps_ok == [2.0]


def test_9b_retry_exhaustion_and_structured_permanent_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    chunks = _make_sample_chunks(count=2, include_synthetic=False)

    # Retry exhaustion: 3 consecutive 503 errors with max_retries=3 -> 3 calls, 2 sleeps [2.0, 4.0]
    client = FakeChromaClient()
    sleeps: list[float] = []
    emb_exhaust = FakeEmbeddingService(
        failures_by_call={
            1: [RuntimeError("503 Unavailable #1")],
            2: [RuntimeError("503 Unavailable #2")],
            3: [RuntimeError("503 Unavailable #3")],
        }
    )
    with pytest.raises(RuntimeError, match="503 Unavailable #3"):
        V2VectorIndexer(
            embedding_service=emb_exhaust,
            chroma_client=client,
            batch_size=2,
            pace_seconds=0,
            max_retries=3,
            base_backoff_seconds=2.0,
            max_backoff_seconds=10.0,
            sleep_fn=sleeps.append,
            lock_file=tmp_path / "lock_exhaust",
        ).index_chunks(chunks, execute=True)
    assert len(emb_exhaust.calls) == 3
    assert sleeps == [2.0, 4.0]

    # Genuine HTTP 404 / 401 via structured status_code attribute never retries
    class HttpStatusErr(RuntimeError):
        status_code = 403

    sleeps_perm: list[float] = []
    emb_perm = FakeEmbeddingService(failures_by_call={1: [HttpStatusErr("Forbidden")]})
    with pytest.raises(HttpStatusErr):
        V2VectorIndexer(
            embedding_service=emb_perm,
            chroma_client=FakeChromaClient(),
            max_retries=3,
            sleep_fn=sleeps_perm.append,
            lock_file=tmp_path / "lock_perm",
        ).index_chunks(chunks, execute=True)
    assert len(emb_perm.calls) == 1
    assert sleeps_perm == []


def test_10_rejects_nan_inf_metadata_in_dry_run_and_empty_chunks_before_chromadb(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    client = FakeChromaClient()
    emb = FakeEmbeddingService()
    indexer = V2VectorIndexer(
        embedding_service=emb,
        chroma_client=client,
        pace_seconds=0,
        lock_file=tmp_path / "lock",
    )

    with pytest.raises(ChunkValidationError, match="must not be empty"):
        indexer.index_chunks([], execute=True)
    assert client.list_calls == 0
    assert client.created_calls == []
    assert client.collections == {}

    for bad_num in (math.nan, math.inf, -math.inf):
        bad_chunk = {
            "id": "const_v2_bad_meta",
            "content": "Valid content.",
            "metadata": {"is_synthetic": False, "score": bad_num},
        }
        rep = indexer.dry_run([bad_chunk])
        assert rep.scalar_metadata_valid is False
        assert any("non-finite float metadata" in err for err in rep.validation_errors)
        with pytest.raises(ChunkValidationError, match="non-finite float metadata"):
            indexer.index_chunks([bad_chunk], execute=True)
        assert client.created_calls == []


def test_11_wrong_collection_handle_and_fresh_server_metadata_refresh_per_batch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    chunks = _make_sample_chunks(count=4, include_synthetic=False)

    # Wrong collection handle returned by client is rejected
    wrong_client = FakeChromaClient(
        [FakeChromaCollection(DEFAULT_V2_COLLECTION, metadata=V2EmbeddingProvenance().to_collection_metadata())],
        return_wrong_handle_name="wrong_other_collection",
    )
    with pytest.raises(UnsafeTargetCollectionError, match="Collection handle name mismatch"):
        V2VectorIndexer(
            embedding_service=FakeEmbeddingService(),
            chroma_client=wrong_client,
            lock_file=tmp_path / "lock1",
        ).index_chunks(chunks, execute=True)

    # Mutate SERVER metadata right after batch 1 commits while old handle metadata stays stale:
    # calls: 1=post-create, 2=pre-batch1-embed, 3=pre-batch1-write, 4=pre-batch2-embed (mutated!)
    tampered_meta = V2EmbeddingProvenance().to_collection_metadata()
    tampered_meta["embedding_model"] = "tampered-server-model"
    refresh_client = FakeChromaClient(
        mutate_server_metadata_on_get_count=(4, tampered_meta)
    )
    emb = FakeEmbeddingService()
    with pytest.raises(ProvenanceValidationError, match="Embedding model mismatch"):
        V2VectorIndexer(
            embedding_service=emb,
            chroma_client=refresh_client,
            batch_size=2,
            pace_seconds=0,
            lock_file=tmp_path / "lock2",
        ).index_chunks(chunks, execute=True)

    # Batch 1 completed via get_collection refreshes 1..3; batch 2 aborted on refresh #4 before embed!
    assert len(refresh_client.collections[DEFAULT_V2_COLLECTION].add_calls) == 1
    assert len(emb.calls) == 1
    assert len(refresh_client.get_collection_calls) == 4


def test_12_lockfile_cleanup_on_write_failure_and_in_loop_duplicate_recheck(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    # (a) H-1 / L-2: If os.write raises in _ProcessFileLock.__enter__, fd closes, lockfile unlinks, exception propagates
    leak_lock_path = tmp_path / "leak.lock"
    orig_write = os.write

    def fail_write(fd: int, data: bytes) -> int:
        raise OSError("Simulated disk full")

    monkeypatch.setattr(os, "write", fail_write)
    lock_obj = _ProcessFileLock(leak_lock_path)
    with pytest.raises(OSError, match="Simulated disk full"):
        with lock_obj:
            pass
    monkeypatch.setattr(os, "write", orig_write)
    assert lock_obj._fd is None
    assert not leak_lock_path.exists()

    # Subsequent lock acquisition succeeds cleanly AND __exit__ preserves original error if unlink fails
    def fail_unlink(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("Simulated unlink EPERM")

    with pytest.raises(ValueError, match="original indexing error"):
        with _ProcessFileLock(leak_lock_path):
            monkeypatch.setattr(Path, "unlink", fail_unlink)
            raise ValueError("original indexing error")
    monkeypatch.undo()
    if leak_lock_path.exists():
        leak_lock_path.unlink()

    # (b) Concurrent ID inserted AFTER pre-loop filter (between batch 1 and batch 2)
    _unlock_mock_execution(monkeypatch)
    chunks = _make_sample_chunks(count=4, include_synthetic=False)

    def inject_concurrent_id_after_batch1(col: FakeChromaCollection, written_ids: list[str]) -> None:
        if "const_v2_art001" in written_ids and "const_v2_art003" not in col.records:
            col.records["const_v2_art003"] = {
                "document": chunks[2]["content"],
                "metadata": dict(chunks[2]["metadata"], chunk_id="const_v2_art003"),
                "embedding": [0.9] * 3072,
            }

    server_col = FakeChromaCollection(
        DEFAULT_V2_COLLECTION,
        metadata=V2EmbeddingProvenance().to_collection_metadata(),
        configuration_json={"hnsw": {"space": "l2"}},
        _on_add=inject_concurrent_id_after_batch1,
    )
    client = FakeChromaClient([server_col])
    emb = FakeEmbeddingService()

    res = V2VectorIndexer(
        embedding_service=emb,
        chroma_client=client,
        batch_size=2,
        pace_seconds=0,
        lock_file=tmp_path / "race.lock",
    ).index_chunks(chunks, execute=True)

    # Batch 1 embedded & wrote [art001, art002]; in-loop recheck caught art003 -> batch 2 embedded only [art004]!
    assert res.skipped_existing_count == 1
    assert res.indexed_count == 3
    assert [len(call) for call in emb.calls] == [2, 1]
    assert emb.calls[1] == [chunks[3]["content"]]
    assert not (tmp_path / "race.lock").exists()


def test_12b_active_lockfile_and_collection_creation_race_handling(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    chunks = _make_sample_chunks(count=2, include_synthetic=False)
    lock_path = tmp_path / "active.lock"
    lock_path.write_text("pid=99999\n", encoding="utf-8")

    client = FakeChromaClient()
    emb = FakeEmbeddingService()
    with pytest.raises(ConcurrentIndexingError, match="lockfile already active"):
        V2VectorIndexer(
            embedding_service=emb,
            chroma_client=client,
            lock_file=lock_path,
        ).index_chunks(chunks, execute=True)
    assert emb.calls == []
    assert client.created_calls == []
    lock_path.unlink()

    race_col = FakeChromaCollection(
        DEFAULT_V2_COLLECTION,
        metadata=V2EmbeddingProvenance().to_collection_metadata(),
        configuration_json={"hnsw": {"space": "l2"}},
    )
    race_client = FakeChromaClient(simulate_create_race_collection=race_col)
    res = V2VectorIndexer(
        embedding_service=emb,
        chroma_client=race_client,
        pace_seconds=0,
        lock_file=lock_path,
    ).index_chunks(chunks, execute=True)
    assert res.indexed_count == 2
    assert not lock_path.exists()


def test_13_execution_gate_bypass_prevention_and_internal_lock(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    emb = FakeEmbeddingService()
    client = FakeChromaClient()
    indexer = V2VectorIndexer(embedding_service=emb, chroma_client=client, lock_file=tmp_path / "lock")
    chunks = _make_sample_chunks()

    with pytest.raises(TypeError):
        indexer.index_chunks(chunks, execute=True, env={LIVE_INDEXING_ENV_VAR: "true"})  # type: ignore[call-arg]

    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")
    with pytest.raises(LiveIndexingDisabledError, match="PHASE_2B_LIVE_EXECUTION_ENABLED=False"):
        indexer.index_chunks(chunks, execute=True)

    monkeypatch.setattr(v2_mod, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.delenv(LIVE_INDEXING_ENV_VAR, raising=False)
    with pytest.raises(LiveIndexingDisabledError):
        indexer.index_chunks(chunks, execute=True)

    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "false")
    with pytest.raises(LiveIndexingDisabledError):
        indexer.index_chunks(chunks, execute=True)

    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")
    with pytest.raises(LiveIndexingDisabledError):
        indexer.index_chunks(chunks, execute=False)

    assert emb.calls == []
    assert client.created_calls == []


def test_14_dry_run_never_calls_external_services_and_checks_801_chunks():
    emb = FakeEmbeddingService()
    client = FakeChromaClient()
    indexer = V2VectorIndexer(embedding_service=emb, chroma_client=client, batch_size=50)

    dup = _make_sample_chunks(count=2, include_synthetic=False)
    dup.append(dict(dup[0]))
    dup_report = indexer.dry_run(dup)
    assert dup_report.duplicate_id_validation_passed is False
    assert dup_report.duplicate_chunk_ids == [dup[0]["id"]]

    if CHUNKS_V2_PATH.exists():
        real_report = indexer.dry_run(CHUNKS_V2_PATH)
        assert real_report.input_chunk_count == 801
        assert real_report.source_derived_chunk_count == 800
        assert real_report.synthetic_chunk_count == 1
        assert real_report.unique_chunk_id_count == 801
        assert real_report.duplicate_id_validation_passed is True
        assert real_report.scalar_metadata_valid is True
        assert real_report.estimated_batch_count == 17
        assert real_report.validation_errors == []
        assert emb.calls == []
        assert client.created_calls == []


def test_15_module_import_no_chromadb_and_v1_retriever_untouched():
    probe = (
        "import chromadb; "
        "chromadb.HttpClient = lambda *a, **k: (_ for _ in ()).throw(AssertionError('HttpClient called on import')); "
        "from app.rag.indexing import V2VectorIndexer; "
        "print(V2VectorIndexer().target_collection)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == DEFAULT_V2_COLLECTION

    retriever_src = VECTOR_RETRIEVER_PATH.read_text(encoding="utf-8")
    assert 'collection_name="nyayaai_legal_documents"' in retriever_src

    indexer_tree = ast.parse(V2_INDEXER_MODULE_PATH.read_text(encoding="utf-8"))
    imported_names: set[str] = set()
    for node in ast.walk(indexer_tree):
        if isinstance(node, ast.Import):
            imported_names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_names.add(node.module)
    assert all("vector_retriever" not in name for name in imported_names)


def test_16_cli_argument_validation_error_files_and_explicit_execute_refusal(tmp_path: Path):
    base_env = {k: v for k, v in os.environ.items() if k != LIVE_INDEXING_ENV_VAR}

    # Invalid batch size returns exit code 2
    p_bad_bs = subprocess.run(
        [sys.executable, str(CLI_SCRIPT_PATH), "--batch-size", "0"],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=base_env,
    )
    assert p_bad_bs.returncode == 2
    assert "ERROR:" in p_bad_bs.stderr

    # Protected v1 target returns exit code 2
    p_v1 = subprocess.run(
        [sys.executable, str(CLI_SCRIPT_PATH), "--target-collection", "NYAYAAI_LEGAL_DOCUMENTS"],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=base_env,
    )
    assert p_v1.returncode == 2

    # Missing JSONL returns clean exit code 2
    p_missing = subprocess.run(
        [sys.executable, str(CLI_SCRIPT_PATH), "--chunks-jsonl", str(tmp_path / "does_not_exist.jsonl")],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=base_env,
    )
    assert p_missing.returncode == 2
    assert "ERROR:" in p_missing.stderr

    # Malformed JSON returns clean exit code 2
    bad_jsonl = tmp_path / "bad.jsonl"
    bad_jsonl.write_text("{not valid json\n", encoding="utf-8")
    p_malformed = subprocess.run(
        [sys.executable, str(CLI_SCRIPT_PATH), "--chunks-jsonl", str(bad_jsonl)],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=base_env,
    )
    assert p_malformed.returncode == 2
    assert "ERROR:" in p_malformed.stderr

    # --execute WITH env opt-in returns exit code 2 due to internal lock
    unlocked_env = dict(base_env)
    unlocked_env[LIVE_INDEXING_ENV_VAR] = "true"
    p_locked = subprocess.run(
        [sys.executable, str(CLI_SCRIPT_PATH), "--execute"],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=unlocked_env,
    )
    assert p_locked.returncode == 2
    assert "PHASE_2B_LIVE_EXECUTION_ENABLED=False" in p_locked.stderr

    # Even if internal lock were patched True in-process, CLI --execute explicitly refuses instead of falling back to dry-run
    probe_unlocked_cli = (
        "import sys; "
        "import app.rag.indexing.v2_vector_indexer as v2m; "
        "import scripts.index_constitution_v2 as cli; "
        "v2m.PHASE_2B_LIVE_EXECUTION_ENABLED = True; "
        "cli.PHASE_2B_LIVE_EXECUTION_ENABLED = True; "
        "sys.argv = ['index_constitution_v2.py', '--execute']; "
        "raise SystemExit(cli.main())"
    )
    p_no_fallthrough = subprocess.run(
        [sys.executable, "-c", probe_unlocked_cli],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=unlocked_env,
    )
    assert p_no_fallthrough.returncode == 2
    assert "refusing to fall back to dry-run" in p_no_fallthrough.stderr
    assert p_no_fallthrough.stdout.strip() == ""

    # Default dry-run exits 0 with valid JSON payload
    p_dry = subprocess.run(
        [sys.executable, str(CLI_SCRIPT_PATH)],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        env=base_env,
        check=True,
    )
    payload = json.loads(p_dry.stdout)
    assert payload["live_execution_gates"]["phase_2b_live_execution_enabled"] is False
    assert payload["dry_run_report"]["input_chunk_count"] == 801
    assert payload["dry_run_report"]["estimated_batch_count"] == 17


# ---------------------------------------------------------------------------
# Phase 2C.6 — ChromaV2ClientAdapter, Collection-Only, Canary & CLI Tests
# ---------------------------------------------------------------------------


class FakeRawChromaHttpClient:
    """In-memory mock of `chromadb.HttpClient` tracking `embedding_function` kwargs."""

    def __init__(
        self,
        *,
        initial_collections: list[FakeChromaCollection] | None = None,
        drop_created_metadata: bool = False,
        fail_with: Exception | None = None,
    ) -> None:
        self.collections: dict[str, FakeChromaCollection] = {
            c.name: c for c in (initial_collections or [])
        }
        self.drop_created_metadata = drop_created_metadata
        self.fail_with = fail_with
        self.create_calls: list[dict[str, Any]] = []
        self.get_calls: list[dict[str, Any]] = []
        self.list_calls = 0
        self.heartbeat_calls = 0

    def _maybe_fail(self) -> None:
        if self.fail_with is not None:
            raise self.fail_with

    def heartbeat(self) -> int:
        self.heartbeat_calls += 1
        self._maybe_fail()
        return 123456789

    def list_collections(self) -> list[FakeChromaCollection]:
        self.list_calls += 1
        self._maybe_fail()
        return list(self.collections.values())

    def get_collection(self, name: str, **kwargs: Any) -> FakeChromaCollection:
        self.get_calls.append({"name": name, "kwargs": dict(kwargs)})
        self._maybe_fail()
        if name not in self.collections:
            raise KeyError(f"Collection [{name}] does not exist.")
        server_col = self.collections[name]
        return FakeChromaCollection(
            name=server_col.name,
            metadata=server_col.metadata,
            configuration_json=server_col.configuration_json,
            return_numpy_embeddings=server_col.return_numpy_embeddings,
            _records=server_col.records,
            _get_calls=server_col.get_calls,
            _add_calls=server_col.add_calls,
            _on_add=server_col._on_add,
        )

    def create_collection(
        self,
        name: str,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> FakeChromaCollection:
        self.create_calls.append(
            {
                "name": name,
                "metadata": dict(metadata) if metadata is not None else None,
                "kwargs": dict(kwargs),
            }
        )
        self._maybe_fail()
        if name in self.collections:
            raise RuntimeError(f"Collection {name} already exists")
        stored_meta = None if self.drop_created_metadata else (dict(metadata) if metadata is not None else None)
        col = FakeChromaCollection(
            name=name,
            metadata=stored_meta,
            configuration_json={"hnsw": {"space": stored_meta["hnsw:space"]}}
            if stored_meta and "hnsw:space" in stored_meta
            else None,
        )
        self.collections[name] = col
        return FakeChromaCollection(
            name=col.name,
            metadata=col.metadata,
            configuration_json=col.configuration_json,
            _records=col.records,
            _get_calls=col.get_calls,
            _add_calls=col.add_calls,
        )


def test_17_adapter_defaults_lazy_init_and_no_import_connection():
    adapter_src = CHROMA_ADAPTER_PATH.read_text(encoding="utf-8")
    tree = ast.parse(adapter_src)
    top_level_imports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            top_level_imports.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            top_level_imports.append(node.module)
    assert all("chromadb" not in name and "vector_retriever" not in name for name in top_level_imports)

    probe = (
        "import chromadb; "
        "chromadb.HttpClient = lambda *a, **k: (_ for _ in ()).throw(AssertionError('HttpClient called on import/init')); "
        "from app.rag.indexing import ChromaV2ClientAdapter; "
        "a = ChromaV2ClientAdapter(); "
        "print(f'{a.host}:{a.port}')"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(BACKEND_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == f"{DEFAULT_CHROMA_HOST}:{DEFAULT_CHROMA_PORT}"

    factory_calls: list[tuple[str, int]] = []
    raw = FakeRawChromaHttpClient()

    def fake_factory(h: str, p: int) -> FakeRawChromaHttpClient:
        factory_calls.append((h, p))
        return raw

    custom = ChromaV2ClientAdapter(host="127.0.0.1", port=8123, client_factory=fake_factory)
    assert custom.host == "127.0.0.1"
    assert custom.port == 8123
    assert factory_calls == []
    assert raw.create_calls == []
    assert raw.list_calls == 0

    custom.list_collections()
    assert factory_calls == [("127.0.0.1", 8123)]

    with pytest.raises(ValueError):
        ChromaV2ClientAdapter(host="  ")
    with pytest.raises(ValueError):
        ChromaV2ClientAdapter(port=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ChromaV2ClientAdapter(port=70000)


def test_18_adapter_passes_embedding_function_none_on_create_and_get():
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    meta = V2EmbeddingProvenance().to_collection_metadata()

    created = adapter.create_collection(DEFAULT_V2_COLLECTION, metadata=meta)
    assert created.name == DEFAULT_V2_COLLECTION
    assert len(raw.create_calls) == 1
    assert raw.create_calls[0]["kwargs"].get("embedding_function", "__missing__") is None
    assert len(raw.get_calls) == 1
    assert raw.get_calls[0]["kwargs"].get("embedding_function", "__missing__") is None

    fetched = adapter.get_collection(DEFAULT_V2_COLLECTION)
    assert fetched.name == DEFAULT_V2_COLLECTION
    assert len(raw.get_calls) == 2
    assert raw.get_calls[1]["kwargs"].get("embedding_function", "__missing__") is None


@pytest.mark.parametrize(
    "bad_name",
    [
        "nyayaai_legal_documents",
        "NYAYAAI_LEGAL_DOCUMENTS",
        "  NyayaAI_Legal_Documents  ",
        "",
        "ab",
        "bad..name",
        "invalid name",
    ],
)
def test_19_adapter_rejects_v1_and_invalid_names_before_raw_client(bad_name: str):
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    meta = V2EmbeddingProvenance().to_collection_metadata()

    with pytest.raises(UnsafeTargetCollectionError):
        adapter.get_collection(bad_name)
    with pytest.raises(UnsafeTargetCollectionError):
        adapter.create_collection(bad_name, metadata=meta)

    assert raw.get_calls == []
    assert raw.create_calls == []


def test_20_adapter_rejects_provenance_and_distance_mismatches():
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)

    # Reject missing or mismatched metadata on create before raw client call
    with pytest.raises(ProvenanceValidationError):
        adapter.create_collection(DEFAULT_V2_COLLECTION, metadata=None)

    bad_metric_meta = V2EmbeddingProvenance(distance_metric="cosine").to_collection_metadata()
    with pytest.raises(ProvenanceValidationError):
        adapter.create_collection(DEFAULT_V2_COLLECTION, metadata=bad_metric_meta)
    assert raw.create_calls == []

    # Reject mismatched existing collection on get
    wrong_model_meta = V2EmbeddingProvenance(embedding_model="other-model").to_collection_metadata()
    raw.collections[DEFAULT_V2_COLLECTION] = FakeChromaCollection(
        name=DEFAULT_V2_COLLECTION,
        metadata=wrong_model_meta,
        configuration_json={"hnsw": {"space": "l2"}},
    )
    with pytest.raises(ProvenanceValidationError):
        adapter.get_collection(DEFAULT_V2_COLLECTION)

    # Reject server dropping metadata post-create
    raw_drop = FakeRawChromaHttpClient(drop_created_metadata=True)
    adapter_drop = ChromaV2ClientAdapter(client=raw_drop)
    with pytest.raises(ProvenanceValidationError):
        adapter_drop.create_collection(DEFAULT_V2_COLLECTION, metadata=V2EmbeddingProvenance().to_collection_metadata())


def test_21_adapter_maps_missing_collection_and_connection_errors():
    raw_missing = FakeRawChromaHttpClient()
    adapter_missing = ChromaV2ClientAdapter(client=raw_missing)
    with pytest.raises(ChromaCollectionNotFoundError):
        adapter_missing.get_collection(DEFAULT_V2_COLLECTION)

    raw_down = FakeRawChromaHttpClient(
        fail_with=ValueError("Could not connect to a Chroma server. Are you sure it is running?")
    )
    adapter_down = ChromaV2ClientAdapter(client=raw_down)
    with pytest.raises(ChromaConnectionError):
        adapter_down.heartbeat()
    with pytest.raises(ChromaConnectionError):
        adapter_down.list_collections()
    with pytest.raises(ChromaConnectionError):
        adapter_down.get_collection(DEFAULT_V2_COLLECTION)
    with pytest.raises(ChromaConnectionError):
        adapter_down.create_collection(
            DEFAULT_V2_COLLECTION,
            metadata=V2EmbeddingProvenance().to_collection_metadata(),
        )


def test_22_create_v2_collection_only_creates_and_verifies_without_writes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    emb = FakeEmbeddingService()
    lock_path = tmp_path / "create_only.lock"

    indexer = V2VectorIndexer(
        target_collection=DEFAULT_V2_COLLECTION,
        provenance=V2EmbeddingProvenance(),
        embedding_service=emb,
        chroma_client=adapter,
        lock_file=lock_path,
    )

    # Blocked while internal lock is False
    with pytest.raises(LiveIndexingDisabledError):
        indexer.create_v2_collection_only(execute=True)

    _unlock_mock_execution(monkeypatch)
    result = indexer.create_v2_collection_only(execute=True)
    assert isinstance(result, V2CollectionCreationResult)
    assert result.target_collection == DEFAULT_V2_COLLECTION
    assert result.created is True
    assert result.already_existed is False
    assert result.existing_count == 0
    assert result.executed is True
    assert result.collection_metadata["hnsw:space"] == "l2"
    assert len(raw.create_calls) == 1
    assert raw.create_calls[0]["kwargs"].get("embedding_function", "__missing__") is None
    assert emb.calls == []
    assert raw.collections[DEFAULT_V2_COLLECTION].add_calls == []
    assert not lock_path.exists()


def test_23_create_v2_collection_only_handles_existing_compatible_and_rejects_incompatible(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    prov = V2EmbeddingProvenance()
    v1_col = FakeChromaCollection(name=V1_PROTECTED_COLLECTION, metadata=None)
    compatible_v2 = FakeChromaCollection(
        name=DEFAULT_V2_COLLECTION,
        metadata=prov.to_collection_metadata(),
        configuration_json={"hnsw": {"space": "l2"}},
        _records={"id1": {"document": "doc", "metadata": {"is_synthetic": False}, "embedding": [0.1] * DEFAULT_V2_DIMENSION}},
    )
    raw = FakeRawChromaHttpClient(initial_collections=[v1_col, compatible_v2])
    adapter = ChromaV2ClientAdapter(client=raw, expected_provenance=prov)

    indexer = V2VectorIndexer(chroma_client=adapter, lock_file=tmp_path / "compat.lock")
    res = indexer.create_v2_collection_only(execute=True)
    assert res.created is False
    assert res.already_existed is True
    assert res.existing_count == 1
    assert raw.create_calls == []
    assert v1_col.add_calls == []

    # Incompatible existing collection must be rejected and never overwritten
    incompat_v2 = FakeChromaCollection(
        name=DEFAULT_V2_COLLECTION,
        metadata={"embedding_provider": "gemini", "embedding_model": "wrong-model"},
        configuration_json={"hnsw": {"space": "cosine"}},
    )
    raw_bad = FakeRawChromaHttpClient(initial_collections=[v1_col, incompat_v2])
    adapter_bad = ChromaV2ClientAdapter(client=raw_bad, expected_provenance=prov)
    bad_indexer = V2VectorIndexer(chroma_client=adapter_bad, lock_file=tmp_path / "incompat.lock")
    with pytest.raises(ProvenanceValidationError):
        bad_indexer.create_v2_collection_only(execute=True)
    assert raw_bad.create_calls == []


def test_24_create_v2_collection_only_enforces_exact_v2_target_and_fresh_metadata(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)

    other_target = V2VectorIndexer(
        target_collection="nyayaai_other_v2",
        chroma_client=adapter,
        lock_file=tmp_path / "other.lock",
    )
    with pytest.raises(UnsafeTargetCollectionError):
        other_target.create_v2_collection_only(execute=True)

    # Server dropping metadata on fresh get_collection must raise ProvenanceValidationError
    raw_drop = FakeRawChromaHttpClient(drop_created_metadata=True)
    adapter_drop = ChromaV2ClientAdapter(client=raw_drop)
    drop_indexer = V2VectorIndexer(chroma_client=adapter_drop, lock_file=tmp_path / "drop.lock")
    with pytest.raises(ProvenanceValidationError):
        drop_indexer.create_v2_collection_only(execute=True)


@pytest.mark.parametrize("bad_max_batches", [0, -1, -5, True, False, 1.5, "1"])
def test_25_max_batches_rejects_invalid_and_boolean_values(
    bad_max_batches: Any,
    tmp_path: Path,
):
    indexer = V2VectorIndexer(lock_file=tmp_path / "bad_mb.lock")
    with pytest.raises(ValueError, match="max_batches"):
        indexer.index_chunks(_make_sample_chunks(count=2), execute=True, max_batches=bad_max_batches)


def test_26_canary_max_batches_1_and_2_and_resume_with_no_duplicates(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    emb = FakeEmbeddingService()
    sleeps: list[float] = []
    chunks = _make_sample_chunks(count=125, include_synthetic=True)

    indexer = V2VectorIndexer(
        batch_size=50,
        pace_seconds=32.0,
        sleep_fn=sleeps.append,
        embedding_service=emb,
        chroma_client=adapter,
        lock_file=tmp_path / "canary125.lock",
    )

    canary_res = indexer.index_chunks(chunks, execute=True, max_batches=1)
    assert canary_res.batches_executed == 1
    assert canary_res.indexed_count == 50
    assert canary_res.skipped_existing_count == 0
    assert canary_res.remaining_chunks_count == 75
    assert canary_res.max_batches == 1
    assert sleeps == []
    assert [c["id"] for c in chunks[:50]] == list(raw.collections[DEFAULT_V2_COLLECTION].records.keys())

    # Resume full run: batch 1 skipped cleanly, batches 2-3 indexed
    resume_res = indexer.index_chunks(chunks, execute=True, max_batches=None)
    assert resume_res.skipped_existing_count == 50
    assert resume_res.indexed_count == 75
    assert resume_res.batches_executed == 2
    assert resume_res.remaining_chunks_count == 0
    assert len(raw.collections[DEFAULT_V2_COLLECTION].records) == 125
    assert len(sleeps) == 1

    # Fresh run with max_batches=2 processes strictly 2 batches (100 chunks, 1 sleep)
    raw2 = FakeRawChromaHttpClient()
    adapter2 = ChromaV2ClientAdapter(client=raw2)
    emb2 = FakeEmbeddingService()
    sleeps2: list[float] = []
    indexer2 = V2VectorIndexer(
        batch_size=50,
        pace_seconds=32.0,
        sleep_fn=sleeps2.append,
        embedding_service=emb2,
        chroma_client=adapter2,
        lock_file=tmp_path / "canary2.lock",
    )
    res2 = indexer2.index_chunks(chunks, execute=True, max_batches=2)
    assert res2.batches_executed == 2
    assert res2.indexed_count == 100
    assert res2.remaining_chunks_count == 25
    assert len(sleeps2) == 1


def test_27_canary_and_resume_801_chunk_simulation_and_failure_stops_next_batch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    chunks_801 = _make_sample_chunks(count=801, include_synthetic=True)
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    emb = FakeEmbeddingService()
    sleeps: list[float] = []

    indexer = V2VectorIndexer(
        batch_size=50,
        pace_seconds=32.0,
        sleep_fn=sleeps.append,
        embedding_service=emb,
        chroma_client=adapter,
        lock_file=tmp_path / "sim801.lock",
    )
    canary = indexer.index_chunks(chunks_801, execute=True, max_batches=1)
    assert canary.total_input_chunks == 801
    assert canary.indexed_count == 50
    assert canary.remaining_chunks_count == 751
    assert canary.batches_executed == 1

    resumed = indexer.index_chunks(chunks_801, execute=True)
    assert resumed.skipped_existing_count == 50
    assert resumed.indexed_count == 751
    assert resumed.synthetic_indexed_count == 1
    assert resumed.remaining_chunks_count == 0
    assert resumed.batches_executed == 16
    assert len(raw.collections[DEFAULT_V2_COLLECTION].records) == 801

    # Batch 2 permanent failure with max_batches=3 must stop batch 3 from running
    chunks_150 = _make_sample_chunks(count=150, include_synthetic=False)
    raw_fail = FakeRawChromaHttpClient()
    adapter_fail = ChromaV2ClientAdapter(client=raw_fail)
    emb_fail = FakeEmbeddingService(
        failures_by_call={2: [RuntimeError("HTTP 400 Bad Request: invalid payload")]}
    )
    fail_indexer = V2VectorIndexer(
        batch_size=50,
        pace_seconds=0.0,
        embedding_service=emb_fail,
        chroma_client=adapter_fail,
        lock_file=tmp_path / "fail_stop.lock",
    )
    with pytest.raises(RuntimeError, match="400"):
        fail_indexer.index_chunks(chunks_150, execute=True, max_batches=3)
    assert len(emb_fail.calls) == 2
    assert len(raw_fail.collections[DEFAULT_V2_COLLECTION].records) == 50


def test_28_canary_rejects_duplicate_ids_before_writes(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    _unlock_mock_execution(monkeypatch)
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    emb = FakeEmbeddingService()
    chunks = _make_sample_chunks(count=4)
    chunks.append(dict(chunks[0]))

    indexer = V2VectorIndexer(
        batch_size=2,
        embedding_service=emb,
        chroma_client=adapter,
        lock_file=tmp_path / "dup_canary.lock",
    )
    with pytest.raises(ChunkValidationError, match="duplicate"):
        indexer.index_chunks(chunks, execute=True, max_batches=1)
    assert emb.calls == []
    assert raw.create_calls == []


def test_29_cli_modes_distinct_and_invalid_combinations_rejected(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
):
    import scripts.index_constitution_v2 as cli

    # Subprocess checks with internal lock False cannot be bypassed
    unlocked_env = dict(os.environ)
    unlocked_env[LIVE_INDEXING_ENV_VAR] = "true"
    for mode_args in (
        ["--create-collection-only"],
        ["--execute", "--max-batches", "1"],
    ):
        proc = subprocess.run(
            [sys.executable, str(CLI_SCRIPT_PATH), *mode_args],
            cwd=str(BACKEND_ROOT),
            capture_output=True,
            text=True,
            env=unlocked_env,
        )
        assert proc.returncode == 2
        assert "PHASE_2B_LIVE_EXECUTION_ENABLED=False" in proc.stderr

    # Invalid flag combinations
    for bad_args in (
        ["--dry-run", "--create-collection-only"],
        ["--dry-run", "--execute"],
        ["--create-collection-only", "--execute"],
        ["--dry-run", "--max-batches", "1"],
        ["--max-batches", "1"],
        ["--create-collection-only", "--max-batches", "1"],
        ["--execute", "--max-batches", "0"],
        ["--execute", "--max-batches", "-1"],
        ["--chroma-host", ""],
        ["--chroma-port", "0"],
    ):
        proc = subprocess.run(
            [sys.executable, str(CLI_SCRIPT_PATH), *bad_args],
            cwd=str(BACKEND_ROOT),
            capture_output=True,
            text=True,
            env=unlocked_env,
        )
        assert proc.returncode == 2

    # In-process injected client tests for distinct modes
    monkeypatch.setattr(v2_mod, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")

    chunks_file = tmp_path / "chunks_125.jsonl"
    chunks_125 = _make_sample_chunks(count=125, include_synthetic=True)
    chunks_file.write_text(
        "\n".join(json.dumps(item) for item in chunks_125) + "\n",
        encoding="utf-8",
    )

    # Reject non-v2 collection for --create-collection-only
    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    rc_bad_target = cli.main(
        ["--create-collection-only", "--target-collection", "other_v2_collection"],
        chroma_client=adapter,
    )
    assert rc_bad_target == 2
    assert "nyayaai_constitution_v2" in capsys.readouterr().err

    # 1. Collection-only mode creates empty collection with zero embeddings/docs
    emb = FakeEmbeddingService()
    rc_create = cli.main(
        ["--create-collection-only"],
        chroma_client=adapter,
        embedding_service=emb,
    )
    assert rc_create == 0
    create_payload = json.loads(capsys.readouterr().out)
    assert create_payload["mode"] == "create_collection_only"
    assert create_payload["live_api_used"] is False
    assert create_payload["result"]["created"] is True
    assert create_payload["result"]["existing_count"] == 0
    assert emb.calls == []

    # 2. Controlled canary mode (--execute --max-batches 1) writes strictly 50 chunks
    monkeypatch.setattr(v2_mod.time, "sleep", lambda _s: None)
    rc_canary = cli.main(
        ["--execute", "--max-batches", "1", "--chunks-jsonl", str(chunks_file)],
        chroma_client=adapter,
        embedding_service=emb,
    )
    assert rc_canary == 0
    canary_payload = json.loads(capsys.readouterr().out)
    assert canary_payload["mode"] == "execute_canary"
    assert canary_payload["result"]["batches_executed"] == 1
    assert canary_payload["result"]["indexed_count"] == 50
    assert canary_payload["result"]["remaining_chunks_count"] == 75
    assert canary_payload["result"]["max_batches"] == 1
    assert len(raw.collections[DEFAULT_V2_COLLECTION].records) == 50

    # 3. CLI_LIVE_CLIENT_WIRING_ENABLED=True uses lazy factories without real network I/O
    raw_wired = FakeRawChromaHttpClient()
    adapter_wired = ChromaV2ClientAdapter(client=raw_wired)
    emb_wired = FakeEmbeddingService()
    monkeypatch.setattr(cli, "CLI_LIVE_CLIENT_WIRING_ENABLED", True)
    monkeypatch.setattr(cli, "_build_live_chroma_adapter", lambda **kwargs: adapter_wired)
    monkeypatch.setattr(cli, "_build_live_embedding_service", lambda: emb_wired)
    rc_wired = cli.main(
        ["--execute", "--max-batches", "1", "--chunks-jsonl", str(chunks_file)],
    )
    assert rc_wired == 0
    wired_payload = json.loads(capsys.readouterr().out)
    assert wired_payload["result"]["batches_executed"] == 1
    assert wired_payload["result"]["indexed_count"] == 50


# ---------------------------------------------------------------------------
# Phase 2C.8 — Independent Review Remediation Tests (M-1, M-2, M-3, L-1)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "unexpected_name",
    [
        "nyayaai_unexpected_other_v2",
        "NYAYAAI_CONSTITUTION_V2",
        "Nyayaai_Constitution_v2",
        "  nyayaai_constitution_v2  ",
        "nyayaai_constitution_v3",
        "nyayaai_legal_documents",
        "NYAYAAI_LEGAL_DOCUMENTS",
    ],
)
def test_30_m1_adapter_and_cli_execute_restrict_target_strictly_to_v2(
    unexpected_name: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    import scripts.index_constitution_v2 as cli

    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    meta = V2EmbeddingProvenance().to_collection_metadata()

    with pytest.raises(UnsafeTargetCollectionError):
        adapter.get_collection(unexpected_name)
    with pytest.raises(UnsafeTargetCollectionError):
        adapter.create_collection(unexpected_name, metadata=meta)

    assert raw.get_calls == []
    assert raw.create_calls == []

    # CLI --execute and --create-collection-only reject non-exact v2 collection names cleanly (exit 2)
    monkeypatch.setattr(v2_mod, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")
    emb = FakeEmbeddingService()

    rc_exec = cli.main(
        ["--execute", "--target-collection", unexpected_name],
        chroma_client=adapter,
        embedding_service=emb,
    )
    assert rc_exec == 2
    assert "ERROR:" in capsys.readouterr().err

    rc_create = cli.main(
        ["--create-collection-only", "--target-collection", unexpected_name],
        chroma_client=adapter,
    )
    assert rc_create == 2
    assert "ERROR:" in capsys.readouterr().err
    assert emb.calls == []
    assert raw.create_calls == []


def test_31_m2_cli_factory_errors_and_missing_google_api_key_return_exit_2_without_traceback(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
):
    import scripts.index_constitution_v2 as cli

    monkeypatch.setattr(v2_mod, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")
    monkeypatch.setattr(cli, "CLI_LIVE_CLIENT_WIRING_ENABLED", True)

    chunks_file = tmp_path / "chunks.jsonl"
    chunks_file.write_text(
        json.dumps(_make_sample_chunks(count=1, include_synthetic=False)[0]) + "\n",
        encoding="utf-8",
    )

    # 1. Missing GOOGLE_API_KEY via real EmbeddingService.__init__ (with dotenv disabled so .env is untouched)
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **kw: False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "gemini")

    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    monkeypatch.setattr(cli, "_build_live_chroma_adapter", lambda **kwargs: adapter)

    rc_missing_key = cli.main(["--execute", "--chunks-jsonl", str(chunks_file)])
    assert rc_missing_key == 2
    err_out = capsys.readouterr().err
    assert "ERROR: GOOGLE_API_KEY is not configured" in err_out
    assert "AIza" not in err_out

    # 2. Adapter factory ValueError / ChromaConnectionError in both modes returns clean exit code 2
    def failing_adapter_factory(**kwargs: Any) -> Any:
        raise ChromaConnectionError("Simulated ChromaDB offline failure")

    monkeypatch.setattr(cli, "_build_live_chroma_adapter", failing_adapter_factory)
    monkeypatch.setattr(cli, "_build_live_embedding_service", lambda: FakeEmbeddingService())

    rc_create_fail = cli.main(["--create-collection-only"])
    assert rc_create_fail == 2
    assert "ERROR: Simulated ChromaDB offline failure" in capsys.readouterr().err

    rc_exec_fail = cli.main(["--execute", "--chunks-jsonl", str(chunks_file)])
    assert rc_exec_fail == 2
    assert "ERROR: Simulated ChromaDB offline failure" in capsys.readouterr().err


@pytest.mark.parametrize("programming_exc", [TypeError("bad kwarg"), AttributeError("missing attr")])
def test_32_m3_adapter_propagates_programming_errors_and_maps_transport_errors(
    programming_exc: Exception,
):
    class BuggyClient:
        def heartbeat(self) -> Any:
            raise programming_exc

        def list_collections(self) -> Any:
            raise programming_exc

        def get_collection(self, name: str, **kwargs: Any) -> Any:
            raise programming_exc

        def create_collection(self, name: str, metadata: dict[str, Any] | None = None, **kwargs: Any) -> Any:
            raise programming_exc

    # Factory programming error propagates unchanged
    bad_factory_adapter = ChromaV2ClientAdapter(
        client_factory=lambda _h, _p: (_ for _ in ()).throw(programming_exc)
    )
    with pytest.raises(type(programming_exc)):
        bad_factory_adapter.heartbeat()

    # Client programming errors propagate unchanged (never disguised as ChromaConnectionError)
    buggy_adapter = ChromaV2ClientAdapter(client=BuggyClient())
    meta = V2EmbeddingProvenance().to_collection_metadata()

    with pytest.raises(type(programming_exc)):
        buggy_adapter.heartbeat()
    with pytest.raises(type(programming_exc)):
        buggy_adapter.list_collections()
    with pytest.raises(type(programming_exc)):
        buggy_adapter.get_collection(DEFAULT_V2_COLLECTION)
    with pytest.raises(type(programming_exc)):
        buggy_adapter.create_collection(DEFAULT_V2_COLLECTION, metadata=meta)

    # Genuine transport error still maps cleanly to ChromaConnectionError
    class ConnectError(Exception):
        pass

    transport_adapter = ChromaV2ClientAdapter(
        client_factory=lambda _h, _p: (_ for _ in ()).throw(ConnectError("connection refused"))
    )
    with pytest.raises(ChromaConnectionError):
        transport_adapter.list_collections()


@pytest.mark.parametrize("bad_limit", [0, -1, 51, 52, 100, True, False, 1.5, "50"])
def test_33_l1_max_batches_enforces_upper_bound_50_in_library_and_cli(
    bad_limit: Any,
    tmp_path: Path,
):
    assert MAX_CANARY_BATCHES == 50
    indexer = V2VectorIndexer(lock_file=tmp_path / "mb_limit.lock")
    with pytest.raises(ValueError):
        indexer.index_chunks(_make_sample_chunks(count=2), execute=True, max_batches=bad_limit)


def test_34_l1_max_batches_boundary_50_succeeds_and_51_fails_in_cli(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
):
    import scripts.index_constitution_v2 as cli

    monkeypatch.setattr(v2_mod, "PHASE_2B_LIVE_EXECUTION_ENABLED", True)
    monkeypatch.setenv(LIVE_INDEXING_ENV_VAR, "true")

    chunks_file = tmp_path / "chunks_boundary.jsonl"
    chunks_file.write_text(
        "\n".join(json.dumps(item) for item in _make_sample_chunks(count=3, include_synthetic=True)) + "\n",
        encoding="utf-8",
    )

    raw = FakeRawChromaHttpClient()
    adapter = ChromaV2ClientAdapter(client=raw)
    emb = FakeEmbeddingService()

    # 51 rejected cleanly by CLI validation
    rc_51 = cli.main(
        ["--execute", "--max-batches", "51", "--chunks-jsonl", str(chunks_file)],
        chroma_client=adapter,
        embedding_service=emb,
    )
    assert rc_51 == 2
    assert "must not exceed 50" in capsys.readouterr().err

    # 50 allowed cleanly
    monkeypatch.setattr(v2_mod.time, "sleep", lambda _s: None)
    rc_50 = cli.main(
        ["--execute", "--max-batches", "50", "--chunks-jsonl", str(chunks_file)],
        chroma_client=adapter,
        embedding_service=emb,
    )
    assert rc_50 == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["result"]["max_batches"] == 50
    assert payload["result"]["indexed_count"] == 3
