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


_VALID_PROD_SIDECAR = {
    "PARSER_BACKEND": "sidecar",
    "PARSER_SIDECAR_URL": "http://parser-sandbox.internal:8090",
    "PARSER_SIDECAR_TOKEN": "ProdSidecar_TestTok_9f4b8a7c2e1d6034!",
}


def test_config_production_secret_and_cors_validation():
    """CONFIG-01: Production enforces strong JWT secret >= 32 chars and disallows wildcard CORS."""
    # Short secret rejected in production
    with pytest.raises(ValidationError, match="32"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY="too-short-secret",
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
            **_VALID_PROD_SIDECAR,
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
                **_VALID_PROD_SIDECAR,
            )

    # Wildcard CORS rejected in production (credentials=True)
    with pytest.raises(ValidationError, match="Wildcard CORS"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=_VALID_PROD_SECRET,
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=["*"],
            **_VALID_PROD_SIDECAR,
        )

    # Empty CORS list rejected in production
    with pytest.raises(ValidationError, match="must not be empty"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=_VALID_PROD_SECRET,
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=[],
            **_VALID_PROD_SIDECAR,
        )

    # Non-HTTPS CORS origins rejected in production
    for non_https in ("http://nyayaai.example", "ftp://nyayaai.example", "nyayaai.example"):
        with pytest.raises(ValidationError, match="HTTPS"):
            Settings(
                ENVIRONMENT="production",
                JWT_SECRET_KEY=_VALID_PROD_SECRET,
                DATABASE_URL="sqlite:///:memory:",
                BACKEND_CORS_ORIGINS=[non_https],
                **_VALID_PROD_SIDECAR,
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
                **_VALID_PROD_SIDECAR,
            )

    # Valid HTTPS production settings accepted cleanly
    prod = Settings(
        ENVIRONMENT="PRODUCTION",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example", "https://app.nyayaai.example:8443"],
        **_VALID_PROD_SIDECAR,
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
        **_VALID_PROD_SIDECAR,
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
            **_VALID_PROD_SIDECAR,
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
            **_VALID_PROD_SIDECAR,
        )

    monkeypatch.setenv("WEB_CONCURRENCY", "4")
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "memory")
    with pytest.raises(ValidationError, match="WEB_CONCURRENCY") as env_exc:
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=f"{_VALID_PROD_SECRET}_{jwt_probe}",
            DATABASE_URL=db_probe,
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
            **_VALID_PROD_SIDECAR,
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
        **_VALID_PROD_SIDECAR,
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


