"""Isolated v2 vector indexer for Constitution Chunker v2.

Design guarantees:
1. Never imports or delegates to v1 `VectorRetriever` (which hardcodes `nyayaai_legal_documents`).
2. Never connects to ChromaDB or instantiates external embedding SDKs on module import.
3. Rejects `nyayaai_legal_documents` (case-insensitive), empty, or invalid target names.
4. Enforces full 7-field embedding provenance + mandatory `hnsw:space` and
   `configuration_json` verification via fresh `get_collection()` reads at creation,
   before every batch write, and before final reporting.
5. Validates every embedding vector (shape, finiteness, non-NaN/Inf, NumPy real compatibility).
6. Enforces three independent live-execution gates: `execute=True`, process env
   `NYAYAAI_ENABLE_V2_INDEXING=true` (no `env=` bypass), and internal
   `PHASE_2B_LIVE_EXECUTION_ENABLED = False`, plus exception-safe process lockfile.
"""

from __future__ import annotations

import json
import math
import numbers
import os
import re
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.rag.evaluation.v2_indexer import (
    DEFAULT_V2_COLLECTION,
    SCALAR_METADATA_TYPES,
    V1_PROTECTED_COLLECTION,
    assert_safe_target_collection,
)

DEFAULT_V2_PROVIDER = "gemini"
DEFAULT_V2_MODEL = "gemini-embedding-001"
DEFAULT_V2_DIMENSION = 3072
DEFAULT_V2_CORPUS_VERSION = "Constitution v2"
DEFAULT_V2_CHUNKER_VERSION = "v2"
DEFAULT_V2_SOURCE = "constitution.pdf"
DEFAULT_V2_DISTANCE_METRIC = "l2"
LIVE_INDEXING_ENV_VAR = "NYAYAAI_ENABLE_V2_INDEXING"
SUPPORTED_DISTANCE_METRICS = frozenset({"l2", "cosine", "ip"})

# Library-level lock keeping live Gemini/ChromaDB execution disabled until explicit approval.
PHASE_2B_LIVE_EXECUTION_ENABLED = False
MAX_CANARY_BATCHES = 50

VALID_COLLECTION_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,61}[a-zA-Z0-9]$")

_PERMANENT_ERROR_TOKENS = (
    "invalid_api_key",
    "api_key_invalid",
    "permission_denied",
    "unauthenticated",
    "invalid argument",
)
_RATE_LIMIT_TOKENS = (
    "resource_exhausted",
    "rate limit",
    "too many requests",
)
_TRANSIENT_ERROR_TOKENS = (
    "timeout",
    "timed out",
    "connection",
    "remoteprotocolerror",
    "incomplete chunked read",
    "peer closed connection",
)
_PERMANENT_STATUS_RE = re.compile(r"(?<![A-Za-z0-9_])(?:400|401|403|404)(?![A-Za-z0-9_])")
_RATE_LIMIT_STATUS_RE = re.compile(r"(?<![A-Za-z0-9_])429(?![A-Za-z0-9_])")
_TRANSIENT_STATUS_RE = re.compile(r"(?<![A-Za-z0-9_])(?:500|502|503|504)(?![A-Za-z0-9_])")


class UnsafeTargetCollectionError(ValueError):
    """Raised when a target ChromaDB collection name is invalid or targets v1."""


class ProvenanceValidationError(ValueError):
    """Raised when collection, configuration, or service provenance is invalid/mismatched."""


class EmbeddingValidationError(ValueError):
    """Raised when generated embedding vectors fail dimension or finiteness checks."""


class ChunkValidationError(ValueError):
    """Raised when input chunks fail schema, scalar-metadata, or duplicate-ID checks."""


class LiveIndexingDisabledError(RuntimeError):
    """Raised when live ChromaDB/Gemini indexing is attempted without all explicit gates."""


class ConcurrentIndexingError(RuntimeError):
    """Raised when another v2 indexing process already holds the target collection lock."""


class EmbeddingProviderProtocol(Protocol):
    """Minimal dependency-injected embedding provider contract."""

    provider: str
    model_name: str

    def embed_documents(self, texts: list[str]) -> Sequence[Sequence[Any]]:
        """Embed a batch of document texts into real-valued vectors."""


