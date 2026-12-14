import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import update

from app.api.deps import require_admin as deps_require_admin
from app.api.v1.endpoints import legal_provisions as legal_provisions_endpoint
from app.db.session import get_db
from app.models.user import VALID_USER_ROLES, User


def _provision_payload(*, provision_number: str = "Article 21") -> dict[str, str]:
    return {
        "law_name": "Constitution of India",
        "provision_number": provision_number,
        "title": "Protection of life and personal liberty",
        "provision_type": "Article",
        "legal_text": (
            "No person shall be deprived of his life or personal liberty "
            "except according to procedure established by law."
        ),
    }


def _set_user_state(email: str, *, role: str | None = None, is_active: bool | None = None) -> None:
    db_gen = app_get_db_session()
    db = next(db_gen)
    try:
        values: dict[str, object] = {}
        if role is not None:
            values["role"] = role
        if is_active is not None:
            values["is_active"] = is_active
        if values:
            db.execute(update(User).where(User.email == email.lower()).values(**values))
            db.commit()
    finally:
        next(db_gen, None)


def app_get_db_session():
    from app.main import app

    return app.dependency_overrides[get_db]()


def _register_and_login(
    client,
    *,
    email: str,
    role: str = "user",
    deactivate_after_login: bool = False,
) -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Test Legal User",
            "email": email,
            "password": "Password123!",
        },
    )
    assert reg.status_code == 201

    if role != "user":
        _set_user_state(email, role=role)

    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    if deactivate_after_login:
        _set_user_state(email, is_active=False)

    return headers


def test_valid_user_roles_constant_and_require_admin_compatibility() -> None:
    assert VALID_USER_ROLES == frozenset({"user", "admin"})
    assert legal_provisions_endpoint.require_admin is deps_require_admin

    admin_user = User(
        full_name="Admin User",
        email="admin@example.com",
        hashed_password="hashed",
        role="admin",
    )
    assert deps_require_admin(admin_user) is admin_user

    non_admin = User(
        full_name="Normal User",
        email="normal@example.com",
        hashed_password="hashed",
        role="user",
    )
    with pytest.raises(HTTPException) as exc_info:
        deps_require_admin(non_admin)
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == "Admin access required"


def test_legal_provisions_endpoints_require_authentication(client) -> None:
    missing_id = uuid.uuid4()

    assert client.post("/api/v1/legal-provisions/", json=_provision_payload()).status_code == 401
    assert client.get("/api/v1/legal-provisions/").status_code == 401
    assert client.get(f"/api/v1/legal-provisions/{missing_id}").status_code == 401
    assert (
        client.put(
            f"/api/v1/legal-provisions/{missing_id}",
            json={"title": "Updated provision title"},
        ).status_code
        == 401
    )
    assert client.delete(f"/api/v1/legal-provisions/{missing_id}").status_code == 401


def _assert_provision_state_unchanged(
    client,
    *,
    headers: dict[str, str],
    expected_id: str,
    expected_title: str,
    expected_legal_text: str,
    forbidden_provision_number: str,
) -> None:
    list_resp = client.get("/api/v1/legal-provisions/", headers=headers)
    assert list_resp.status_code == 200
    items = list_resp.json()
    assert [item["id"] for item in items] == [expected_id]
    assert all(item["provision_number"] != forbidden_provision_number for item in items)

    detail_resp = client.get(f"/api/v1/legal-provisions/{expected_id}", headers=headers)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["title"] == expected_title
    assert detail["legal_text"] == expected_legal_text


