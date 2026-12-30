"""Authoritative PostgreSQL models for M2-05 legal corpus sources & derived index versions.

Reuses existing ``LegalProvision`` for statutory provisions without duplication.
PostgreSQL remains authoritative for source provenance & indexing lifecycle;
ChromaDB and BM25 are derived retrieval indexes.
"""

from __future__ import annotations

from datetime import date, datetime
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class LegalSource(Base):
    """Authoritative registry record for a public legal source document."""

    __tablename__ = "legal_sources"
    __table_args__ = (
        CheckConstraint(
            "ingestion_status IN ('source_missing','registered','chunked','indexed_bm25',"
            "'indexed_vector','active','failed','superseded')",
            name="ck_legal_sources_ingestion_status",
        ),
        CheckConstraint("chunk_count >= 0", name="ck_legal_sources_chunk_count_nonneg"),
        Index("ix_legal_sources_doc_type_status", "document_type", "ingestion_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_key: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(300), nullable=False)
    document_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    act_name: Mapped[str] = mapped_column(String(300), nullable=False)
    act_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_file: Mapped[str | None] = mapped_column(String(300), nullable=True)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    version_label: Mapped[str] = mapped_column(String(120), nullable=False)
    language: Mapped[str] = mapped_column(String(20), nullable=False, default="en")
    sha256_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ingestion_status: Mapped[str] = mapped_column(String(32), nullable=False, default="registered")
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    index_versions = relationship(
        "RetrievalIndexVersion",
        back_populates="source",
        cascade="all, delete-orphan",
    )


class RetrievalIndexVersion(Base):
    """Lifecycle & embedding-provenance tracking for derived BM25 and ChromaDB indexes."""

    __tablename__ = "retrieval_index_versions"
    __table_args__ = (
        CheckConstraint("index_kind IN ('bm25','chromadb')", name="ck_retrieval_index_kind"),
        CheckConstraint(
            "status IN ('building','active','stale','failed','superseded')",
            name="ck_retrieval_index_status",
        ),
        CheckConstraint("chunk_count >= 0", name="ck_retrieval_index_chunk_count_nonneg"),
        Index("ix_retrieval_index_source_kind_status", "source_id", "index_kind", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legal_sources.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    index_kind: Mapped[str] = mapped_column(String(20), nullable=False)
    corpus_version: Mapped[str] = mapped_column(String(120), nullable=False)
    collection_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    embedding_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    embedding_dimension: Mapped[int | None] = mapped_column(Integer, nullable=True)
    normalization_config: Mapped[str | None] = mapped_column(String(200), nullable=True)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0")
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="building")
    built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    source = relationship("LegalSource", back_populates="index_versions")
