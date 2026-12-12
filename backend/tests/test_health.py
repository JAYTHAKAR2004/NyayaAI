from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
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