def test_normal_user_can_read_but_cannot_mutate_legal_provisions(client) -> None:
    admin_headers = _register_and_login(client, email="admin-seed@example.com", role="admin")
    user_headers = _register_and_login(client, email="reader-user@example.com", role="user")

    payload = _provision_payload()
    created = client.post(
        "/api/v1/legal-provisions/",
        json=payload,
        headers=admin_headers,
    )
    assert created.status_code == 201
    provision_id = created.json()["id"]

    list_resp = client.get("/api/v1/legal-provisions/", headers=user_headers)
    assert list_resp.status_code == 200
    assert any(item["id"] == provision_id for item in list_resp.json())

    detail_resp = client.get(f"/api/v1/legal-provisions/{provision_id}", headers=user_headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["provision_number"] == "Article 21"

    create_resp = client.post(
        "/api/v1/legal-provisions/",
        json=_provision_payload(provision_number="Article 14"),
        headers=user_headers,
    )
    assert create_resp.status_code == 403
    assert create_resp.json()["detail"] == "Admin access required"
    _assert_provision_state_unchanged(
        client,
        headers=admin_headers,
        expected_id=provision_id,
        expected_title=payload["title"],
        expected_legal_text=payload["legal_text"],
        forbidden_provision_number="Article 14",
    )

    update_resp = client.put(
        f"/api/v1/legal-provisions/{provision_id}",
        json={"title": "Unauthorized update"},
        headers=user_headers,
    )
    assert update_resp.status_code == 403
    assert update_resp.json()["detail"] == "Admin access required"
    _assert_provision_state_unchanged(
        client,
        headers=admin_headers,
        expected_id=provision_id,
        expected_title=payload["title"],
        expected_legal_text=payload["legal_text"],
        forbidden_provision_number="Article 14",
    )

    delete_resp = client.delete(f"/api/v1/legal-provisions/{provision_id}", headers=user_headers)
    assert delete_resp.status_code == 403
    assert delete_resp.json()["detail"] == "Admin access required"
    _assert_provision_state_unchanged(
        client,
        headers=admin_headers,
        expected_id=provision_id,
        expected_title=payload["title"],
        expected_legal_text=payload["legal_text"],
        forbidden_provision_number="Article 14",
    )


@pytest.mark.parametrize("bad_role", ["", "   ", "ADMIN", "moderator", "superadmin"])
def test_malformed_or_unsupported_roles_cannot_mutate_legal_provisions(
    client,
    bad_role: str,
) -> None:
    admin_headers = _register_and_login(client, email="admin-owner@example.com", role="admin")
    payload = _provision_payload()
    created = client.post(
        "/api/v1/legal-provisions/",
        json=payload,
        headers=admin_headers,
    )
    assert created.status_code == 201
    provision_id = created.json()["id"]

    bad_headers = _register_and_login(
        client,
        email=f"bad-role-{uuid.uuid4().hex[:8]}@example.com",
        role=bad_role,
    )

    for response in (
        client.post(
            "/api/v1/legal-provisions/",
            json=_provision_payload(provision_number="Article 19"),
            headers=bad_headers,
        ),
        client.put(
            f"/api/v1/legal-provisions/{provision_id}",
            json={"title": "Blocked mutation"},
            headers=bad_headers,
        ),
        client.delete(f"/api/v1/legal-provisions/{provision_id}", headers=bad_headers),
    ):
        assert response.status_code == 403
        assert response.json()["detail"] == "Admin access required"
        _assert_provision_state_unchanged(
            client,
            headers=admin_headers,
            expected_id=provision_id,
            expected_title=payload["title"],
            expected_legal_text=payload["legal_text"],
            forbidden_provision_number="Article 19",
        )


def test_active_admin_crud_lifecycle_and_inactive_admin_rejection(client) -> None:
    admin_headers = _register_and_login(client, email="active-admin@example.com", role="admin")

    created = client.post(
        "/api/v1/legal-provisions/",
        json=_provision_payload(),
        headers=admin_headers,
    )
    assert created.status_code == 201
    provision_id = created.json()["id"]

    fetched = client.get(f"/api/v1/legal-provisions/{provision_id}", headers=admin_headers)
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Protection of life and personal liberty"

    updated = client.put(
        f"/api/v1/legal-provisions/{provision_id}",
        json={
            "title": "Right to life and personal liberty",
            "legal_text": "Article 21 protects life and personal liberty unless procedure is established by law.",
        },
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Right to life and personal liberty"

    deleted = client.delete(f"/api/v1/legal-provisions/{provision_id}", headers=admin_headers)
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "Legal provision deleted successfully"

    missing_id = uuid.uuid4()
    assert client.get(f"/api/v1/legal-provisions/{provision_id}", headers=admin_headers).status_code == 404
    assert (
        client.put(
            f"/api/v1/legal-provisions/{missing_id}",
            json={"title": "Missing target"},
            headers=admin_headers,
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/legal-provisions/{missing_id}", headers=admin_headers).status_code == 404

    seeded_payload = _provision_payload(provision_number="Article 22")
    seeded = client.post(
        "/api/v1/legal-provisions/",
        json=seeded_payload,
        headers=admin_headers,
    )
    assert seeded.status_code == 201
    existing_id = seeded.json()["id"]

    inactive_admin_headers = _register_and_login(
        client,
        email="inactive-admin@example.com",
        role="admin",
        deactivate_after_login=True,
    )
    for response in (
        client.post(
            "/api/v1/legal-provisions/",
            json=_provision_payload(provision_number="Article 32"),
            headers=inactive_admin_headers,
        ),
        client.put(
            f"/api/v1/legal-provisions/{existing_id}",
            json={"title": "Inactive admin update"},
            headers=inactive_admin_headers,
        ),
        client.delete(f"/api/v1/legal-provisions/{existing_id}", headers=inactive_admin_headers),
    ):
        assert response.status_code == 403
        assert response.json()["detail"] == "Account is inactive"
        _assert_provision_state_unchanged(
            client,
            headers=admin_headers,
            expected_id=existing_id,
            expected_title=seeded_payload["title"],
            expected_legal_text=seeded_payload["legal_text"],
            forbidden_provision_number="Article 32",
        )
