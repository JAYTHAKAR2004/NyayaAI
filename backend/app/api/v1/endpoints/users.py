
from datetime import datetime, timezone

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    status
)

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import enforce_password_change_user_rate_limit, get_current_user
from app.db.session import get_db
from app.core.security import hash_password, normalize_email, verify_password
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

    # Update email if provided (normalized for case-insensitive uniqueness)
    if user_data.email is not None:

        new_email = normalize_email(str(user_data.email))

        existing_user = db.scalar(
            select(User).where(
                func.lower(User.email) == new_email,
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
    current_user: User = Depends(enforce_password_change_user_rate_limit),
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

    expected_old_hash = current_user.hashed_password
    new_hash = hash_password(password_data.new_password)

    # Atomically update password and increment token_version only if hash has not
    # changed concurrently, invalidating all previously issued tokens cleanly.
    try:
        result = db.execute(
            update(User)
            .where(
                User.id == current_user.id,
                User.hashed_password == expected_old_hash,
            )
            .values(
                hashed_password=new_hash,
                token_version=User.token_version + 1,
                updated_at=datetime.now(timezone.utc),
            )
        )
        if result.rowcount != 1:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Password changed concurrently; please re-authenticate."
            )
        db.commit()
        db.refresh(current_user)

    except HTTPException:
        raise
    except Exception:
        db.rollback()
        raise

    return {
        "message": "Password changed successfully"
    }