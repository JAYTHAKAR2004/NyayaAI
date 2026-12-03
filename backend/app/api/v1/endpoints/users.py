
from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status
)

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.core.security import verify_password, hash_password
from app.models.user import User
from app.schemas.auth import UserResponse
from app.schemas.users import UserUpdate, ChangePassword

router = APIRouter(prefix="/users", tags=["Users"])

# =====================================
# 1. GET CURRENT USER PROFILE
# =====================================

@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: User = Depends(get_current_user)
):
    return current_user

# =====================================
# 2. UPDATE CURRENT USER PROFILE
# =====================================

@router.put("/me", response_model=UserResponse)
def update_my_profile(
    user_data: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # Update full name if provided
    if user_data.full_name is not None:
        current_user.full_name = user_data.full_name

    # Update email if provided
    if user_data.email is not None:

        new_email = str(user_data.email)

        existing_user = db.scalar(
            select(User).where(
                User.email == new_email,
                User.id != current_user.id
            )
        )

        if existing_user:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Email already registered"
            )

        current_user.email = new_email

    try:
        db.commit()
        db.refresh(current_user)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered"
        )

    return current_user

# =====================================
# 3. CHANGE CURRENT USER PASSWORD
# =====================================

@router.put("/me/change-password")
def change_password(
    password_data: ChangePassword,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    # Verify current password
    if not verify_password(
        password_data.current_password,
        current_user.hashed_password
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect"
        )

    # Hash the new password
    current_user.hashed_password = hash_password(
        password_data.new_password
    )

    # Save updated password
    try:
        db.commit()
        db.refresh(current_user)

    except Exception:
        db.rollback()
        raise

    return {
        "message": "Password changed successfully"
    }