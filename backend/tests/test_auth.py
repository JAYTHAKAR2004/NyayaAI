
import uuid
from datetime import datetime, timedelta, timezone

import jwt as pyjwt
from sqlalchemy import select, update

from app.core.config import settings
from app.core.jwt import decode_access_token
from app.core.security import hash_password
from app.core.security import verify_password as real_verify_password
from app.db.session import get_db
from app.main import app
from app.models.user import User


def register_user(client):
    return client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Jay Thakar",
            "email": "jay.test@example.com",
            "password": "StrongPass@123",
        },
    )


def login_user(client):
    return client.post(
        "/api/v1/auth/login",
        json={
            "email": "jay.test@example.com",
            "password": "StrongPass@123",
        },
    )


# 1. Successful registration
def test_register(client):
    response = register_user(client)

    assert response.status_code == 201
    assert response.json()["email"] == "jay.test@example.com"
    assert "hashed_password" not in response.json()


# 2. Duplicate email registration
def test_duplicate_register(client):
    register_user(client)

    response = register_user(client)

    assert response.status_code == 409


# 3. Successful login
def test_login(client):
    register_user(client)

    response = login_user(client)

    assert response.status_code == 200
    assert "access_token" in response.json()
    assert response.json()["token_type"] == "bearer"


# 4. Incorrect password
def test_wrong_password(client):
    register_user(client)

    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "jay.test@example.com",
            "password": "WrongPassword123",
        },
    )

    assert response.status_code == 401


# 5. Access profile using valid JWT
def test_get_profile(client):
    register_user(client)

    login_response = login_user(client)
    token = login_response.json()["access_token"]

    response = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "jay.test@example.com"


# 6. Access profile without JWT
def test_profile_without_token(client):
    response = client.get("/api/v1/users/me")

    assert response.status_code == 401


# 7. Access profile with invalid JWT
def test_profile_with_invalid_token(client):
    response = client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401


