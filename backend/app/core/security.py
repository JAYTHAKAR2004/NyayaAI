
from pwdlib import PasswordHash

# Create password hashing instance
password_hash = PasswordHash.recommended()


def normalize_email(email: str) -> str:
    """Normalize an email address consistently for lookup, storage, and uniqueness."""
    return (email or "").strip().lower()


def hash_password(password: str) -> str:
    """Convert plain password into a secure hash."""
    return password_hash.hash(password)


def verify_password(
    plain_password: str,
    hashed_password: str
) -> bool:
    """Verify password against its stored hash."""
    return password_hash.verify(
        plain_password,
        hashed_password
    )
