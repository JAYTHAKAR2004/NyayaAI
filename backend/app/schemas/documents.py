"""Pydantic v2 schemas for user-owned document metadata, status, text, and pagination (M2-04 Phase 1)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

DocumentStatusType = Literal[
    "uploaded",
    "queued",
    "processing",
    "processed",
    "failed",
]

ExtractionMethodType = Literal[
    "pymupdf_text",
    "ocr_tesseract",
    "docx_xml",
    "mixed_pdf_ocr",
    "none",
]


class DocumentOut(BaseModel):
    """Public document metadata schema; excludes user_id, storage paths, keys, and nonces."""

    model_config = ConfigDict(from_attributes=True, extra="ignore")

    id: UUID
    complaint_id: UUID | None = None
    original_filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(min_length=1, max_length=120)
    file_extension: str = Field(pattern=r"^\.(pdf|png|jpg|docx)$")

    @field_validator("file_extension", mode="before")
    @classmethod
    def _canonicalize_extension(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if cleaned == ".jpeg":
                return ".jpg"
            return cleaned
        return value
    size_bytes: int = Field(gt=0)
    processing_status: DocumentStatusType
    page_count: int | None = Field(default=None, ge=0)
    ocr_applied: bool = False
    is_encrypted: bool = True
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None = None


class DocumentDetailOut(DocumentOut):
    """Extended document status/provenance metadata without exposing internal secrets or paths."""

    sha256_checksum: str = Field(pattern=r"^[0-9a-fA-F]{64}$")
    extraction_method: ExtractionMethodType | None = None
    processing_attempts: int = Field(ge=0)
    processing_error: str | None = Field(default=None, max_length=300)
    processing_started_at: datetime | None = None


class DocumentTextOut(BaseModel):
    """Decrypted extracted/OCR text response returned to the authenticated owner for review."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    processing_status: DocumentStatusType
    extraction_method: ExtractionMethodType | None = None
    ocr_applied: bool = False
    page_count: int | None = Field(default=None, ge=0)
    extracted_text: str | None = None
    limitations: list[str] = Field(default_factory=list)


class DocumentProcessRequest(BaseModel):
    """Request payload for triggering or retrying document extraction/OCR."""

    model_config = ConfigDict(extra="forbid")

    force_ocr: bool = False


class DocumentListOut(BaseModel):
    """Paginated document list and authenticated user quota telemetry."""

    model_config = ConfigDict(extra="ignore")

    items: list[DocumentOut] = Field(default_factory=list)
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    quota_used_bytes: int = Field(ge=0)
    quota_limit_bytes: int = Field(gt=0)
