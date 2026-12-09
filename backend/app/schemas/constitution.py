"""Pydantic v2 schemas for the Constitution Tutor API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConstitutionAskRequest(BaseModel):
    """Request payload for POST /api/v1/constitution/ask."""

    question: str = Field(min_length=2, max_length=4000)
    conversation_id: UUID | None = None
    language: Literal["en", "hi", "gu"] = "en"


class CitationOut(BaseModel):
    """Structured legal citation returned from grounded retrieval."""

    source_id: str
    source: str
    unit_type: str | None = None
    article_number: str | None = None
    article_title: str | None = None
    part_number: str | None = None
    part_title: str | None = None
    schedule_number: str | None = None
    appendix_number: str | None = None
    clause_paths: list[str] = Field(default_factory=list)
    pdf_start_page: int | None = None
    pdf_end_page: int | None = None
    printed_page_range: str | None = None
    provision_status: str | None = None
    is_synthetic: bool = False
    retrieval_channels: list[str] = Field(default_factory=list)
    bm25_rank: int | None = None
    bm25_score: float | None = None
    vector_rank: int | None = None
    vector_score: float | None = None
    rrf_score: float | None = None
    excerpt: str = ""


class RelevantArticleOut(BaseModel):
    """Deduplicated Constitutional Article/Schedule/Appendix reference."""

    article_number: str | None = None
    article_title: str | None = None
    unit_type: str | None = None
    part_number: str | None = None
    schedule_number: str | None = None
    appendix_number: str | None = None
    provision_status: str | None = None
    is_synthetic: bool = False


class VerbatimExcerptOut(BaseModel):
    """Verbatim constitutional text kept distinct from plain-language explanation."""

    source_id: str
    source: str | None = None
    article_number: str | None = None
    article_title: str | None = None
    unit_type: str | None = None
    part_number: str | None = None
    part_title: str | None = None
    pdf_start_page: int | None = None
    pdf_end_page: int | None = None
    printed_page_range: str | None = None
    is_synthetic: bool = False
    text: str


class ConstitutionProtectionPointOut(BaseModel):
    """Structured key protection or concept card for Constitution study mode."""

    title: str
    description: str


class ConstitutionEducationalOut(BaseModel):
    """Structured educational reading breakdown grounded in retrieved Constitution text."""

    heading: str
    introduction: str
    protections: list[ConstitutionProtectionPointOut] = Field(default_factory=list)
    clarification_heading: str | None = None
    clarification_text: str | None = None
    key_takeaway: str | None = None
    legal_context_note: str | None = None


class ConstitutionAnswerOut(BaseModel):
    """Structured answer separating verbatim constitutional text from explanation."""

    text: str
    has_sufficient_context: bool
    verbatim_excerpts: list[VerbatimExcerptOut] = Field(default_factory=list)
    educational: ConstitutionEducationalOut | None = None
    disclaimer: str


class ConstitutionMessageOut(BaseModel):
    """Persisted message turn in a Constitution conversation."""

    id: UUID
    role: str
    content: str
    stage: str | None = None
    is_emergency: bool = False
    created_at: datetime
    citations: list[CitationOut] = Field(default_factory=list)
    answer: ConstitutionAnswerOut | None = None
    relevant_articles: list[RelevantArticleOut] = Field(default_factory=list)
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class ConstitutionAskResponse(BaseModel):
    """Response payload for POST /api/v1/constitution/ask."""

    conversation_id: UUID
    message: ConstitutionMessageOut
    answer: ConstitutionAnswerOut
    citations: list[CitationOut] = Field(default_factory=list)
    relevant_articles: list[RelevantArticleOut] = Field(default_factory=list)
    source_metadata: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


class ConstitutionSearchHitOut(BaseModel):
    """Single article/provision search hit for GET /api/v1/constitution/search."""

    source_id: str
    article_number: str | None = None
    article_title: str | None = None
    unit_type: str | None = None
    part_number: str | None = None
    schedule_number: str | None = None
    appendix_number: str | None = None
    excerpt: str
    page_metadata: dict[str, Any] = Field(default_factory=dict)
    retrieval_score: float | None = None
    match_type: str = "bm25"
    is_synthetic: bool = False


class ConstitutionSearchResponse(BaseModel):
    """Response payload for GET /api/v1/constitution/search."""

    query: str
    total_results: int
    results: list[ConstitutionSearchHitOut] = Field(default_factory=list)


class ConversationSummaryOut(BaseModel):
    """Summary of a user-owned conversation."""

    id: UUID
    title: str
    module: str
    language: str
    linked_complaint_id: UUID | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConstitutionConversationDetailOut(BaseModel):
    """Full Constitution conversation detail with persisted messages and citations."""

    id: UUID
    title: str
    module: str
    language: str
    created_at: datetime
    updated_at: datetime
    messages: list[ConstitutionMessageOut] = Field(default_factory=list)
