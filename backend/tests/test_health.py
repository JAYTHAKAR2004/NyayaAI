import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.main import app, create_app
from app.db.base import Base
from app.db.session import get_db

client = TestClient(app)


def test_root():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json()["message"] == "Welcome to NyayaAI API"


def test_health():
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_readiness():
    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_readiness_db_unavailable_no_credential_leak(monkeypatch):
    """Readiness endpoint returns generic error without exposing DB credentials or connection details."""
    # Create a broken engine that will fail to connect
    broken_engine = create_engine(
        "postgresql://invalid:invalid@nonexistent:5432/invalid",
        poolclass=StaticPool,
    )
    BrokenSessionLocal = sessionmaker(bind=broken_engine, autocommit=False, autoflush=False)

    def override_get_db():
        db = BrokenSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as test_client:
            response = test_client.get("/api/v1/ready")
            assert response.status_code == 503
            detail = response.json()["detail"]
            # Verify generic error message
            assert detail["status"] == "not_ready"
            assert "dependencies" in detail
            assert detail["dependencies"]["postgresql"]["ready"] is False
            # Verify no credentials or connection details leaked
            detail_str = str(detail)
            assert "invalid" not in detail_str.lower()  # No password/username
            assert "nonexistent" not in detail_str.lower()  # No host
            assert "5432" not in detail_str  # No port
            assert "postgresql://" not in detail_str  # No connection string
    finally:
        app.dependency_overrides.pop(get_db, None)


_VALID_PROD_SECRET = "NyayaAI_Prod_Secret_9f4b8a7c2e1d6034_Key!"


def test_config_rejects_invalid_environment_algorithm_and_blank_secret():
    """CONFIG-01: Invalid ENVIRONMENT, invalid JWT_ALGORITHM, and blank secret fail fast."""
    with pytest.raises(ValidationError, match="ENVIRONMENT"):
        Settings(
            ENVIRONMENT="qa-local",
            JWT_SECRET_KEY="test-secret-only",
            DATABASE_URL="sqlite:///:memory:",
        )

    for bad_algo in ("none", "NONE", "RS512", ""):
        with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
            Settings(
                ENVIRONMENT="development",
                JWT_ALGORITHM=bad_algo,
                JWT_SECRET_KEY="test-secret-only",
                DATABASE_URL="sqlite:///:memory:",
            )

    for blank_secret in ("", "   "):
        with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY=blank_secret,
                DATABASE_URL="sqlite:///:memory:",
            )


def test_config_production_secret_and_cors_validation():
    """CONFIG-01: Production enforces strong JWT secret >= 32 chars and disallows wildcard CORS."""
    # Short secret rejected in production
    with pytest.raises(ValidationError, match="32"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="too-short-secret",
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        )

    # Weak placeholder secrets rejected even when >= 32 characters
    for placeholder in (
        "your-secret-key-change-in-production",
        "test-secret-only-padded-to-32-chars",
        "a" * 40,
    ):
        with pytest.raises(ValidationError, match="weak or placeholder"):
            Settings(
                ENVIRONMENT="production",
                JWT_SECRET_KEY=placeholder,
                DATABASE_URL="sqlite:///:memory:",
                BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
            )

    # Wildcard CORS rejected in production (credentials=True)
    with pytest.raises(ValidationError, match="Wildcard CORS"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=_VALID_PROD_SECRET,
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=["*"],
        )

    # Empty CORS list rejected in production
    with pytest.raises(ValidationError, match="must not be empty"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=_VALID_PROD_SECRET,
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=[],
        )

    # Non-HTTPS CORS origins rejected in production
    for non_https in ("http://nyayaai.example", "ftp://nyayaai.example", "nyayaai.example"):
        with pytest.raises(ValidationError, match="HTTPS"):
            Settings(
                ENVIRONMENT="production",
                JWT_SECRET_KEY=_VALID_PROD_SECRET,
                DATABASE_URL="sqlite:///:memory:",
                BACKEND_CORS_ORIGINS=[non_https],
            )

    # Localhost and loopback IP origins rejected in production (even over HTTPS)
    for loopback_origin in (
        "https://localhost",
        "https://localhost:3000",
        "https://app.localhost",
        "https://127.0.0.1",
        "https://127.0.0.1:3000",
        "https://127.0.1.1",
        "https://[::1]",
        "https://[::ffff:127.0.0.1]",
    ):
        with pytest.raises(ValidationError, match="Loopback CORS"):
            Settings(
                ENVIRONMENT="production",
                JWT_SECRET_KEY=_VALID_PROD_SECRET,
                DATABASE_URL="sqlite:///:memory:",
                BACKEND_CORS_ORIGINS=[loopback_origin],
            )

    # Valid HTTPS production settings accepted cleanly
    prod = Settings(
        ENVIRONMENT="PRODUCTION",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example", "https://app.nyayaai.example:8443"],
    )
    assert prod.ENVIRONMENT == "production"
    assert prod.JWT_ALGORITHM == "HS256"
    assert prod.BACKEND_CORS_ORIGINS == [
        "https://nyayaai.example",
        "https://app.nyayaai.example:8443",
    ]

    # Non-production compatibility preserved (http://localhost:3000, test-secret-only & test env)
    non_prod = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-secret-only",
        DATABASE_URL="sqlite:///:memory:",
    )
    assert non_prod.ENVIRONMENT == "test"
    assert non_prod.JWT_SECRET_KEY == "test-secret-only"
    assert non_prod.BACKEND_CORS_ORIGINS == ["http://localhost:3000"]

    dev_settings = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
    )
    assert dev_settings.BACKEND_CORS_ORIGINS == ["http://localhost:3000"]


def test_production_app_disables_docs_and_preserves_root_and_health():
    """CONFIG-01: /docs, /redoc, /openapi.json disabled in production while / and /health work."""
    prod_settings = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
    )
    prod_app = create_app(prod_settings)

    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/docs").status_code == 404
        assert prod_client.get("/redoc").status_code == 404
        assert prod_client.get("/openapi.json").status_code == 404

        root_res = prod_client.get("/")
        assert root_res.status_code == 200
        assert root_res.json()["message"] == "Welcome to NyayaAI API"
        assert root_res.json()["version"] == prod_settings.APP_VERSION
        assert "documentation" not in root_res.json()

        health_res = prod_client.get("/api/v1/health")
        assert health_res.status_code == 200
        assert health_res.json()["status"] == "healthy"

    # Non-production still exposes OpenAPI/docs cleanly
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    assert client.get("/openapi.json").status_code == 200