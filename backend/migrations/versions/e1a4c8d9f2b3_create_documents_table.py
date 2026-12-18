"""create documents table

Revision ID: e1a4c8d9f2b3
Revises: c2e4f6a8b1d0
Create Date: 2026-12-18 18:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e1a4c8d9f2b3"
down_revision: Union[str, Sequence[str], None] = "c2e4f6a8b1d0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the documents table with encryption, ownership, and job-recovery constraints."""
    op.create_table(
        "documents",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("complaint_id", sa.Uuid(), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=120), nullable=False),
        sa.Column("file_extension", sa.String(length=16), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
        sa.Column(
            "storage_backend",
            sa.String(length=20),
            server_default=sa.text("'local'"),
            nullable=False,
        ),
        sa.Column("storage_key", sa.String(length=255), nullable=False),
        sa.Column(
            "is_encrypted",
            sa.Boolean(),
            server_default=sa.true(),
            nullable=False,
        ),
        sa.Column(
            "encryption_algorithm",
            sa.String(length=32),
            server_default=sa.text("'AES-256-GCM'"),
            nullable=False,
        ),
        sa.Column(
            "encryption_key_version",
            sa.String(length=32),
            server_default=sa.text("'v1'"),
            nullable=False,
        ),
        sa.Column("file_encryption_nonce", sa.String(length=32), nullable=False),
        sa.Column("text_encryption_nonce", sa.String(length=32), nullable=True),
        sa.Column(
            "processing_status",
            sa.String(length=32),
            server_default=sa.text("'uploaded'"),
            nullable=False,
        ),
        sa.Column("extraction_method", sa.String(length=32), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column(
            "ocr_applied",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column("extracted_text_encrypted", sa.Text(), nullable=True),
        sa.Column("processing_error", sa.String(length=300), nullable=True),
        sa.Column(
            "processing_attempts",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.CheckConstraint("size_bytes > 0", name="ck_documents_size_positive"),
        sa.CheckConstraint(
            "processing_attempts >= 0",
            name="ck_documents_attempts_non_negative",
        ),
        sa.CheckConstraint(
            "page_count IS NULL OR page_count >= 0",
            name="ck_documents_page_count_non_negative",
        ),
        sa.CheckConstraint(
            "processing_status IN ('uploaded', 'queued', 'processing', 'processed', 'failed')",
            name="ck_documents_status_valid",
        ),
        sa.CheckConstraint(
            "file_extension IN ('.pdf', '.png', '.jpg', '.docx')",
            name="ck_documents_extension_valid",
        ),
        sa.CheckConstraint(
            "encryption_algorithm = 'AES-256-GCM'",
            name="ck_documents_encryption_algorithm_valid",
        ),
        sa.ForeignKeyConstraint(["complaint_id"], ["complaints.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key", name="uq_documents_storage_key"),
    )
    op.create_index("ix_documents_complaint_id", "documents", ["complaint_id"], unique=False)
    op.create_index("ix_documents_key_version", "documents", ["encryption_key_version"], unique=False)
    op.create_index(
        "ix_documents_status_started",
        "documents",
        ["processing_status", "processing_started_at"],
        unique=False,
    )
    op.create_index(
        "ix_documents_user_created",
        "documents",
        ["user_id", "created_at"],
        unique=False,
    )
    op.create_index("ix_documents_user_id", "documents", ["user_id"], unique=False)
    op.create_index(
        "ix_documents_user_sha256",
        "documents",
        ["user_id", "sha256_checksum"],
        unique=False,
    )


def downgrade() -> None:
    """Drop documents indexes and table cleanly."""
    op.drop_index("ix_documents_user_sha256", table_name="documents")
    op.drop_index("ix_documents_user_id", table_name="documents")
    op.drop_index("ix_documents_user_created", table_name="documents")
    op.drop_index("ix_documents_status_started", table_name="documents")
    op.drop_index("ix_documents_key_version", table_name="documents")
    op.drop_index("ix_documents_complaint_id", table_name="documents")
    op.drop_table("documents")
