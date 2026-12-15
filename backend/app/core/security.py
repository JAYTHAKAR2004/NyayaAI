
from functools import lru_cache
import secrets

from pwdlib import PasswordHash
from pwdlib.exceptions import PwdlibError

# Create password hashing instance
password_hash = PasswordHash.recommended()


def normalize_email(email: str) -> str:
    """Normalize an email address consistently for lookup, storage, and uniqueness."""
    return (email or "").strip().lower()


def hash_password(password: str) -> str:
    """Convert plain password into a secure hash."""
    return password_hash.hash(password)


@lru_cache(maxsize=1)
def get_dummy_password_hash() -> str:
    """Generate and cache a single dummy Argon2 hash matching real password config."""
    return hash_password(secrets.token_urlsafe(32))


def verify_password(
    plain_password: str,
    hashed_password: str
) -> bool:
    """Verify password against its stored hash, failing closed on malformed hashes."""
    if (
        not isinstance(plain_password, str)
        or not isinstance(hashed_password, str)
        or not hashed_password
    ):
        return False
    try:
        return password_hash.verify(
            plain_password,
            hashed_password
        )
    except (PwdlibError, ValueError, TypeError):
        return False
