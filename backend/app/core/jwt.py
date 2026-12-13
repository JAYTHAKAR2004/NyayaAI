
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings

_ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512", "RS256", "ES256"})


def _get_validated_jwt_algorithm() -> str:
    algo = (settings.JWT_ALGORITHM or "").strip()
    if algo not in _ALLOWED_JWT_ALGORITHMS:
        raise RuntimeError(f"Unsupported JWT_ALGORITHM configuration: {algo!r}")
    return algo


def create_access_token(user_id: str, *, token_version: int = 1) -> str:
    """Generate a signed JWT access token with mandatory lifecycle and version claims."""
    algo = _get_validated_jwt_algorithm()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(
        minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )

    payload = {
        "sub": str(user_id),
        "exp": expire,
        "iat": now,
        "ver": int(token_version),
    }

    token = jwt.encode(
        payload,
        settings.JWT_SECRET_KEY,
        algorithm=algo,
    )

    return token


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token, enforcing algorithm and required claims."""
    algo = _get_validated_jwt_algorithm()
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[algo],
        options={"require": ["exp", "sub"]},
    )
    subject = payload.get("sub")
    if not isinstance(subject, str) or not subject.strip():
        raise jwt.InvalidTokenError("Missing or invalid subject claim")

    return payload
