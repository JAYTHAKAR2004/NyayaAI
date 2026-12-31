
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.jwt import decode_access_token
from app.db.session import get_db
from app.models.user import VALID_USER_ROLES, User


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
) -> User:

    # Check whether token is provided
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    try:
        # Decode and validate JWT (requires exp and valid UUID sub + integer ver claim)
        payload = decode_access_token(credentials.credentials)

        # Extract user ID and token version
        user_id = UUID(payload["sub"])
        token_version = payload.get("ver")
        if not isinstance(token_version, int) or isinstance(token_version, bool):
            raise ValueError("Missing or invalid token version")

    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # Find user in database
    user = db.scalar(
        select(User).where(User.id == user_id)
    )

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive"
        )

    if token_version != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Ensure the authenticated active user holds a valid admin role."""
    if (
        not isinstance(current_user.role, str)
        or current_user.role not in VALID_USER_ROLES
        or current_user.role != "admin"
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return current_user


async def enforce_password_change_user_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> User:
    """Enforce secondary per-user rate limit only after full authentication succeeds."""
    limiter = getattr(request.state, "_rate_limiter", None)
    if limiter is not None:
        await limiter.enforce_authenticated_user_limit(f"pw-user:{current_user.id}")
    return current_user


async def enforce_retrieval_answer_user_rate_limit(
    request: Request,
    current_user: User = Depends(get_current_user),
) -> User:
    """Enforce secondary per-user rate limit on unified legal answer requests post-auth."""
    limiter = getattr(request.state, "_rate_limiter", None)
    if limiter is not None:
        await limiter.enforce_authenticated_user_limit(f"ans-user:{current_user.id}")
    return current_user
