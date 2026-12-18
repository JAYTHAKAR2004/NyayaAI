"""SQLAlchemy model and encryption metadata contract for user-owned legal documents (M2-04 Phase 1)."""

from __future__ import annotations

from datetime import datetime
import re
import uuid

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
    false,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.db.base import Base

DOCUMENT_PROCESSING_STATUSES = (
    "uploaded",
    "queued",
    "processing",
    "processed",
    "failed",
)
DOCUMENT_EXTRACTION_METHODS = (
    "pymupdf_text",
    "ocr_tesseract",
    "docx_xml",
    "mixed_pdf_ocr",
    "none",
)
DOCUMENT_STORAGE_BACKENDS = ("local",)
DOCUMENT_SUPPORTED_EXTENSIONS = (".pdf", ".png", ".jpg", ".docx")
DOCUMENT_ENCRYPTION_ALGORITHM = "AES-256-GCM"
AES_GCM_NONCE_BYTES = 12
_AAD_KEY_VERSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_AAD_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def normalize_document_extension(extension: str) -> str:
    """Canonicalize document extensions (mapping .jpeg -> .jpg) and enforce supported types."""
    if not isinstance(extension, str):
        raise ValueError("File extension must be a string.")
    cleaned = extension.strip().lower()
    if cleaned == ".jpeg":
        cleaned = ".jpg"
    if cleaned not in DOCUMENT_SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported document extension {cleaned!r}; allowed: {DOCUMENT_SUPPORTED_EXTENSIONS}."
        )
    return cleaned


def _validate_aad_uuid(value: uuid.UUID, field_name: str) -> None:
    if not isinstance(value, uuid.UUID):
        raise ValueError(f"{field_name} must be a UUID instance.")


def _validate_aad_key_version(key_version: str) -> str:
    if not isinstance(key_version, str) or not _AAD_KEY_VERSION_RE.fullmatch(key_version):
        raise ValueError("key_version must match ^[A-Za-z0-9_-]{1,32}$ for AAD construction.")
    return key_version


def build_document_file_aad(
    *,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    sha256_checksum: str,
    key_version: str,
) -> bytes:
    """Build immutable AES-256-GCM AAD binding encrypted file blobs to owner and checksum."""
    _validate_aad_uuid(document_id, "document_id")
    _validate_aad_uuid(user_id, "user_id")
    if not isinstance(sha256_checksum, str) or not _AAD_SHA256_RE.fullmatch(sha256_checksum):
        raise ValueError("sha256_checksum must be a 64-character hexadecimal SHA-256 digest.")
    validated_version = _validate_aad_key_version(key_version)
    return (
        f"nyayaai:doc-blob:v1:{document_id}:{user_id}:{sha256_checksum.lower()}:{validated_version}"
    ).encode("ascii")


def build_document_text_aad(
    *,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    key_version: str,
) -> bytes:
    """Build immutable AES-256-GCM AAD binding encrypted extracted text to owner and document."""
    _validate_aad_uuid(document_id, "document_id")
    _validate_aad_uuid(user_id, "user_id")
    validated_version = _validate_aad_key_version(key_version)
    return (
        f"nyayaai:doc-text:v1:{document_id}:{user_id}:{validated_version}"
    ).encode("ascii")


class Document(Base):
    """User-owned uploaded legal document with AES-256-GCM encryption and OCR tracking metadata."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("size_bytes > 0", name="ck_documents_size_positive"),
        CheckConstraint(
            "processing_attempts >= 0",
            name="ck_documents_attempts_non_negative",
        ),
        CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name="ck_documents_page_count_non_negative",
        ),
        CheckConstraint(
            "processing_status IN ('uploaded', 'queued', 'processing', 'processed', 'failed')",
            name="ck_documents_status_valid",
        ),
        CheckConstraint(
            "file_extension IN ('.pdf', '.png', '.jpg', '.docx')",
            name="ck_documents_extension_valid",
        ),
        CheckConstraint(
            "encryption_algorithm = 'AES-256-GCM'",
            name="ck_documents_encryption_algorithm_valid",
        ),
        CheckConstraint(
            "storage_backend IN ('local')",
            name="ck_documents_storage_backend_valid",
        ),
        CheckConstraint(
            "extraction_method IS NULL OR extraction_method IN ('pymupdf_text', 'ocr_tesseract', 'docx_xml', 'mixed_pdf_ocr', 'none')",
            name="ck_documents_extraction_method_valid",
        ),
        Index("ix_documents_user_created", "user_id", "created_at"),
        Index("ix_documents_status_started", "processing_status", "processing_started_at"),
        Index("ix_documents_user_sha256", "user_id", "sha256_checksum"),
        Index("ix_documents_key_version", "encryption_key_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    complaint_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("complaints.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    content_type: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    file_extension: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )

    size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )

    sha256_checksum: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    storage_backend: Mapped[str] = mapped_column(
        String(20),
        default="local",
        server_default=text("'local'"),
        nullable=False,
    )

    storage_key: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
    )

    is_encrypted: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=true(),
        nullable=False,
    )

    encryption_algorithm: Mapped[str] = mapped_column(
        String(32),
        default=DOCUMENT_ENCRYPTION_ALGORITHM,
        server_default=text(f"'{DOCUMENT_ENCRYPTION_ALGORITHM}'"),
        nullable=False,
    )

    encryption_key_version: Mapped[str] = mapped_column(
        String(32),
        default="v1",
        server_default=text("'v1'"),
        nullable=False,
    )

    file_encryption_nonce: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )

    text_encryption_nonce: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )

    processing_status: Mapped[str] = mapped_column(
        String(32),
        default="uploaded",
        server_default=text("'uploaded'"),
        nullable=False,
    )

    extraction_method: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
    )

    page_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    ocr_applied: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=false(),
        nullable=False,
    )

    extracted_text_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    processing_error: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )

    processing_attempts: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )

    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    user = relationship("User", back_populates="documents")
    complaint = relationship("Complaint", back_populates="documents")

    @validates("file_extension")
    def _canonicalize_file_extension(self, _key: str, value: str) -> str:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            if cleaned == ".jpeg":
                return ".jpg"
            return cleaned
        return value

    def __repr__(self) -> str:
        return f"<Document(id={self.id}, status={self.processing_status})>"
