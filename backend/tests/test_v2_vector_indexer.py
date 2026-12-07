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
    DEFAULT_V2_COLLECTION,
    DEFAULT_V2_DIMENSION,
    LIVE_INDEXING_ENV_VAR,
    PHASE_2B_LIVE_EXECUTION_ENABLED,
    V1_PROTECTED_COLLECTION,
    ChunkValidationError,
    ConcurrentIndexingError,
    EmbeddingValidationError,
    LiveIndexingDisabledError,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
    V2EmbeddingProvenance,
    V2VectorIndexer,
    validate_collection_provenance,
    validate_embedding_vectors,
    validate_target_collection_name,
)
from app.rag.indexing.v2_vector_indexer import _ProcessFileLock

CHUNKS_V2_PATH = BACKEND_ROOT / "reports" / "constitution_chunks_v2" / "chunks.jsonl"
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
