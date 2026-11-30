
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
