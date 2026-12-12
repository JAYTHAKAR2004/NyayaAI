
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.endpoints.constitution import get_constitution_rag_service
from app.api.v1.endpoints.bns import get_bns_retriever
from app.db.session import get_db
from app.models.user import User
from app.models.complaint import Complaint
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.schemas.complaints import (
    ComplaintChatRequest,
    ComplaintChatResponse,
    ComplaintConversationDetailOut,
    ComplaintCreate,
    ComplaintUpdate,
    ComplaintResponse,
    ComplaintStatusUpdate,
)
from app.schemas.constitution import ConversationSummaryOut
from app.services.bns_rag_service import BNSRAGService
from app.services.conversation_service import (
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    ConversationValidationError,
)
from app.services.rag_service import LegalRAGService, RAGServiceError
from app.workflows.complaint.intake_workflow import ComplaintIntakeWorkflow

router = APIRouter(prefix="/complaints", tags=["Complaints"])


def get_complaint_constitution_rag_service(
    rag_service: LegalRAGService = Depends(get_constitution_rag_service),
) -> LegalRAGService:
    """Dependency providing LegalRAGService (Constitution-backed) for Complaint AI intake."""
    return rag_service


def get_complaint_bns_retriever(
    retriever: BNSRetriever = Depends(get_bns_retriever),
) -> BNSRetriever:
    """Dependency providing BNSRetriever for Complaint AI intake (criminal law queries)."""
    return retriever


def get_complaint_bns_rag_service(
    retriever: BNSRetriever = Depends(get_complaint_bns_retriever),
) -> BNSRAGService:
    """Dependency providing BNSRAGService for Complaint AI intake (criminal law queries)."""
    from app.services.bns_rag_service import BNSRAGService
    return BNSRAGService(retriever=retriever)


def _handle_complaint_ai_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ConversationNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, ConversationAccessDeniedError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, (ConversationValidationError, ValueError)):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, RAGServiceError):
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Complaint AI legal information service is temporarily unavailable.",
        )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected error occurred while processing the complaint chat request.",
    )


@router.post("/chat", response_model=ComplaintChatResponse)
def complaint_chat(
    payload: ComplaintChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    constitution_rag: LegalRAGService = Depends(get_complaint_constitution_rag_service),
    bns_retriever: BNSRetriever = Depends(get_complaint_bns_retriever),
    bns_rag: BNSRAGService = Depends(get_complaint_bns_rag_service),
) -> ComplaintChatResponse:
    """Process a user complaint turn with 112 safety triage, fact extraction, and grounded retrieval."""
    workflow = ComplaintIntakeWorkflow(
        constitution_rag=constitution_rag,
        bns_retriever=bns_retriever,
        bns_rag=bns_rag,
    )
    try:
        return workflow.chat(
            db,
            user_id=current_user.id,
            message=payload.message,
            conversation_id=payload.conversation_id,
            language=payload.language,
            attachment_ids=payload.attachment_ids,
        )
    except (
        ConversationNotFoundError,
        ConversationAccessDeniedError,
        ConversationValidationError,
        ValueError,
        RAGServiceError,
    ) as exc:
        raise _handle_complaint_ai_error(exc) from exc


@router.get("/conversations", response_model=list[ConversationSummaryOut])
def list_complaint_conversations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ConversationSummaryOut]:
    """List Complaint Assistant conversations belonging to the authenticated user."""
    return ComplaintIntakeWorkflow.list_conversations(
        db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ComplaintConversationDetailOut,
)
def get_complaint_conversation(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ComplaintConversationDetailOut:
    """Fetch a single Complaint conversation and persisted case/message history."""
    try:
        return ComplaintIntakeWorkflow.get_conversation_detail(
            db,
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
    except (
        ConversationNotFoundError,
        ConversationAccessDeniedError,
        ConversationValidationError,
    ) as exc:
        raise _handle_complaint_ai_error(exc) from exc

# Helper: fetch a complaint belonging to the logged-in user
def get_user_complaint(
    complaint_id: UUID,
    current_user: User,
    db: Session
):
    complaint = db.scalar(
        select(Complaint).where(
            Complaint.id == complaint_id,
            Complaint.user_id == current_user.id
        )
    )

    if complaint is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Complaint not found"
        )

    return complaint

# 1. Create complaint
@router.post(
    "/",
    response_model=ComplaintResponse,
    status_code=status.HTTP_201_CREATED
)
def create_complaint(
    complaint_data: ComplaintCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    complaint = Complaint(
        **complaint_data.model_dump(),
        user_id=current_user.id
    )

    db.add(complaint)
    db.commit()
    db.refresh(complaint)

    return complaint

# 2. Get all complaints of logged-in user
@router.get("/", response_model=list[ComplaintResponse])
def get_my_complaints(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    complaints = db.scalars(
        select(Complaint)
        .where(Complaint.user_id == current_user.id)
        .order_by(Complaint.created_at.desc())
    ).all()

    return complaints

# 3. Get a specific complaint
@router.get("/{complaint_id}", response_model=ComplaintResponse)
def get_complaint(
    complaint_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    return get_user_complaint(complaint_id, current_user, db)

# 4. Update complaint details
@router.put("/{complaint_id}", response_model=ComplaintResponse)
def update_complaint(
    complaint_id: UUID,
    complaint_data: ComplaintUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    complaint = get_user_complaint(complaint_id, current_user, db)

    update_data = complaint_data.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide at least one field to update"
        )

    for field, value in update_data.items():
        setattr(complaint, field, value)

    db.commit()
    db.refresh(complaint)

    return complaint

# 5. Delete complaint
@router.delete("/{complaint_id}")
def delete_complaint(
    complaint_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    complaint = get_user_complaint(complaint_id, current_user, db)

    db.delete(complaint)
    db.commit()

    return {"message": "Complaint deleted successfully"}

# 6. Update complaint status
@router.patch("/{complaint_id}/status", response_model=ComplaintResponse)
def update_complaint_status(
    complaint_id: UUID,
    status_data: ComplaintStatusUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    complaint = get_user_complaint(complaint_id, current_user, db)

    complaint.status = status_data.status

    db.commit()
    db.refresh(complaint)

    return complaint