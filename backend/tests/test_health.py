import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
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


def test_config_redis_rate_limit_validation_and_secret_redaction(monkeypatch):
    """Phase 2B Step 1.1: Validate Redis/worker settings and prevent secret disclosure in errors."""
    # Invalid backend rejected; valid string normalized
    with pytest.raises(ValidationError, match="RATE_LIMIT_BACKEND"):
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="memcached",
        )

    norm_mem = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="  MEMORY  ",
    )
    assert norm_mem.RATE_LIMIT_BACKEND == "memory"
    assert norm_mem.WEB_CONCURRENCY == 1
    assert norm_mem.REDIS_TIMEOUT_SECONDS == 0.5
    assert norm_mem.REDIS_KEY_PREFIX == "nyayaai:{rl}:v1"

    # Missing/blank REDIS_URL rejected when backend is redis
    for blank_url in (None, "", "   ", SecretStr("   ")):
        with pytest.raises(ValidationError, match="REDIS_URL is required"):
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY="dev-secret-only",
                DATABASE_URL="sqlite:///:memory:",
                RATE_LIMIT_BACKEND="redis",
                REDIS_URL=blank_url,
            )

    # Malformed scheme, host, or port (including port 0) rejected without leaking any secrets
    jwt_probe = "JwtSecretLeakProbe88"
    db_probe = "postgresql://dbuser:DbSecretLeak77@db.internal:5432/nyayaai"
    for bad_url in (
        "http://admin:TokXYZ@badhost:6379/0",
        "redis://",
        "redis://:TokXYZ@badhost:0/0",
        "redis://:TokXYZ@badhost:99999/0",
        "not-a-redis-url",
    ):
        with pytest.raises(ValidationError) as exc_info:
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY=jwt_probe,
                DATABASE_URL=db_probe,
                RATE_LIMIT_BACKEND="redis",
                REDIS_URL=bad_url,
            )
        exc = exc_info.value
        for secret in ("TokXYZ", jwt_probe, "DbSecretLeak77"):
            assert secret not in str(exc)
            assert secret not in repr(exc)
            assert secret not in repr(exc.errors())

    # Non-production redis:// accepted cleanly and wrapped in SecretStr
    dev_redis = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="redis://:TokXYZ@nyayaai-redis:6379/0",
    )
    assert dev_redis.RATE_LIMIT_BACKEND == "redis"
    assert isinstance(dev_redis.REDIS_URL, SecretStr)
    assert dev_redis.REDIS_URL.get_secret_value() == "redis://:TokXYZ@nyayaai-redis:6379/0"
    assert "TokXYZ" not in repr(dev_redis)

    # Production redis:// (non-TLS) rejected without leaking short tail credentials, JWT, or DB URL
    with pytest.raises(ValidationError, match="rediss://") as prod_tls_exc:
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=f"{_VALID_PROD_SECRET}_{jwt_probe}",
            DATABASE_URL=db_probe,
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
            RATE_LIMIT_BACKEND="redis",
            REDIS_URL="redis://:TokXYZ@badhost:6379/0",
        )
    prod_err = prod_tls_exc.value
    for secret in ("TokXYZ", jwt_probe, "DbSecretLeak77"):
        assert secret not in str(prod_err)
        assert secret not in repr(prod_err)
        assert secret not in repr(prod_err.errors())

    # Multi-worker production + memory backend rejected (via explicit field AND WEB_CONCURRENCY env var)
    with pytest.raises(ValidationError, match="WEB_CONCURRENCY"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=_VALID_PROD_SECRET,
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
            WEB_CONCURRENCY=4,
            RATE_LIMIT_BACKEND="memory",
        )

    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    with pytest.raises(ValidationError, match="WEB_CONCURRENCY") as env_exc:
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=f"{_VALID_PROD_SECRET}_{jwt_probe}",
            DATABASE_URL=db_probe,
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        )
    for secret in (jwt_probe, "DbSecretLeak77"):
        assert secret not in str(env_exc.value)
        assert secret not in repr(env_exc.value)
        assert secret not in repr(env_exc.value.errors())
    monkeypatch.delenv("WEB_CONCURRENCY")
    monkeypatch.delenv("RATE_LIMIT_BACKEND")

    # Multi-worker production + rediss:// accepted cleanly
    prod_redis = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        WEB_CONCURRENCY=4,
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="rediss://:ProdSecret!@redis.nyayaai.internal:6380/0",
        REDIS_TIMEOUT_SECONDS=0.75,
        REDIS_KEY_PREFIX="nyayaai:{custom_rl}:v2",
    )
    assert prod_redis.WEB_CONCURRENCY == 4
    assert prod_redis.RATE_LIMIT_BACKEND == "redis"
    assert prod_redis.REDIS_KEY_PREFIX == "nyayaai:{custom_rl}:v2"
    assert isinstance(prod_redis.REDIS_URL, SecretStr)
    assert prod_redis.REDIS_URL.get_secret_value() == "rediss://:ProdSecret!@redis.nyayaai.internal:6380/0"
    assert "ProdSecret!" not in repr(prod_redis)

    # Invalid WEB_CONCURRENCY rejected
    for bad_workers in (0, -2, True):
        with pytest.raises(ValidationError, match="WEB_CONCURRENCY"):
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY="dev-secret-only",
                DATABASE_URL="sqlite:///:memory:",
                WEB_CONCURRENCY=bad_workers,
            )

    # Invalid REDIS_TIMEOUT_SECONDS rejected
    for bad_timeout in (0, -0.5, True, float("nan"), float("inf")):
        with pytest.raises(ValidationError, match="REDIS_TIMEOUT_SECONDS"):
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY="dev-secret-only",
                DATABASE_URL="sqlite:///:memory:",
                REDIS_TIMEOUT_SECONDS=bad_timeout,
            )

    # Invalid REDIS_KEY_PREFIX rejected (blank, whitespace, missing or empty Cluster hash tag)
    for bad_prefix in ("", "   ", "nyayaai {rl}", "nyayaai:v1", "nyayaai:{}:v1", "nyayaai:}{:v1"):
        with pytest.raises(ValidationError, match="REDIS_KEY_PREFIX"):
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY="dev-secret-only",
                DATABASE_URL="sqlite:///:memory:",
                REDIS_KEY_PREFIX=bad_prefix,
            )


