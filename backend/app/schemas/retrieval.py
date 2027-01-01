"""Strict Pydantic v2 request/response schemas for M2-05 Hybrid RAG Retrieval API."""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.rag.generation.grounded_orchestrator import GroundedAnswerResponse


class RetrievalFilters(BaseModel):
    """Allowlisted metadata filters for public legal corpus search."""

    model_config = ConfigDict(extra="forbid")

    document_type: Literal["constitution", "bns", "ipc", "statute"] | None = None
    act_name: str | None = Field(default=None, max_length=200)
    part_number: str | None = Field(default=None, max_length=32)
    chapter_number: str | None = Field(default=None, max_length=32)
    article_number: str | None = Field(default=None, max_length=32)
    section_number: str | None = Field(default=None, max_length=32)
    language: Literal["en", "hi", "gu"] | None = None


class RetrievalSearchRequest(BaseModel):
    """Request payload for ``POST /api/v1/retrieval/search``."""

    model_config = ConfigDict(extra="forbid")

    query: str = Field(..., min_length=1, max_length=1000)
    language: Literal["en", "hi", "gu", "auto"] = "auto"
    top_k: int = Field(default=10, ge=1, le=25)
    filters: RetrievalFilters | None = None
    include_related_frameworks: bool = False


class CitationOut(BaseModel):
    chunk_id: str
    document_id: str
    act_name: str
    document_type: str
    provision_type: str
    provision_number: str
    clause_or_subsection: str | None = None
    part: str | None = None
    chapter: str | None = None
    version: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    commencement_status: str | None = None
    source_authority: str | None = None
    source_reference: str | None = None
    source_sha256: str | None = None
    exact_passage: str
    verified: bool
    verification_status: Literal["verified", "unverified"]
    unverified_reason: str | None = None
    injection_warning: bool
    label: str


class RetrievalCandidateOut(BaseModel):
    chunk_id: str
    content: str
    source_metadata: dict[str, Any]
    citation: CitationOut
    lexical_score: float | None = None
    vector_score: float | None = None
    rrf_score: float
    reranker_score: float | None = None
    final_rank: int
    matched_channels: list[str]
    exact_identifier_match: bool
    reranker_reasons: list[str]


class RetrievalDiagnosticsOut(BaseModel):
    bm25_status: Literal["ok", "disabled", "timeout", "error", "version_mismatch"]
    vector_status: Literal["ok", "disabled", "timeout", "error", "version_mismatch"]
    retrieval_mode: Literal[
        "hybrid",
        "bm25_only",
        "bm25_only_degraded",
        "vector_only_degraded",
        "unavailable",
    ]
    rrf_constant: int
    bm25_candidates: int
    vector_candidates: int
    fused_candidates: int
    bm25_latency_ms: float
    vector_latency_ms: float
    rrf_latency_ms: float
    rerank_latency_ms: float
    total_latency_ms: float
    reranker_used: str
    index_versions: dict[str, str | None]
    degraded_mode: bool
    notes: list[str]


class RetrievalSearchResponse(BaseModel):
    query_id: str
    original_query: str
    normalized_query: str
    detected_language: str
    law_framework: str
    temporal_warning: str | None = None
    retrieval_mode: str
    candidates: list[RetrievalCandidateOut]
    retrieval_diagnostics: RetrievalDiagnosticsOut
    warnings: list[str]


class LegalSourceOut(BaseModel):
    source_key: str
    title: str
    issuing_authority: str
    document_type: str
    act_name: str
    act_number: str | None = None
    source_url: str | None = None
    source_file: str | None = None
    retrieved_at: str | None = None
    published_date: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    version_label: str
    language: str
    sha256_checksum: str | None = None
    ingestion_status: str
    chunk_count: int
    is_synthetic: bool
    notes: str | None = None


class RetrievalSourcesResponse(BaseModel):
    sources: list[LegalSourceOut]


class LegalAnswerRequest(BaseModel):
    """Strict request payload for ``POST /api/v1/retrieval/answer``."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=1000)
    language: Literal["en", "hi", "gu", "auto"] = "auto"
    top_k: int = Field(default=5, ge=1, le=25)
    filters: RetrievalFilters | None = None
    include_related_frameworks: bool = False
    conversation_id: UUID | None = None
    create_conversation: bool = False
    client_message_id: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("question")
    @classmethod
    def _reject_blank_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("question must not be empty or whitespace only.")
        return cleaned


class RetrievalHealthResponse(BaseModel):
    status: Literal["healthy", "degraded"]
    constitution_bm25_loaded: bool
    bns_bm25_loaded: bool
    vector_enabled: bool
    vector_collection: str | None = None
    constitution_vector_enabled: bool = False
    constitution_vector_collection: str | None = None
    bns_vector_enabled: bool = False
    bns_vector_collection: str | None = None
    vector_coverage: dict[str, dict[str, Any] | None] = Field(default_factory=dict)
    rrf_constant: int
    reranker: str
    index_versions: dict[str, str | None]
    metrics: dict[str, Any]
