
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.schemas.auth import (
    UserLogin,
    TokenResponse,
    UserRegister,
    UserResponse,
)
from app.core.security import (
    get_dummy_password_hash,
    hash_password,
    normalize_email,
    verify_password,
)
from app.core.jwt import create_access_token
from app.db.session import get_db
from app.models.user import User


router = APIRouter(prefix="/auth", tags=["Authentication"])


# =====================================
# 1. USER REGISTRATION API
# =====================================

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register_user(
    user_data: UserRegister,
    db: Session = Depends(get_db)
):
    normalized_email = normalize_email(str(user_data.email))
    existing_user = db.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered"
        )

    hashed_password = hash_password(user_data.password)

    new_user = User(
        full_name=user_data.full_name,
        email=normalized_email,
        hashed_password=hashed_password
    )

    try:
        db.add(new_user)
        db.commit()
        db.refresh(new_user)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered"
        )

    return new_user


# =====================================
# 2. USER LOGIN API
# =====================================

@router.post(
    "/login",
    response_model=TokenResponse
)
def login_user(
    user_data: UserLogin,
    db: Session = Depends(get_db)
):
    # Find user by normalized email
    normalized_email = normalize_email(str(user_data.email))
    user = db.scalar(
        select(User).where(func.lower(User.email) == normalized_email)
    )

    # Always perform Argon2 verification (dummy hash if user is absent) to prevent
    # timing enumeration, and keep login error status/message uniform across failures.
    if user is None:
        verify_password(user_data.password, get_dummy_password_hash())
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    if not verify_password(user_data.password, user.hashed_password) or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password"
        )

    # Generate JWT token bound to current token_version
    access_token = create_access_token(
        str(user.id),
        token_version=user.token_version,
    )

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


# =====================================
# 3. USER LOGOUT / TOKEN REVOCATION API
# =====================================

@router.post("/logout")
def logout_user(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke all previously issued access tokens for the authenticated user."""
    try:
        db.execute(
            update(User)
            .where(User.id == current_user.id)
            .values(
                token_version=User.token_version + 1,
                updated_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return {"message": "Logged out successfully"}