def test_settings_repr_and_str_hide_secrets_while_preserving_str_interfaces(monkeypatch):
    """Phase 2B Step 1.2: Hide JWT, DB, Google API, and Redis secrets from repr/str while preserving str types."""
    jwt_secret = "JwtReprHardeningProbe_88a1b2c3"
    db_url = "postgresql://nyaya_user:DbReprHardeningProbe_77x9@db.internal:5432/nyayaai"
    google_key = "AIzaSy_ReprHardeningProbe_99z4"
    redis_url = "redis://:RedisReprHardeningProbe_66k2@redis.internal:6379/0"

    configured = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY=jwt_secret,
        DATABASE_URL=db_url,
        GOOGLE_API_KEY=google_key,
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=redis_url,
    )

    rendered_repr = repr(configured)
    rendered_str = str(configured)
    for secret in (
        jwt_secret,
        "DbReprHardeningProbe_77x9",
        db_url,
        google_key,
        "RedisReprHardeningProbe_66k2",
        redis_url,
    ):
        assert secret not in rendered_repr
        assert secret not in rendered_str

    # Preserve existing runtime types and ordinary string attribute access
    assert type(configured.JWT_SECRET_KEY) is str
    assert type(configured.DATABASE_URL) is str
    assert type(configured.GOOGLE_API_KEY) is str
    assert configured.JWT_SECRET_KEY == jwt_secret
    assert configured.DATABASE_URL == db_url
    assert configured.GOOGLE_API_KEY == google_key
    assert isinstance(configured.REDIS_URL, SecretStr)
    assert configured.REDIS_URL.get_secret_value() == redis_url

    # Required fields remain required when omitted
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
