"""Live Redis 7.4 integration tests for Phase 2B Step 2.2E.

All tests in this module execute against a live local Redis 7.4 instance
(`redis://127.0.0.1:6379/0`) and isolate all keys under a per-test unique prefix
containing a Redis Cluster hash tag (`{rl}`). Cleanup scans and deletes ONLY keys
matching the test prefix and never executes FLUSHDB or FLUSHALL.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
import hashlib
import logging
import os
import socket
import threading
import uuid

from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
import pytest
import redis
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.jwt import create_access_token
from app.core.redis_client import RedisClientManager, format_safe_redis_target
from app.core.redis_lua import extract_cluster_hash_tag
from app.core.redis_registry import build_bounded_rate_limit_keys, build_registry_key
from app.core.redis_store import RedisRateLimitStore, build_ip_quota_key
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import RateLimitMiddleware, create_app
from app.models.user import User

LIVE_REDIS_URL = os.environ.get("NYAYA_TEST_REDIS_URL", "redis://127.0.0.1:6379/0")


def _make_live_prefix() -> str:
    return f"nyayaai_live_{uuid.uuid4().hex[:12]}:{{rl}}:v1"


def _cleanup_prefix(prefix: str) -> None:
    client = redis.from_url(LIVE_REDIS_URL, decode_responses=False)
    try:
        cursor = 0
        pattern = f"{prefix}:*"
        while True:
            cursor, keys = client.scan(cursor=cursor, match=pattern, count=200)
            if keys:
                client.delete(*keys)
            if cursor == 0:
                break
    finally:
        client.close()


@pytest.fixture
def live_prefix() -> Iterator[str]:
    prefix = _make_live_prefix()
    try:
        yield prefix
    finally:
        _cleanup_prefix(prefix)


def _make_isolated_sqlite_db():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Iterator[Session]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    return engine, TestingSessionLocal, override_get_db


def _make_live_settings(
    prefix: str,
    *,
    redis_url: str = LIVE_REDIS_URL,
    environment: str = "development",
    timeout_seconds: float = 0.5,
) -> Settings:
    return Settings(
        ENVIRONMENT=environment,
        JWT_SECRET_KEY="dev-secret-only-for-live-redis-tests",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        WEB_CONCURRENCY=1,
        REDIS_URL=redis_url,
        REDIS_TIMEOUT_SECONDS=timeout_seconds,
        REDIS_KEY_PREFIX=prefix,
    )


class _ToggleableTcpProxy:
    """In-process loopback TCP forwarder to simulate real Redis outages & recovery safely."""

    def __init__(self, target_host: str = "127.0.0.1", target_port: int = 6379) -> None:
        self._target_host = target_host
        self._target_port = target_port
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind(("127.0.0.1", 0))
        self._server.listen(32)
        self._server.settimeout(0.05)
        self.port = int(self._server.getsockname()[1])
        self._running = True
        self.outage = False
        self._lock = threading.Lock()
        self._active_sockets: list[socket.socket] = []
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()

    def _track(self, sock: socket.socket) -> None:
        with self._lock:
            self._active_sockets.append(sock)

    def _close_sock(self, sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def drop_active_connections(self) -> None:
        with self._lock:
            socks = list(self._active_sockets)
            self._active_sockets.clear()
        for s in socks:
            self._close_sock(s)

    def set_outage(self, enabled: bool) -> None:
        self.outage = enabled
        if enabled:
            self.drop_active_connections()

    @staticmethod
    def _pipe(src: socket.socket, dst: socket.socket) -> None:
        try:
            while True:
                data = src.recv(4096)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def _handle_client(self, client_sock: socket.socket) -> None:
        if self.outage:
            self._close_sock(client_sock)
            return
        try:
            upstream = socket.create_connection((self._target_host, self._target_port), timeout=1.0)
            upstream.settimeout(None)
        except OSError:
            self._close_sock(client_sock)
            return

        self._track(client_sock)
        self._track(upstream)
        t1 = threading.Thread(target=self._pipe, args=(client_sock, upstream), daemon=True)
        t2 = threading.Thread(target=self._pipe, args=(upstream, client_sock), daemon=True)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self._close_sock(client_sock)
        self._close_sock(upstream)

    def _accept_loop(self) -> None:
        while self._running:
            try:
                client_sock, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(client_sock,), daemon=True).start()

    def close(self) -> None:
        self._running = False
        self.drop_active_connections()
        self._close_sock(self._server)
        self._thread.join(timeout=1.0)


def test_live_redis_client_lifecycle_evalsha_noscript_and_cleanup(live_prefix: str):
    """Verify real Redis 7.4 PING, client manager startup/close, and AsyncScript NOSCRIPT recovery."""
    cfg = _make_live_settings(live_prefix)
    mgr = RedisClientManager(cfg)
    store = RedisRateLimitStore(client_manager=mgr, key_prefix=live_prefix, timeout_seconds=0.5)

    async def _run() -> None:
        assert await store.ping() is False
        client = await mgr.startup(verify_ping=True)
        assert client is not None
        assert await store.ping() is True

        # Register Lua scripts via initial call -> caches SHA on real Redis 7.4
        first = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.1", acct_key=None, requests_per_minute=5
        )
        assert first.allowed is True

        # Flush Redis script cache to verify real EVALSHA NOSCRIPT automatic recovery
        await client.script_flush()
        second = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.1", acct_key=None, requests_per_minute=5
        )
        assert second.allowed is True

        await store.close()
        await store.close()
        assert mgr.client is None
        assert await store.ping() is False

        # Re-open cleanly after close
        reopened = await mgr.startup(verify_ping=True)
        assert reopened is not None
        assert await store.ping() is True
        await store.close()

    asyncio.run(_run())


def test_live_redis_dotenv_and_app_lifespan_readiness_liveness(live_prefix: str, monkeypatch: pytest.MonkeyPatch):
    """Verify backend/.env settings, FastAPI startup/shutdown cycles, /health, and /ready PING."""
    # Load actual backend/.env file cleanly by clearing conftest process-env overrides in this test scope
    monkeypatch.delenv("RATE_LIMIT_BACKEND", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    dotenv_settings = Settings(_env_file=".env", REDIS_KEY_PREFIX=live_prefix)
    assert dotenv_settings.RATE_LIMIT_BACKEND == "redis"
    assert dotenv_settings.WEB_CONCURRENCY == 1
    assert format_safe_redis_target(
        dotenv_settings.REDIS_URL.get_secret_value() if dotenv_settings.REDIS_URL else None
    ) == "redis://127.0.0.1:6379/0"

    engine, _, override_get_db = _make_isolated_sqlite_db()
    app = create_app(dotenv_settings)
    app.dependency_overrides[get_db] = override_get_db

    try:
        # Cycle 1
        with TestClient(app) as client:
            health = client.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "healthy"

            ready = client.get("/api/v1/ready")
            assert ready.status_code == 200
            body = ready.json()
            assert body["status"] == "ready"
            assert body["dependencies"]["redis"] == {"ready": True, "backend": "redis"}
            assert app.state.redis_client_manager.client is not None

        # Closed cleanly after lifespan exit
        assert app.state.redis_client_manager.client is None

        # Cycle 2 (repeated lifespan startup/shutdown)
        with TestClient(app) as client2:
            assert client2.get("/api/v1/ready").status_code == 200
            assert app.state.redis_client_manager.client is not None

        assert app.state.redis_client_manager.client is None
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_live_redis_atomic_sliding_window_concurrency_ttl_and_capacity(live_prefix: str):
    """Verify live Redis TIME sliding window, PTTL invariants, concurrency, ghost cleanup, and quota."""
    cfg = _make_live_settings(live_prefix)
    mgr = RedisClientManager(cfg)
    window_ms = 1_500
    store = RedisRateLimitStore(
        client_manager=mgr,
        key_prefix=live_prefix,
        window_ms=window_ms,
        max_tracked_keys=4,
        max_account_keys=4,
        max_accounts_per_ip=3,
        ghost_sweep_batch_size=2,
        max_ghost_sweep_batches=4,
        timeout_seconds=0.5,
    )

    async def _run() -> None:
        client = await mgr.startup(verify_ping=True)

        # 1. Concurrent primary requests against live Redis 7.4: strictly 5/20 allowed
        results = await asyncio.gather(
            *[
                store.check_and_record_request(
                    primary_key="auth-ip:203.0.113.10", acct_key=None, requests_per_minute=5
                )
                for _ in range(20)
            ]
        )
        allowed = [r for r in results if r.allowed]
        denied = [r for r in results if not r.allowed]
        assert len(allowed) == 5
        assert len(denied) == 15
        assert all(d.status_code == 429 and int(d.retry_after or "0") >= 1 for d in denied)

        bucket_key, seq_key, reg_key = build_bounded_rate_limit_keys(
            "auth-ip:203.0.113.10", kind="primary", key_prefix=live_prefix
        )
        assert len({extract_cluster_hash_tag(k) for k in (bucket_key, seq_key, reg_key)}) == 1
        assert await client.zcard(bucket_key) == 5
        b_pttl = await client.pttl(bucket_key)
        r_pttl = await client.pttl(reg_key)
        s_pttl = await client.pttl(seq_key)
        assert 1 <= b_pttl <= window_ms
        assert 1 <= r_pttl <= window_ms
        assert 1 <= s_pttl <= window_ms * 2

        # Additional rejected 429 must not insert events or extend bucket PTTL beyond window_ms
        extra_429 = await store.check_and_record_request(
            primary_key="auth-ip:203.0.113.10", acct_key=None, requests_per_minute=5
        )
        assert extra_429.status_code == 429
        assert await client.zcard(bucket_key) == 5
        assert (await client.pttl(bucket_key)) <= b_pttl

        # 2. Sliding-window expiration on real Redis TIME recovers capacity cleanly
        await asyncio.sleep(1.65)
        after_expiry = await store.check_and_record_request(
            primary_key="auth-ip:203.0.113.10", acct_key=None, requests_per_minute=5
        )
        assert after_expiry.allowed is True

        # 3. Primary registry capacity (4/4) + ghost cleanup + single retry + fail-closed 503
        for idx in range(3):
            res = await store.check_and_record_request(
                primary_key=f"auth-ip:203.0.113.{20 + idx}", acct_key=None, requests_per_minute=5
            )
            assert res.allowed is True
        assert await client.zcard(reg_key) == 4

        # Saturation with all 4 active fails closed 503 Retry-After: 60
        sat = await store.check_and_record_request(
            primary_key="auth-ip:203.0.113.99", acct_key=None, requests_per_minute=5
        )
        assert sat.status_code == 503 and sat.retry_after == "60"

        # Delete 1 active bucket (creates ghost in reg:primary) -> sweep cleans ghost & admits new IP
        ghost_bucket, _, _ = build_bounded_rate_limit_keys(
            "auth-ip:203.0.113.21", kind="primary", key_prefix=live_prefix
        )
        await client.delete(ghost_bucket)
        admitted = await store.check_and_record_request(
            primary_key="auth-ip:203.0.113.99", acct_key=None, requests_per_minute=5
        )
        assert admitted.allowed is True

        # Wait for all primary keys to expire cleanly before testing account quota cleanly
        await asyncio.sleep(1.65)

        # 4. Concurrent distinct-account-per-IP quota (max_accounts_per_ip=3)
        nat_ip = "auth-ip:198.51.100.77"
        raw_emails = [f"live-quota-{i}@example.com" for i in range(6)]
        acct_keys = [
            f"auth-acct:{hashlib.sha256(f'auth-login:{e}'.encode()).hexdigest()[:32]}"
            for e in raw_emails
        ]
        quota_decs = await asyncio.gather(
            *[
                store.check_and_record_request(
                    primary_key=nat_ip, acct_key=a_k, requests_per_minute=20
                )
                for a_k in acct_keys
            ]
        )
        assert all(d.allowed for d in quota_decs)
        ip_quota_key = build_ip_quota_key(nat_ip, key_prefix=live_prefix)
        acct_reg_key = build_registry_key("account", key_prefix=live_prefix)
        assert await client.zcard(ip_quota_key) == 3
        assert await client.zcard(acct_reg_key) == 3

        # Confirm zero raw emails exist in any Redis keys or ZSET members under live_prefix
        cursor = 0
        while True:
            cursor, keys = await client.scan(cursor=cursor, match=f"{live_prefix}:*", count=200)
            for k in keys:
                k_str = k.decode("utf-8", errors="replace")
                assert "live-quota" not in k_str
                if await client.type(k) == b"zset":
                    members = await client.zrange(k, 0, -1)
                    for m in members:
                        assert b"live-quota" not in m
            if cursor == 0:
                break

        await store.close()

    asyncio.run(_run())


def test_live_redis_fastapi_login_user_buckets_and_post_auth_limits(live_prefix: str):
    """Exercise full FastAPI RateLimitMiddleware + SQLite user + live Redis 7.4 buckets."""
    engine, TestingSessionLocal, override_get_db = _make_isolated_sqlite_db()
    user_id = uuid.uuid4()
    email = "live.integration.user@example.com"
    with TestingSessionLocal() as db:
        db.add(
            User(
                id=user_id,
                email=email,
                full_name="Live Redis Tester",
                hashed_password=hash_password("StrongPass123!"),
                role="user",
                is_active=True,
                token_version=0,
            )
        )
        db.commit()

    # Build a realistic FastAPI app with RedisRateLimitStore & tight limit=2 to observe live 429s
    cfg = _make_live_settings(live_prefix)
    mgr = RedisClientManager(cfg)
    store = RedisRateLimitStore(client_manager=mgr, key_prefix=live_prefix, timeout_seconds=0.5)

    test_app = create_app(cfg)
    # Also verify direct FastAPI + tight RateLimitMiddleware over real Redis 7.4
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _tight_lifespan(_a: FastAPI):
        await mgr.startup(verify_ping=True)
        try:
            yield
        finally:
            await store.close()

    tight_app = FastAPI(lifespan=_tight_lifespan)
    tight_app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=2,
        enabled=True,
        trusted_proxies=["testclient"],
        store=store,
    )

    @tight_app.post("/api/v1/auth/login")
    async def _login_stub(request: Request):
        body = await request.json()
        return {"email": body.get("email")}

    @tight_app.post("/api/v1/bns/ask")
    async def _bns_stub():
        return {"ok": True}

    @tight_app.post("/api/v1/users/me/change-password")
    async def _pw_stub(request: Request, _db: Session = Depends(get_db)):
        limiter = getattr(request.state, "_rate_limiter", None)
        assert limiter is not None
        await limiter.enforce_authenticated_user_limit(f"pw-user:{user_id}")
        return {"changed": True}

    tight_app.dependency_overrides[get_db] = override_get_db

    try:
        token = create_access_token(str(user_id), token_version=0)
        with TestClient(tight_app) as tc:
            # 1. Login IP/account limiting with raw email absent from Redis
            assert tc.post("/api/v1/auth/login", json={"email": email, "password": "x"}).status_code == 200
            assert tc.post("/api/v1/auth/login", json={"email": email, "password": "x"}).status_code == 200
            r_login_429 = tc.post("/api/v1/auth/login", json={"email": email, "password": "x"})
            assert r_login_429.status_code == 429
            assert int(r_login_429.headers["Retry-After"]) >= 1

            # 2. LLM endpoint: unauthenticated ip fallback vs verified JWT user bucket
            assert tc.post("/api/v1/bns/ask").status_code == 200
            assert tc.post("/api/v1/bns/ask").status_code == 200
            assert tc.post("/api/v1/bns/ask").status_code == 429

            # Forged/invalid bearer token falls back to ip bucket (already exhausted -> 429)
            assert tc.post("/api/v1/bns/ask", headers={"Authorization": "Bearer forged.jwt.token"}).status_code == 429

            # Verified JWT gets its own user:{sub} bucket independent of exhausted ip bucket
            auth_headers = {"Authorization": f"Bearer {token}"}
            assert tc.post("/api/v1/bns/ask", headers=auth_headers).status_code == 200
            assert tc.post("/api/v1/bns/ask", headers=auth_headers).status_code == 200
            assert tc.post("/api/v1/bns/ask", headers=auth_headers).status_code == 429

            # 3. Post-auth password change limit works across distinct IPs (pw-user:{user_id})
            assert tc.post("/api/v1/users/me/change-password").status_code == 429  # blocked cleanly by auth-ip:testclient
            assert tc.post("/api/v1/users/me/change-password", headers={"X-Forwarded-For": "198.51.100.70"}).status_code == 200
            assert tc.post("/api/v1/users/me/change-password", headers={"X-Forwarded-For": "198.51.100.71"}).status_code == 200
            pw_429 = tc.post("/api/v1/users/me/change-password", headers={"X-Forwarded-For": "198.51.100.72"})
            assert pw_429.status_code == 429
            assert int(pw_429.headers["Retry-After"]) >= 1

        # Confirm test_app via create_app also accepts a real DB-backed login before cleanup
        test_app.dependency_overrides[get_db] = override_get_db
        with TestClient(test_app) as full_client:
            res = full_client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "StrongPass123!"},
            )
            assert res.status_code == 200
            assert "access_token" in res.json()
    finally:
        tight_app.dependency_overrides.clear()
        test_app.dependency_overrides.clear()
        engine.dispose()


def test_live_redis_outage_fail_closed_recovery_and_secret_redaction(
    live_prefix: str, caplog: pytest.LogCaptureFixture
):
    """Verify real Redis TCP outage -> /health 200, /ready 503, login 503 -> recovery -> 200, no secret leaks."""
    proxy = _ToggleableTcpProxy()
    engine, _, override_get_db = _make_isolated_sqlite_db()
    proxy_url = f"redis://127.0.0.1:{proxy.port}/0"
    cfg = _make_live_settings(live_prefix, redis_url=proxy_url, timeout_seconds=0.25)
    app = create_app(cfg)
    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as tc:
            # 1. Healthy via live Redis 7.4 over proxy
            assert tc.get("/api/v1/health").status_code == 200
            assert tc.get("/api/v1/ready").status_code == 200
            r_login_ok = tc.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong"},
            )
            assert r_login_ok.status_code == 401

            # 2. Real TCP outage -> liveness 200, readiness 503, protected login 503 Retry-After: 60
            proxy.set_outage(True)
            assert tc.get("/api/v1/health").status_code == 200
            r_ready_down = tc.get("/api/v1/ready")
            assert r_ready_down.status_code == 503
            assert r_ready_down.json()["detail"]["dependencies"]["redis"] == {
                "ready": False,
                "backend": "redis",
            }
            r_login_503 = tc.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong"},
            )
            assert r_login_503.status_code == 503
            assert r_login_503.headers["Retry-After"] == "60"

            # 3. Restore Redis TCP connectivity -> readiness & login recover automatically
            proxy.set_outage(False)
            assert tc.get("/api/v1/ready").status_code == 200
            r_login_recovered = tc.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong"},
            )
            assert r_login_recovered.status_code == 401
    finally:
        proxy.close()
        app.dependency_overrides.clear()
        engine.dispose()

    # Verify unreachable secret URL never leaks in HTTP error payloads or logs
    secret_url = "redis://live_svc:LiveSecretProbe_99!@127.0.0.1:6399/0?token=LiveQTok"
    engine2, _, override_get_db2 = _make_isolated_sqlite_db()
    bad_app = create_app(_make_live_settings(live_prefix, redis_url=secret_url, timeout_seconds=0.15))
    bad_app.dependency_overrides[get_db] = override_get_db2
    try:
        with caplog.at_level(logging.WARNING):
            with TestClient(bad_app) as bad_tc:
                assert bad_tc.get("/api/v1/health").status_code == 200
                r_503 = bad_tc.get("/api/v1/ready")
                assert r_503.status_code == 503
                assert bad_tc.post(
                    "/api/v1/auth/login",
                    json={"email": "x@example.com", "password": "y"},
                ).status_code == 503
                body_str = r_503.text
                for secret in (secret_url, "LiveSecretProbe_99!", "LiveQTok", "live_svc"):
                    assert secret not in body_str
    finally:
        bad_app.dependency_overrides.clear()
        engine2.dispose()

    for record in caplog.records:
        for secret in (secret_url, "LiveSecretProbe_99!", "LiveQTok", "live_svc"):
            assert secret not in record.getMessage()
            assert secret not in str(getattr(record, "detail", ""))
            assert secret not in str(getattr(record, "redis_target", ""))
