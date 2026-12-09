"""Transactional conversation, message, assessment, and citation persistence service."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.complaint import Complaint
from app.models.conversation import (
    Conversation,
    LegalAssessmentRecord,
    Message,
    MessageCitation,
)
from app.services.rag_service import StructuredCitation

VALID_CONVERSATION_MODULES = frozenset({"complaint", "constitution"})
VALID_CONVERSATION_LANGUAGES = frozenset({"en", "hi", "gu"})
VALID_MESSAGE_ROLES = frozenset({"user", "assistant", "system"})


class ConversationError(RuntimeError):
    """Base error for conversation persistence operations."""


class ConversationNotFoundError(ConversationError):
    """Raised when a requested conversation, message, or assessment does not exist."""


class ConversationAccessDeniedError(ConversationError):
    """Raised when an authenticated user attempts to access another user's record."""


class ConversationValidationError(ValueError):
    """Raised when conversation or message input values violate domain constraints."""


def _normalize_module(module: str) -> str:
    cleaned = (module or "").strip().lower()
    if cleaned not in VALID_CONVERSATION_MODULES:
        raise ConversationValidationError(
            f"Unsupported conversation module '{module}'. Expected one of: {sorted(VALID_CONVERSATION_MODULES)}."
        )
    return cleaned


def _normalize_language(language: str) -> str:
    cleaned = (language or "en").strip().lower()
    if cleaned not in VALID_CONVERSATION_LANGUAGES:
        raise ConversationValidationError(
            f"Unsupported language '{language}'. Expected one of: {sorted(VALID_CONVERSATION_LANGUAGES)}."
        )
    return cleaned


def _normalize_role(role: str) -> str:
    cleaned = (role or "").strip().lower()
    if cleaned not in VALID_MESSAGE_ROLES:
        raise ConversationValidationError(
            f"Unsupported message role '{role}'. Expected one of: {sorted(VALID_MESSAGE_ROLES)}."
        )
    return cleaned


def _optional_uuid(val: uuid.UUID | str | None) -> uuid.UUID | None:
    if val is None or val == "":
        return None
    if isinstance(val, uuid.UUID):
        return val
    return uuid.UUID(str(val))


def _require_uuid(val: uuid.UUID | str) -> uuid.UUID:
    parsed = _optional_uuid(val)
    if parsed is None:
        raise ConversationValidationError("A valid UUID is required.")
    return parsed


def _citation_to_model(
    citation: StructuredCitation | dict[str, Any],
    *,
    message_id: uuid.UUID,
    user_id: uuid.UUID,
    rank: int,
) -> MessageCitation:
    if isinstance(citation, StructuredCitation):
        data = citation.to_dict()
    elif isinstance(citation, dict):
        data = dict(citation)
    else:
        raise ConversationValidationError(
            f"Invalid citation type {type(citation).__name__}; expected StructuredCitation or dict."
        )

    source_id = str(data.get("source_id") or "").strip()
    source = str(data.get("source") or "constitution.pdf").strip()
    if not source_id:
        raise ConversationValidationError("Citation is missing non-empty 'source_id'.")

    legal_prov_id = _optional_uuid(data.get("legal_provision_id"))
    extra_meta = {
        "part_title": data.get("part_title"),
        "clause_paths": list(data.get("clause_paths") or []),
        "retrieval_channels": list(data.get("retrieval_channels") or []),
        "bm25_rank": data.get("bm25_rank"),
        "bm25_score": data.get("bm25_score"),
        "vector_rank": data.get("vector_rank"),
        "vector_score": data.get("vector_score"),
        "authority": data.get("authority"),
        "section_or_article": data.get("section_or_article"),
        "url": data.get("url"),
    }
    cleaned_extra = {k: v for k, v in extra_meta.items() if v not in (None, [], "")}

    return MessageCitation(
        message_id=message_id,
        user_id=user_id,
        legal_provision_id=legal_prov_id,
        source_id=source_id[:128],
        source=source[:255],
        unit_type=data.get("unit_type"),
        article_number=data.get("article_number"),
        article_title=data.get("article_title"),
        part_number=data.get("part_number"),
        schedule_number=data.get("schedule_number"),
        appendix_number=data.get("appendix_number"),
        pdf_start_page=data.get("pdf_start_page"),
        pdf_end_page=data.get("pdf_end_page"),
        printed_page_range=data.get("printed_page_range"),
        provision_status=data.get("provision_status"),
        is_synthetic=bool(data.get("is_synthetic", False)),
        rank=int(rank),
        rrf_score=(
            float(data["rrf_score"])
            if data.get("rrf_score") is not None
            else None
        ),
        excerpt=data.get("excerpt"),
        citation_metadata=cleaned_extra or None,
    )


