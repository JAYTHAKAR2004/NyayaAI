"""Offline v2 indexing validation, provenance checks, and dry-run planning.

Phase 2A strictly supports offline validation and read-only provenance
checks. No ChromaDB mutations or Gemini embedding calls occur here.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

V1_PROTECTED_COLLECTION = "nyayaai_legal_documents"
DEFAULT_V2_COLLECTION = "nyayaai_constitution_v2"
DEFAULT_V2_CORPUS_FILE = "storage/constitution_v2_corpus.jsonl"

SCALAR_METADATA_TYPES = (str, int, float, bool)


def assert_safe_target_collection(collection_name: str) -> None:
    """Prevent any accidental write to the protected v1 ChromaDB collection."""
    cleaned = (collection_name or "").strip()
    if not cleaned:
        raise ValueError("Target ChromaDB collection name must not be empty.")
    if cleaned.lower() == V1_PROTECTED_COLLECTION.lower():
        raise ValueError(
            f"Refusing write operation on protected v1 collection "
            f"'{V1_PROTECTED_COLLECTION}'."
        )


@dataclass
class ProvenanceCheckResult:
    """Read-only compatibility verdict between v1 vectors and configured embeddings."""

    status: str  # verified_compatible | unverified_requires_explicit_confirmation | incompatible_mismatch
    can_proceed_without_confirmation: bool
    v1_collection: str
    v1_vector_dimension: int | None
    v1_recorded_provider: str | None
    v1_recorded_model: str | None
    configured_provider: str
    configured_model: str
    configured_dimension: int | None
    warnings: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def verify_v1_embedding_provenance(
    *,
    v1_collection: str,
    v1_collection_metadata: dict[str, Any] | None,
    v1_vector_dimension: int | None,
    configured_provider: str,
    configured_model: str,
    configured_dimension: int | None,
) -> ProvenanceCheckResult:
    """Verify whether existing v1 collection vectors have proven embedding provenance.

    Rules enforced:
    1. Current `.env` settings never prove what generated historical v1 vectors.
    2. Equal vector dimensions alone never prove model/normalization compatibility.
    """
    meta = v1_collection_metadata or {}
    rec_provider = meta.get("embedding_provider")
    rec_model = meta.get("embedding_model") or meta.get("embedding_model_name")
    warnings: list[str] = []
    reasons: list[str] = []

    norm_cfg_provider = (configured_provider or "").strip().lower()
    norm_cfg_model = (configured_model or "").strip()

    if (
        v1_vector_dimension is not None
        and configured_dimension is not None
        and v1_vector_dimension != configured_dimension
    ):
        reasons.append(
            f"Embedding dimension mismatch: v1={v1_vector_dimension}, "
            f"configured={configured_dimension}."
        )
        return ProvenanceCheckResult(
            status="incompatible_mismatch",
            can_proceed_without_confirmation=False,
            v1_collection=v1_collection,
            v1_vector_dimension=v1_vector_dimension,
            v1_recorded_provider=str(rec_provider) if rec_provider is not None else None,
            v1_recorded_model=str(rec_model) if rec_model is not None else None,
            configured_provider=configured_provider,
            configured_model=configured_model,
            configured_dimension=configured_dimension,
            warnings=warnings,
            reasons=reasons,
        )

    if rec_provider is not None and str(rec_provider).strip().lower() != norm_cfg_provider:
        reasons.append(
            f"Recorded v1 embedding provider '{rec_provider}' differs from "
            f"configured '{configured_provider}'."
        )
        return ProvenanceCheckResult(
            status="incompatible_mismatch",
            can_proceed_without_confirmation=False,
            v1_collection=v1_collection,
            v1_vector_dimension=v1_vector_dimension,
            v1_recorded_provider=str(rec_provider),
            v1_recorded_model=str(rec_model) if rec_model is not None else None,
            configured_provider=configured_provider,
            configured_model=configured_model,
            configured_dimension=configured_dimension,
            warnings=warnings,
            reasons=reasons,
        )

    if rec_model is not None and str(rec_model).strip() != norm_cfg_model:
        reasons.append(
            f"Recorded v1 embedding model '{rec_model}' differs from "
            f"configured '{configured_model}'."
        )
        return ProvenanceCheckResult(
            status="incompatible_mismatch",
            can_proceed_without_confirmation=False,
            v1_collection=v1_collection,
            v1_vector_dimension=v1_vector_dimension,
            v1_recorded_provider=str(rec_provider) if rec_provider is not None else None,
            v1_recorded_model=str(rec_model),
            configured_provider=configured_provider,
            configured_model=configured_model,
            configured_dimension=configured_dimension,
            warnings=warnings,
            reasons=reasons,
        )

    if not rec_provider or not rec_model:
        warnings.append(
            f"Collection '{v1_collection}' lacks explicit embedding_provider/embedding_model metadata."
        )
        warnings.append(
            "Current .env configuration does not prove the provenance of historical v1 vectors."
        )
        if (
            v1_vector_dimension is not None
            and configured_dimension is not None
            and v1_vector_dimension == configured_dimension
        ):
            warnings.append(
                f"Equal vector dimension ({v1_vector_dimension}) does not prove "
                "embedding model or normalization compatibility."
            )
        reasons.append(
            "Explicit human confirmation required before Phase 2B indexing or Phase 2C vector comparison."
        )
        return ProvenanceCheckResult(
            status="unverified_requires_explicit_confirmation",
            can_proceed_without_confirmation=False,
            v1_collection=v1_collection,
            v1_vector_dimension=v1_vector_dimension,
            v1_recorded_provider=str(rec_provider) if rec_provider else None,
            v1_recorded_model=str(rec_model) if rec_model else None,
            configured_provider=configured_provider,
            configured_model=configured_model,
            configured_dimension=configured_dimension,
            warnings=warnings,
            reasons=reasons,
        )

    if v1_vector_dimension is None or configured_dimension is None:
        warnings.append(
            "Vector dimension could not be verified for both collections in offline check."
        )
        reasons.append(
            "Explicit dimension verification required before Phase 2B indexing."
        )
        return ProvenanceCheckResult(
            status="unverified_requires_explicit_confirmation",
            can_proceed_without_confirmation=False,
            v1_collection=v1_collection,
            v1_vector_dimension=v1_vector_dimension,
            v1_recorded_provider=str(rec_provider),
            v1_recorded_model=str(rec_model),
            configured_provider=configured_provider,
            configured_model=configured_model,
            configured_dimension=configured_dimension,
            warnings=warnings,
            reasons=reasons,
        )

    return ProvenanceCheckResult(
        status="verified_compatible",
        can_proceed_without_confirmation=True,
        v1_collection=v1_collection,
        v1_vector_dimension=v1_vector_dimension,
        v1_recorded_provider=str(rec_provider),
        v1_recorded_model=str(rec_model),
        configured_provider=configured_provider,
        configured_model=configured_model,
        configured_dimension=configured_dimension,
        warnings=warnings,
        reasons=["Explicit collection provenance and embedding dimensions match."],
    )


@dataclass
class DryRunValidationResult:
    """Summary of offline v2 chunk validation and planned indexing parameters."""

    chunks_jsonl_path: str
    target_collection: str
    protected_v1_collection: str
    total_chunks: int
    source_derived_chunks: int
    synthetic_chunks: int
    unique_ids_valid: bool
    scalar_metadata_valid: bool
    batch_size: int
    planned_batches: int
    pace_seconds: int
    estimated_pacing_minutes: float
    proposed_collection_metadata: dict[str, Any]
    validation_errors: list[str] = field(default_factory=list)


def load_and_validate_v2_chunks(chunks_jsonl_path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Load `chunks.jsonl` and validate schema, uniqueness, and ChromaDB scalar metadata."""
    if not chunks_jsonl_path.exists():
        raise FileNotFoundError(f"Chunker v2 JSONL not found: {chunks_jsonl_path}")

    chunks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    with chunks_jsonl_path.open("r", encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            chunk_id = str(record.get("id", "")).strip()
            content = record.get("content")
            metadata = record.get("metadata")

            if not chunk_id:
                errors.append(f"Line {line_no}: empty chunk id.")
            elif chunk_id in seen_ids:
                errors.append(f"Line {line_no}: duplicate chunk id '{chunk_id}'.")
            else:
                seen_ids.add(chunk_id)

            if not isinstance(content, str) or not content.strip():
                errors.append(f"Line {line_no} ({chunk_id}): empty or non-string content.")

            if not isinstance(metadata, dict):
                errors.append(f"Line {line_no} ({chunk_id}): metadata must be a JSON object.")
                metadata = {}

            if "is_synthetic" not in metadata or not isinstance(metadata["is_synthetic"], bool):
                errors.append(f"Line {line_no} ({chunk_id}): metadata.is_synthetic must be bool.")

            for key, val in metadata.items():
                if not isinstance(val, SCALAR_METADATA_TYPES):
                    errors.append(
                        f"Line {line_no} ({chunk_id}): non-scalar metadata '{key}' "
                        f"({type(val).__name__})."
                    )

            chunks.append(record)

    return chunks, errors


def prepare_dry_run_plan(
    chunks_jsonl_path: Path,
    *,
    target_collection: str = DEFAULT_V2_COLLECTION,
    batch_size: int = 50,
    pace_seconds: int = 32,
    configured_provider: str = "uninspected_offline",
    configured_model: str = "uninspected_offline",
) -> DryRunValidationResult:
    """Validate Chunker v2 JSONL offline and return a zero-side-effect Phase 2B plan."""
    assert_safe_target_collection(target_collection)
    if batch_size <= 0:
        raise ValueError("batch_size must be positive.")

    chunks, errors = load_and_validate_v2_chunks(chunks_jsonl_path)
    total = len(chunks)
    synthetic = sum(1 for c in chunks if c.get("metadata", {}).get("is_synthetic") is True)
    source_derived = total - synthetic
    planned_batches = math.ceil(total / batch_size) if total else 0
    estimated_minutes = round((max(0, planned_batches - 1) * pace_seconds) / 60.0, 2)

    sample_meta = chunks[0]["metadata"] if chunks else {}
    proposed_meta = {
        "corpus_version": str(sample_meta.get("corpus_version", "unknown")),
        "chunker_version": str(sample_meta.get("reconstruction_version", "v2.0")),
        "source": str(sample_meta.get("source", "constitution.pdf")),
        "embedding_provider": configured_provider,
        "embedding_model": configured_model,
        "distance_metric": "l2",
    }

    return DryRunValidationResult(
        chunks_jsonl_path=str(chunks_jsonl_path),
        target_collection=target_collection,
        protected_v1_collection=V1_PROTECTED_COLLECTION,
        total_chunks=total,
        source_derived_chunks=source_derived,
        synthetic_chunks=synthetic,
        unique_ids_valid=not any("duplicate chunk id" in e or "empty chunk id" in e for e in errors),
        scalar_metadata_valid=not any("non-scalar metadata" in e for e in errors),
        batch_size=batch_size,
        planned_batches=planned_batches,
        pace_seconds=pace_seconds,
        estimated_pacing_minutes=estimated_minutes,
        proposed_collection_metadata=proposed_meta,
        validation_errors=errors,
    )

