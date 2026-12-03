
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.models.complaint import Complaint
from app.schemas.complaints import (
    ComplaintCreate,
    ComplaintUpdate,
    ComplaintResponse,
    ComplaintStatusUpdate,
)

router = APIRouter(prefix="/complaints", tags=["Complaints"])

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