"""SQLAlchemy models for authenticated legal conversations, messages, assessments, and citations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Conversation(Base):
    """User-owned legal assistance conversation (Complaint Assistant or Constitution Tutor)."""

    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    module: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    language: Mapped[str] = mapped_column(
        String(10),
        default="en",
        nullable=False,
    )

    linked_complaint_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("complaints.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    case_information: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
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

    user = relationship("User", back_populates="conversations")
    linked_complaint = relationship("Complaint", back_populates="conversations")
    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )
    assessments = relationship(
        "LegalAssessmentRecord",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="LegalAssessmentRecord.created_at",
    )

    def __repr__(self) -> str:
        return f"<Conversation(id={self.id}, module={self.module}, user_id={self.user_id})>"


class Message(Base):
    """Single message turn inside a user-owned conversation."""

    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    stage: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    is_emergency: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    conversation = relationship("Conversation", back_populates="messages")
    user = relationship("User", back_populates="messages")
    citations = relationship(
        "MessageCitation",
        back_populates="message",
        cascade="all, delete-orphan",
        order_by="MessageCitation.rank",
    )
    assessment = relationship(
        "LegalAssessmentRecord",
        back_populates="message",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Message(id={self.id}, role={self.role}, conversation_id={self.conversation_id})>"


class LegalAssessmentRecord(Base):
    """Structured preliminary legal assessment or Constitution answer snapshot linked to an assistant turn."""

    __tablename__ = "legal_assessments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    complaint_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("complaints.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    assessment_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    summary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    is_emergency: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    case_information: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    provisions: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    recommended_next_steps: Mapped[list[str] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    limitations: Mapped[list[str] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    structured_payload: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    conversation = relationship("Conversation", back_populates="assessments")
    message = relationship("Message", back_populates="assessment")
    user = relationship("User", back_populates="legal_assessments")
    complaint = relationship("Complaint", back_populates="legal_assessments")

    def __repr__(self) -> str:
        return f"<LegalAssessmentRecord(id={self.id}, type={self.assessment_type}, user_id={self.user_id})>"


class MessageCitation(Base):
    """Traceable legal source citation attached to a persisted assistant message."""

    __tablename__ = "message_citations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    legal_provision_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("legal_provisions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    source_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        index=True,
    )

    source: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    unit_type: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    article_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        index=True,
    )

    article_title: Mapped[str | None] = mapped_column(
        String(300),
        nullable=True,
    )

    part_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    schedule_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    appendix_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    pdf_start_page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    pdf_end_page: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    printed_page_range: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    provision_status: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )

    is_synthetic: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )

    rank: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
    )

    rrf_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )

    excerpt: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    citation_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSON,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    message = relationship("Message", back_populates="citations")
    user = relationship("User", back_populates="citations")
    legal_provision = relationship("LegalProvision", back_populates="citations")

    def __repr__(self) -> str:
        return f"<MessageCitation(id={self.id}, source_id={self.source_id}, article={self.article_number})>"

