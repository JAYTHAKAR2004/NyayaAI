"""SQLAlchemy models for M2-04 Phase 2 encrypted blob lifecycle and storage intents (Unit 2A-3).

Implements the owner-approved two-table additive model (OD-10) from v4.0 §§3.5 and 6.2:
- ``storage_blobs``: single authoritative physical object lifecycle record (I1–I2, I5).
- ``document_storage_intents``: workflow, idempotency, and audit history (I4–I5).

Intentional boundaries:
- ``document_id`` carries NO foreign key to ``documents`` on either table so records survive
  document deletion for idempotent ``410`` replay, async ``PURGE`` execution, and audit history.
- ``user_id`` uses ``ON DELETE SET NULL`` (never ``CASCADE``) on both tables so user deletion
  never strands encrypted blobs or drops outstanding cleanup obligations.
- No ``storage_blob_readers`` table (OD-17 Option A — best-effort reader contract).
- No ``BEFORE DELETE`` trigger on ``documents`` (OD-19).
- No filesystem operations, upload/purge services, or background cleanup live here.
"""

from __future__ import annotations

from datetime import datetime
import re
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql.expression import ColumnElement

from app.db.base import Base

STORAGE_BLOB_STATES = (
    "RESERVED",
    "ACTIVE",
    "CLEANUP_PENDING",
    "PURGED",
    "QUARANTINED",
)
STORAGE_INTENT_KINDS = (
    "UPLOAD",
    "ROTATION",
    "PURGE",
)
STORAGE_INTENT_STATES = (
    "RESERVED",
    "COMMITTED",
    "CLEANUP_PENDING",
    "DONE",
    "QUARANTINED",
)

STORAGE_BLOB_KEY_PATTERN = (
    r"^objects/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{32}_[0-9a-f]{32}\.enc$"
)
REQUEST_FINGERPRINT_HEX_PATTERN = r"^[0-9a-f]{64}$"

STORAGE_BLOB_KEY_RE = re.compile(STORAGE_BLOB_KEY_PATTERN)
REQUEST_FINGERPRINT_HEX_RE = re.compile(REQUEST_FINGERPRINT_HEX_PATTERN)

_SQLITE_BLOB_KEY_GLOB = (
    "objects/"
    + ("[0-9a-f]" * 2)
    + "/"
    + ("[0-9a-f]" * 2)
    + "/"
    + ("[0-9a-f]" * 32)
    + "_"
    + ("[0-9a-f]" * 32)
    + ".enc"
)
_BLOB_KEY_LENGTH = 83  # len("objects/xx/yy/<32>_<32>.enc")


class _BlobKeyFormatCheck(ColumnElement[bool]):
    """Dialect-aware CHECK expression validating the exact canonical blob_key format."""

    type = Boolean()
    inherit_cache = True


@compiles(_BlobKeyFormatCheck, "postgresql")
def _compile_blob_key_format_pg(_element: _BlobKeyFormatCheck, _compiler: object, **_kw: object) -> str:
    return f"blob_key ~ '{STORAGE_BLOB_KEY_PATTERN}'"


@compiles(_BlobKeyFormatCheck, "sqlite")
def _compile_blob_key_format_sqlite(_element: _BlobKeyFormatCheck, _compiler: object, **_kw: object) -> str:
    return f"length(blob_key) = {_BLOB_KEY_LENGTH} AND blob_key GLOB '{_SQLITE_BLOB_KEY_GLOB}'"


@compiles(_BlobKeyFormatCheck)
def _compile_blob_key_format_default(_element: _BlobKeyFormatCheck, _compiler: object, **_kw: object) -> str:
    return f"blob_key ~ '{STORAGE_BLOB_KEY_PATTERN}'"


class _FingerprintHexCheck(ColumnElement[bool]):
    """Dialect-aware CHECK expression validating nullable lowercase 64-hex SHA-256."""

    type = Boolean()
    inherit_cache = True


@compiles(_FingerprintHexCheck, "postgresql")
def _compile_fingerprint_hex_pg(_element: _FingerprintHexCheck, _compiler: object, **_kw: object) -> str:
    return f"request_fingerprint IS NULL OR request_fingerprint ~ '{REQUEST_FINGERPRINT_HEX_PATTERN}'"


@compiles(_FingerprintHexCheck, "sqlite")
def _compile_fingerprint_hex_sqlite(_element: _FingerprintHexCheck, _compiler: object, **_kw: object) -> str:
    return (
        "request_fingerprint IS NULL OR "
        "(length(request_fingerprint) = 64 AND request_fingerprint NOT GLOB '*[^0-9a-f]*')"
    )


@compiles(_FingerprintHexCheck)
def _compile_fingerprint_hex_default(_element: _FingerprintHexCheck, _compiler: object, **_kw: object) -> str:
    return f"request_fingerprint IS NULL OR request_fingerprint ~ '{REQUEST_FINGERPRINT_HEX_PATTERN}'"