def test_email_normalization_duplicate_prevention_and_profile_update(client):
    """Emails normalize consistently on register, login, and profile updates."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Mixed Case User",
            "email": "  Mixed.User@Example.COM  ",
            "password": "StrongPass@123",
        },
    )
    assert reg.status_code == 201
    assert reg.json()["email"] == "mixed.user@example.com"

    # Case-variant duplicate registration rejected with 409
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Duplicate Attempt",
            "email": "MIXED.USER@example.com",
            "password": "AnotherPass@123",
        },
    )
    assert dup.status_code == 409

    # Login succeeds with arbitrary email casing
    login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "  mIxEd.UsEr@eXaMpLe.CoM ",
            "password": "StrongPass@123",
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Register second user to verify case-insensitive update conflict check
    other_reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Other User",
            "email": "other.person@example.com",
            "password": "StrongPass@123",
        },
    )
    assert other_reg.status_code == 201

    conflict_update = client.put(
        "/api/v1/users/me",
        headers=headers,
        json={"email": "OTHER.PERSON@EXAMPLE.COM"},
    )
    assert conflict_update.status_code == 409

    # Valid profile email update normalizes before storing
    ok_update = client.put(
        "/api/v1/users/me",
        headers=headers,
        json={"email": "  New.Canonical@Example.COM "},
    )
    assert ok_update.status_code == 200
    assert ok_update.json()["email"] == "new.canonical@example.com"


def test_role_and_status_escalation_attempts_blocked(client):
    """Normal users cannot elevate role or alter is_active via register or profile update."""
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Escalation Tester",
            "email": "escalate@example.com",
            "password": "StrongPass@123",
            "role": "admin",
            "is_active": False,
        },
    )
    assert reg.status_code == 201
    assert reg.json()["role"] == "user"
    assert reg.json()["is_active"] is True

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "escalate@example.com", "password": "StrongPass@123"},
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    upd = client.put(
        "/api/v1/users/me",
        headers=headers,
        json={
            "full_name": "Updated Tester",
            "role": "admin",
            "is_active": False,
        },
    )
    assert upd.status_code == 200
    assert upd.json()["full_name"] == "Updated Tester"
    assert upd.json()["role"] == "user"
    assert upd.json()["is_active"] is True

    # Confirm non-admin still blocked from admin-only legal-provisions mutation
    admin_attempt = client.post(
        "/api/v1/legal-provisions/",
        headers=headers,
        json={
            "law_name": "BNS",
            "provision_number": "1",
            "title": "Title",
            "provision_type": "section",
            "legal_text": "Some statutory legal text here.",
        },
    )
    assert admin_attempt.status_code == 403


def test_jwt_required_claims_expiry_subject_and_algorithm_enforcement(client):
    """Missing exp/sub/ver, expired tokens, invalid UUID subjects, and alg mismatches fail."""
    register_user(client)
    token = login_user(client).json()["access_token"]
    valid_payload = decode_access_token(token)
    user_id = valid_payload["sub"]
    assert "iat" in valid_payload
    assert valid_payload["ver"] == 1

    future_exp = datetime.now(timezone.utc) + timedelta(minutes=15)
    past_exp = datetime.now(timezone.utc) - timedelta(minutes=5)

    bad_tokens = [
        # Missing exp
        pyjwt.encode({"sub": user_id, "ver": 1}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
        # Missing sub
        pyjwt.encode({"exp": future_exp, "ver": 1}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
        # Non-UUID sub
        pyjwt.encode({"sub": "not-a-uuid", "exp": future_exp, "ver": 1}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
        # Missing ver
        pyjwt.encode({"sub": user_id, "exp": future_exp}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
        # Boolean ver (must not equal int 1)
        pyjwt.encode({"sub": user_id, "exp": future_exp, "ver": True}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
        # Expired token
        pyjwt.encode({"sub": user_id, "exp": past_exp, "ver": 1}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
        # Algorithm mismatch (HS384 signed when HS256 configured)
        pyjwt.encode({"sub": user_id, "exp": future_exp, "ver": 1}, settings.JWT_SECRET_KEY, algorithm="HS384"),
        # Unknown non-existent user UUID
        pyjwt.encode({"sub": str(uuid.uuid4()), "exp": future_exp, "ver": 1}, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM),
    ]

    for bad_token in bad_tokens:
        resp = client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {bad_token}"})
        assert resp.status_code == 401

    # Explicitly verify alg=none unsigned token is rejected
    none_token = pyjwt.encode({"sub": user_id, "exp": int(future_exp.timestamp()), "ver": 1}, None, algorithm=None)
    assert client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {none_token}"}).status_code == 401


def test_password_change_invalidates_prior_tokens_and_allows_new_login(client):
    """Changing password atomically increments token_version and revokes old JWTs."""
    register_user(client)
    old_token = login_user(client).json()["access_token"]
    old_headers = {"Authorization": f"Bearer {old_token}"}

    # Verify old token works prior to password change
    assert client.get("/api/v1/users/me", headers=old_headers).status_code == 200

    pw_resp = client.put(
        "/api/v1/users/me/change-password",
        headers=old_headers,
        json={
            "current_password": "StrongPass@123",
            "new_password": "NewStrongPass@456",
        },
    )
    assert pw_resp.status_code == 200
    assert pw_resp.json()["message"] == "Password changed successfully"

    # Previously issued JWT is now rejected
    assert client.get("/api/v1/users/me", headers=old_headers).status_code == 401

    # Old password no longer logs in
    old_login = client.post(
        "/api/v1/auth/login",
        json={"email": "jay.test@example.com", "password": "StrongPass@123"},
    )
    assert old_login.status_code == 401

    # New password login issues a working JWT with bumped token_version
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "jay.test@example.com", "password": "NewStrongPass@456"},
    )
    assert new_login.status_code == 200
    new_token = new_login.json()["access_token"]
    assert decode_access_token(new_token)["ver"] == 2
    assert (
        client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {new_token}"}).status_code
        == 200
    )


def test_logout_revokes_previous_jwt_while_new_login_succeeds(client):
    """POST /api/v1/auth/logout bumps token_version so prior JWTs cannot access protected routes."""
    register_user(client)
    first_token = login_user(client).json()["access_token"]
    first_headers = {"Authorization": f"Bearer {first_token}"}

    logout_resp = client.post("/api/v1/auth/logout", headers=first_headers)
    assert logout_resp.status_code == 200

    # Prior token rejected on /users/me and even on another /auth/logout
    assert client.get("/api/v1/users/me", headers=first_headers).status_code == 401
    assert client.post("/api/v1/auth/logout", headers=first_headers).status_code == 401

    # Subsequent login issues a valid token with updated version
    second_token = login_user(client).json()["access_token"]
    assert decode_access_token(second_token)["ver"] == 2
    assert (
        client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {second_token}"}).status_code
        == 200
    )


def test_concurrent_password_change_conflict_preserves_version_and_winner_hash(client, monkeypatch):
    """If another request rotates the password mid-flight, conditional UPDATE returns 409 safely."""
    register_user(client)
    token = login_user(client).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    user_id = uuid.UUID(decode_access_token(token)["sub"])

    concurrent_committed = False

    def _verify_and_simulate_concurrent_change(plain_pw: str, hashed_pw: str) -> bool:
        nonlocal concurrent_committed
        ok = real_verify_password(plain_pw, hashed_pw)
        if ok and not concurrent_committed:
            concurrent_committed = True
            gen = app.dependency_overrides[get_db]()
            other_db = next(gen)
            try:
                other_db.execute(
                    update(User)
                    .where(User.id == user_id)
                    .values(
                        hashed_password=hash_password("ConcurrentWinner@789"),
                        token_version=User.token_version + 1,
                    )
                )
                other_db.commit()
            finally:
                next(gen, None)
        return ok

    monkeypatch.setattr(
        "app.api.v1.endpoints.users.verify_password",
        _verify_and_simulate_concurrent_change,
    )

    resp = client.put(
        "/api/v1/users/me/change-password",
        headers=headers,
        json={
            "current_password": "StrongPass@123",
            "new_password": "LostRacePassword@999",
        },
    )
    assert resp.status_code == 409
    assert "concurrently" in resp.json()["detail"].lower()

    # Verify DB retained winner password & token_version == 2 (not bumped to 3 or overwritten)
    gen = app.dependency_overrides[get_db]()
    check_db = next(gen)
    try:
        user_row = check_db.scalar(select(User).where(User.id == user_id))
        assert user_row is not None
        assert user_row.token_version == 2
    finally:
        next(gen, None)

    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "jay.test@example.com", "password": "LostRacePassword@999"},
        ).status_code
        == 401
    )
    winner_login = client.post(
        "/api/v1/auth/login",
        json={"email": "jay.test@example.com", "password": "ConcurrentWinner@789"},
    )
    assert winner_login.status_code == 200
    assert decode_access_token(winner_login.json()["access_token"])["ver"] == 2
