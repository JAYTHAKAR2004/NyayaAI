"""Dedicated BNS 2023 flat-chunk to V2VectorIndexer schema adapter (M2-05.4).

Design guarantees:
1. Leaves Constitution v2 (`nyayaai_constitution_v2`), `V2VectorIndexer`, and
   `ChromaV2ClientAdapter` completely untouched.
2. Maps flat `bns_chunks.jsonl` records into the nested `{id, content, metadata}`
   schema required by `validate_chunks_for_v2_indexing()` while preserving original
   BNS text verbatim (zero truncation, zero rewriting).
3. Enforces strict collection isolation: `BnsChromaV2ClientAdapter` and
   `run_bns_v2_dry_run()` target ONLY `nyayaai_bns_2023_v1`, rejecting both
   `nyayaai_legal_documents` (v1) and `nyayaai_constitution_v2`.
4. Rejects missing required metadata, wrong types, invalid SHA-256, empty content,
   IPC/Constitution cross-corpus inputs, and duplicate source/generated IDs. Never
   silently drops invalid records.
5. Zero network, Gemini, or ChromaDB I/O at import time or during dry-run.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION, V1_PROTECTED_COLLECTION
from app.rag.indexing.chroma_v2_adapter import (
    DEFAULT_CHROMA_HOST,
    DEFAULT_CHROMA_PORT,
    ChromaCollectionNotFoundError,
    ChromaConnectionError,
    _default_http_client_factory,
    _is_already_exists_error,
    _is_connection_error,
    _is_not_found_error,
)
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    DEFAULT_V2_DISTANCE_METRIC,
    DEFAULT_V2_MODEL,
    DEFAULT_V2_PROVIDER,
    ChromaCollectionProtocol,
    ChunkValidationError,
    UnsafeTargetCollectionError,
    V2DryRunReport,
    V2EmbeddingProvenance,
    V2VectorIndexer,
    validate_collection_provenance,
    validate_target_collection_name,
)

DEFAULT_BNS_V2_COLLECTION = "nyayaai_bns_2023_v1"
DEFAULT_BNS_DOCUMENT_ID = "bns_2023"
DEFAULT_BNS_CORPUS_VERSION = "official_gazette_enacted_2023_12_25"
DEFAULT_BNS_CHUNKER_VERSION = "pypdf_coordinate_layout_v1"
DEFAULT_BNS_SOURCE = "bns_2023_official_gazette_original.pdf"
DEFAULT_BNS_EFFECTIVE_FROM = "2024-07-01"

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_FORBIDDEN_BNS_COLLECTIONS = frozenset(
    {V1_PROTECTED_COLLECTION.lower(), DEFAULT_V2_COLLECTION.lower()}
)

REQUIRED_BNS_STRING_FIELDS: tuple[str, ...] = (
    "document_id",
    "document_type",
    "act_name",
    "act_number",
    "chapter_number",
    "chapter_title",
    "section_number",
    "section_title",
    "chunk_id",
    "chunk_type",
    "content",
    "extraction_method",
    "gazette_identifier",
    "source_file",
    "source_sha256",
    "source_version",
)

REQUIRED_BNS_INT_FIELDS: tuple[str, ...] = (
    "year",
    "chunk_index",
    "source_page_start",
    "source_page_end",
)


class BnsSchemaValidationError(ChunkValidationError):
    """Raised when one or more BNS chunks fail strict v2 schema adaptation checks."""


def validate_bns_target_collection(collection_name: Any) -> str:
    """Validate target collection name and enforce strict isolation from v1 & Constitution v2."""
    cleaned = validate_target_collection_name(collection_name)
    if cleaned.lower() in _FORBIDDEN_BNS_COLLECTIONS:
        raise UnsafeTargetCollectionError(
            f"BNS vector indexing must NOT target '{cleaned}'. "
            f"Use dedicated collection '{DEFAULT_BNS_V2_COLLECTION}'."
        )
    if collection_name != DEFAULT_BNS_V2_COLLECTION or cleaned != DEFAULT_BNS_V2_COLLECTION:
        raise UnsafeTargetCollectionError(
            f"BNS adapter only permits exact target collection '{DEFAULT_BNS_V2_COLLECTION}', "
            f"got '{collection_name}'."
        )
    return cleaned


def build_bns_v2_provenance(
    *,
    embedding_provider: str = DEFAULT_V2_PROVIDER,
    embedding_model: str = DEFAULT_V2_MODEL,
    embedding_dimension: int = DEFAULT_V2_DIMENSION,
    corpus_version: str = DEFAULT_BNS_CORPUS_VERSION,
    chunker_version: str = DEFAULT_BNS_CHUNKER_VERSION,
    source: str = DEFAULT_BNS_SOURCE,
    distance_metric: str = DEFAULT_V2_DISTANCE_METRIC,
) -> V2EmbeddingProvenance:
    """Construct immutable 7-field provenance contract for `nyayaai_bns_2023_v1`."""
    return V2EmbeddingProvenance(
        embedding_provider=embedding_provider,
        embedding_model=embedding_model,
        embedding_dimension=embedding_dimension,
        corpus_version=corpus_version,
        chunker_version=chunker_version,
        source=source,
        distance_metric=distance_metric,
    )


def build_bns_deterministic_id(raw_chunk: Mapping[str, Any]) -> str:
    """Compute a stable, globally distinct v2 vector ID for a validated BNS chunk."""
    canonical = "|".join(
        (
            str(raw_chunk["document_id"]).strip(),
            str(raw_chunk["source_version"]).strip(),
            str(raw_chunk["source_sha256"]).strip().lower(),
            str(raw_chunk["chunk_id"]).strip(),
            str(raw_chunk["content"]),
        )
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"bns_v1_{digest}"


def _require_bns_str(chunk: Mapping[str, Any], field: str, label: str, errors: list[str]) -> str:
    val = chunk.get(field)
    if not isinstance(val, str) or not val.strip():
        errors.append(f"{label}: missing or empty required string field '{field}'.")
        return ""
    return val if field == "content" else val.strip()


def _require_bns_int(chunk: Mapping[str, Any], field: str, label: str, errors: list[str]) -> int | None:
    val = chunk.get(field)
    if isinstance(val, bool) or not isinstance(val, int):
        errors.append(f"{label}: required integer field '{field}' is missing or invalid ({type(val).__name__}).")
        return None
    return val


def _optional_bns_str(chunk: Mapping[str, Any], field: str, label: str, errors: list[str]) -> str:
    val = chunk.get(field)
    if val is None:
        return ""
    if not isinstance(val, str):
        errors.append(f"{label}: optional field '{field}' must be str or null (got {type(val).__name__}).")
        return ""
    return val.strip()


def _resolve_is_synthetic(chunk: Mapping[str, Any], label: str, errors: list[str]) -> bool:
    if "is_synthetic" not in chunk:
        return False
    val = chunk["is_synthetic"]
    if not isinstance(val, bool):
        errors.append(f"{label}: 'is_synthetic' must be a boolean when provided (got {type(val).__name__}).")
        return False
    return val


def convert_bns_chunk_to_v2(
    raw_chunk: Mapping[str, Any],
    *,
    index: int = 1,
    expected_source_sha256: str | None = None,
) -> dict[str, Any]:
    """Convert one flat BNS 2023 chunk dict into strict v2 indexer schema.

    Preserves exact ``content`` text verbatim without trimming internal legal wording.
    """
    label = f"BNS chunk #{index}"
    if not isinstance(raw_chunk, Mapping):
        raise BnsSchemaValidationError(f"{label}: record must be a mapping.")

    errors: list[str] = []
    str_vals: dict[str, str] = {}
    for field in REQUIRED_BNS_STRING_FIELDS:
        str_vals[field] = _require_bns_str(raw_chunk, field, label, errors)

    int_vals: dict[str, int] = {}
    for field in REQUIRED_BNS_INT_FIELDS:
        parsed = _require_bns_int(raw_chunk, field, label, errors)
        if parsed is not None:
            int_vals[field] = parsed

    subsection_number = _optional_bns_str(raw_chunk, "subsection_number", label, errors)
    clause_number = _optional_bns_str(raw_chunk, "clause_number", label, errors)
    is_synthetic = _resolve_is_synthetic(raw_chunk, label, errors)

    if str_vals["document_id"] and str_vals["document_id"] != DEFAULT_BNS_DOCUMENT_ID:
        errors.append(
            f"{label}: unexpected document_id '{str_vals['document_id']}' "
            f"(expected '{DEFAULT_BNS_DOCUMENT_ID}'; refusing cross-corpus mixing)."
        )
    if str_vals["document_type"] and str_vals["document_type"].lower() in ("ipc", "constitution"):
        errors.append(
            f"{label}: forbidden document_type '{str_vals['document_type']}' in BNS adapter."
        )
    sha = str_vals["source_sha256"].lower()
    if sha and not _SHA256_RE.match(sha):
        errors.append(f"{label}: source_sha256 must be a 64-character hex digest.")
    if expected_source_sha256 and sha and sha != expected_source_sha256.strip().lower():
        errors.append(f"{label}: source_sha256 mismatch against expected manifest checksum.")

    if "chunk_index" in int_vals and int_vals["chunk_index"] < 0:
        errors.append(f"{label}: chunk_index must be >= 0.")
    if "year" in int_vals and int_vals["year"] != 2023:
        errors.append(f"{label}: expected year=2023 for BNS 2023 (got {int_vals['year']}).")
    if (
        "source_page_start" in int_vals
        and "source_page_end" in int_vals
        and (int_vals["source_page_start"] <= 0 or int_vals["source_page_end"] < int_vals["source_page_start"])
    ):
        errors.append(f"{label}: invalid source page range ({int_vals['source_page_start']}-{int_vals['source_page_end']}).")

    if errors:
        raise BnsSchemaValidationError(f"{label} failed validation: {'; '.join(errors)}")

    generated_id = build_bns_deterministic_id(raw_chunk)
    section_num = str_vals["section_number"]
    commencement_note = (
        "Section 106(2) explicitly NOT_IN_FORCE per S.O. 850(E) (2024-02-23)."
        if section_num == "106"
        else ""
    )

    metadata: dict[str, str | int | bool] = {
        "document_id": str_vals["document_id"],
        "document_type": str_vals["document_type"],
        "act_name": str_vals["act_name"],
        "act_number": str_vals["act_number"],
        "year": int_vals["year"],
        "chapter_number": str_vals["chapter_number"],
        "chapter_title": str_vals["chapter_title"],
        "section_number": section_num,
        "section_title": str_vals["section_title"],
        "subsection_number": subsection_number,
        "clause_number": clause_number,
        "source_chunk_id": str_vals["chunk_id"],
        "chunk_index": int_vals["chunk_index"],
        "chunk_type": str_vals["chunk_type"],
        "extraction_method": str_vals["extraction_method"],
        "gazette_identifier": str_vals["gazette_identifier"],
        "source_file": str_vals["source_file"],
        "source_page_start": int_vals["source_page_start"],
        "source_page_end": int_vals["source_page_end"],
        "source_sha256": sha,
        "source_version": str_vals["source_version"],
        "corpus_collection": DEFAULT_BNS_V2_COLLECTION,
        "effective_from": DEFAULT_BNS_EFFECTIVE_FROM,
        "is_synthetic": is_synthetic,
    }
    if commencement_note:
        metadata["commencement_note"] = commencement_note

    return {
        "id": generated_id,
        "content": str_vals["content"],
        "metadata": metadata,
    }


def convert_bns_chunks_to_v2(
    raw_chunks: Sequence[Mapping[str, Any]],
    *,
    expected_source_sha256: str | None = None,
) -> list[dict[str, Any]]:
    """Convert all BNS chunks strictly, rejecting any invalid or duplicate record."""
    if not raw_chunks:
        raise BnsSchemaValidationError("BNS chunk list must not be empty.")

    converted: list[dict[str, Any]] = []
    seen_source_ids: set[str] = set()
    seen_generated_ids: set[str] = set()
    errors: list[str] = []

    for idx, raw in enumerate(raw_chunks, start=1):
        try:
            item = convert_bns_chunk_to_v2(
                raw,
                index=idx,
                expected_source_sha256=expected_source_sha256,
            )
        except BnsSchemaValidationError as exc:
            errors.append(str(exc))
            continue

        src_id = str(item["metadata"]["source_chunk_id"])
        gen_id = str(item["id"])
        if src_id in seen_source_ids:
            errors.append(f"BNS chunk #{idx}: duplicate source chunk_id '{src_id}'.")
            continue
        if gen_id in seen_generated_ids:
            errors.append(f"BNS chunk #{idx}: duplicate generated v2 id '{gen_id}'.")
            continue

        seen_source_ids.add(src_id)
        seen_generated_ids.add(gen_id)
        converted.append(item)

    if errors:
        raise BnsSchemaValidationError(
            f"BNS-to-v2 conversion failed with {len(errors)} error(s): {errors[:5]}"
        )
    return converted


def load_bns_chunks_jsonl(chunks_jsonl_path: Path) -> list[dict[str, Any]]:
    """Load flat BNS chunks JSONL strictly from disk."""
    if not chunks_jsonl_path.is_file():
        raise FileNotFoundError(f"BNS chunks JSONL not found: {chunks_jsonl_path}")

    records: list[dict[str, Any]] = []
    for line_no, line in enumerate(chunks_jsonl_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError as exc:
            raise BnsSchemaValidationError(f"Invalid JSONL in BNS corpus at line {line_no}.") from exc
        if not isinstance(obj, dict):
            raise BnsSchemaValidationError(f"Expected JSON object at line {line_no}.")
        records.append(obj)
    return records


def run_bns_v2_dry_run(
    chunks_jsonl_path: Path,
    *,
    target_collection: str = DEFAULT_BNS_V2_COLLECTION,
    batch_size: int = 50,
    expected_source_sha256: str | None = None,
    provenance: V2EmbeddingProvenance | None = None,
) -> V2DryRunReport:
    """Convert BNS JSONL and run offline `V2VectorIndexer.dry_run()` (zero external I/O)."""
    validated_target = validate_bns_target_collection(target_collection)
    raw_chunks = load_bns_chunks_jsonl(chunks_jsonl_path)
    converted = convert_bns_chunks_to_v2(
        raw_chunks,
        expected_source_sha256=expected_source_sha256,
    )
    indexer = V2VectorIndexer(
        target_collection=validated_target,
        provenance=provenance or build_bns_v2_provenance(),
        batch_size=batch_size,
    )
    return indexer.dry_run(converted)


class BnsChromaV2ClientAdapter:
    """Isolated ChromaDB HTTP adapter locked strictly to `nyayaai_bns_2023_v1`.

    Mirrors `ChromaV2ClientAdapter` guarantees (`embedding_function=None`, fresh
    handle validation, full 7-field provenance + `hnsw:space` verification) while
    refusing both v1 (`nyayaai_legal_documents`) and Constitution v2
    (`nyayaai_constitution_v2`).
    """

    def __init__(
        self,
        *,
        host: str = DEFAULT_CHROMA_HOST,
        port: int = DEFAULT_CHROMA_PORT,
        expected_provenance: V2EmbeddingProvenance | None = None,
        client: Any | None = None,
        client_factory: Callable[[str, int], Any] | None = None,
    ) -> None:
        if not isinstance(host, str) or not host.strip():
            raise ValueError("BnsChromaV2ClientAdapter host must be a non-empty string.")
        if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("BnsChromaV2ClientAdapter port must be an integer between 1 and 65535.")
        if expected_provenance is not None and not isinstance(expected_provenance, V2EmbeddingProvenance):
            raise TypeError("expected_provenance must be a V2EmbeddingProvenance instance or None.")

        self._host = host.strip()
        self._port = int(port)
        self._expected_provenance = expected_provenance or build_bns_v2_provenance()
        self._client = client
        self._client_factory = client_factory or _default_http_client_factory

    @property
    def target_collection(self) -> str:
        return DEFAULT_BNS_V2_COLLECTION

    @property
    def expected_provenance(self) -> V2EmbeddingProvenance:
        return self._expected_provenance

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                self._client = self._client_factory(self._host, self._port)
            except Exception as exc:
                if _is_connection_error(exc):
                    raise ChromaConnectionError(
                        f"Failed to connect to ChromaDB at {self._host}:{self._port}: {exc}"
                    ) from exc
                raise
        return self._client

    def list_collections(self) -> list[Any]:
        raw_client = self._get_client()
        try:
            return list(raw_client.list_collections())
        except Exception as exc:
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB list_collections failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

    def get_collection(
        self,
        name: str,
        *,
        validate_provenance: bool = True,
        check_sample_dimension: bool = False,
    ) -> ChromaCollectionProtocol:
        target = validate_bns_target_collection(name)
        raw_client = self._get_client()
        try:
            collection = raw_client.get_collection(name=target, embedding_function=None)
        except Exception as exc:
            if _is_not_found_error(exc):
                raise ChromaCollectionNotFoundError(
                    f"ChromaDB collection '{target}' was not found at {self._host}:{self._port}."
                ) from exc
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB get_collection('{target}') failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

        actual_name = getattr(collection, "name", None)
        if not isinstance(actual_name, str) or actual_name != DEFAULT_BNS_V2_COLLECTION:
            raise UnsafeTargetCollectionError(
                f"BNS collection handle name mismatch: expected '{DEFAULT_BNS_V2_COLLECTION}', got '{actual_name}'."
            )

        if validate_provenance:
            existing_dim: int | None = None
            if check_sample_dimension and collection.count() > 0:
                sample = collection.get(limit=1, include=["embeddings"])
                sample_embs = sample.get("embeddings")
                if sample_embs is not None and len(sample_embs) > 0:
                    existing_dim = len(sample_embs[0])
            validate_collection_provenance(
                getattr(collection, "metadata", None),
                self._expected_provenance,
                existing_vector_dimension=existing_dim,
                collection_configuration=getattr(collection, "configuration_json", None),
            )
        return collection

    def create_collection(
        self,
        name: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChromaCollectionProtocol:
        target = validate_bns_target_collection(name)
        validate_collection_provenance(metadata, self._expected_provenance)
        raw_client = self._get_client()
        try:
            raw_client.create_collection(
                name=target,
                metadata=dict(metadata),
                embedding_function=None,
            )
        except Exception as exc:
            if _is_already_exists_error(exc):
                raise
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB create_collection('{target}') failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

        return self.get_collection(
            target,
            validate_provenance=True,
            check_sample_dimension=False,
        )
