"""Strict Pydantic v2 schemas for M2-11 unified persistent conversation management API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ConversationModule = Literal["assistant", "constitution", "complaint"]
ConversationLanguage = Literal["en", "hi", "gu"]


class ConversationCreateRequest(BaseModel):
    """Request payload for ``POST /api/v1/conversations``."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=255)
    module: ConversationModule = "assistant"
    language: ConversationLanguage = "en"
    linked_complaint_id: UUID | None = None

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be empty or whitespace only.")
        return cleaned


class ConversationUpdateRequest(BaseModel):
    """Request payload for ``PATCH /api/v1/conversations/{conversation_id}``."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=255)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be empty or whitespace only.")
        return cleaned


class PersistedCitationOut(BaseModel):
    """Traceable citation stored with a persisted assistant message."""

    id: UUID
    source_id: str
    source: str
    unit_type: str | None = None
    article_number: str | None = None
    article_title: str | None = None
    part_number: str | None = None
    schedule_number: str | None = None
    appendix_number: str | None = None
    provision_status: str | None = None
    is_synthetic: bool = False
    rank: int = 1
    excerpt: str | None = None
    citation_metadata: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)


class PersistedMessageOut(BaseModel):
    """Single persisted turn inside a user-owned conversation."""

    id: UUID
    role: str
    content: str
    stage: str | None = None
    is_emergency: bool = False
    metadata_json: dict[str, Any] | None = None
    citations: list[PersistedCitationOut] = Field(default_factory=list)
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UnifiedConversationSummaryOut(BaseModel):
    """Summary row returned when listing user-owned conversations."""

    id: UUID
    module: str
    title: str
    language: str
    linked_complaint_id: UUID | None = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UnifiedConversationListResponse(BaseModel):
    """Paginated response payload for ``GET /api/v1/conversations``."""

    items: list[UnifiedConversationSummaryOut] = Field(default_factory=list)
    total: int = 0
    limit: int = 50
    offset: int = 0


class UnifiedConversationDetailOut(BaseModel):
    """Full conversation payload including ordered messages and citations."""

    id: UUID
    module: str
    title: str
    language: str
    linked_complaint_id: UUID | None = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime
    messages: list[PersistedMessageOut] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