def test_redis_lifespan_readiness_liveness_recovery_and_no_secret_leak(monkeypatch, caplog):
    """Step 2.2D (mocked): Redis readiness uses PING, liveness stays 200, shutdown cleans pool, no leaks."""
    import sys
    import types

    secret_url = "redis://rl_svc:HealthProbeSecret_44!@redis.nyayaai.internal:6379/0?auth=HdrTok"

    class _FakePool:
        def __init__(self, url: str, **kwargs) -> None:
            self.url = url
            self.kwargs = kwargs
            self.aclose_calls = 0

        async def aclose(self) -> None:
            self.aclose_calls += 1

    class _FakeClient:
        def __init__(self, pool: _FakePool) -> None:
            self.connection_pool = pool
            self.ping_calls = 0
            self.aclose_calls = 0
            self.available = True

        async def ping(self) -> bool:
            self.ping_calls += 1
            if not self.available:
                raise ConnectionError(f"Connection refused for {secret_url}")
            return True

        async def aclose(self) -> None:
            self.aclose_calls += 1

        def register_script(self, script: str):
            async def _noop(**kwargs):
                if not self.available:
                    raise ConnectionError(f"Redis down: {secret_url}")
                return [1, 0, 1, 1, 1_700_000_000_000]

            return _noop

    state = {"boot_available": True, "clients": []}

    class _FakeRedisAsyncio:
        class ConnectionPool:
            @staticmethod
            def from_url(url: str, **kwargs):
                return _FakePool(url, **kwargs)

        @staticmethod
        def Redis(*, connection_pool):
            c = _FakeClient(connection_pool)
            c.available = state["boot_available"]
            state["clients"].append(c)
            return c

    fake_pkg = types.ModuleType("redis")
    fake_pkg.asyncio = _FakeRedisAsyncio  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "redis", fake_pkg)
    monkeypatch.setitem(sys.modules, "redis.asyncio", _FakeRedisAsyncio)

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    cfg_redis = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=secret_url,
        REDIS_TIMEOUT_SECONDS=0.25,
    )
    app_a = create_app(cfg_redis)
    app_b = create_app(cfg_redis)
    assert app_a.state.rate_limit_store is not app_b.state.rate_limit_store
    assert app_a.state.redis_client_manager is not app_b.state.redis_client_manager

    app_a.dependency_overrides[get_db] = override_get_db
    try:
        # 1. Healthy startup -> PING during startup & readiness; outages fail closed 503 while /health stays 200
        with caplog.at_level("WARNING"):
            with TestClient(app_a) as tc:
                assert tc.get("/api/v1/health").status_code == 200
                r_ok = tc.get("/api/v1/ready")
                assert r_ok.status_code == 200
                assert r_ok.json()["dependencies"]["redis"] == {"ready": True, "backend": "redis"}
                assert len(state["clients"]) == 1
                client_1 = state["clients"][0]
                pings_before_outage = client_1.ping_calls

                # Simulate Redis outage -> /health still 200, /ready 503 without secrets, rate-limited login 503
                client_1.available = False
                assert tc.get("/api/v1/health").status_code == 200
                r_down = tc.get("/api/v1/ready")
                assert r_down.status_code == 503
                assert client_1.ping_calls > pings_before_outage
                detail = r_down.json()["detail"]
                assert detail["dependencies"]["redis"] == {"ready": False, "backend": "redis"}
                for secret in (secret_url, "HealthProbeSecret_44!", "HdrTok", "rl_svc"):
                    assert secret not in str(detail)

                login_503 = tc.post(
                    "/api/v1/auth/login",
                    json={"email": "outage@example.com", "password": "pw"},
                )
                assert login_503.status_code == 503
                assert login_503.headers["Retry-After"] == "60"

                # Recovery when Redis comes back up -> /ready flips back to 200
                client_1.available = True
                r_rec = tc.get("/api/v1/ready")
                assert r_rec.status_code == 200
                assert r_rec.json()["dependencies"]["redis"]["ready"] is True

            # Shutdown closed client & pool cleanly
            assert client_1.aclose_calls == 1
            assert client_1.connection_pool.aclose_calls == 1

            # 2. Boot while Redis unavailable -> startup degrades cleanly to fail-closed 503 & /health 200, then recovers
            state["boot_available"] = False
            with TestClient(app_a) as tc2:
                assert tc2.get("/api/v1/health").status_code == 200
                assert tc2.get("/api/v1/ready").status_code == 503
                boot_503 = tc2.post(
                    "/api/v1/auth/login",
                    json={"email": "bootdown@example.com", "password": "pw"},
                )
                assert boot_503.status_code == 503
                assert boot_503.headers["Retry-After"] == "60"

                # Redis becomes available after boot -> /ready recovers cleanly
                state["boot_available"] = True
                assert tc2.get("/api/v1/ready").status_code == 200

            client_boot = state["clients"][-1]
            assert client_boot.aclose_calls == 1
            assert client_boot.connection_pool.aclose_calls == 1
    finally:
        app_a.dependency_overrides.clear()
        engine.dispose()

    for record in caplog.records:
        for secret in (secret_url, "HealthProbeSecret_44!", "HdrTok", "rl_svc"):
            assert secret not in record.getMessage()
            assert secret not in str(getattr(record, "detail", ""))
            assert secret not in str(getattr(record, "redis_target", ""))


def test_redis_lifespan_partial_startup_failure_and_memory_isolation(monkeypatch):
    """Step 2.2D (mocked): Post-Redis startup failure still closes pool; memory backend stays unchanged."""
    import sys
    import types

    created_pools = []
    created_clients = []

    class _FakePool:
        def __init__(self, url: str, **kwargs) -> None:
            self.url = url
            self.aclose_calls = 0
            created_pools.append(self)

        async def aclose(self) -> None:
            self.aclose_calls += 1

    class _FakeClient:
        def __init__(self, pool: _FakePool) -> None:
            self.connection_pool = pool
            self.aclose_calls = 0
            created_clients.append(self)

        async def ping(self) -> bool:
            return True

        async def aclose(self) -> None:
            self.aclose_calls += 1

    class _FakeRedisAsyncio:
        class ConnectionPool:
            @staticmethod
            def from_url(url: str, **kwargs):
                return _FakePool(url, **kwargs)

        @staticmethod
        def Redis(*, connection_pool):
            return _FakeClient(connection_pool)

    fake_pkg = types.ModuleType("redis")
    fake_pkg.asyncio = _FakeRedisAsyncio  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "redis", fake_pkg)
    monkeypatch.setitem(sys.modules, "redis.asyncio", _FakeRedisAsyncio)

    # Simulate failure after Redis startup succeeds (dummy hash warmup raises) -> Redis MUST still close
    def _boom_hash():
        raise RuntimeError("dummy hash warmup failure")

    monkeypatch.setattr("app.main.get_dummy_password_hash", _boom_hash)

    cfg = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="redis://localhost:6379/0",
    )
    failing_app = create_app(cfg)
    with pytest.raises(RuntimeError, match="dummy hash warmup failure"):
        with TestClient(failing_app):
            pass

    assert len(created_clients) == 1
    assert created_clients[0].aclose_calls == 1
    assert created_pools[0].aclose_calls == 1

    # Memory backend app reports redis as not_configured and keeps readiness=200
    mem_cfg = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="memory",
    )
    mem_app = create_app(mem_cfg)
    assert mem_app.state.rate_limit_store is None
    assert mem_app.state.redis_client_manager is None
    with TestClient(mem_app) as mem_client:
        res = mem_client.get("/api/v1/ready")
        assert res.status_code == 200
        assert res.json()["dependencies"]["redis"] == {
            "ready": None,
            "status": "not_configured",
            "backend": "memory",
        }
