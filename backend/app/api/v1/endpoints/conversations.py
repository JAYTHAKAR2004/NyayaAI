"""Authenticated unified conversation management API (M2-11).

Reuses the existing PostgreSQL ``conversations``, ``messages``, and
``message_citations`` tables via ``ConversationService`` without duplicating
tables or trusting client-provided user identifiers.
"""

from __future__ import annotations

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.conversation import Message
from app.models.user import User
from app.schemas.conversations import (
    ConversationCreateRequest,
    ConversationModule,
    ConversationUpdateRequest,
    PersistedCitationOut,
    PersistedMessageOut,
    UnifiedConversationDetailOut,
    UnifiedConversationListResponse,
    UnifiedConversationSummaryOut,
)
from app.services.conversation_service import (
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    ConversationService,
    ConversationValidationError,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/conversations", tags=["Conversations"])


def _handle_conversation_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ConversationNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    if isinstance(exc, ConversationAccessDeniedError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    if isinstance(exc, (ConversationValidationError, ValueError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    logger.error("Unexpected conversation error", extra={"error_type": type(exc).__name__})
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected error occurred while managing conversations.",
    )


def _to_summary(conv, msg_count: int) -> UnifiedConversationSummaryOut:
    return UnifiedConversationSummaryOut(
        id=conv.id,
        module=conv.module,
        title=conv.title,
        language=conv.language,
        linked_complaint_id=conv.linked_complaint_id,
        message_count=msg_count,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.post("", response_model=UnifiedConversationSummaryOut, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UnifiedConversationSummaryOut:
    """Create a new user-owned conversation."""
    try:
        conv = ConversationService.create_conversation(
            db,
            user_id=current_user.id,
            module=payload.module,
            title=payload.title,
            language=payload.language,
            linked_complaint_id=payload.linked_complaint_id,
        )
    except (ConversationNotFoundError, ConversationAccessDeniedError, ConversationValidationError, ValueError) as exc:
        raise _handle_conversation_error(exc) from exc
    logger.info(
        "Conversation created",
        extra={"conversation_id": str(conv.id), "user_id": str(current_user.id), "module": conv.module},
    )
    return _to_summary(conv, 0)


@router.get("", response_model=UnifiedConversationListResponse)
def list_conversations(
    module: ConversationModule | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UnifiedConversationListResponse:
    """List authenticated user's conversations with aggregate message counts."""
    try:
        rows, total = ConversationService.list_user_conversations_with_counts(
            db,
            user_id=current_user.id,
            module=module,
            limit=limit,
            offset=offset,
        )
    except (ConversationValidationError, ValueError) as exc:
        raise _handle_conversation_error(exc) from exc

    return UnifiedConversationListResponse(
        items=[_to_summary(conv, count) for conv, count in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{conversation_id}", response_model=UnifiedConversationDetailOut)
def get_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UnifiedConversationDetailOut:
    """Fetch a single user-owned conversation including ordered messages and citations."""
    try:
        conv = ConversationService.get_user_conversation(
            db,
            conversation_id=conversation_id,
            user_id=current_user.id,
            load_messages=True,
        )
    except (ConversationNotFoundError, ConversationAccessDeniedError, ConversationValidationError, ValueError) as exc:
        raise _handle_conversation_error(exc) from exc

    messages = [
        PersistedMessageOut(
            id=msg.id,
            role=msg.role,
            content=msg.content,
            stage=msg.stage,
            is_emergency=msg.is_emergency,
            metadata_json=msg.metadata_json,
            citations=[PersistedCitationOut.model_validate(c) for c in msg.citations],
            created_at=msg.created_at,
        )
        for msg in conv.messages
    ]
    return UnifiedConversationDetailOut(
        id=conv.id,
        module=conv.module,
        title=conv.title,
        language=conv.language,
        linked_complaint_id=conv.linked_complaint_id,
        message_count=len(messages),
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=messages,
    )


@router.patch("/{conversation_id}", response_model=UnifiedConversationSummaryOut)
def rename_conversation(
    conversation_id: UUID,
    payload: ConversationUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UnifiedConversationSummaryOut:
    """Rename a user-owned conversation."""
    try:
        conv = ConversationService.rename_user_conversation(
            db,
            conversation_id=conversation_id,
            user_id=current_user.id,
            title=payload.title,
        )
        msg_count = int(
            db.scalar(
                select(func.count(Message.id)).where(
                    Message.conversation_id == conv.id,
                    Message.user_id == current_user.id,
                )
            )
            or 0
        )
    except (ConversationNotFoundError, ConversationAccessDeniedError, ConversationValidationError, ValueError) as exc:
        raise _handle_conversation_error(exc) from exc

    return _to_summary(conv, msg_count)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Delete a user-owned conversation and cascade-remove its messages and citations."""
    try:
        ConversationService.delete_user_conversation(
            db,
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
    except (ConversationNotFoundError, ConversationAccessDeniedError, ConversationValidationError, ValueError) as exc:
        raise _handle_conversation_error(exc) from exc
    logger.info(
        "Conversation deleted",
        extra={"conversation_id": str(conversation_id), "user_id": str(current_user.id)},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