class ConversationService:
    """User-scoped, transactional persistence for legal conversations, messages, assessments, and citations."""

    @staticmethod
    def _verify_complaint_ownership(
        db: Session,
        *,
        complaint_id: uuid.UUID | str | None,
        user_id: uuid.UUID,
    ) -> uuid.UUID | None:
        parsed_cid = _optional_uuid(complaint_id)
        if parsed_cid is None:
            return None
        complaint = db.get(Complaint, parsed_cid)
        if complaint is None:
            raise ConversationNotFoundError(f"Complaint '{parsed_cid}' was not found.")
        if complaint.user_id != user_id:
            raise ConversationAccessDeniedError(
                "You do not have permission to link or access this complaint."
            )
        return parsed_cid

    @staticmethod
    def create_conversation(
        db: Session,
        *,
        user_id: uuid.UUID | str,
        module: str,
        title: str,
        language: str = "en",
        linked_complaint_id: uuid.UUID | str | None = None,
        case_information: dict[str, Any] | None = None,
    ) -> Conversation:
        uid = _require_uuid(user_id)
        norm_module = _normalize_module(module)
        norm_lang = _normalize_language(language)
        clean_title = (title or "").strip()
        if not clean_title:
            raise ConversationValidationError("Conversation title must not be empty.")

        try:
            verified_complaint_id = ConversationService._verify_complaint_ownership(
                db,
                complaint_id=linked_complaint_id,
                user_id=uid,
            )
            conversation = Conversation(
                user_id=uid,
                module=norm_module,
                title=clean_title[:255],
                language=norm_lang,
                linked_complaint_id=verified_complaint_id,
                case_information=dict(case_information) if case_information is not None else None,
            )
            db.add(conversation)
            db.commit()
            db.refresh(conversation)
            return conversation
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def list_user_conversations(
        db: Session,
        *,
        user_id: uuid.UUID | str,
        module: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        uid = _require_uuid(user_id)
        stmt = select(Conversation).where(Conversation.user_id == uid)
        if module is not None:
            stmt = stmt.where(Conversation.module == _normalize_module(module))
        stmt = (
            stmt.order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
            .offset(max(0, int(offset)))
            .limit(max(1, min(int(limit), 200)))
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def get_user_conversation(
        db: Session,
        *,
        conversation_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
        load_messages: bool = False,
    ) -> Conversation:
        cid = _require_uuid(conversation_id)
        uid = _require_uuid(user_id)

        if load_messages:
            stmt = (
                select(Conversation)
                .where(Conversation.id == cid)
                .options(
                    selectinload(Conversation.messages).selectinload(Message.citations),
                    selectinload(Conversation.messages).selectinload(Message.assessment),
                )
            )
            conversation = db.scalars(stmt).first()
        else:
            conversation = db.get(Conversation, cid)

        if conversation is None:
            raise ConversationNotFoundError(f"Conversation '{cid}' was not found.")
        if conversation.user_id != uid:
            raise ConversationAccessDeniedError(
                "You do not have permission to access this conversation."
            )
        return conversation

    @staticmethod
    def update_conversation_case_info(
        db: Session,
        *,
        conversation_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
        case_information: dict[str, Any],
        title: str | None = None,
    ) -> Conversation:
        uid = _require_uuid(user_id)
        try:
            conversation = ConversationService.get_user_conversation(
                db,
                conversation_id=conversation_id,
                user_id=uid,
            )
            conversation.case_information = dict(case_information)
            if title is not None and title.strip():
                conversation.title = title.strip()[:255]
            conversation.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(conversation)
            return conversation
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def add_user_message(
        db: Session,
        *,
        conversation_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
        content: str,
        stage: str | None = None,
        is_emergency: bool = False,
        metadata_json: dict[str, Any] | None = None,
    ) -> Message:
        uid = _require_uuid(user_id)
        clean_content = (content or "").strip()
        if not clean_content:
            raise ConversationValidationError("Message content must not be empty.")

        try:
            conversation = ConversationService.get_user_conversation(
                db,
                conversation_id=conversation_id,
                user_id=uid,
            )
            message = Message(
                conversation_id=conversation.id,
                user_id=uid,
                role="user",
                content=clean_content,
                stage=stage,
                is_emergency=bool(is_emergency),
                metadata_json=dict(metadata_json) if metadata_json is not None else None,
            )
            db.add(message)
            conversation.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(message)
            return message
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def persist_turn_atomically(
        db: Session,
        *,
        user_id: uuid.UUID | str,
        module: str,
        user_content: str,
        assistant_content: str,
        conversation_id: uuid.UUID | str | None = None,
        new_conversation_title: str | None = None,
        language: str = "en",
        user_stage: str | None = None,
        assistant_stage: str | None = None,
        user_is_emergency: bool = False,
        assistant_is_emergency: bool = False,
        metadata_json: dict[str, Any] | None = None,
        citations: list[StructuredCitation | dict[str, Any]] | None = None,
        assessment: dict[str, Any] | None = None,
        updated_case_information: dict[str, Any] | None = None,
        complaint_id: uuid.UUID | str | None = None,
    ) -> tuple[Conversation, Message, Message]:
        """Atomically persist a complete (user + assistant + citations + assessment) turn in one transaction."""
        uid = _require_uuid(user_id)
        norm_module = _normalize_module(module)
        norm_lang = _normalize_language(language)
        clean_user = (user_content or "").strip()
        if not clean_user:
            raise ConversationValidationError("Message content must not be empty.")
        clean_assistant = (assistant_content or "").strip()
        if not clean_assistant:
            raise ConversationValidationError("Assistant message content must not be empty.")

        try:
            verified_complaint_id = ConversationService._verify_complaint_ownership(
                db,
                complaint_id=complaint_id,
                user_id=uid,
            )

            if conversation_id is None:
                title = (new_conversation_title or clean_user[:90]).strip()
                if not title:
                    raise ConversationValidationError("Conversation title must not be empty.")
                conversation = Conversation(
                    user_id=uid,
                    module=norm_module,
                    title=title[:255],
                    language=norm_lang,
                    linked_complaint_id=verified_complaint_id,
                    case_information=(
                        dict(updated_case_information)
                        if updated_case_information is not None
                        else None
                    ),
                )
                db.add(conversation)
                db.flush()
            else:
                conversation = ConversationService.get_user_conversation(
                    db,
                    conversation_id=conversation_id,
                    user_id=uid,
                )
                if conversation.module != norm_module:
                    raise ConversationValidationError(
                        "The specified conversation belongs to a different module."
                    )
                if updated_case_information is not None:
                    conversation.case_information = dict(updated_case_information)

            user_ts = datetime.now(timezone.utc)
            assistant_ts = user_ts + timedelta(microseconds=1000)

            user_message = Message(
                conversation_id=conversation.id,
                user_id=uid,
                role="user",
                content=clean_user,
                stage=user_stage,
                is_emergency=bool(user_is_emergency),
                created_at=user_ts,
            )
            db.add(user_message)

            assistant_message = Message(
                conversation_id=conversation.id,
                user_id=uid,
                role="assistant",
                content=clean_assistant,
                stage=assistant_stage,
                is_emergency=bool(assistant_is_emergency),
                metadata_json=dict(metadata_json) if metadata_json is not None else None,
                created_at=assistant_ts,
            )
            db.add(assistant_message)
            db.flush()

            if citations:
                for idx, citation_item in enumerate(citations, start=1):
                    cit_row = _citation_to_model(
                        citation_item,
                        message_id=assistant_message.id,
                        user_id=uid,
                        rank=idx,
                    )
                    db.add(cit_row)

            if assessment is not None:
                summary = str(assessment.get("summary") or clean_assistant).strip()
                assessment_type = str(
                    assessment.get("assessment_type") or conversation.module
                ).strip()[:30]
                assessment_row = LegalAssessmentRecord(
                    conversation_id=conversation.id,
                    message_id=assistant_message.id,
                    user_id=uid,
                    complaint_id=verified_complaint_id or conversation.linked_complaint_id,
                    assessment_type=assessment_type,
                    summary=summary,
                    is_emergency=bool(
                        assessment.get("is_emergency", assistant_is_emergency)
                    ),
                    case_information=assessment.get("case_information"),
                    provisions=assessment.get("provisions"),
                    recommended_next_steps=assessment.get("recommended_next_steps"),
                    limitations=assessment.get("limitations"),
                    structured_payload=assessment.get("structured_payload"),
                )
                db.add(assessment_row)

            conversation.updated_at = assistant_ts
            db.commit()
            db.refresh(conversation)
            db.refresh(user_message)
            db.refresh(assistant_message)
            return conversation, user_message, assistant_message
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def add_assistant_turn(
        db: Session,
        *,
        conversation_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
        content: str,
        role: str = "assistant",
        stage: str | None = None,
        is_emergency: bool = False,
        metadata_json: dict[str, Any] | None = None,
        citations: list[StructuredCitation | dict[str, Any]] | None = None,
        assessment: dict[str, Any] | None = None,
        updated_case_information: dict[str, Any] | None = None,
        complaint_id: uuid.UUID | str | None = None,
    ) -> Message:
        """Atomically persist an assistant message, its citations, optional assessment, and case state."""
        uid = _require_uuid(user_id)
        norm_role = _normalize_role(role)
        clean_content = (content or "").strip()
        if not clean_content:
            raise ConversationValidationError("Assistant message content must not be empty.")

        try:
            conversation = ConversationService.get_user_conversation(
                db,
                conversation_id=conversation_id,
                user_id=uid,
            )
            verified_complaint_id = ConversationService._verify_complaint_ownership(
                db,
                complaint_id=complaint_id,
                user_id=uid,
            )

            message = Message(
                conversation_id=conversation.id,
                user_id=uid,
                role=norm_role,
                content=clean_content,
                stage=stage,
                is_emergency=bool(is_emergency),
                metadata_json=dict(metadata_json) if metadata_json is not None else None,
            )
            db.add(message)
            db.flush()

            if citations:
                for idx, citation_item in enumerate(citations, start=1):
                    cit_row = _citation_to_model(
                        citation_item,
                        message_id=message.id,
                        user_id=uid,
                        rank=idx,
                    )
                    db.add(cit_row)

            if assessment is not None:
                summary = str(assessment.get("summary") or clean_content).strip()
                assessment_type = str(
                    assessment.get("assessment_type") or conversation.module
                ).strip()[:30]
                assessment_row = LegalAssessmentRecord(
                    conversation_id=conversation.id,
                    message_id=message.id,
                    user_id=uid,
                    complaint_id=verified_complaint_id or conversation.linked_complaint_id,
                    assessment_type=assessment_type,
                    summary=summary,
                    is_emergency=bool(assessment.get("is_emergency", is_emergency)),
                    case_information=assessment.get("case_information"),
                    provisions=assessment.get("provisions"),
                    recommended_next_steps=assessment.get("recommended_next_steps"),
                    limitations=assessment.get("limitations"),
                    structured_payload=assessment.get("structured_payload"),
                )
                db.add(assessment_row)

            if updated_case_information is not None:
                conversation.case_information = dict(updated_case_information)

            conversation.updated_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(message)
            return message
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def persist_turn_atomically(
        db: Session,
        *,
        user_id: uuid.UUID | str,
        module: str,
        user_content: str,
        assistant_content: str,
        conversation_id: uuid.UUID | str | None = None,
        new_conversation_title: str | None = None,
        language: str = "en",
        user_stage: str | None = None,
        assistant_stage: str | None = None,
        user_is_emergency: bool = False,
        assistant_is_emergency: bool = False,
        metadata_json: dict[str, Any] | None = None,
        citations: list[StructuredCitation | dict[str, Any]] | None = None,
        assessment: dict[str, Any] | None = None,
        updated_case_information: dict[str, Any] | None = None,
        complaint_id: uuid.UUID | str | None = None,
    ) -> tuple[Conversation, Message, Message]:
        """Atomically persist a complete (user + assistant + citations + assessment) turn in one transaction."""
        uid = _require_uuid(user_id)
        norm_module = _normalize_module(module)
        norm_lang = _normalize_language(language)
        clean_user = (user_content or "").strip()
        if not clean_user:
            raise ConversationValidationError("Message content must not be empty.")
        clean_assistant = (assistant_content or "").strip()
        if not clean_assistant:
            raise ConversationValidationError("Assistant message content must not be empty.")

        try:
            verified_complaint_id = ConversationService._verify_complaint_ownership(
                db,
                complaint_id=complaint_id,
                user_id=uid,
            )

            if conversation_id is None:
                title = (new_conversation_title or clean_user[:90]).strip()
                if not title:
                    raise ConversationValidationError("Conversation title must not be empty.")
                conversation = Conversation(
                    user_id=uid,
                    module=norm_module,
                    title=title[:255],
                    language=norm_lang,
                    linked_complaint_id=verified_complaint_id,
                    case_information=(
                        dict(updated_case_information)
                        if updated_case_information is not None
                        else None
                    ),
                )
                db.add(conversation)
                db.flush()
            else:
                conversation = ConversationService.get_user_conversation(
                    db,
                    conversation_id=conversation_id,
                    user_id=uid,
                )
                if conversation.module != norm_module:
                    raise ConversationValidationError(
                        "The specified conversation belongs to a different module."
                    )
                if updated_case_information is not None:
                    conversation.case_information = dict(updated_case_information)

            user_ts = datetime.now(timezone.utc)
            assistant_ts = user_ts + timedelta(microseconds=1000)

            user_message = Message(
                conversation_id=conversation.id,
                user_id=uid,
                role="user",
                content=clean_user,
                stage=user_stage,
                is_emergency=bool(user_is_emergency),
                created_at=user_ts,
            )
            db.add(user_message)

            assistant_message = Message(
                conversation_id=conversation.id,
                user_id=uid,
                role="assistant",
                content=clean_assistant,
                stage=assistant_stage,
                is_emergency=bool(assistant_is_emergency),
                metadata_json=dict(metadata_json) if metadata_json is not None else None,
                created_at=assistant_ts,
            )
            db.add(assistant_message)
            db.flush()

            if citations:
                for idx, citation_item in enumerate(citations, start=1):
                    cit_row = _citation_to_model(
                        citation_item,
                        message_id=assistant_message.id,
                        user_id=uid,
                        rank=idx,
                    )
                    db.add(cit_row)

            if assessment is not None:
                summary = str(assessment.get("summary") or clean_assistant).strip()
                assessment_type = str(
                    assessment.get("assessment_type") or conversation.module
                ).strip()[:30]
                assessment_row = LegalAssessmentRecord(
                    conversation_id=conversation.id,
                    message_id=assistant_message.id,
                    user_id=uid,
                    complaint_id=verified_complaint_id or conversation.linked_complaint_id,
                    assessment_type=assessment_type,
                    summary=summary,
                    is_emergency=bool(
                        assessment.get("is_emergency", assistant_is_emergency)
                    ),
                    case_information=assessment.get("case_information"),
                    provisions=assessment.get("provisions"),
                    recommended_next_steps=assessment.get("recommended_next_steps"),
                    limitations=assessment.get("limitations"),
                    structured_payload=assessment.get("structured_payload"),
                )
                db.add(assessment_row)

            conversation.updated_at = assistant_ts
            db.commit()
            db.refresh(conversation)
            db.refresh(user_message)
            db.refresh(assistant_message)
            return conversation, user_message, assistant_message
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def get_conversation_messages(
        db: Session,
        *,
        conversation_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
    ) -> list[Message]:
        conversation = ConversationService.get_user_conversation(
            db,
            conversation_id=conversation_id,
            user_id=user_id,
            load_messages=True,
        )
        return list(conversation.messages)

    @staticmethod
    def get_user_assessment(
        db: Session,
        *,
        assessment_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
    ) -> LegalAssessmentRecord:
        aid = _require_uuid(assessment_id)
        uid = _require_uuid(user_id)
        record = db.get(LegalAssessmentRecord, aid)
        if record is None:
            raise ConversationNotFoundError(f"Legal assessment '{aid}' was not found.")
        if record.user_id != uid:
            raise ConversationAccessDeniedError(
                "You do not have permission to access this legal assessment."
            )
        return record

    @staticmethod
    def get_message_citations(
        db: Session,
        *,
        message_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
    ) -> list[MessageCitation]:
        mid = _require_uuid(message_id)
        uid = _require_uuid(user_id)
        message = db.get(Message, mid)
        if message is None:
            raise ConversationNotFoundError(f"Message '{mid}' was not found.")
        if message.user_id != uid:
            raise ConversationAccessDeniedError(
                "You do not have permission to access citations for this message."
            )
        stmt = (
            select(MessageCitation)
            .where(MessageCitation.message_id == mid, MessageCitation.user_id == uid)
            .order_by(MessageCitation.rank.asc(), MessageCitation.created_at.asc())
        )
        return list(db.scalars(stmt).all())

    @staticmethod
    def delete_user_conversation(
        db: Session,
        *,
        conversation_id: uuid.UUID | str,
        user_id: uuid.UUID | str,
    ) -> None:
        uid = _require_uuid(user_id)
        try:
            conversation = ConversationService.get_user_conversation(
                db,
                conversation_id=conversation_id,
                user_id=uid,
            )
            db.delete(conversation)
            db.commit()
        except Exception:
            db.rollback()
            raise

