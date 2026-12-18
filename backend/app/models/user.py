
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


VALID_USER_ROLES = frozenset({"user", "admin"})


class User(Base):

    __tablename__ = "users"
    __table_args__ = (
        Index("ix_users_email_lower", text("LOWER(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    full_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False
    )

    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    role: Mapped[str] = mapped_column(
        String(30),
        default="user",
        nullable=False
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False
    )

    token_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    complaints = relationship(
        "Complaint",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    conversations = relationship(
        "Conversation",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    messages = relationship(
        "Message",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    legal_assessments = relationship(
        "LegalAssessmentRecord",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    citations = relationship(
        "MessageCitation",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    # Note: User deletion cascades DB rows via ondelete='CASCADE'; Phase 2+ storage
    # services must also purge physical encrypted document blobs prior to account removal.
    documents = relationship(
        "Document",
        back_populates="user",
        cascade="all, delete-orphan",
    )

    def __repr__(self):
        return f"<User(email={self.email})>"
