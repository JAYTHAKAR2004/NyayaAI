"""create legal_sources and retrieval_index_versions tables (M2-05 Hybrid RAG)

Revision ID: a8d3f1c9e4b2
Revises: c4a9e2b7d103
Create Date: 2026-12-29
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a8d3f1c9e4b2"
down_revision: Union[str, None] = "c4a9e2b7d103"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "legal_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("source_key", sa.String(length=120), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("issuing_authority", sa.String(length=300), nullable=False),
        sa.Column("document_type", sa.String(length=50), nullable=False),
        sa.Column("act_name", sa.String(length=300), nullable=False),
        sa.Column("act_number", sa.String(length=100), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("source_file", sa.String(length=300), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_date", sa.Date(), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("version_label", sa.String(length=120), nullable=False),
        sa.Column("language", sa.String(length=20), nullable=False, server_default="en"),
        sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
        sa.Column("ingestion_status", sa.String(length=32), nullable=False, server_default="registered"),
        sa.Column("is_synthetic", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "ingestion_status IN ('source_missing','registered','chunked','indexed_bm25',"
            "'indexed_vector','active','failed','superseded')",
            name="ck_legal_sources_ingestion_status",
        ),
        sa.CheckConstraint("chunk_count >= 0", name="ck_legal_sources_chunk_count_nonneg"),
    )
    op.create_index("ix_legal_sources_source_key", "legal_sources", ["source_key"], unique=True)
    op.create_index("ix_legal_sources_document_type", "legal_sources", ["document_type"])
    op.create_index("ix_legal_sources_doc_type_status", "legal_sources", ["document_type", "ingestion_status"])

    op.create_table(
        "retrieval_index_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("index_kind", sa.String(length=20), nullable=False),
        sa.Column("corpus_version", sa.String(length=120), nullable=False),
        sa.Column("collection_name", sa.String(length=120), nullable=True),
        sa.Column("embedding_provider", sa.String(length=64), nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
        sa.Column("normalization_config", sa.String(length=200), nullable=True),
        sa.Column("schema_version", sa.String(length=32), nullable=False, server_default="1.0"),
        sa.Column("chunk_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="building"),
        sa.Column("built_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_id"], ["legal_sources.id"], ondelete="CASCADE"),
        sa.CheckConstraint("index_kind IN ('bm25','chromadb')", name="ck_retrieval_index_kind"),
        sa.CheckConstraint(
            "status IN ('building','active','stale','failed','superseded')",
            name="ck_retrieval_index_status",
        ),
        sa.CheckConstraint("chunk_count >= 0", name="ck_retrieval_index_chunk_count_nonneg"),
    )
    op.create_index("ix_retrieval_index_versions_source_id", "retrieval_index_versions", ["source_id"])
    op.create_index(
        "ix_retrieval_index_source_kind_status",
        "retrieval_index_versions",
        ["source_id", "index_kind", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_retrieval_index_source_kind_status", table_name="retrieval_index_versions")
    op.drop_index("ix_retrieval_index_versions_source_id", table_name="retrieval_index_versions")
    op.drop_table("retrieval_index_versions")
    op.drop_index("ix_legal_sources_doc_type_status", table_name="legal_sources")
    op.drop_index("ix_legal_sources_document_type", table_name="legal_sources")
    op.drop_index("ix_legal_sources_source_key", table_name="legal_sources")
    op.drop_table("legal_sources")
