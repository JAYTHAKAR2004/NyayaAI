"""Pydantic v2 schemas for the Bharatiya Nyaya Sanhita (BNS), 2023 RAG service."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CommencementStatusType = Literal["in_force", "not_in_force", "status_unverified"]


class BNSQuestionRequest(BaseModel):
    """Input request payload for asking a grounded BNS 2023 statutory question."""

    question: str = Field(min_length=2, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    language: Literal["en", "hi", "gu"] = "en"

    @field_validator("question")
    @classmethod
    def validate_non_whitespace_question(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Question must contain at least 2 non-whitespace characters.")
        return cleaned


class BNSCitation(BaseModel):
    """Traceable statutory citation derived strictly from a retrieved BNS chunk."""

    model_config = ConfigDict(frozen=True)

    act_name: str
    act_number: str
    chapter_number: str
    chapter_title: str
    section_number: str
    subsection_number: str | None = None
    clause_number: str | None = None
    section_title: str | None = None
    source_page: int
    source_page_start: int
    source_page_end: int
    source_file: str
    chunk_id: str
    chunk_index: int
    chunk_type: str
    gazette_identifier: str
    source_sha256: str
    commencement_status: CommencementStatusType
    commencement_note: str | None = None
    excluded_subsections: list[str] = Field(default_factory=list)
    excerpt: str
    score: float
    rank: int

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class BNSSearchResponse(BaseModel):
    """Response payload for GET /api/v1/bns/search."""

    model_config = ConfigDict(frozen=True)

    query: str
    total_results: int
    has_sufficient_context: bool
    primary_section: str | None = None
    related_sections: list[str] = Field(default_factory=list)
    commencement_status: CommencementStatusType
    retrieval_method: str
    relevance_score: float
    results: list[BNSCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    abstention_reason: str | None = None


class BNSSubsectionCommencementInfo(BaseModel):
    """Subsection-level commencement status derived strictly from verified Phase 9.1 audit."""

    model_config = ConfigDict(frozen=True)

    subsection: str
    commencement_status: CommencementStatusType
    effective_date: str | None = None
    notification: str | None = None
    note: str


class BNSSectionDetailResponse(BaseModel):
    """Exact statutory section text and provenance for GET /api/v1/bns/sections/{section_number}."""

    model_config = ConfigDict(frozen=True)

    act_name: str
    act_number: str
    chapter_number: str
    chapter_title: str
    section_number: str
    section_title: str | None = None
    source_file: str
    source_page_start: int
    source_page_end: int
    gazette_identifier: str
    source_sha256: str
    commencement_status: CommencementStatusType
    subsection_commencement: list[BNSSubsectionCommencementInfo] = Field(default_factory=list)
    content: str
    chunks: list[BNSCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BNSRetrievalMetadata(BaseModel):
    """Structured provenance and execution telemetry for offline BNS retrieval and generation."""

    model_config = ConfigDict(frozen=True)

    retrieval_method: str
    corpus_chunk_count: int
    returned_chunk_count: int
    relevance_score: float
    abstention_reason: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    corpus_isolated_from_constitution: bool = True

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class BNSSearchResponse(BaseModel):
    """Response payload for GET /api/v1/bns/search."""

    model_config = ConfigDict(frozen=True)

    query: str
    total_results: int
    has_sufficient_context: bool
    primary_section: str | None = None
    related_sections: list[str] = Field(default_factory=list)
    commencement_status: CommencementStatusType
    retrieval_method: str
    relevance_score: float
    results: list[BNSCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    abstention_reason: str | None = None


class BNSSubsectionCommencementInfo(BaseModel):
    """Subsection-level commencement status derived strictly from verified Phase 9.1 audit."""

    model_config = ConfigDict(frozen=True)

    subsection: str
    commencement_status: CommencementStatusType
    effective_date: str | None = None
    notification: str | None = None
    note: str


class BNSSectionDetailResponse(BaseModel):
    """Exact statutory section text and provenance for GET /api/v1/bns/sections/{section_number}."""

    model_config = ConfigDict(frozen=True)

    act_name: str
    act_number: str
    chapter_number: str
    chapter_title: str
    section_number: str
    section_title: str | None = None
    source_file: str
    source_page_start: int
    source_page_end: int
    gazette_identifier: str
    source_sha256: str
    commencement_status: CommencementStatusType
    subsection_commencement: list[BNSSubsectionCommencementInfo] = Field(default_factory=list)
    content: str
    chunks: list[BNSCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class BNSStructuredExplanation(BaseModel):
    """Validated structured breakdown when LLM emits JSON matching BNS schema."""

    model_config = ConfigDict(frozen=True)

    statutory_text_summary: str
    plain_explanation: str
    commencement_notice: str | None = None
    key_points: list[str] = Field(default_factory=list)
    limitations: str | None = None


class BNSRAGResponse(BaseModel):
    """Complete grounded response returned by `BNSRAGService.answer_question`."""

    model_config = ConfigDict(frozen=True)

    question: str
    answer: str
    has_sufficient_context: bool
    primary_section: str | None = None
    related_sections: list[str] = Field(default_factory=list)
    citations: list[BNSCitation] = Field(default_factory=list)
    commencement_status: CommencementStatusType
    legal_disclaimer: str
    retrieval_metadata: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    language: str = "en"
    structured_explanation: BNSStructuredExplanation | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class BNSSearchResponse(BaseModel):
    """Response payload for GET /api/v1/bns/search."""

    model_config = ConfigDict(frozen=True)

    query: str
    total_results: int
    has_sufficient_context: bool
    primary_section: str | None = None
    related_sections: list[str] = Field(default_factory=list)
    commencement_status: CommencementStatusType
    retrieval_method: str
    relevance_score: float
    results: list[BNSCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    abstention_reason: str | None = None


class BNSSubsectionCommencementInfo(BaseModel):
    """Subsection-level commencement status derived strictly from verified Phase 9.1 audit."""

    model_config = ConfigDict(frozen=True)

    subsection: str
    commencement_status: CommencementStatusType
    effective_date: str | None = None
    notification: str | None = None
    note: str


class BNSSectionDetailResponse(BaseModel):
    """Exact statutory section text and provenance for GET /api/v1/bns/sections/{section_number}."""

    model_config = ConfigDict(frozen=True)

    act_name: str
    act_number: str
    chapter_number: str
    chapter_title: str
    section_number: str
    section_title: str | None = None
    source_file: str
    source_page_start: int
    source_page_end: int
    gazette_identifier: str
    source_sha256: str
    commencement_status: CommencementStatusType
    subsection_commencement: list[BNSSubsectionCommencementInfo] = Field(default_factory=list)
    content: str
    chunks: list[BNSCitation] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
