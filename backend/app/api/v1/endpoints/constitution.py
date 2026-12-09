
"""FastAPI router for the Indian Constitution AI Tutor (Module B)."""

from __future__ import annotations

import logging
from functools import lru_cache
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.rag.generation.llm_provider import sanitize_error_text
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.v2_vector_retriever import ChromaV2VectorRetrieverAdapter
from app.schemas.constitution import (
    ConstitutionAskRequest,
    ConstitutionAskResponse,
    ConstitutionConversationDetailOut,
    ConstitutionSearchResponse,
    ConversationSummaryOut,
)
from app.services.conversation_service import (
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    ConversationValidationError,
)
from app.services.rag_service import LegalRAGService, RAGServiceError
from app.workflows.constitution.tutor_workflow import ConstitutionTutorWorkflow

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/constitution", tags=["Constitution AI Tutor"])


def _exception_class_chain(exc: BaseException) -> str:
    classes: list[str] = []
    cur: BaseException | None = exc
    while cur is not None and len(classes) < 6:
        classes.append(type(cur).__name__)
        cur = cur.__cause__ or cur.__context__
    return " <- ".join(classes)


@lru_cache
def get_constitution_retriever() -> ConstitutionV2Retriever:
    """Return shared read-only Constitution v2 BM25 + optional vector retriever."""
    vector_adapter = ChromaV2VectorRetrieverAdapter(
        host=settings.CHROMA_HOST,
        port=settings.CHROMA_PORT,
        enabled=settings.RAG_ENABLE_V2_VECTOR_RETRIEVAL,
    )
    return ConstitutionV2Retriever(
        chunks_jsonl_path=settings.CONSTITUTION_V2_CHUNKS_PATH,
        vector_adapter=vector_adapter,
        rrf_constant=settings.RAG_RRF_CONSTANT,
    )


def get_constitution_rag_service(
    retriever: ConstitutionV2Retriever = Depends(get_constitution_retriever),
) -> LegalRAGService:
    """Dependency providing LegalRAGService backed by the shared Constitution retriever."""
    return LegalRAGService(retriever=retriever)


def _handle_domain_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ConversationNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ConversationAccessDeniedError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, (ConversationValidationError, ValueError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, RAGServiceError):
        root_exc: BaseException = exc
        while root_exc.__cause__ is not None:
            root_exc = root_exc.__cause__
        logger.error(
            "Constitution generation failed [chain=%s, root=%s]: %s",
            _exception_class_chain(exc),
            type(root_exc).__name__,
            sanitize_error_text(str(exc), extra_secret=settings.GOOGLE_API_KEY),
        )
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Constitutional answer generation is temporarily unavailable.",
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected error occurred while processing the Constitution request.",
    )


@router.post("/ask", response_model=ConstitutionAskResponse)
def ask_constitution(
    payload: ConstitutionAskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    rag_service: LegalRAGService = Depends(get_constitution_rag_service),
) -> ConstitutionAskResponse:
    """Ask a constitutional question grounded in the Constitution v2 corpus."""
    workflow = ConstitutionTutorWorkflow(rag_service=rag_service)
    try:
        return workflow.ask(
            db,
            user_id=current_user.id,
            question=payload.question,
            conversation_id=payload.conversation_id,
            language=payload.language,
        )
    except (
        ConversationNotFoundError,
        ConversationAccessDeniedError,
        ConversationValidationError,
        ValueError,
        RAGServiceError,
    ) as exc:
        raise _handle_domain_error(exc) from exc


@router.get("/search", response_model=ConstitutionSearchResponse)
def search_constitution_articles(
    q: str = Query(..., min_length=1, max_length=200),
    limit: int = Query(default=10, ge=1, le=25),
    current_user: User = Depends(get_current_user),
    retriever: ConstitutionV2Retriever = Depends(get_constitution_retriever),
) -> ConstitutionSearchResponse:
    """Search indexed Constitutional Articles, Schedules, and Appendices offline."""
    _ = current_user
    clean_query = q.strip()
    if not clean_query:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["query", "q"],
                    "msg": "Search query must contain at least one non-whitespace character.",
                    "type": "value_error",
                }
            ],
        )
    workflow = ConstitutionTutorWorkflow(
        rag_service=LegalRAGService(retriever=retriever),
        retriever=retriever,
    )
    return workflow.search(query=clean_query, limit=limit)


@router.get("/conversations", response_model=list[ConversationSummaryOut])
def list_constitution_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummaryOut]:
    """List Constitution AI Tutor conversations belonging to the authenticated user."""
    return ConstitutionTutorWorkflow.list_conversations(
        db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConstitutionConversationDetailOut,
)
def get_constitution_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConstitutionConversationDetailOut:
    """Fetch a single Constitution conversation and its persisted messages/citations."""
    try:
        return ConstitutionTutorWorkflow.get_conversation_detail(
            db,
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
    except (
        ConversationNotFoundError,
        ConversationAccessDeniedError,
        ConversationValidationError,
    ) as exc:
        raise _handle_domain_error(exc) from exc