class ChromaCollectionProtocol(Protocol):
    """Minimal ChromaDB collection contract for offline mocks and live clients."""

    name: str
    metadata: dict[str, Any] | None

    def get(
        self,
        ids: list[str] | None = None,
        limit: int | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        """Retrieve stored IDs, metadata, or sample embeddings."""

    def add(
        self,
        *,
        ids: list[str],
        documents: list[str],
        metadatas: list[dict[str, Any]],
        embeddings: list[list[float]],
    ) -> Any:
        """Persist validated records and vectors into this collection only."""

    def count(self) -> int:
        """Return the number of vectors currently stored in this collection."""


class ChromaClientProtocol(Protocol):
    """Minimal ChromaDB client contract for dependency injection."""

    def list_collections(self) -> list[Any]:
        """List available collections (either collection objects or names)."""

    def get_collection(self, name: str) -> ChromaCollectionProtocol:
        """Fetch a fresh collection handle from ChromaDB without modifying v1."""

    def create_collection(
        self,
        name: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChromaCollectionProtocol:
        """Create a brand-new collection with explicit provenance metadata."""


@dataclass(frozen=True)
class V2EmbeddingProvenance:
    """Explicit provenance contract attached to the isolated v2 collection."""

    embedding_provider: str = DEFAULT_V2_PROVIDER
    embedding_model: str = DEFAULT_V2_MODEL
    embedding_dimension: int = DEFAULT_V2_DIMENSION
    corpus_version: str = DEFAULT_V2_CORPUS_VERSION
    chunker_version: str = DEFAULT_V2_CHUNKER_VERSION
    source: str = DEFAULT_V2_SOURCE
    distance_metric: str = DEFAULT_V2_DISTANCE_METRIC

    def __post_init__(self) -> None:
        for field_name in (
            "embedding_provider",
            "embedding_model",
            "corpus_version",
            "chunker_version",
            "source",
            "distance_metric",
        ):
            val = getattr(self, field_name)
            if not isinstance(val, str) or not val.strip():
                raise ProvenanceValidationError(
                    f"V2EmbeddingProvenance.{field_name} must be a non-empty string."
                )

        if isinstance(self.embedding_dimension, bool) or not isinstance(self.embedding_dimension, int) or self.embedding_dimension <= 0:
            raise ProvenanceValidationError(
                "V2EmbeddingProvenance.embedding_dimension must be a positive integer."
            )

        norm_metric = self.distance_metric.strip().lower()
        if norm_metric not in SUPPORTED_DISTANCE_METRICS:
            raise ProvenanceValidationError(
                f"Unsupported distance_metric '{self.distance_metric}'. "
                f"Expected one of: {sorted(SUPPORTED_DISTANCE_METRICS)}."
            )

    def to_collection_metadata(self) -> dict[str, str | int]:
        """Serialize all 7 provenance fields plus ChromaDB native `hnsw:space`."""
        return {
            "embedding_provider": self.embedding_provider.strip(),
            "embedding_model": self.embedding_model.strip(),
            "embedding_dimension": int(self.embedding_dimension),
            "corpus_version": self.corpus_version.strip(),
            "chunker_version": self.chunker_version.strip(),
            "source": self.source.strip(),
            "distance_metric": self.distance_metric.strip().lower(),
            "hnsw:space": self.distance_metric.strip().lower(),
        }


@dataclass
class V2DryRunReport:
    """Offline dry-run summary produced with zero Gemini or ChromaDB I/O."""

    target_collection: str
    protected_v1_collection: str
    input_chunk_count: int
    unique_chunk_id_count: int
    duplicate_chunk_ids: list[str]
    duplicate_id_validation_passed: bool
    source_derived_chunk_count: int
    synthetic_chunk_count: int
    embedding_provider: str
    embedding_model: str
    expected_dimension: int
    proposed_collection_metadata: dict[str, str | int]
    batch_size: int
    estimated_batch_count: int
    scalar_metadata_valid: bool
    validation_errors: list[str] = field(default_factory=list)
    dry_run: bool = True


@dataclass
class V2CollectionCreationResult:
    """Structured result from an authorized collection-creation-only operation."""

    target_collection: str
    created: bool
    already_existed: bool
    existing_count: int
    collection_metadata: dict[str, Any]
    executed: bool


@dataclass
class V2IndexResult:
    """Structured result from an authorized live v2 indexing run."""

    target_collection: str
    total_input_chunks: int
    skipped_existing_count: int
    indexed_count: int
    synthetic_indexed_count: int
    batches_executed: int
    collection_metadata: dict[str, Any]
    executed: bool
    remaining_chunks_count: int = 0
    max_batches: int | None = None


def _validate_max_batches(max_batches: Any) -> int | None:
    """Validate optional positive integer canary batch cap (bounded to MAX_CANARY_BATCHES)."""
    if max_batches is None:
        return None
    if isinstance(max_batches, bool) or not isinstance(max_batches, int) or max_batches <= 0:
        raise ValueError("max_batches must be a positive integer or None.")
    if max_batches > MAX_CANARY_BATCHES:
        raise ValueError(
            f"max_batches must not exceed {MAX_CANARY_BATCHES} (got {max_batches})."
        )
    return int(max_batches)


def validate_target_collection_name(collection_name: Any) -> str:
    """Ensure the target collection name is valid and never points to protected v1."""
    if not isinstance(collection_name, str):
        raise UnsafeTargetCollectionError(
            "Target ChromaDB collection name must be a non-empty string."
        )
    cleaned = collection_name.strip()
    if not cleaned:
        raise UnsafeTargetCollectionError(
            "Target ChromaDB collection name must not be empty."
        )
    try:
        assert_safe_target_collection(cleaned)
    except ValueError as exc:
        raise UnsafeTargetCollectionError(str(exc)) from exc

    if ".." in cleaned or not VALID_COLLECTION_NAME_RE.match(cleaned):
        raise UnsafeTargetCollectionError(
            f"Invalid target ChromaDB collection name '{collection_name}'. "
            "Use 3-63 alphanumeric characters, underscores, or hyphens."
        )
    return cleaned


def _require_non_empty_str_field(
    metadata: Mapping[str, Any],
    key: str,
) -> str:
    val = metadata.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ProvenanceValidationError(
            f"Collection metadata is missing explicit non-empty '{key}'."
        )
    return val.strip()


def _extract_hnsw_space_from_configuration(config: Any) -> tuple[bool, Any]:
    """Inspect ChromaDB `configuration_json` for HNSW space configuration if present."""
    if not isinstance(config, Mapping):
        return False, None

    for key in ("hnsw", "hnsw_configuration"):
        section = config.get(key)
        if isinstance(section, Mapping) and "space" in section:
            return True, section.get("space")
    if "hnsw:space" in config:
        return True, config.get("hnsw:space")
    return False, None


def validate_collection_provenance(
    existing_metadata: dict[str, Any] | None,
    expected: V2EmbeddingProvenance,
    *,
    existing_vector_dimension: int | None = None,
    collection_configuration: Mapping[str, Any] | None = None,
) -> None:
    """Verify all 7 provenance fields, mandatory `hnsw:space`, and HNSW configuration.

    Rules enforced:
    1. Missing/null metadata (such as historical v1 `metadata=None`) is rejected.
    2. Current `.env` settings never count as proof of historical collection provenance.
    3. All 7 fields (`embedding_provider`, `embedding_model`, `embedding_dimension`,
       `corpus_version`, `chunker_version`, `source`, `distance_metric`) must match.
    4. `hnsw:space` is mandatory in collection metadata and must match `distance_metric`.
    5. When `collection_configuration` (`configuration_json`) contains HNSW `space`, it
       must also match `distance_metric`.
    """
    if not isinstance(existing_metadata, dict) or not existing_metadata:
        raise ProvenanceValidationError(
            "Target collection lacks explicit embedding provenance metadata. "
            "Refusing to infer provenance from current .env or assume compatibility."
        )

    rec_provider = _require_non_empty_str_field(existing_metadata, "embedding_provider")
    rec_model = _require_non_empty_str_field(existing_metadata, "embedding_model")
    rec_dim = existing_metadata.get("embedding_dimension")
    if isinstance(rec_dim, bool) or not isinstance(rec_dim, int) or rec_dim <= 0:
        raise ProvenanceValidationError(
            "Collection metadata is missing a valid positive integer 'embedding_dimension'."
        )
    rec_corpus = _require_non_empty_str_field(existing_metadata, "corpus_version")
    rec_chunker = _require_non_empty_str_field(existing_metadata, "chunker_version")
    rec_source = _require_non_empty_str_field(existing_metadata, "source")
    rec_distance = _require_non_empty_str_field(existing_metadata, "distance_metric")
    rec_hnsw_space = _require_non_empty_str_field(existing_metadata, "hnsw:space")

    expected_metric = expected.distance_metric.strip().lower()
    if rec_provider.lower() != expected.embedding_provider.strip().lower():
        raise ProvenanceValidationError(
            f"Embedding provider mismatch: collection has '{rec_provider}', "
            f"expected '{expected.embedding_provider}'."
        )
    if rec_model != expected.embedding_model.strip():
        raise ProvenanceValidationError(
            f"Embedding model mismatch: collection has '{rec_model}', "
            f"expected '{expected.embedding_model}'."
        )
    if rec_dim != expected.embedding_dimension:
        raise ProvenanceValidationError(
            f"Embedding dimension mismatch: collection metadata has {rec_dim}, "
            f"expected {expected.embedding_dimension}."
        )
    if rec_corpus != expected.corpus_version.strip():
        raise ProvenanceValidationError(
            f"Corpus version mismatch: collection has '{rec_corpus}', "
            f"expected '{expected.corpus_version}'."
        )
    if rec_chunker != expected.chunker_version.strip():
        raise ProvenanceValidationError(
            f"Chunker version mismatch: collection has '{rec_chunker}', "
            f"expected '{expected.chunker_version}'."
        )
    if rec_source != expected.source.strip():
        raise ProvenanceValidationError(
            f"Source mismatch: collection has '{rec_source}', "
            f"expected '{expected.source}'."
        )
    if rec_distance.lower() != expected_metric:
        raise ProvenanceValidationError(
            f"Distance metric mismatch: collection has '{rec_distance}', "
            f"expected '{expected_metric}'."
        )
    if rec_hnsw_space.lower() not in SUPPORTED_DISTANCE_METRICS or rec_hnsw_space.lower() != expected_metric:
        raise ProvenanceValidationError(
            f"Chroma hnsw:space mismatch: collection has '{rec_hnsw_space}', "
            f"expected '{expected_metric}'."
        )

    has_cfg_space, cfg_space = _extract_hnsw_space_from_configuration(collection_configuration)
    if has_cfg_space:
        if not isinstance(cfg_space, str) or not cfg_space.strip():
            raise ProvenanceValidationError(
                "Collection configuration_json contains invalid HNSW 'space' value."
            )
        if cfg_space.strip().lower() != expected_metric:
            raise ProvenanceValidationError(
                f"Collection configuration_json HNSW space mismatch: has '{cfg_space}', "
                f"expected '{expected_metric}'."
            )

    if existing_vector_dimension is not None and existing_vector_dimension != expected.embedding_dimension:
        raise ProvenanceValidationError(
            f"Stored vector dimension mismatch: collection vectors have {existing_vector_dimension} dims, "
            f"expected {expected.embedding_dimension}."
        )


def validate_embedding_service_provenance(
    embedding_service: EmbeddingProviderProtocol,
    expected: V2EmbeddingProvenance,
) -> None:
    """Confirm the injected embedding service matches expected v2 provider and model."""
    actual_provider = getattr(embedding_service, "provider", None)
    actual_model = getattr(embedding_service, "model_name", None)

    if not isinstance(actual_provider, str) or not actual_provider.strip():
        raise ProvenanceValidationError(
            "Injected embedding service does not declare a valid 'provider'."
        )
    if not isinstance(actual_model, str) or not actual_model.strip():
        raise ProvenanceValidationError(
            "Injected embedding service does not declare a valid 'model_name'."
        )

    if actual_provider.strip().lower() != expected.embedding_provider.strip().lower():
        raise ProvenanceValidationError(
            f"Injected embedding provider '{actual_provider}' does not match "
            f"expected '{expected.embedding_provider}'."
        )
    if actual_model.strip() != expected.embedding_model.strip():
        raise ProvenanceValidationError(
            f"Injected embedding model '{actual_model}' does not match "
            f"expected '{expected.embedding_model}'."
        )


def _is_sequence_like(obj: Any) -> bool:
    """Accept Python sequences and NumPy arrays while rejecting strings, dicts, and sets."""
    if obj is None or isinstance(obj, (str, bytes, bytearray, Mapping, set)):
        return False
    if isinstance(obj, Sequence):
        return True
    return hasattr(obj, "__len__") and hasattr(obj, "__getitem__")


def validate_embedding_vectors(
    vectors: Any,
    *,
    expected_count: int,
    expected_dimension: int = DEFAULT_V2_DIMENSION,
) -> None:
    """Validate embedding outputs before any ChromaDB write call."""
    if expected_count <= 0:
        raise EmbeddingValidationError("expected_count must be positive.")
    if expected_dimension <= 0:
        raise EmbeddingValidationError("expected_dimension must be positive.")

    if not _is_sequence_like(vectors):
        raise EmbeddingValidationError("Embedding output must be a non-empty sequence of vectors.")
    if len(vectors) == 0:
        raise EmbeddingValidationError("Embedding output must not be empty.")
    if len(vectors) != expected_count:
        raise EmbeddingValidationError(
            f"Embedding vector count mismatch: expected {expected_count}, got {len(vectors)}."
        )

    for idx in range(len(vectors)):
        vec = vectors[idx]
        if not _is_sequence_like(vec):
            raise EmbeddingValidationError(
                f"Vector at index {idx} is not a numeric sequence."
            )
        if len(vec) != expected_dimension:
            raise EmbeddingValidationError(
                f"Vector at index {idx} has wrong dimension: expected {expected_dimension}, "
                f"got {len(vec)}."
            )
        for dim_idx in range(len(vec)):
            value = vec[dim_idx]
            if isinstance(value, bool) or not isinstance(value, numbers.Real):
                raise EmbeddingValidationError(
                    f"Vector at index {idx} element {dim_idx} is non-numeric ({type(value).__name__})."
                )
            try:
                fval = float(value)
            except OverflowError as exc:
                raise EmbeddingValidationError(
                    f"Vector at index {idx} element {dim_idx} overflows float64."
                ) from exc
            if not math.isfinite(fval):
                raise EmbeddingValidationError(
                    f"Vector at index {idx} element {dim_idx} is non-finite ({value!r})."
                )


def _prepare_scalar_metadata(
    raw_metadata: Any,
    chunk_id: str,
    *,
    label: str,
    errors: list[str],
) -> dict[str, str | int | float | bool]:
    """Validate ChromaDB scalar metadata contract and preserve `is_synthetic` & `chunk_id`."""
    id_label = chunk_id or "unknown"
    if not isinstance(raw_metadata, dict):
        errors.append(f"{label} ({id_label}): metadata must be a dictionary.")
        return {}

    if "is_synthetic" not in raw_metadata or not isinstance(raw_metadata["is_synthetic"], bool):
        errors.append(f"{label} ({id_label}): metadata.is_synthetic must be a boolean.")

    prepared: dict[str, str | int | float | bool] = {}
    for key, val in raw_metadata.items():
        if not isinstance(val, SCALAR_METADATA_TYPES):
            errors.append(
                f"{label} ({id_label}): non-scalar metadata '{key}' ({type(val).__name__})."
            )
            continue
        if isinstance(val, float) and not math.isfinite(val):
            errors.append(
                f"{label} ({id_label}): non-finite float metadata '{key}' ({val!r})."
            )
            continue
        prepared[str(key)] = val

    if chunk_id:
        prepared["chunk_id"] = chunk_id
    return prepared


def validate_chunks_for_v2_indexing(
    chunks: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Validate chunk IDs, content, `is_synthetic` flag, and scalar ChromaDB metadata."""
    prepared_records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    errors: list[str] = []

    for idx, chunk in enumerate(chunks, start=1):
        label = f"Chunk #{idx}"
        if not isinstance(chunk, dict):
            errors.append(f"{label}: record must be a dictionary.")
            continue

        raw_id = chunk.get("id")
        chunk_id = raw_id.strip() if isinstance(raw_id, str) else ""
        if not chunk_id:
            errors.append(f"{label}: missing or empty chunk id.")
        elif chunk_id in seen_ids:
            duplicate_ids.append(chunk_id)
            errors.append(f"{label}: duplicate chunk id '{chunk_id}'.")
        else:
            seen_ids.add(chunk_id)

        content = chunk.get("content")
        if not isinstance(content, str) or not content.strip():
            errors.append(f"{label} ({chunk_id or 'unknown'}): empty or non-string content.")

        prepared_meta = _prepare_scalar_metadata(
            chunk.get("metadata"),
            chunk_id,
            label=label,
            errors=errors,
        )
        prepared_records.append(
            {
                "id": chunk_id,
                "content": content if isinstance(content, str) else "",
                "metadata": prepared_meta,
            }
        )

    return prepared_records, duplicate_ids, errors


def load_chunks_jsonl(chunks_jsonl_path: Path) -> list[dict[str, Any]]:
    """Load Chunker v2 JSONL records from disk."""
    if not chunks_jsonl_path.exists():
        raise FileNotFoundError(f"Chunker v2 JSONL not found: {chunks_jsonl_path}")

    records: list[dict[str, Any]] = []
    with chunks_jsonl_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                records.append(json.loads(line))
    return records


def assert_live_execution_authorized(*, execute: bool) -> None:
    """Enforce all three live-execution gates strictly from `os.environ` and library lock."""
    if not PHASE_2B_LIVE_EXECUTION_ENABLED:
        raise LiveIndexingDisabledError(
            "Live v2 indexing is locked internally (PHASE_2B_LIVE_EXECUTION_ENABLED=False)."
        )
    env_flag = os.environ.get(LIVE_INDEXING_ENV_VAR, "").strip().lower()
    if not execute or env_flag != "true":
        raise LiveIndexingDisabledError(
            "Live v2 indexing requires BOTH explicit opt-ins: "
            f"execute=True (or --execute) AND {LIVE_INDEXING_ENV_VAR}=true in os.environ."
        )


def _extract_collection_names(collections: list[Any]) -> set[str]:
    names: set[str] = set()
    for item in collections:
        if isinstance(item, str):
            names.add(item)
        else:
            name = getattr(item, "name", None)
            if isinstance(name, str):
                names.add(name)
    return names


def _extract_status_code(exc: Exception) -> int | None:
    for candidate in (
        getattr(exc, "status_code", None),
        getattr(exc, "code", None),
        getattr(getattr(exc, "response", None), "status_code", None),
    ):
        if isinstance(candidate, int) and not isinstance(candidate, bool):
            return candidate
    return None


def _classify_embedding_error(exc: Exception) -> tuple[bool, bool]:
    """Return `(is_retryable, is_rate_limit)` using structured codes & bounded regexes."""
    if isinstance(
        exc,
        (
            EmbeddingValidationError,
            ProvenanceValidationError,
            ChunkValidationError,
            UnsafeTargetCollectionError,
            LiveIndexingDisabledError,
            ConcurrentIndexingError,
            ValueError,
            TypeError,
        ),
    ):
        return False, False

    status_code = _extract_status_code(exc)
    if status_code is not None:
        if status_code in (400, 401, 403, 404):
            return False, False
        if status_code == 429:
            return True, True
        if status_code in (500, 502, 503, 504):
            return True, False

    err_lower = str(exc).lower()
    if any(tok in err_lower for tok in _PERMANENT_ERROR_TOKENS):
        return False, False
    if _RATE_LIMIT_STATUS_RE.search(err_lower) or any(tok in err_lower for tok in _RATE_LIMIT_TOKENS):
        return True, True
    if (
        isinstance(exc, (TimeoutError, ConnectionError))
        or _TRANSIENT_STATUS_RE.search(err_lower)
        or any(tok in err_lower for tok in _TRANSIENT_ERROR_TOKENS)
    ):
        return True, False
    if _PERMANENT_STATUS_RE.search(err_lower):
        return False, False
    return False, False


class _ProcessFileLock:
    """Exception-safe exclusive atomic lockfile guard for single-writer live indexing."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fd: int | None = None

    def _cleanup_safely(self) -> None:
        if self._fd is not None:
            fd = self._fd
            self._fd = None
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass

    def __enter__(self) -> _ProcessFileLock:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._fd = os.open(
                str(self.lock_path),
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            )
        except FileExistsError as exc:
            raise ConcurrentIndexingError(
                f"Concurrent v2 indexing blocked: lockfile already active at {self.lock_path}."
            ) from exc

        try:
            os.write(self._fd, f"pid={os.getpid()}\n".encode("utf-8"))
        except Exception:
            self._cleanup_safely()
            raise
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if exc_type is not None:
            # Preserve the active exception even if fd close or lock unlink fails.
            self._cleanup_safely()
            return

        if self._fd is not None:
            fd = self._fd
            self._fd = None
            try:
                os.close(fd)
            finally:
                self.lock_path.unlink(missing_ok=True)
        else:
            self.lock_path.unlink(missing_ok=True)


class V2VectorIndexer:
    """Isolated v2 indexer targeting `nyayaai_constitution_v2` via dependency injection."""

    def __init__(
        self,
        *,
        target_collection: str = DEFAULT_V2_COLLECTION,
        provenance: V2EmbeddingProvenance | None = None,
        batch_size: int = 50,
        pace_seconds: float = 32.0,
        max_retries: int = 5,
        base_backoff_seconds: float = 2.0,
        max_backoff_seconds: float = 60.0,
        sleep_fn: Callable[[float], None] = time.sleep,
        lock_file: Path | None = None,
        embedding_service: EmbeddingProviderProtocol | None = None,
        chroma_client: ChromaClientProtocol | None = None,
    ) -> None:
        self._target_collection = validate_target_collection_name(target_collection)
        self._provenance = provenance or V2EmbeddingProvenance()
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size <= 0:
            raise ValueError("batch_size must be a positive integer.")
        if isinstance(pace_seconds, bool) or not isinstance(pace_seconds, (int, float)) or not math.isfinite(float(pace_seconds)) or float(pace_seconds) < 0:
            raise ValueError("pace_seconds must be a finite non-negative number.")
        if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries <= 0:
            raise ValueError("max_retries must be a positive integer.")
        if isinstance(base_backoff_seconds, bool) or not isinstance(base_backoff_seconds, (int, float)) or not math.isfinite(float(base_backoff_seconds)) or float(base_backoff_seconds) <= 0:
            raise ValueError("base_backoff_seconds must be a finite positive number.")
        if isinstance(max_backoff_seconds, bool) or not isinstance(max_backoff_seconds, (int, float)) or not math.isfinite(float(max_backoff_seconds)) or float(max_backoff_seconds) < float(base_backoff_seconds):
            raise ValueError("max_backoff_seconds must be finite and >= base_backoff_seconds.")

        self.batch_size = batch_size
        self.pace_seconds = float(pace_seconds)
        self.max_retries = max_retries
        self.base_backoff_seconds = float(base_backoff_seconds)
        self.max_backoff_seconds = float(max_backoff_seconds)
        self.sleep_fn = sleep_fn
        self.lock_file = lock_file or (
            Path(tempfile.gettempdir()) / f"nyayaai_v2_index_{self._target_collection}.lock"
        )
        self.embedding_service = embedding_service
        self.chroma_client = chroma_client

    @property
    def target_collection(self) -> str:
        """Read-only validated target collection name."""
        return self._target_collection

    @property
    def provenance(self) -> V2EmbeddingProvenance:
        """Read-only embedding and corpus provenance contract."""
        return self._provenance

    def _resolve_chunks(self, chunks: list[dict[str, Any]] | Path) -> list[dict[str, Any]]:
        if isinstance(chunks, Path):
            return load_chunks_jsonl(chunks)
        return list(chunks)

    def dry_run(self, chunks: list[dict[str, Any]] | Path) -> V2DryRunReport:
        """Validate chunks and return an offline indexing plan with zero external calls."""
        validate_target_collection_name(self._target_collection)
        raw_chunks = self._resolve_chunks(chunks)
        prepared, duplicate_ids, errors = validate_chunks_for_v2_indexing(raw_chunks)

        unique_ids = {r["id"] for r in prepared if r["id"]}
        synthetic_count = sum(1 for r in prepared if r["metadata"].get("is_synthetic") is True)
        source_derived_count = sum(1 for r in prepared if r["metadata"].get("is_synthetic") is False)
        input_count = len(raw_chunks)
        estimated_batches = math.ceil(input_count / self.batch_size) if input_count else 0

        scalar_metadata_valid = not any(
            ("non-scalar metadata" in e or "non-finite float metadata" in e)
            for e in errors
        )

        return V2DryRunReport(
            target_collection=self._target_collection,
            protected_v1_collection=V1_PROTECTED_COLLECTION,
            input_chunk_count=input_count,
            unique_chunk_id_count=len(unique_ids),
            duplicate_chunk_ids=duplicate_ids,
            duplicate_id_validation_passed=len(duplicate_ids) == 0,
            source_derived_chunk_count=source_derived_count,
            synthetic_chunk_count=synthetic_count,
            embedding_provider=self._provenance.embedding_provider,
            embedding_model=self._provenance.embedding_model,
            expected_dimension=self._provenance.embedding_dimension,
            proposed_collection_metadata=self._provenance.to_collection_metadata(),
            batch_size=self.batch_size,
            estimated_batch_count=estimated_batches,
            scalar_metadata_valid=scalar_metadata_valid,
            validation_errors=errors,
            dry_run=True,
        )

    def _assert_collection_handle_and_provenance(
        self,
        collection: ChromaCollectionProtocol,
        target: str,
        *,
        existing_vector_dimension: int | None = None,
    ) -> None:
        """Verify collection handle exact name (never v1 or wrong target), metadata, and HNSW space."""
        validate_target_collection_name(target)
        actual_name = getattr(collection, "name", None)
        if not isinstance(actual_name, str) or actual_name.strip().lower() == V1_PROTECTED_COLLECTION.lower():
            raise UnsafeTargetCollectionError(
                f"Refusing operation on protected v1 collection '{V1_PROTECTED_COLLECTION}'."
            )
        if actual_name != target:
            raise UnsafeTargetCollectionError(
                f"Collection handle name mismatch: expected '{target}', got '{actual_name}'."
            )
        validate_collection_provenance(
            getattr(collection, "metadata", None),
            self._provenance,
            existing_vector_dimension=existing_vector_dimension,
            collection_configuration=getattr(collection, "configuration_json", None),
        )

    def _refresh_and_validate_collection(
        self,
        target: str,
        *,
        check_sample_dim: bool = False,
    ) -> ChromaCollectionProtocol:
        """Re-fetch a fresh collection handle from ChromaDB so metadata is never stale."""
        assert self.chroma_client is not None
        collection = self.chroma_client.get_collection(target)
        existing_dim: int | None = None
        if check_sample_dim and collection.count() > 0:
            sample = collection.get(limit=1, include=["embeddings"])
            sample_embs = sample.get("embeddings")
            if sample_embs is not None and len(sample_embs) > 0:
                existing_dim = len(sample_embs[0])
        self._assert_collection_handle_and_provenance(
            collection,
            target,
            existing_vector_dimension=existing_dim,
        )
        return collection

    def _get_or_create_validated_v2_collection(self) -> ChromaCollectionProtocol:
        """Fetch and validate an existing v2 collection or create and re-fetch with verified metadata."""
        assert self.chroma_client is not None
        target = validate_target_collection_name(self._target_collection)
        existing_names = _extract_collection_names(self.chroma_client.list_collections())

        if target in existing_names:
            return self._refresh_and_validate_collection(target, check_sample_dim=True)

        validate_target_collection_name(target)
        try:
            self.chroma_client.create_collection(
                name=target,
                metadata=self._provenance.to_collection_metadata(),
            )
        except Exception as exc:
            err_text = f"{type(exc).__name__} {exc}".lower()
            if "already exists" in err_text or "unique" in err_text:
                return self._refresh_and_validate_collection(target, check_sample_dim=True)
            raise

        # Re-fetch from client immediately after create_collection to verify persisted state.
        return self._refresh_and_validate_collection(target, check_sample_dim=False)

    def _filter_existing_batch(
        self,
        collection: ChromaCollectionProtocol,
        records: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], int]:
        """Query existing IDs for a batch immediately prior to embedding/writing."""
        existing_ids: set[str] = set()
        for start in range(0, len(records), self.batch_size):
            batch_ids = [r["id"] for r in records[start : start + self.batch_size]]
            res = collection.get(ids=batch_ids, include=[])
            res_ids = res.get("ids")
            if res_ids is not None:
                existing_ids.update(res_ids)
        remaining = [r for r in records if r["id"] not in existing_ids]
        return remaining, len(records) - len(remaining)

    def _compute_retry_delay(
        self,
        exc: Exception,
        attempt: int,
        *,
        is_rate_limit: bool,
    ) -> float:
        delay = min(
            self.base_backoff_seconds * (2 ** (attempt - 1)),
            self.max_backoff_seconds,
        )
        if is_rate_limit:
            match = re.search(r"retry in (\d+(?:\.\d+)?)s", str(exc), re.IGNORECASE)
            if match:
                delay = min(max(delay, float(match.group(1))), self.max_backoff_seconds)
        return float(delay)

    def _embed_batch_with_retry(self, texts: list[str]) -> Sequence[Sequence[Any]]:
        assert self.embedding_service is not None
        for attempt in range(1, self.max_retries + 1):
            try:
                return self.embedding_service.embed_documents(texts)
            except Exception as exc:
                is_retryable, is_rate_limit = _classify_embedding_error(exc)
                if not is_retryable or attempt >= self.max_retries:
                    raise
                delay = self._compute_retry_delay(exc, attempt, is_rate_limit=is_rate_limit)
                self.sleep_fn(delay)
        raise RuntimeError("Unreachable retry loop termination.")

    def create_v2_collection_only(
        self,
        *,
        execute: bool = False,
    ) -> V2CollectionCreationResult:
        """Create/verify the isolated v2 collection (`nyayaai_constitution_v2`) with zero writes or embeddings.

        Requires BOTH `execute=True` AND `NYAYAAI_ENABLE_V2_INDEXING=true` in `os.environ`
        AND `PHASE_2B_LIVE_EXECUTION_ENABLED = True`.
        """
        assert_live_execution_authorized(execute=execute)
        target = validate_target_collection_name(self._target_collection)
        if target != DEFAULT_V2_COLLECTION:
            raise UnsafeTargetCollectionError(
                f"Collection-creation-only requires exact target '{DEFAULT_V2_COLLECTION}', got '{target}'."
            )
        if self.chroma_client is None:
            raise RuntimeError(
                "An injected chroma_client is required for v2 collection creation."
            )

        with _ProcessFileLock(self.lock_file):
            existing_names = _extract_collection_names(self.chroma_client.list_collections())
            created = False
            already_existed = target in existing_names

            if already_existed:
                collection = self._refresh_and_validate_collection(target, check_sample_dim=True)
            else:
                try:
                    self.chroma_client.create_collection(
                        name=target,
                        metadata=self._provenance.to_collection_metadata(),
                    )
                    created = True
                    collection = self._refresh_and_validate_collection(target, check_sample_dim=False)
                except Exception as exc:
                    err_text = f"{type(exc).__name__} {exc}".lower()
                    if "already exists" in err_text or "unique" in err_text:
                        already_existed = True
                        created = False
                        collection = self._refresh_and_validate_collection(target, check_sample_dim=True)
                    else:
                        raise

            persisted_metadata = getattr(collection, "metadata", None)
            if not isinstance(persisted_metadata, dict):
                raise ProvenanceValidationError(
                    "Persisted collection metadata missing after collection creation check."
                )

            return V2CollectionCreationResult(
                target_collection=target,
                created=created,
                already_existed=already_existed,
                existing_count=int(collection.count()),
                collection_metadata=dict(persisted_metadata),
                executed=True,
            )

    def index_chunks(
        self,
        chunks: list[dict[str, Any]] | Path,
        *,
        execute: bool = False,
        max_batches: int | None = None,
    ) -> V2IndexResult:
        """Index validated Chunker v2 records into the isolated v2 collection.

        Requires BOTH `execute=True` AND `NYAYAAI_ENABLE_V2_INDEXING=true` in `os.environ`
        AND `PHASE_2B_LIVE_EXECUTION_ENABLED = True`.
        """
        validated_max_batches = _validate_max_batches(max_batches)
        assert_live_execution_authorized(execute=execute)
        target = validate_target_collection_name(self._target_collection)

        if self.embedding_service is None:
            raise RuntimeError(
                "An injected embedding_service is required for v2 indexing "
                "(no implicit fallback to VectorRetriever)."
            )
        if self.chroma_client is None:
            raise RuntimeError(
                "An injected chroma_client is required for v2 indexing."
            )

        validate_embedding_service_provenance(self.embedding_service, self._provenance)

        raw_chunks = self._resolve_chunks(chunks)
        if not raw_chunks:
            raise ChunkValidationError("Input chunk list must not be empty.")

        prepared, duplicate_ids, errors = validate_chunks_for_v2_indexing(raw_chunks)
        if duplicate_ids or errors:
            raise ChunkValidationError(
                f"Chunk validation failed with {len(errors)} error(s): {errors[:5]}"
            )

        with _ProcessFileLock(self.lock_file):
            collection = self._get_or_create_validated_v2_collection()
            remaining, skipped_count = self._filter_existing_batch(collection, prepared)

            indexed_count = 0
            synthetic_indexed = 0
            batches_executed = 0

            total_batches = math.ceil(len(remaining) / self.batch_size) if remaining else 0
            for batch_idx, start in enumerate(range(0, len(remaining), self.batch_size), start=1):
                if validated_max_batches is not None and batches_executed >= validated_max_batches:
                    break

                batch_candidates = remaining[start : start + self.batch_size]

                # Re-fetch collection handle & verify metadata/IDs before embedding
                collection = self._refresh_and_validate_collection(target)
                batch, batch_skipped = self._filter_existing_batch(collection, batch_candidates)
                skipped_count += batch_skipped
                if not batch:
                    continue

                vectors = self._embed_batch_with_retry([r["content"] for r in batch])
                validate_embedding_vectors(
                    vectors,
                    expected_count=len(batch),
                    expected_dimension=self._provenance.embedding_dimension,
                )

                # Re-fetch collection handle & verify metadata immediately before write
                collection = self._refresh_and_validate_collection(target)
                collection.add(
                    ids=[r["id"] for r in batch],
                    documents=[r["content"] for r in batch],
                    metadatas=[dict(r["metadata"]) for r in batch],
                    embeddings=[
                        [float(vec[d]) for d in range(len(vec))]
                        for vec in (vectors[i] for i in range(len(vectors)))
                    ],
                )
                indexed_count += len(batch)
                synthetic_indexed += sum(
                    1 for r in batch if r["metadata"].get("is_synthetic") is True
                )
                batches_executed += 1

                if (
                    self.pace_seconds > 0
                    and batch_idx < total_batches
                    and (validated_max_batches is None or batches_executed < validated_max_batches)
                ):
                    self.sleep_fn(self.pace_seconds)

            final_collection = self._refresh_and_validate_collection(target)
            persisted_metadata = final_collection.metadata
            if not isinstance(persisted_metadata, dict):
                raise ProvenanceValidationError(
                    "Persisted collection metadata missing after indexing run."
                )

            remaining_chunks_count = max(0, len(prepared) - skipped_count - indexed_count)
            return V2IndexResult(
                target_collection=target,
                total_input_chunks=len(prepared),
                skipped_existing_count=skipped_count,
                indexed_count=indexed_count,
                synthetic_indexed_count=synthetic_indexed,
                batches_executed=batches_executed,
                collection_metadata=dict(persisted_metadata),
                executed=True,
                remaining_chunks_count=remaining_chunks_count,
                max_batches=validated_max_batches,
            )
