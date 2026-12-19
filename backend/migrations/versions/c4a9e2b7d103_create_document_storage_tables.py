"""create storage_blobs and document_storage_intents tables (M2-04 Unit 2A-3)

Revision ID: c4a9e2b7d103
Revises: f2b5d7e8a9c1
Create Date: 2026-12-19 19:35:00.000000

Owner decisions encoded:
- OD-10: Two-table additive model (storage_blobs + document_storage_intents).
- OD-17: Option A best-effort reader contract (no storage_blob_readers table).
- OD-19: No BEFORE DELETE trigger on documents.
- Phase 1 tables (users, complaints, documents) and existing migrations are untouched.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "c4a9e2b7d103"
down_revision: Union[str, Sequence[str], None] = "f2b5d7e8a9c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PG_BLOB_KEY_CHECK = (
    "blob_key ~ '^objects/[0-9a-f]{2}/[0-9a-f]{2}/[0-9a-f]{32}_[0-9a-f]{32}\\.enc$'"
)
_SQLITE_BLOB_KEY_CHECK = (
    "length(blob_key) = 83 AND blob_key GLOB "
    "'objects/"
    + ("[0-9a-f]" * 2)
    + "/"
    + ("[0-9a-f]" * 2)
    + "/"
    + ("[0-9a-f]" * 32)
    + "_"
    + ("[0-9a-f]" * 32)
    + ".enc'"
)

_PG_FINGERPRINT_CHECK = "request_fingerprint IS NULL OR request_fingerprint ~ '^[0-9a-f]{64}$'"
_SQLITE_FINGERPRINT_CHECK = (
    "request_fingerprint IS NULL OR "
    "(length(request_fingerprint) = 64 AND request_fingerprint NOT GLOB '*[^0-9a-f]*')"
)


def upgrade() -> None:
    """Create storage_blobs and document_storage_intents with constraints and partial indexes."""
    bind = op.get_bind()
    is_sqlite = bind.dialect.name == "sqlite"
    blob_key_check = _SQLITE_BLOB_KEY_CHECK if is_sqlite else _PG_BLOB_KEY_CHECK
    fingerprint_check = _SQLITE_FINGERPRINT_CHECK if is_sqlite else _PG_FINGERPRINT_CHECK

    op.create_table(
        "storage_blobs",
        sa.Column("blob_key", sa.String(length=255), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("staging_dir_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quarantine_reason", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(blob_key_check, name="ck_storage_blobs_key_format"),
        sa.CheckConstraint(
            "state IN ('RESERVED', 'ACTIVE', 'CLEANUP_PENDING', 'PURGED', 'QUARANTINED')",
            name="ck_storage_blobs_state",
        ),
        sa.CheckConstraint(
            "state <> 'RESERVED' OR lease_expires_at IS NOT NULL",
            name="ck_storage_blobs_reserved_lease",
        ),
        sa.CheckConstraint(
            "(state = 'PURGED') = (purged_at IS NOT NULL)",
            name="ck_storage_blobs_purged_at",
        ),
        sa.CheckConstraint(
            "state <> 'QUARANTINED' OR quarantine_reason IS NOT NULL",
            name="ck_storage_blobs_quarantine_reason",
        ),
        # Deliberately NO foreign key on document_id; user_id MUST NOT cascade.
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("blob_key"),
        sa.UniqueConstraint("staging_dir_id", name="uq_storage_blobs_staging_dir_id"),
    )
    op.create_index("ix_storage_blobs_document_id", "storage_blobs", ["document_id"], unique=False)
    op.create_index("ix_storage_blobs_user_id", "storage_blobs", ["user_id"], unique=False)
    op.create_index(
        "uq_storage_blobs_active_doc",
        "storage_blobs",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("state = 'ACTIVE'"),
        sqlite_where=sa.text("state = 'ACTIVE'"),
    )
    op.create_index(
        "ix_storage_blobs_reserved_lease",
        "storage_blobs",
        ["lease_expires_at", "user_id"],
        unique=False,
        postgresql_where=sa.text("state = 'RESERVED'"),
        sqlite_where=sa.text("state = 'RESERVED'"),
    )
    op.create_index(
        "ix_storage_blobs_cleanup",
        "storage_blobs",
        ["updated_at"],
        unique=False,
        postgresql_where=sa.text("state = 'CLEANUP_PENDING'"),
        sqlite_where=sa.text("state = 'CLEANUP_PENDING'"),
    )

    op.create_table(
        "document_storage_intents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("blob_key", sa.String(length=255), nullable=False),
        sa.Column("idempotency_key", sa.Uuid(), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("state", sa.String(length=24), nullable=False),
        sa.Column("idempotency_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("audit_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("quarantine_reason", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('UPLOAD', 'ROTATION', 'PURGE')",
            name="ck_intents_kind",
        ),
        sa.CheckConstraint(
            "(kind IN ('UPLOAD', 'ROTATION') AND state IN ('RESERVED', 'COMMITTED', 'CLEANUP_PENDING', 'DONE', 'QUARANTINED')) "
            "OR (kind = 'PURGE' AND state IN ('CLEANUP_PENDING', 'DONE', 'QUARANTINED'))",
            name="ck_intents_kind_state",
        ),
        sa.CheckConstraint(
            "(kind = 'UPLOAD' AND (user_id IS NULL OR state IN ('COMMITTED', 'DONE', 'QUARANTINED') OR idempotency_key IS NOT NULL)) "
            "OR (kind IN ('ROTATION', 'PURGE') AND idempotency_key IS NULL)",
            name="ck_intents_upload_idem",
        ),
        sa.CheckConstraint(fingerprint_check, name="ck_intents_fingerprint_hex"),
        sa.CheckConstraint(
            "state <> 'QUARANTINED' OR quarantine_reason IS NOT NULL",
            name="ck_intents_quarantine_reason",
        ),
        sa.ForeignKeyConstraint(
            ["blob_key"],
            ["storage_blobs.blob_key"],
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_document_storage_intents_blob_key",
        "document_storage_intents",
        ["blob_key"],
        unique=False,
    )
    op.create_index(
        "ix_document_storage_intents_document_id",
        "document_storage_intents",
        ["document_id"],
        unique=False,
    )
    op.create_index(
        "ix_document_storage_intents_user_id",
        "document_storage_intents",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "uq_intents_upload_idempotency",
        "document_storage_intents",
        ["user_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text(
            "kind = 'UPLOAD' AND user_id IS NOT NULL AND idempotency_key IS NOT NULL"
        ),
        sqlite_where=sa.text(
            "kind = 'UPLOAD' AND user_id IS NOT NULL AND idempotency_key IS NOT NULL"
        ),
    )
    op.create_index(
        "uq_intents_one_creator_per_blob",
        "document_storage_intents",
        ["blob_key"],
        unique=True,
        postgresql_where=sa.text("kind IN ('UPLOAD', 'ROTATION')"),
        sqlite_where=sa.text("kind IN ('UPLOAD', 'ROTATION')"),
    )
    op.create_index(
        "uq_intents_one_purge_per_blob",
        "document_storage_intents",
        ["blob_key"],
        unique=True,
        postgresql_where=sa.text("kind = 'PURGE'"),
        sqlite_where=sa.text("kind = 'PURGE'"),
    )
    op.create_index(
        "ix_intents_retention",
        "document_storage_intents",
        ["state", "idempotency_expires_at", "audit_expires_at"],
        unique=False,
        postgresql_where=sa.text("state IN ('COMMITTED', 'DONE')"),
        sqlite_where=sa.text("state IN ('COMMITTED', 'DONE')"),
    )


def downgrade() -> None:
    """Drop document_storage_intents first (ON DELETE RESTRICT FK), then storage_blobs."""
    op.drop_index("ix_intents_retention", table_name="document_storage_intents")
    op.drop_index("uq_intents_one_purge_per_blob", table_name="document_storage_intents")
    op.drop_index("uq_intents_one_creator_per_blob", table_name="document_storage_intents")
    op.drop_index("uq_intents_upload_idempotency", table_name="document_storage_intents")
    op.drop_index("ix_document_storage_intents_user_id", table_name="document_storage_intents")
    op.drop_index("ix_document_storage_intents_document_id", table_name="document_storage_intents")
    op.drop_index("ix_document_storage_intents_blob_key", table_name="document_storage_intents")
    op.drop_table("document_storage_intents")

    op.drop_index("ix_storage_blobs_cleanup", table_name="storage_blobs")
    op.drop_index("ix_storage_blobs_reserved_lease", table_name="storage_blobs")
    op.drop_index("uq_storage_blobs_active_doc", table_name="storage_blobs")
    op.drop_index("ix_storage_blobs_user_id", table_name="storage_blobs")
    op.drop_index("ix_storage_blobs_document_id", table_name="storage_blobs")
    op.drop_table("storage_blobs")