class StorageBlob(Base):
    """Authoritative physical lifecycle record for one encrypted object under ``objects/``."""

    __tablename__ = "storage_blobs"
    __table_args__ = (
        CheckConstraint(
            _BlobKeyFormatCheck(),
            name="ck_storage_blobs_key_format",
        ),
        CheckConstraint(
            "state IN ('RESERVED', 'ACTIVE', 'CLEANUP_PENDING', 'PURGED', 'QUARANTINED')",
            name="ck_storage_blobs_state",
        ),
        CheckConstraint(
            "state <> 'RESERVED' OR lease_expires_at IS NOT NULL",
            name="ck_storage_blobs_reserved_lease",
        ),
        CheckConstraint(
            "(state = 'PURGED') = (purged_at IS NOT NULL)",
            name="ck_storage_blobs_purged_at",
        ),
        CheckConstraint(
            "state <> 'QUARANTINED' OR quarantine_reason IS NOT NULL",
            name="ck_storage_blobs_quarantine_reason",
        ),
        # At most one ACTIVE physical blob per document_id (rotation must deactivate old first).
        Index(
            "uq_storage_blobs_active_doc",
            "document_id",
            unique=True,
            postgresql_where=text("state = 'ACTIVE'"),
            sqlite_where=text("state = 'ACTIVE'"),
        ),
        Index(
            "ix_storage_blobs_reserved_lease",
            "lease_expires_at",
            "user_id",
            postgresql_where=text("state = 'RESERVED'"),
            sqlite_where=text("state = 'RESERVED'"),
        ),
        Index(
            "ix_storage_blobs_cleanup",
            "updated_at",
            postgresql_where=text("state = 'CLEANUP_PENDING'"),
            sqlite_where=text("state = 'CLEANUP_PENDING'"),
        ),
    )

    # Globally unique, immutable physical object path (never reused; PURGED is terminal).
    blob_key: Mapped[str] = mapped_column(
        String(255),
        primary_key=True,
    )

    # Deliberately NO foreign key to documents (survives document deletion for purge/audit).
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )

    # Never ON DELETE CASCADE: user deletion must preserve cleanup obligations.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    staging_dir_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        unique=True,
    )

    state: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    purged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    quarantine_reason: Mapped[str | None] = mapped_column(
        String(300),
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

    def __repr__(self) -> str:
        return f"<StorageBlob(document_id={self.document_id}, state={self.state})>"


class DocumentStorageIntent(Base):
    """Workflow, upload-idempotency, and audit history record linked to ``storage_blobs``."""

    __tablename__ = "document_storage_intents"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('UPLOAD', 'ROTATION', 'PURGE')",
            name="ck_intents_kind",
        ),
        CheckConstraint(
            "(kind IN ('UPLOAD', 'ROTATION') AND state IN ('RESERVED', 'COMMITTED', 'CLEANUP_PENDING', 'DONE', 'QUARANTINED')) "
            "OR (kind = 'PURGE' AND state IN ('CLEANUP_PENDING', 'DONE', 'QUARANTINED'))",
            name="ck_intents_kind_state",
        ),
        CheckConstraint(
            "(kind = 'UPLOAD' AND (user_id IS NULL OR state IN ('COMMITTED', 'DONE', 'QUARANTINED') OR idempotency_key IS NOT NULL)) "
            "OR (kind IN ('ROTATION', 'PURGE') AND idempotency_key IS NULL)",
            name="ck_intents_upload_idem",
        ),
        CheckConstraint(
            _FingerprintHexCheck(),
            name="ck_intents_fingerprint_hex",
        ),
        CheckConstraint(
            "state <> 'QUARANTINED' OR quarantine_reason IS NOT NULL",
            name="ck_intents_quarantine_reason",
        ),
        # Serializes concurrent same-key uploads per active user (C-23).
        Index(
            "uq_intents_upload_idempotency",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text(
                "kind = 'UPLOAD' AND user_id IS NOT NULL AND idempotency_key IS NOT NULL"
            ),
            sqlite_where=text(
                "kind = 'UPLOAD' AND user_id IS NOT NULL AND idempotency_key IS NOT NULL"
            ),
        ),
        # Allows historical UPLOAD/COMMITTED + later PURGE/DONE for the same blob_key (I4).
        Index(
            "uq_intents_one_creator_per_blob",
            "blob_key",
            unique=True,
            postgresql_where=text("kind IN ('UPLOAD', 'ROTATION')"),
            sqlite_where=text("kind IN ('UPLOAD', 'ROTATION')"),
        ),
        Index(
            "uq_intents_one_purge_per_blob",
            "blob_key",
            unique=True,
            postgresql_where=text("kind = 'PURGE'"),
            sqlite_where=text("kind = 'PURGE'"),
        ),
        Index(
            "ix_intents_retention",
            "state",
            "idempotency_expires_at",
            "audit_expires_at",
            postgresql_where=text("state IN ('COMMITTED', 'DONE')"),
            sqlite_where=text("state IN ('COMMITTED', 'DONE')"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    kind: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )

    # Never ON DELETE CASCADE: scrubbing sets user_id to NULL while keeping purge/audit rows.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Deliberately NO foreign key to documents (survives document deletion for 410/purge/audit).
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        nullable=False,
        index=True,
    )

    # ON DELETE RESTRICT guarantees terminal intents are removed before PURGED blob records.
    blob_key: Mapped[str] = mapped_column(
        String(255),
        ForeignKey("storage_blobs.blob_key", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    idempotency_key: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )

    # SHA-256 hex digest only; never store original filenames or plaintext PII.
    request_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )

    state: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
    )

    idempotency_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    audit_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    quarantine_reason: Mapped[str | None] = mapped_column(
        String(300),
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

    def __repr__(self) -> str:
        return (
            f"<DocumentStorageIntent(id={self.id}, kind={self.kind}, state={self.state})>"
        )
