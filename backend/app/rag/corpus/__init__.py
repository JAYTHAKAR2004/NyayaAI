"""Authoritative legal corpus source registration & idempotent ingestion (M2-05)."""

from app.rag.corpus.source_registry import (
    CorpusIngestionError,
    CorpusSecurityBoundaryError,
    CorpusVersionConflictError,
    IngestionResult,
    LegalCorpusRegistry,
    LegalSourceRecord,
    build_default_source_registry,
    compute_text_sha256,
    ingest_json_chunks,
    ingest_pdf_document,
    ingest_text_document,
    normalize_legal_text,
)

__all__ = [
    "CorpusIngestionError",
    "CorpusSecurityBoundaryError",
    "CorpusVersionConflictError",
    "IngestionResult",
    "LegalCorpusRegistry",
    "LegalSourceRecord",
    "build_default_source_registry",
    "compute_text_sha256",
    "ingest_json_chunks",
    "ingest_pdf_document",
    "ingest_text_document",
    "normalize_legal_text",
]
