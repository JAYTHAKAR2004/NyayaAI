from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, ConfigDict

from app.schemas.constitution import CitationOut

class ComplaintCreate(BaseModel):
    title: str = Field(min_length=5, max_length=200)
    description: str = Field(min_length=20)
    category: str = Field(min_length=2, max_length=100)
    location: str | None = None
    incident_date: datetime | None = None

class ComplaintUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=5, max_length=200)
    description: str | None = Field(default=None, min_length=20)
    category: str | None = Field(default=None, min_length=2, max_length=100)
    location: str | None = None
    incident_date: datetime | None = None

class ComplaintStatusUpdate(BaseModel):
    status: str = Field(
        pattern="^(draft|submitted|under_review|resolved)$"
    )

class ComplaintResponse(BaseModel):
    id: UUID
    title: str
    description: str
    category: str
    location: str | None
    incident_date: datetime | None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ComplaintChatRequest(BaseModel):
    """Request payload for POST /api/v1/complaints/chat."""

    message: str = Field(min_length=2, max_length=6000)
    conversation_id: UUID | None = None
    language: Literal["en", "hi", "gu"] = "en"
    attachment_ids: list[str] | None = None


class CaseInformationOut(BaseModel):
    """Structured facts extracted conservatively from user complaint turns."""

    case_category: str
    incident_date: str | None = None
    location: str | None = None
    parties_involved: list[str] = Field(default_factory=list)
    extracted_facts: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    evidence_uploaded: list[str] = Field(default_factory=list)
    analysis_status: str = "Information Required"
    stage: str = "initial_complaint"
    temporal_statute_guidance: str


class ComplaintProvisionOut(BaseModel):
    """Legal provision reference consulted from verified Constitution or DB records."""

    law_name: str
    provision_number: str
    title: str
    source: str
    applicability_note: str
    temporal_note: str | None = None


class LegalAssessmentOut(BaseModel):
    """Preliminary legal assessment with strict limitations and non-advocate disclaimer."""

    complaint_summary: str
    has_sufficient_context: bool
    provisions: list[ComplaintProvisionOut] = Field(default_factory=list)
    applicability_explanation: str
    missing_information: list[str] = Field(default_factory=list)
    recommended_next_steps: list[str] = Field(default_factory=list)
    ipc_bns_temporal_note: str
    limitations: list[str] = Field(default_factory=list)
    disclaimer: str


class ComplaintMessageOut(BaseModel):
    """Persisted message turn in a Complaint Assistant conversation."""

    id: UUID
    role: str
    content: str
    stage: str | None = None
    is_emergency: bool = False
    created_at: datetime
    citations: list[CitationOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class ComplaintChatResponse(BaseModel):
    """Response payload for POST /api/v1/complaints/chat."""

    conversation_id: UUID
    message: ComplaintMessageOut
    case_information: CaseInformationOut
    legal_assessment: LegalAssessmentOut
    citations: list[CitationOut] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    is_emergency: bool = False


class ComplaintConversationDetailOut(BaseModel):
    """Full Complaint conversation detail with persisted messages and case state."""

    id: UUID
    title: str
    module: str
    language: str
    linked_complaint_id: UUID | None = None
    case_information: dict[str, Any] | None = None
    created_at: datetime
    updated_at: datetime
    messages: list[ComplaintMessageOut] = Field(default_factory=list)