
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.models.legal_provision import LegalProvision
from app.schemas.legal_provisions import (
    LegalProvisionCreate,
    LegalProvisionUpdate,
    LegalProvisionResponse,
)

router = APIRouter(
    prefix="/legal-provisions",
    tags=["Legal Knowledge"]
)

# Admin authorization
def require_admin(current_user: User):
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )

# 1. Add a legal provision (Admin only)
@router.post(
    "/",
    response_model=LegalProvisionResponse,
    status_code=status.HTTP_201_CREATED
)
def create_legal_provision(
    provision_data: LegalProvisionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    require_admin(current_user)

    data = provision_data.model_dump()

    if data["source_url"] is not None:
        data["source_url"] = str(data["source_url"])

    provision = LegalProvision(**data)

    db.add(provision)
    db.commit()
    db.refresh(provision)

    return provision

# 2. Get all legal provisions
@router.get("/", response_model=list[LegalProvisionResponse])
def get_legal_provisions(
    law_name: str | None = None,
    provision_type: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = select(LegalProvision)

    if law_name:
        query = query.where(
            LegalProvision.law_name.ilike(f"%{law_name}%")
        )

    if provision_type:
        query = query.where(
            LegalProvision.provision_type.ilike(provision_type)
        )

    return db.scalars(
        query.order_by(LegalProvision.law_name,
                       LegalProvision.provision_number)
    ).all()

# 3. Get a specific legal provision
@router.get("/{provision_id}", response_model=LegalProvisionResponse)
def get_legal_provision(
    provision_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    provision = db.get(LegalProvision, provision_id)

    if provision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legal provision not found"
        )

    return provision

# 4. Update a legal provision (Admin only)
@router.put("/{provision_id}", response_model=LegalProvisionResponse)
def update_legal_provision(
    provision_id: UUID,
    provision_data: LegalProvisionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    require_admin(current_user)

    provision = db.get(LegalProvision, provision_id)

    if provision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legal provision not found"
        )

    update_data = provision_data.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        if field == "source_url" and value is not None:
            value = str(value)

        setattr(provision, field, value)

    db.commit()
    db.refresh(provision)

    return provision

# 5. Delete a legal provision (Admin only)
@router.delete("/{provision_id}")
def delete_legal_provision(
    provision_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    require_admin(current_user)

    provision = db.get(LegalProvision, provision_id)

    if provision is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Legal provision not found"
        )

    db.delete(provision)
    db.commit()

    return {"message": "Legal provision deleted successfully"}