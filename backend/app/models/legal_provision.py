
import uuid
from datetime import date, datetime

from sqlalchemy import (
    String,
    Text,
    Date,
    DateTime,
    Uuid,
    func
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

class LegalProvision(Base):
    __tablename__ = "legal_provisions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    law_name: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        index=True
    )

    provision_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    title: Mapped[str] = mapped_column(
        String(300),
        nullable=False
    )

    provision_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    legal_text: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    source_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    effective_from: Mapped[date | None] = mapped_column(
        Date,
        nullable=True
    )

    effective_until: Mapped[date | None] = mapped_column(
        Date,
        nullable=True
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

    citations = relationship(
        "MessageCitation",
        back_populates="legal_provision",
    )

    def __repr__(self):
        return (
            f"<LegalProvision("
            f"law={self.law_name}, "
            f"provision={self.provision_number})>"
        )