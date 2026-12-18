
import os

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Set test environment and isolate offline unit tests from local .env Redis settings
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("RATE_LIMIT_BACKEND", "memory")
os.environ.setdefault("REDIS_URL", "")

from app.main import app
from app.db.base import Base
from app.db.session import get_db
from app import models as _models  # noqa: F401  -- registers all SQLAlchemy models on Base.metadata


@pytest.fixture
def client():
    # Create an isolated in-memory SQLite database
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine,
    )

    # Create database tables
    Base.metadata.create_all(bind=engine)

    # Replace the real database dependency
    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    # Clean up after testing
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
