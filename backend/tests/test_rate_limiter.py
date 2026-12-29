"""Offline security tests for RateLimitMiddleware (AUTH-01 & AUTH-02)."""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import jwt as pyjwt
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import ClientDisconnect

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.jwt import create_access_token, decode_access_token
from app.core.rate_limit import InMemoryRateLimitStore, RateLimitDecision, RateLimitStore
from app.core.security import get_dummy_password_hash
from app.db.base import Base
from app.db.session import get_db
from app.main import RateLimitMiddleware, create_app, rate_limit_enabled
from app.models.user import User


def _build_rate_limited_test_app(
    *,
    requests_per_minute: int = 3,
    trusted_proxies: list[str] | None = None,
    max_tracked_keys: int = 100,
    cleanup_interval_seconds: float = 30.0,
    max_account_keys: int | None = None,
    max_accounts_per_ip: int = 10,
    capacity_cleanup_cooldown_seconds: float | None = None,
) -> tuple[FastAPI, RateLimitMiddleware]:
    app = FastAPI()

    @app.post("/api/v1/auth/login")
    async def mock_login(request: Request):
        body = await request.json()
        return {"email": body.get("email"), "ok": True}

    @app.post("/api/v1/auth/register")
    async def mock_register():
        return {"ok": True}

    @app.post("/api/v1/bns/ask")
    async def mock_bns_ask():
        return {"ok": True}

    app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=requests_per_minute,
        enabled=True,
        trusted_proxies=trusted_proxies,
        max_tracked_keys=max_tracked_keys,
        cleanup_interval_seconds=cleanup_interval_seconds,
        max_account_keys=max_account_keys,
        max_accounts_per_ip=max_accounts_per_ip,
        capacity_cleanup_cooldown_seconds=capacity_cleanup_cooldown_seconds,
    )
    # Locate the wrapped middleware instance once built via TestClient startup or helper
    return app, RateLimitMiddleware(
        app,
        requests_per_minute=requests_per_minute,
        enabled=True,
        trusted_proxies=trusted_proxies,
        max_tracked_keys=max_tracked_keys,
        cleanup_interval_seconds=cleanup_interval_seconds,
        max_account_keys=max_account_keys,
        max_accounts_per_ip=max_accounts_per_ip,
        capacity_cleanup_cooldown_seconds=capacity_cleanup_cooldown_seconds,
    )


def _find_rate_limiter(test_app: FastAPI) -> RateLimitMiddleware:
    cur = test_app.middleware_stack
    while cur is not None:
        if isinstance(cur, RateLimitMiddleware):
            return cur
        cur = getattr(cur, "app", None)
    raise AssertionError("RateLimitMiddleware not found in middleware_stack")


def _make_scope_request(
    *,
    peer_host: str | None = "198.51.100.10",
    headers: dict[str, str] | None = None,
    raw_headers: list[tuple[bytes, bytes]] | None = None,
    path: str = "/api/v1/bns/ask",
) -> Request:
    encoded_headers = (
        list(raw_headers)
        if raw_headers is not None
        else [
            (k.lower().encode("latin-1"), v.encode("latin-1"))
            for k, v in (headers or {}).items()
        ]
    )
    scope = {
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": encoded_headers,
        "client": (peer_host, 12345) if peer_host is not None else None,
        "query_string": b"",
    }
    return Request(scope)


def test_unauthenticated_and_rotating_arbitrary_bearer_tokens_cannot_bypass_limits() -> None:
    """Missing, random, malformed, forged, missing-exp, and expired Bearer tokens fall back to IP."""
    app, _ = _build_rate_limited_test_app(requests_per_minute=3)

    with TestClient(app) as client:
        limiter = _find_rate_limiter(app)

        # 1. Request without Authorization uses IP bucket
        assert client.post("/api/v1/bns/ask").status_code == 200
        # 2. Request with arbitrary Bearer token still hits the SAME IP bucket
        assert (
            client.post(
                "/api/v1/bns/ask",
                headers={"Authorization": "Bearer random-attacker-token-1"},
            ).status_code
            == 200
        )
        # 3. Request with forged/wrong-signature JWT still uses the SAME IP bucket
        forged_jwt = pyjwt.encode(
            {"sub": str(uuid.uuid4()), "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            "wrong-signing-secret-0123456789abcdef",
            algorithm="HS256",
        )
        assert (
            client.post(
                "/api/v1/bns/ask",
                headers={"Authorization": f"Bearer {forged_jwt}"},
            ).status_code
            == 200
        )

        # 4. Rotating another random Bearer token OR expired JWT MUST trigger 429 + Retry-After
        expired_jwt = pyjwt.encode(
            {"sub": str(uuid.uuid4()), "exp": datetime.now(timezone.utc) - timedelta(minutes=5)},
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        blocked_exp = client.post(
            "/api/v1/bns/ask",
            headers={"Authorization": f"Bearer {expired_jwt}"},
        )
        assert blocked_exp.status_code == 429
        assert int(blocked_exp.headers["Retry-After"]) >= 1

        # 5. Token signed without `exp` claim must also NOT create a custom user bucket
        no_exp_jwt = pyjwt.encode(
            {"sub": str(uuid.uuid4())},
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        assert (
            client.post(
                "/api/v1/bns/ask",
                headers={"Authorization": f"Bearer {no_exp_jwt}"},
            ).status_code
            == 429
        )

        # Confirm NO `user:...` bucket was created for any invalid/expired/missing-exp token
        assert list(limiter.requests.keys()) == ["ip:testclient"]


def test_auth_endpoints_ignore_valid_jwts_and_hash_normalized_login_email() -> None:
    """/auth/login and /auth/register always enforce IP limits; login also tracks hashed email safely."""
    app, _ = _build_rate_limited_test_app(requests_per_minute=2)
    user_id = str(uuid.uuid4())
    valid_jwt = create_access_token(user_id)

    with TestClient(app) as client:
        limiter = _find_rate_limiter(app)

        # Even with a valid Bearer token, /auth/register enforces IP throttling and cannot bypass
        assert (
            client.post(
                "/api/v1/auth/register",
                headers={"Authorization": f"Bearer {valid_jwt}"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/auth/register",
                headers={"Authorization": "Bearer rotated-fake-string"},
            ).status_code
            == 200
        )
        blocked_reg = client.post(
            "/api/v1/auth/register",
            headers={"Authorization": f"Bearer {create_access_token(str(uuid.uuid4()))}"},
        )
        assert blocked_reg.status_code == 429
        assert "Retry-After" in blocked_reg.headers

    # Now verify /auth/login body replay + hashed normalized email bucket (no plaintext email leaked)
    login_app, _ = _build_rate_limited_test_app(requests_per_minute=2)
    with TestClient(login_app) as client:
        limiter = _find_rate_limiter(login_app)
        r1 = client.post(
            "/api/v1/auth/login",
            headers={"Authorization": f"Bearer {valid_jwt}"},
            json={"email": "Alice.Smith@Example.COM"},
        )
        assert r1.status_code == 200
        assert r1.json()["email"] == "Alice.Smith@Example.COM"

        r2 = client.post(
            "/api/v1/auth/login",
            json={"email": "  alice.smith@example.com  "},
        )
        assert r2.status_code == 200

        # 3rd login attempt on same IP/email hits 429
        r3 = client.post("/api/v1/auth/login", json={"email": "alice.smith@example.com"})
        assert r3.status_code == 429

        keys = list(limiter.requests.keys())
        acct_keys = list(limiter.account_requests.keys())
        assert "auth-ip:testclient" in keys
        assert not any(k.startswith("auth-acct:") for k in keys)
        expected_hash = hashlib.sha256(b"auth-login:alice.smith@example.com").hexdigest()[:32]
        assert f"auth-acct:{expected_hash}" in acct_keys
        assert all("alice" not in k.lower() and "example.com" not in k.lower() for k in keys + acct_keys)


def test_valid_jwt_buckets_by_verified_subject_across_token_rotations() -> None:
    """Two valid tokens for the same user share one verified `user:<sub_uuid>` bucket on LLM endpoints."""
    app, _ = _build_rate_limited_test_app(requests_per_minute=2)
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())
    tok_a1 = create_access_token(user_a)
    # Create second token for same user with slightly different exp timestamp claim
    tok_a2 = pyjwt.encode(
        {"sub": user_a, "exp": datetime.now(timezone.utc) + timedelta(minutes=25)},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    tok_b = create_access_token(user_b)

    with TestClient(app) as client:
        limiter = _find_rate_limiter(app)

        assert (
            client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {tok_a1}"}).status_code
            == 200
        )
        assert (
            client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {tok_a2}"}).status_code
            == 200
        )
        # Same verified user_a cannot bypass by minting/rotating another valid token
        assert (
            client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {tok_a2}"}).status_code
            == 429
        )
        # Distinct verified user_b is unaffected
        assert (
            client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {tok_b}"}).status_code
            == 200
        )
        assert f"user:{user_a}" in limiter.requests
        assert f"user:{user_b}" in limiter.requests


def test_storage_bounds_fail_closed_and_cleanup_expired_entries(monkeypatch) -> None:
    """Storage stays strictly bounded at max_tracked_keys, cleans expired entries, and never disables limits."""
    fake_clock = SimpleNamespace(now=1000.0)
    monkeypatch.setattr("app.main.time.monotonic", lambda: fake_clock.now)

    app, _ = _build_rate_limited_test_app(
        requests_per_minute=2,
        trusted_proxies=["10.0.0.1"],
        max_tracked_keys=2,
        cleanup_interval_seconds=10.0,
    )

    with TestClient(app) as client:
        limiter = _find_rate_limiter(app)
        # Monkeypatch peer check via client header simulating trusted proxy 10.0.0.1 is not possible
        # on TestClient's fixed peer "testclient", so use TWO distinct valid users + 3rd IP/user.
        u1 = create_access_token(str(uuid.uuid4()))
        u2 = create_access_token(str(uuid.uuid4()))
        u3 = create_access_token(str(uuid.uuid4()))

        assert client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {u1}"}).status_code == 200
        assert client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {u2}"}).status_code == 200
        assert len(limiter.requests) == 2

        # 3rd unseen key while both active buckets exist fails closed (429) & keeps storage bounded at 2
        saturated = client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {u3}"})
        assert saturated.status_code == 429
        assert saturated.headers["Retry-After"] == "60"
        assert len(limiter.requests) == 2

        # Existing tracked key u1 STILL obeys normal per-key allowance (not disabled!)
        assert client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {u1}"}).status_code == 200
        assert client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {u1}"}).status_code == 429

        # Advance monotonic clock past 60s window -> expired buckets evicted, u3 admitted cleanly
        fake_clock.now += 61.0
        assert client.post("/api/v1/bns/ask", headers={"Authorization": f"Bearer {u3}"}).status_code == 200
        assert len(limiter.requests) == 1


def test_real_login_endpoint_works_cleanly_through_enabled_rate_limiter() -> None:
    """Confirm body replay in RateLimitMiddleware does not break FastAPI's real login handler."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    test_app = FastAPI()
    test_app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=3,
        enabled=True,
    )
    test_app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(test_app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Rate Test User",
                    "email": "ratelimit.user@example.com",
                    "password": "StrongPass@123",
                },
            )
            assert reg.status_code == 201

            bad_login = client.post(
                "/api/v1/auth/login",
                headers={"Authorization": "Bearer fake-rotate-1"},
                json={"email": "ratelimit.user@example.com", "password": "wrong"},
            )
            assert bad_login.status_code == 401

            good_login = client.post(
                "/api/v1/auth/login",
                headers={"Authorization": "Bearer fake-rotate-2"},
                json={"email": "ratelimit.user@example.com", "password": "StrongPass@123"},
            )
            assert good_login.status_code == 200
            assert "access_token" in good_login.json()

            # 4th auth request from same IP blocked by rate limiter despite rotated Bearer header
            throttled = client.post(
                "/api/v1/auth/login",
                headers={"Authorization": "Bearer fake-rotate-3"},
                json={"email": "ratelimit.user@example.com", "password": "StrongPass@123"},
            )
            assert throttled.status_code == 429
            assert "Retry-After" in throttled.headers
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_test_environment_disables_default_app_rate_limiting() -> None:
    """Preserve existing ENVIRONMENT == 'test' flag disabling default app RateLimitMiddleware."""
    assert settings.ENVIRONMENT == "test"
    assert rate_limit_enabled is False


def test_trusted_proxy_rightmost_untrusted_ip_and_spoofing_protection() -> None:
    """Verify AUTH-02 right-to-left proxy parsing and spoofed X-Forwarded-For immunity."""
    # 1. Untrusted peer cannot spoof X-Forwarded-For
    limiter_untrusted = RateLimitMiddleware(FastAPI(), trusted_proxies=["10.0.0.1"])
    req_spoof = _make_scope_request(
        peer_host="198.51.100.99",
        headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"},
    )
    assert limiter_untrusted._get_client_ip(req_spoof) == "198.51.100.99"

    # 2. Single trusted proxy resolves rightmost untrusted address (ignores spoofed leftmost IP)
    req_single = _make_scope_request(
        peer_host="10.0.0.1",
        headers={"X-Forwarded-For": "1.1.1.1, 203.0.113.42"},
    )
    assert limiter_untrusted._get_client_ip(req_single) == "203.0.113.42"

    # 3. Multiple trusted proxies (including CIDR ranges) walk right-to-left past all proxies
    limiter_multi = RateLimitMiddleware(
        FastAPI(),
        trusted_proxies=["127.0.0.1", "10.0.0.0/8", "172.16.0.1"],
    )
    req_chain = _make_scope_request(
        peer_host="172.16.0.1",
        headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.77, 10.2.3.4, 127.0.0.1"},
    )
    assert limiter_multi._get_client_ip(req_chain) == "203.0.113.77"

    # 4. Malformed forwarded address falls back safely to verified peer host
    req_malformed = _make_scope_request(
        peer_host="172.16.0.1",
        headers={"X-Forwarded-For": "not-an-ip, 10.2.3.4"},
    )
    assert limiter_multi._get_client_ip(req_malformed) == "172.16.0.1"

    # 5. Missing or empty X-Forwarded-For falls back safely to peer host
    req_missing = _make_scope_request(peer_host="172.16.0.1", headers={})
    assert limiter_multi._get_client_ip(req_missing) == "172.16.0.1"

    req_empty = _make_scope_request(
        peer_host="172.16.0.1",
        headers={"X-Forwarded-For": " ,  , "},
    )
    assert limiter_multi._get_client_ip(req_empty) == "172.16.0.1"


def test_login_body_replay_edge_cases_through_real_fastapi_endpoint() -> None:
    """Verify normal, empty, invalid JSON, Content-Length > 8192, and chunked > 8192 bodies."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    test_app = FastAPI()
    test_app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=6,
        enabled=True,
    )
    test_app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(test_app) as client:
            limiter = _find_rate_limiter(test_app)

            # 1. Normal login JSON body -> reaches FastAPI handler & returns expected 401
            normal = client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong"},
            )
            assert normal.status_code == 401
            assert len(limiter.account_requests) == 1

            # 2. Empty body -> downstream FastAPI validation returns 422, no crash
            empty = client.post(
                "/api/v1/auth/login",
                content=b"",
                headers={"Content-Type": "application/json"},
            )
            assert empty.status_code == 422

            # 3. Invalid JSON -> downstream FastAPI validation returns 422, no crash
            invalid = client.post(
                "/api/v1/auth/login",
                content=b"{not-valid-json",
                headers={"Content-Type": "application/json"},
            )
            assert invalid.status_code == 422

            # 4. Content-Length > 8192 valid JSON -> complete body reaches FastAPI (401, not 422)
            oversized_payload = json.dumps(
                {
                    "email": "oversized-cl@example.com",
                    "password": "wrong",
                    "padding": "a" * 9500,
                }
            ).encode("utf-8")
            assert len(oversized_payload) > 8192
            oversized_cl = client.post(
                "/api/v1/auth/login",
                content=oversized_payload,
                headers={"Content-Type": "application/json"},
            )
            assert oversized_cl.status_code == 401

            # 5. Chunked oversized body without Content-Length -> lossless replay to FastAPI
            chunked_payload = json.dumps(
                {
                    "email": "oversized-chunked@example.com",
                    "password": "wrong",
                    "padding": "b" * 9800,
                }
            ).encode("utf-8")
            assert len(chunked_payload) > 8192

            def _chunk_iter():
                for i in range(0, len(chunked_payload), 512):
                    yield chunked_payload[i : i + 512]

            chunked_resp = client.post(
                "/api/v1/auth/login",
                content=_chunk_iter(),
                headers={"Content-Type": "application/json"},
            )
            assert chunked_resp.status_code == 401

            # Oversized bodies did not pollute account buckets, and all 5 counted toward IP cap
            assert len(limiter.account_requests) == 1

            # 6th request allowed; 7th request blocked by IP rate limit (429)
            sixth = client.post(
                "/api/v1/auth/login",
                content=_chunk_iter(),
                headers={"Content-Type": "application/json"},
            )
            assert sixth.status_code == 401
            seventh = client.post(
                "/api/v1/auth/login",
                content=_chunk_iter(),
                headers={"Content-Type": "application/json"},
            )
            assert seventh.status_code == 429
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_chunked_oversized_asgi_stream_replays_losslessly_and_respects_ip_limit() -> None:
    """Explicit multi-chunk ASGI stream without Content-Length replays every byte intact."""
    app = FastAPI()
    observed: list[bytes] = []

    @app.post("/api/v1/auth/login")
    async def inspect_body(request: Request):
        raw = await request.body()
        observed.append(raw)
        parsed = json.loads(raw.decode("utf-8"))
        return {"bytes": len(raw), "email": parsed["email"]}

    app.add_middleware(RateLimitMiddleware, requests_per_minute=2, enabled=True)
    app.middleware_stack = app.build_middleware_stack()
    limiter = _find_rate_limiter(app)

    payload = json.dumps(
        {"email": "stream@example.com", "password": "pw", "pad": "z" * 10000}
    ).encode("utf-8")
    chunks = [payload[i : i + 512] for i in range(0, len(payload), 512)]
    assert len(chunks) > 16

    async def _send_chunked_once() -> tuple[int, bytes]:
        chunk_index = 0
        status_code = 0
        response_body = bytearray()

        async def receive():
            nonlocal chunk_index
            if chunk_index < len(chunks):
                chunk = chunks[chunk_index]
                chunk_index += 1
                more = chunk_index < len(chunks)
                return {"type": "http.request", "body": chunk, "more_body": more}
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            elif message["type"] == "http.response.body":
                response_body.extend(message.get("body", b""))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/auth/login",
            "raw_path": b"/api/v1/auth/login",
            "query_string": b"",
            "headers": [
                (b"host", b"testserver"),
                (b"content-type", b"application/json"),
                (b"transfer-encoding", b"chunked"),
            ],
            "client": ("198.51.100.77", 45678),
            "server": ("testserver", 80),
        }
        await app(scope, receive, send)
        return status_code, bytes(response_body)

    async def _run():
        s1, b1 = await _send_chunked_once()
        s2, _ = await _send_chunked_once()
        s3, _ = await _send_chunked_once()
        return (s1, b1), s2, s3

    (s1, b1), s2, s3 = asyncio.run(_run())
    assert s1 == 200
    assert json.loads(b1.decode("utf-8")) == {"bytes": len(payload), "email": "stream@example.com"}
    assert observed == [payload, payload]
    assert s2 == 200
    assert s3 == 429
    assert len(limiter.account_requests) == 0


def _asgi_build_app_and_post(app: FastAPI):
    app.middleware_stack = app.build_middleware_stack()

    async def _post(
        path: str,
        *,
        method: str = "POST",
        body: bytes = b"",
        client_ip: str = "198.51.100.10",
        headers: list[tuple[bytes, bytes]] | None = None,
    ) -> tuple[int, bytes]:
        sent = False
        status_code = 0
        resp_body = bytearray()

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            elif message["type"] == "http.response.body":
                resp_body.extend(message.get("body", b""))

        req_headers = [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
            *(headers or []),
        ]
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": b"",
            "headers": req_headers,
            "client": (client_ip, 12345),
            "server": ("testserver", 80),
        }
        await app(scope, receive, send)
        return status_code, bytes(resp_body)

    return _post


def test_account_isolation_per_ip_quota_and_capacity_recovery(monkeypatch) -> None:
    """IP/account flooding falls back to IP-only limiting without affecting unrelated IPs."""
    fake_clock = SimpleNamespace(now=2000.0)
    monkeypatch.setattr("app.main.time.monotonic", lambda: fake_clock.now)

    app, _ = _build_rate_limited_test_app(
        requests_per_minute=20,
        trusted_proxies=["10.0.0.1"],
        max_tracked_keys=5,
        max_account_keys=3,
        max_accounts_per_ip=2,
        cleanup_interval_seconds=10.0,
    )
    post = _asgi_build_app_and_post(app)
    limiter = _find_rate_limiter(app)

    async def _run():
        # IP1 sprays 4 distinct emails while max_accounts_per_ip=2 & max_account_keys=3.
        # First 2 get dedicated account buckets; 3rd & 4th fall back to IP-only limiting.
        for idx in range(4):
            payload = json.dumps({"email": f"spray{idx}@example.com", "password": "wrong"}).encode()
            status_code, _ = await post("/api/v1/auth/login", body=payload, client_ip="198.51.100.11")
            assert status_code == 200

        assert len(limiter.requests) == 1
        assert len(limiter.account_requests) == 2

        # Unrelated IP2 is never throttled or denied a new account bucket (global cap still has 1 free)
        p2 = json.dumps({"email": "legit-ip2@example.com", "password": "pw"}).encode()
        s2, _ = await post("/api/v1/auth/login", body=p2, client_ip="198.51.100.22")
        assert s2 == 200
        assert len(limiter.account_requests) == 3

        # Now global max_account_keys=3 is full, yet unrelated IP3 still logs in via IP-only limiting!
        for idx in range(5):
            p3 = json.dumps({"email": f"legit-ip3-{idx}@example.com", "password": "pw"}).encode()
            s3, _ = await post("/api/v1/auth/login", body=p3, client_ip="198.51.100.33")
            assert s3 == 200
        assert len(limiter.account_requests) == 3

        # Separate verified API user is unaffected by login account-bucket saturation
        user_token = create_access_token(str(uuid.uuid4()))
        api_status, _ = await post(
            "/api/v1/bns/ask",
            client_ip="198.51.100.44",
            headers=[(b"authorization", f"Bearer {user_token}".encode("ascii"))],
        )
        assert api_status == 200

        # Advance past 60s window -> both stores and IP-account quotas reset cleanly
        fake_clock.now += 61.0
        fresh_payload = json.dumps({"email": "fresh@example.com", "password": "wrong"}).encode()
        fresh_status, _ = await post("/api/v1/auth/login", body=fresh_payload, client_ip="198.51.100.11")
        assert fresh_status == 200
        assert len(limiter.requests) == 1
        assert len(limiter.account_requests) == 1

    asyncio.run(_run())


def test_nat_stale_account_quotas_expire_independently_of_ip_traffic(monkeypatch) -> None:
    """Ten NAT accounts expire independently even while the same NAT IP remains active."""
    fake_clock = SimpleNamespace(now=3000.0)
    monkeypatch.setattr("app.main.time.monotonic", lambda: fake_clock.now)

    app, _ = _build_rate_limited_test_app(
        requests_per_minute=50,
        max_tracked_keys=100,
        max_account_keys=100,
        max_accounts_per_ip=10,
        cleanup_interval_seconds=10.0,
    )
    post = _asgi_build_app_and_post(app)
    limiter = _find_rate_limiter(app)
    nat_ip = "203.0.113.50"

    async def _run():
        # 1. Ten distinct users behind one NAT log in at t=3000..3005
        for idx in range(10):
            fake_clock.now = 3000.0 + (idx * 0.5)
            body = json.dumps({"email": f"nat-user-{idx}@corp.example", "password": "pw"}).encode()
            status_code, _ = await post("/api/v1/auth/login", body=body, client_ip=nat_ip)
            assert status_code == 200
        assert len(limiter._ip_account_quotas[f"auth-ip:{nat_ip}"]) == 10
        assert len(limiter.account_requests) == 10

        # 2. Continued unrelated traffic from same NAT at t=3050 keeps auth-ip active in self.requests
        fake_clock.now = 3050.0
        reg_status, _ = await post("/api/v1/auth/register", client_ip=nat_ip)
        assert reg_status == 200

        # 3. Account windows from t=3000..3004.5 expire by t=3066 while NAT IP stayed active from t=3050
        fake_clock.now = 3066.0
        assert f"auth-ip:{nat_ip}" in limiter.requests

        # 4. New account identities from the same NAT are admitted cleanly with fresh account buckets
        for idx in range(10):
            body = json.dumps({"email": f"nat-fresh-{idx}@corp.example", "password": "pw"}).encode()
            status_code, _ = await post("/api/v1/auth/login", body=body, client_ip=nat_ip)
            assert status_code == 200
        assert len(limiter._ip_account_quotas[f"auth-ip:{nat_ip}"]) == 10
        assert len(limiter.account_requests) == 10

    asyncio.run(_run())


def test_cleanup_cooldown_prevents_repeated_scans_at_full_capacity(monkeypatch) -> None:
    """Reaching capacity does not trigger full cleanup scans on every incoming request."""
    fake_clock = SimpleNamespace(now=4000.0)
    monkeypatch.setattr("app.main.time.monotonic", lambda: fake_clock.now)

    app, _ = _build_rate_limited_test_app(
        requests_per_minute=2,
        max_tracked_keys=2,
        max_account_keys=2,
        cleanup_interval_seconds=30.0,
        capacity_cleanup_cooldown_seconds=5.0,
    )
    post = _asgi_build_app_and_post(app)
    limiter = _find_rate_limiter(app)

    cleanup_calls = 0
    orig_cleanup = limiter._cleanup_expired

    def _counting_cleanup(now: float) -> None:
        nonlocal cleanup_calls
        cleanup_calls += 1
        orig_cleanup(now)

    monkeypatch.setattr(limiter, "_cleanup_expired", _counting_cleanup)

    async def _run():
        nonlocal cleanup_calls
        # Fill primary capacity with 2 distinct IPs
        assert (await post("/api/v1/bns/ask", client_ip="198.51.100.1"))[0] == 200
        assert (await post("/api/v1/bns/ask", client_ip="198.51.100.2"))[0] == 200
        assert len(limiter.requests) == 2

        cleanup_calls = 0
        # Flood 15 unseen-IP requests within cooldown (< 5s): fails closed with 0 extra scans
        for step in range(15):
            fake_clock.now = 4000.0 + (step * 0.2)
            status_code, _ = await post("/api/v1/bns/ask", client_ip=f"198.51.100.{50 + step}")
            assert status_code == 429
        assert cleanup_calls == 0

        # Advance past capacity cooldown (5s) while buckets are still active: runs at most 1 scan across 10 requests
        for step in range(10):
            fake_clock.now = 4006.0 + (step * 0.2)
            status_code, _ = await post("/api/v1/bns/ask", client_ip=f"198.51.100.{100 + step}")
            assert status_code == 429
        assert cleanup_calls == 1

        # Advance past 60s window expiry -> cleanup reclaims expired buckets and admits unseen IP
        fake_clock.now = 4065.0
        assert (await post("/api/v1/bns/ask", client_ip="198.51.100.200"))[0] == 200
        assert len(limiter.requests) == 1

    asyncio.run(_run())


def test_duplicate_xff_headers_and_ipv4_ipv6_normalization() -> None:
    """Verify duplicate X-Forwarded-For handling, IPv4/IPv6 CIDR matching, and IPv4-mapped IPv6."""
    limiter = RateLimitMiddleware(
        FastAPI(),
        trusted_proxies=["10.0.0.0/8", "fd00::/8", "172.16.0.1"],
    )

    # 1. Duplicate X-Forwarded-For headers: attacker forges 1st header, trusted proxy appends 2nd
    req_dup = _make_scope_request(
        peer_host="10.0.0.5",
        raw_headers=[
            (b"x-forwarded-for", b"1.1.1.1"),
            (b"x-forwarded-for", b"203.0.113.99"),
        ],
    )
    assert limiter._get_client_ip(req_dup) == "203.0.113.99"

    # 2. Duplicate X-Forwarded-For with second header ending in trusted proxy hop
    req_dup_multi = _make_scope_request(
        peer_host="fd00::10",
        raw_headers=[
            (b"x-forwarded-for", b"8.8.8.8"),
            (b"x-forwarded-for", b"2001:0db8:0000:0000:0000:0000:0000:0001, fd00::20"),
        ],
    )
    assert limiter._get_client_ip(req_dup_multi) == "2001:db8::1"

    # 3. Untrusted peer cannot spoof duplicate X-Forwarded-For headers
    req_untrusted_dup = _make_scope_request(
        peer_host="2001:0db8:0000:0000::0042",
        raw_headers=[
            (b"x-forwarded-for", b"1.1.1.1"),
            (b"x-forwarded-for", b"2.2.2.2"),
        ],
    )
    assert limiter._get_client_ip(req_untrusted_dup) == "2001:db8::42"

    # 4. Malformed duplicate X-Forwarded-For rejects safely back to normalized peer IP
    req_bad_dup = _make_scope_request(
        peer_host="::ffff:10.0.0.9",
        raw_headers=[
            (b"x-forwarded-for", b"203.0.113.10"),
            (b"x-forwarded-for", b"not-an-ip"),
        ],
    )
    assert limiter._get_client_ip(req_bad_dup) == "10.0.0.9"

    # 5. IPv4-mapped IPv6 proxy and client normalization + multi-hop IPv4/IPv6 chain
    req_v4_mapped = _make_scope_request(
        peer_host="::ffff:10.1.2.3",
        raw_headers=[
            (b"x-forwarded-for", b"::ffff:198.51.100.77, 172.16.0.1, ::ffff:10.9.9.9"),
        ],
    )
    assert limiter._get_client_ip(req_v4_mapped) == "198.51.100.77"

    # 6. Direct peer normalization (IPv4-mapped IPv6 and expanded IPv6)
    req_direct_mapped = _make_scope_request(peer_host="::ffff:198.51.100.5", headers={})
    assert limiter._get_client_ip(req_direct_mapped) == "198.51.100.5"


def test_asgi_body_chunk_limit_disconnect_exception_and_cancellation() -> None:
    """Verify zero-byte flood cap, disconnect rejection, exception replay, and cancellation safety."""
    # A. Normal chunked small body (< 8192 bytes, < 64 chunks) replays cleanly and extracts email
    app_ok = FastAPI()
    observed_ok: list[bytes] = []

    @app_ok.post("/api/v1/auth/login")
    async def ok_login(request: Request):
        raw = await request.body()
        observed_ok.append(raw)
        return {"email": json.loads(raw)["email"]}

    app_ok.add_middleware(RateLimitMiddleware, requests_per_minute=5, enabled=True)
    app_ok.middleware_stack = app_ok.build_middleware_stack()
    limiter_ok = _find_rate_limiter(app_ok)

    async def _run_normal_and_zero_byte():
        # Normal multi-chunk body
        small_payload = json.dumps({"email": "Chunked.User@Example.COM", "password": "pw"}).encode()
        small_chunks = [small_payload[i : i + 10] for i in range(0, len(small_payload), 10)]
        idx = 0
        status_code = 0
        resp_body = bytearray()

        async def recv_small():
            nonlocal idx
            if idx < len(small_chunks):
                ch = small_chunks[idx]
                idx += 1
                return {"type": "http.request", "body": ch, "more_body": idx < len(small_chunks)}
            return {"type": "http.disconnect"}

        async def send_small(msg):
            nonlocal status_code
            if msg["type"] == "http.response.start":
                status_code = msg["status"]
            elif msg["type"] == "http.response.body":
                resp_body.extend(msg.get("body", b""))

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/auth/login",
            "raw_path": b"/api/v1/auth/login",
            "query_string": b"",
            "headers": [(b"host", b"testserver"), (b"content-type", b"application/json")],
            "client": ("198.51.100.10", 12345),
            "server": ("testserver", 80),
        }
        await app_ok(scope, recv_small, send_small)
        assert status_code == 200
        assert observed_ok == [small_payload]
        assert len(limiter_ok.account_requests) == 1

        # Excessive zero-byte ASGI messages (> 64) stops inspecting at 64, does NOT buffer unboundedly,
        # and still delivers the trailing JSON body intact to downstream FastAPI!
        calls = 0
        status_zero = 0

        async def recv_zero_flood():
            nonlocal calls
            calls += 1
            if calls <= 80:
                return {"type": "http.request", "body": b"", "more_body": True}
            if calls == 81:
                return {"type": "http.request", "body": small_payload, "more_body": False}
            return {"type": "http.disconnect"}

        async def send_zero(msg):
            nonlocal status_zero
            if msg["type"] == "http.response.start":
                status_zero = msg["status"]

        await app_ok(scope, recv_zero_flood, send_zero)
        assert status_zero == 200
        assert observed_ok == [small_payload, small_payload]
        assert len(limiter_ok.account_requests) == 1  # Zero-byte flood skipped email hashing

    asyncio.run(_run_normal_and_zero_byte())

    # B. Client disconnect does NOT invoke downstream endpoint (even if endpoint doesn't read body)
    app_disc = FastAPI()
    downstream_called = False

    @app_disc.post("/api/v1/auth/login")
    async def disc_login():
        nonlocal downstream_called
        downstream_called = True
        return {"ok": True}

    app_disc.add_middleware(RateLimitMiddleware, requests_per_minute=5, enabled=True)
    app_disc.middleware_stack = app_disc.build_middleware_stack()

    async def _run_disconnect():
        step = 0
        status_disc = 0

        async def recv_disc():
            nonlocal step
            step += 1
            if step == 1:
                return {"type": "http.request", "body": b'{"email":', "more_body": True}
            return {"type": "http.disconnect"}

        async def send_disc(msg):
            nonlocal status_disc
            if msg["type"] == "http.response.start":
                status_disc = msg["status"]

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/auth/login",
            "raw_path": b"/api/v1/auth/login",
            "query_string": b"",
            "headers": [(b"host", b"testserver")],
            "client": ("198.51.100.11", 12345),
            "server": ("testserver", 80),
        }
        await app_disc(scope, recv_disc, send_disc)
        assert status_disc == 499
        assert downstream_called is False

    asyncio.run(_run_disconnect())

    # C. Exception & CancelledError after 1st consumed chunk restore consumed message & propagate
    limiter_direct = RateLimitMiddleware(FastAPI(), requests_per_minute=5, enabled=True)

    async def _run_exception_and_cancel():
        async def _make_partial_request(exc_to_raise: BaseException) -> Request:
            call_num = 0

            async def flaky_receive():
                nonlocal call_num
                call_num += 1
                if call_num == 1:
                    return {"type": "http.request", "body": b'{"email":', "more_body": True}
                raise exc_to_raise

            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/v1/auth/login",
                "headers": [],
                "client": ("198.51.100.12", 12345),
                "query_string": b"",
            }
            return Request(scope, receive=flaky_receive)

        # Exception after first chunk -> restores chunk 1 & propagates RuntimeError
        req_exc = await _make_partial_request(RuntimeError("socket reset"))
        with pytest.raises(RuntimeError, match="socket reset"):
            await limiter_direct._extract_login_account_key(req_exc)
        first_replayed = await req_exc.receive()
        assert first_replayed == {"type": "http.request", "body": b'{"email":', "more_body": True}
        with pytest.raises(RuntimeError, match="socket reset"):
            await req_exc.receive()

        # asyncio.CancelledError after first chunk -> restores chunk 1 & does NOT swallow CancelledError
        req_cancel = await _make_partial_request(asyncio.CancelledError())
        with pytest.raises(asyncio.CancelledError):
            await limiter_direct._extract_login_account_key(req_cancel)
        cancel_replayed = await req_cancel.receive()
        assert cancel_replayed == {"type": "http.request", "body": b'{"email":', "more_body": True}

    asyncio.run(_run_exception_and_cancel())


def test_concurrent_requests_cannot_exceed_primary_account_quota_or_capacity() -> None:
    """Concurrent asyncio.gather floods strictly obey primary, account, per-IP quota, and capacity caps."""
    # 1. Primary IP limit concurrency test
    app_ip, _ = _build_rate_limited_test_app(requests_per_minute=5, max_tracked_keys=50)
    post_ip = _asgi_build_app_and_post(app_ip)

    async def _check_primary():
        statuses = await asyncio.gather(
            *[
                post_ip("/api/v1/bns/ask", client_ip="198.51.100.55")
                for _ in range(20)
            ]
        )
        codes = [s for s, _ in statuses]
        assert codes.count(200) == 5
        assert codes.count(429) == 15

    asyncio.run(_check_primary())

    # 2. Account limit concurrency test (same email hammered concurrently from 15 distinct IPs)
    app_acct, _ = _build_rate_limited_test_app(
        requests_per_minute=3, max_tracked_keys=50, max_account_keys=50
    )
    post_acct = _asgi_build_app_and_post(app_acct)
    target_body = json.dumps({"email": "target@example.com", "password": "pw"}).encode()

    async def _check_account():
        statuses = await asyncio.gather(
            *[
                post_acct(
                    "/api/v1/auth/login",
                    body=target_body,
                    client_ip=f"198.51.101.{idx}",
                )
                for idx in range(15)
            ]
        )
        codes = [s for s, _ in statuses]
        assert codes.count(200) == 3
        assert codes.count(429) == 12

    asyncio.run(_check_account())

    # 3. Per-IP distinct-account quota concurrency test
    app_quota, _ = _build_rate_limited_test_app(
        requests_per_minute=30, max_tracked_keys=50, max_account_keys=50, max_accounts_per_ip=4
    )
    post_quota = _asgi_build_app_and_post(app_quota)
    limiter_quota = _find_rate_limiter(app_quota)

    async def _check_quota():
        statuses = await asyncio.gather(
            *[
                post_quota(
                    "/api/v1/auth/login",
                    body=json.dumps({"email": f"user-{idx}@example.com", "password": "pw"}).encode(),
                    client_ip="198.51.102.10",
                )
                for idx in range(12)
            ]
        )
        codes = [s for s, _ in statuses]
        assert all(c == 200 for c in codes)
        assert len(limiter_quota._ip_account_quotas["auth-ip:198.51.102.10"]) == 4
        assert len(limiter_quota.account_requests) == 4

    asyncio.run(_check_quota())

    # 4. Global storage capacity concurrency test
    app_cap, _ = _build_rate_limited_test_app(requests_per_minute=10, max_tracked_keys=5)
    post_cap = _asgi_build_app_and_post(app_cap)
    limiter_cap = _find_rate_limiter(app_cap)

    async def _check_capacity():
        statuses = await asyncio.gather(
            *[
                post_cap("/api/v1/bns/ask", client_ip=f"198.51.103.{idx}")
                for idx in range(20)
            ]
        )
        codes = [s for s, _ in statuses]
        assert codes.count(200) == 5
        assert codes.count(429) == 15
        assert len(limiter_cap.requests) == 5

    asyncio.run(_check_capacity())


def test_jwt_config_error_not_swallowed_while_token_error_falls_back(monkeypatch) -> None:
    """Client token failures fall back to IP, whereas server key/config errors propagate."""
    app, _ = _build_rate_limited_test_app(requests_per_minute=3)

    with TestClient(app) as client:
        limiter = _find_rate_limiter(app)

        # Malformed / forged token -> InvalidTokenError -> safe IP fallback
        for _ in range(3):
            resp = client.post(
                "/api/v1/bns/ask",
                headers={"Authorization": "Bearer forged.jwt.token"},
            )
            assert resp.status_code == 200
        assert "ip:testclient" in limiter.requests

        # Server-side key/config error (PyJWTError outside InvalidTokenError) must propagate
        def _raise_invalid_key(_token: str):
            raise pyjwt.InvalidKeyError("misconfigured verification key")

        monkeypatch.setattr("app.main.decode_access_token", _raise_invalid_key)
        with pytest.raises(pyjwt.InvalidKeyError, match="misconfigured verification key"):
            client.post(
                "/api/v1/bns/ask",
                headers={"Authorization": "Bearer any.token.value"},
            )


def test_change_password_is_rate_limited_without_trusting_unverified_bearer() -> None:
    """USER-02: /users/me/change-password enforces configured IP limits and allows normal flow."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    test_app = FastAPI()
    test_app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=2,
        enabled=True,
    )
    test_app.include_router(api_router, prefix=settings.API_V1_PREFIX)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    test_app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(test_app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "PW Rate User",
                    "email": "pw.ratelimit@example.com",
                    "password": "StrongPass@123",
                },
            )
            assert reg.status_code == 201
            login = client.post(
                "/api/v1/auth/login",
                json={"email": "pw.ratelimit@example.com", "password": "StrongPass@123"},
            )
            assert login.status_code == 200
            valid_token = login.json()["access_token"]

        # Note: register + login above consumed 2/2 auth-ip slots; build a fresh client window
        # for clean password-change assertions without touching time.monotonic.
        test_app_pw = FastAPI()
        test_app_pw.add_middleware(RateLimitMiddleware, requests_per_minute=2, enabled=True)
        test_app_pw.include_router(api_router, prefix=settings.API_V1_PREFIX)
        test_app_pw.dependency_overrides[get_db] = override_get_db

        with TestClient(test_app_pw) as pw_client:
            pw_limiter = _find_rate_limiter(test_app_pw)

            # 1st attempt: wrong current password (400) counts toward auth-ip
            r1 = pw_client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {valid_token}"},
                json={"current_password": "WrongPassword", "new_password": "NewStrongPass@456"},
            )
            assert r1.status_code == 400

            # 2nd attempt: normal successful password change (200) within configured limit
            r2 = pw_client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {valid_token}"},
                json={"current_password": "StrongPass@123", "new_password": "NewStrongPass@456"},
            )
            assert r2.status_code == 200

            # 3rd attempt even with a rotated fake bearer token hits 429 (never trusts unverified JWT)
            r3 = pw_client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": "Bearer rotated-unverified-token"},
                json={"current_password": "NewStrongPass@456", "new_password": "ThirdPass@789"},
            )
            assert r3.status_code == 429
            assert "Retry-After" in r3.headers
            assert "auth-ip:testclient" in pw_limiter.requests
            assert len(pw_limiter.account_requests) == 0
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _setup_change_password_test_db(db_url: str = "sqlite://"):
    engine_kwargs: dict[str, object] = {"connect_args": {"check_same_thread": False}}
    if db_url == "sqlite://":
        engine_kwargs["poolclass"] = StaticPool
    else:
        engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(db_url, **engine_kwargs)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    return engine, override_get_db


def _register_and_login_pw_user(override_get_db, *, email: str) -> tuple[str, str]:
    setup_app = FastAPI()
    setup_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    setup_app.dependency_overrides[get_db] = override_get_db
    with TestClient(setup_app) as setup_client:
        reg = setup_client.post(
            "/api/v1/auth/register",
            json={
                "full_name": "TR01 User",
                "email": email,
                "password": "StrongPass@123",
            },
        )
        assert reg.status_code == 201
        login = setup_client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": "StrongPass@123"},
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        return reg.json()["id"], token


def test_tr01_change_password_limits_same_user_across_distinct_ips() -> None:
    """TR-01: Rotating client IPs with a stolen valid JWT cannot bypass per-user password-change limits."""
    engine, override_get_db = _setup_change_password_test_db()
    try:
        user_id, token = _register_and_login_pw_user(override_get_db, email="tr01.roam@example.com")

        pw_app = FastAPI()
        pw_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=2,
            enabled=True,
            trusted_proxies=["testclient"],
        )
        pw_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        pw_app.dependency_overrides[get_db] = override_get_db

        with TestClient(pw_app) as client:
            limiter = _find_rate_limiter(pw_app)

            r1 = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token}", "X-Forwarded-For": "203.0.113.1"},
                json={"current_password": "Wrong1", "new_password": "NewStrongPass@456"},
            )
            assert r1.status_code == 400

            r2 = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token}", "X-Forwarded-For": "203.0.113.2"},
                json={"current_password": "Wrong2", "new_password": "NewStrongPass@456"},
            )
            assert r2.status_code == 400

            # 3rd attempt from a brand-new IP is blocked by pw-user:{user_id}
            r3 = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token}", "X-Forwarded-For": "203.0.113.3"},
                json={"current_password": "StrongPass@123", "new_password": "NewStrongPass@456"},
            )
            assert r3.status_code == 429
            assert int(r3.headers["Retry-After"]) >= 1
            assert f"pw-user:{user_id}" in limiter.requests
            assert "auth-ip:203.0.113.1" in limiter.requests
            assert "auth-ip:203.0.113.2" in limiter.requests
            assert "auth-ip:203.0.113.3" in limiter.requests
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_tr01_independent_user_buckets_ip_limit_and_untrusted_tokens() -> None:
    """TR-01: Invalid/expired/forged/revoked JWTs never consume user buckets; distinct users isolate."""
    engine, override_get_db = _setup_change_password_test_db()
    try:
        user_a_id, token_a = _register_and_login_pw_user(override_get_db, email="tr01.usera@example.com")
        user_b_id, token_b = _register_and_login_pw_user(override_get_db, email="tr01.userb@example.com")

        pw_app = FastAPI()
        pw_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=2,
            enabled=True,
            trusted_proxies=["testclient"],
        )
        pw_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        pw_app.dependency_overrides[get_db] = override_get_db

        with TestClient(pw_app) as client:
            limiter = _find_rate_limiter(pw_app)

            # 1. User A exhausts their user bucket across IPs .10 and .11
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {token_a}", "X-Forwarded-For": "203.0.113.10"},
                    json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
                ).status_code
                == 400
            )
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {token_a}", "X-Forwarded-For": "203.0.113.11"},
                    json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
                ).status_code
                == 400
            )
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {token_a}", "X-Forwarded-For": "203.0.113.12"},
                    json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
                ).status_code
                == 429
            )

            # 2. Invalid/expired/forged/arbitrary Bearer headers do NOT touch User B's bucket
            forged = pyjwt.encode(
                {"sub": user_b_id, "exp": datetime.now(timezone.utc) + timedelta(minutes=5), "ver": 1},
                "wrong-secret-0123456789abcdef0123456789",
                algorithm="HS256",
            )
            expired = pyjwt.encode(
                {"sub": user_b_id, "exp": datetime.now(timezone.utc) - timedelta(minutes=5), "ver": 1},
                settings.JWT_SECRET_KEY,
                algorithm=settings.JWT_ALGORITHM,
            )
            for idx, bad_hdr in enumerate((
                "Bearer arbitrary-garbage-token",
                f"Bearer {forged}",
                f"Bearer {expired}",
            )):
                resp = client.put(
                    "/api/v1/users/me/change-password",
                    headers={
                        "Authorization": bad_hdr,
                        "X-Forwarded-For": f"203.0.113.{20 + idx}",
                        "X-User-Id": user_b_id,
                    },
                    json={"user_id": user_b_id, "current_password": "StrongPass@123", "new_password": "NewStrongPass@456"},
                )
                assert resp.status_code == 401
            assert f"pw-user:{user_b_id}" not in limiter.requests

            # 3. User B still has a fresh independent user bucket (1st attempt changes password -> 200)
            ok_b = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token_b}", "X-Forwarded-For": "203.0.113.30"},
                json={"current_password": "StrongPass@123", "new_password": "UserBNewPass@456"},
            )
            assert ok_b.status_code == 200
            assert len(limiter.requests[f"pw-user:{user_b_id}"]) == 1

            # 4. Revoked old token_b fails with 401 and does NOT consume pw-user:{user_b_id}
            revoked_b = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token_b}", "X-Forwarded-For": "203.0.113.31"},
                json={"current_password": "UserBNewPass@456", "new_password": "UserBThird@789"},
            )
            assert revoked_b.status_code == 401
            assert len(limiter.requests[f"pw-user:{user_b_id}"]) == 1

            # 5. Existing shared IP limit remains active even across distinct users on the same IP
            # Login fresh User B token (with separate client so we don't spend IP .50 on login)
            login_client = TestClient(pw_app)
            new_b_login = login_client.post(
                "/api/v1/auth/login",
                headers={"X-Forwarded-For": "203.0.113.200"},
                json={"email": "tr01.userb@example.com", "password": "UserBNewPass@456"},
            )
            assert new_b_login.status_code == 200
            new_token_b = new_b_login.json()["access_token"]

            user_c_id, token_c = _register_and_login_pw_user(override_get_db, email="tr01.userc@example.com")
            shared_ip = "203.0.113.50"
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {new_token_b}", "X-Forwarded-For": shared_ip},
                    json={"current_password": "Wrong", "new_password": "UserBThird@789"},
                ).status_code
                == 400
            )
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {token_c}", "X-Forwarded-For": shared_ip},
                    json={"current_password": "Wrong", "new_password": "UserCNew@789"},
                ).status_code
                == 400
            )
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {token_c}", "X-Forwarded-For": shared_ip},
                    json={"current_password": "Wrong", "new_password": "UserCNew@789"},
                ).status_code
                == 429
            )
            assert f"pw-user:{user_a_id}" in limiter.requests
            assert f"pw-user:{user_c_id}" in limiter.requests
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_tr01_user_bucket_storage_bounded_fail_closed_and_cleanup(monkeypatch) -> None:
    """TR-01: Secondary pw-user buckets honor max_tracked_keys, fail closed at capacity, and expire."""
    fake_clock = SimpleNamespace(now=5000.0)
    monkeypatch.setattr("app.main.time.monotonic", lambda: fake_clock.now)

    engine, override_get_db = _setup_change_password_test_db()
    try:
        user_a_id, token_a = _register_and_login_pw_user(override_get_db, email="tr01.cap.a@example.com")
        user_b_id, token_b = _register_and_login_pw_user(override_get_db, email="tr01.cap.b@example.com")

        pw_app = FastAPI()
        pw_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=2,
            enabled=True,
            max_tracked_keys=2,
            cleanup_interval_seconds=10.0,
            trusted_proxies=["testclient"],
        )
        pw_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        pw_app.dependency_overrides[get_db] = override_get_db

        with TestClient(pw_app) as client:
            limiter = _find_rate_limiter(pw_app)

            # Consumes 2 slots: auth-ip:203.0.113.60 and pw-user:{user_a_id}
            assert (
                client.put(
                    "/api/v1/users/me/change-password",
                    headers={"Authorization": f"Bearer {token_a}", "X-Forwarded-For": "203.0.113.60"},
                    json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
                ).status_code
                == 400
            )
            assert len(limiter.requests) == 2

            # Unseen pw-user:{user_b_id} on the same IP fails closed (429) without exceeding cap
            saturated = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token_b}", "X-Forwarded-For": "203.0.113.60"},
                json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
            )
            assert saturated.status_code == 429
            assert saturated.headers["Retry-After"] == "60"
            assert len(limiter.requests) == 2
            assert f"pw-user:{user_b_id}" not in limiter.requests

            # After 60s window expires, cleanup removes stale IP and user_a buckets so user_b enters
            fake_clock.now += 61.0
            admitted = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {token_b}", "X-Forwarded-For": "203.0.113.60"},
                json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
            )
            assert admitted.status_code == 400
            assert f"pw-user:{user_a_id}" not in limiter.requests
            assert f"pw-user:{user_b_id}" in limiter.requests
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_tr01_concurrent_password_changes_respect_limit_atomicity_and_revocation(
    tmp_path: Path,
) -> None:
    """TR-01: Concurrent password-change flood enforces cap, allows at most one 200, revokes prior JWT."""
    # Use a per-test file-backed SQLite DB so concurrent AnyIO worker threads get
    # separate DB connections rather than sharing one StaticPool sqlite3 connection.
    db_file = tmp_path / "tr01_race.db"
    engine, override_get_db = _setup_change_password_test_db(f"sqlite:///{db_file}")
    try:
        # Part 1: Verify exact concurrency limit (5/8) across distinct IPs without mid-flight revocation
        _, wrong_token = _register_and_login_pw_user(override_get_db, email="tr01.flood@example.com")
        pw_app = FastAPI()
        pw_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=5,
            enabled=True,
            max_tracked_keys=50,
        )
        pw_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        pw_app.dependency_overrides[get_db] = override_get_db

        put_req = _asgi_build_app_and_post(pw_app)
        wrong_payload = json.dumps(
            {"current_password": "WrongPassword!", "new_password": "RaceWinnerPass@789"}
        ).encode("utf-8")

        async def _flood_wrong():
            results = await asyncio.gather(
                *[
                    put_req(
                        "/api/v1/users/me/change-password",
                        method="PUT",
                        body=wrong_payload,
                        client_ip=f"198.51.104.{idx}",
                        headers=[(b"authorization", f"Bearer {wrong_token}".encode("ascii"))],
                    )
                    for idx in range(8)
                ]
            )
            return [status_code for status_code, _ in results]

        wrong_codes = asyncio.run(_flood_wrong())
        assert wrong_codes.count(400) == 5
        assert wrong_codes.count(429) == 3

        # Part 2: Concurrent valid password changes allow exactly one 200, fail safely (401/409/429),
        # and cleanly revoke prior tokens via token_version == 2.
        user_id, token = _register_and_login_pw_user(override_get_db, email="tr01.race@example.com")
        payload = json.dumps(
            {"current_password": "StrongPass@123", "new_password": "RaceWinnerPass@789"}
        ).encode("utf-8")

        async def _flood_valid():
            results = await asyncio.gather(
                *[
                    put_req(
                        "/api/v1/users/me/change-password",
                        method="PUT",
                        body=payload,
                        client_ip=f"198.51.105.{idx}",
                        headers=[(b"authorization", f"Bearer {token}".encode("ascii"))],
                    )
                    for idx in range(8)
                ]
            )
            return [status_code for status_code, _ in results]

        codes = asyncio.run(_flood_valid())
        assert codes.count(200) == 1
        assert all(code in (200, 401, 409, 429) for code in codes)
        assert codes.count(429) + codes.count(401) >= 3

        # Verify original JWT is revoked and new password works with ver == 2
        verify_app = FastAPI()
        verify_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        verify_app.dependency_overrides[get_db] = override_get_db
        with TestClient(verify_app) as client:
            assert (
                client.get(
                    "/api/v1/users/me",
                    headers={"Authorization": f"Bearer {token}"},
                ).status_code
                == 401
            )
            old_login = client.post(
                "/api/v1/auth/login",
                json={"email": "tr01.race@example.com", "password": "StrongPass@123"},
            )
            assert old_login.status_code == 401

            new_login = client.post(
                "/api/v1/auth/login",
                json={"email": "tr01.race@example.com", "password": "RaceWinnerPass@789"},
            )
            assert new_login.status_code == 200
            claims = decode_access_token(new_login.json()["access_token"])
            assert claims["sub"] == user_id
            assert claims["ver"] == 2
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_tr01_inactive_user_jwt_rejected_403_without_consuming_user_bucket() -> None:
    """TR-01: Valid JWT for an inactive user receives 403 and never creates pw-user:<id>."""
    engine, override_get_db = _setup_change_password_test_db()
    try:
        inactive_user_id, valid_jwt = _register_and_login_pw_user(
            override_get_db,
            email="tr01.inactive@example.com",
        )

        # Deactivate user in DB while their JWT signature/claims remain valid
        db_gen = override_get_db()
        db = next(db_gen)
        try:
            db.execute(
                update(User)
                .where(User.id == uuid.UUID(inactive_user_id))
                .values(is_active=False)
            )
            db.commit()
        finally:
            next(db_gen, None)

        pw_app = FastAPI()
        pw_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=2,
            enabled=True,
            trusted_proxies=["testclient"],
        )
        pw_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        pw_app.dependency_overrides[get_db] = override_get_db

        with TestClient(pw_app) as client:
            limiter = _find_rate_limiter(pw_app)

            resp = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {valid_jwt}", "X-Forwarded-For": "203.0.113.70"},
                json={"current_password": "StrongPass@123", "new_password": "NewStrongPass@456"},
            )
            assert resp.status_code == 403
            assert resp.json() == {"detail": "Account is inactive"}
            assert f"pw-user:{inactive_user_id}" not in limiter.requests
            assert "auth-ip:203.0.113.70" in limiter.requests
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_user03_lifespan_warms_dummy_hash_only_outside_test_env(monkeypatch) -> None:
    """USER-03: create_app lifespan warms get_dummy_password_hash in non-test environments only."""
    get_dummy_password_hash.cache_clear()
    warm_calls = 0

    def _counting_hash(pw: str) -> str:
        nonlocal warm_calls
        warm_calls += 1
        return f"$argon2id$warm${warm_calls}"

    monkeypatch.setattr("app.core.security.hash_password", _counting_hash)
    try:
        test_app = create_app(settings)
        with TestClient(test_app) as client:
            assert client.get("/api/v1/health").status_code == 200
        assert warm_calls == 0

        from pydantic import SecretStr

        prod_settings = settings.model_copy(
            update={
                "ENVIRONMENT": "production",
                "JWT_SECRET_KEY": "prod-secret-key-with-sufficient-entropy-32+",
                "BACKEND_CORS_ORIGINS": ["https://nyayaai.example.com"],
                "PARSER_BACKEND": "sidecar",
                "PARSER_SIDECAR_URL": "http://parser-sandbox.internal:8090",
                "PARSER_SIDECAR_TOKEN": SecretStr("ProdSidecar_TestTok_9f4b8a7c2e1d6034!"),
            }
        )
        prod_app = create_app(prod_settings)
        with TestClient(prod_app) as prod_client:
            assert prod_client.get("/api/v1/health").status_code == 200
        assert warm_calls == 1
    finally:
        get_dummy_password_hash.cache_clear()


def test_rate_limit_store_protocol_and_inmemory_direct_parity() -> None:
    """Phase 2A: InMemoryRateLimitStore conforms to RateLimitStore protocol and enforces bounds."""
    fake_now = 6000.0
    store = InMemoryRateLimitStore(
        max_tracked_keys=2,
        max_account_keys=2,
        max_accounts_per_ip=2,
        time_fn=lambda: fake_now,
    )
    assert isinstance(store, RateLimitStore)

    with pytest.raises(ValueError, match="max_tracked_keys"):
        InMemoryRateLimitStore(max_tracked_keys=0)
    with pytest.raises(ValueError, match="max_accounts_per_ip"):
        InMemoryRateLimitStore(max_accounts_per_ip=0)
    with pytest.raises(ValueError, match="max_account_keys"):
        InMemoryRateLimitStore(max_account_keys=0)

    async def _run():
        assert await store.ping() is True
        d1 = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.1",
            acct_key="auth-acct:one",
            requests_per_minute=2,
        )
        assert d1 == RateLimitDecision(allowed=True)

        d2 = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.1",
            acct_key="auth-acct:one",
            requests_per_minute=2,
        )
        assert d2.allowed is True

        # 3rd request hits window limit
        d3 = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.1",
            acct_key="auth-acct:one",
            requests_per_minute=2,
        )
        assert d3.allowed is False
        assert d3.status_code == 429
        assert d3.retry_after == "60"

        # Secondary post-auth user bucket fills remaining slot (2 of 2) then blocks 3rd key at capacity
        u1 = await store.check_and_record_authenticated_user(
            user_key="pw-user:user-1",
            requests_per_minute=2,
        )
        assert u1.allowed is True

        u_cap = await store.check_and_record_authenticated_user(
            user_key="pw-user:user-2",
            requests_per_minute=2,
        )
        assert u_cap.allowed is False
        assert u_cap.status_code == 429
        assert u_cap.retry_after == "60"

        for bad_rpm in (0, -1):
            with pytest.raises(ValueError, match="requests_per_minute"):
                await store.check_and_record_request(
                    primary_key="auth-ip:198.51.100.1",
                    acct_key=None,
                    requests_per_minute=bad_rpm,
                )
            with pytest.raises(ValueError, match="requests_per_minute"):
                await store.check_and_record_authenticated_user(
                    user_key="pw-user:user-1",
                    requests_per_minute=bad_rpm,
                )
        await store.close()

    for method_name in (
        "check_and_record_request",
        "check_and_record_authenticated_user",
        "ping",
        "close",
    ):
        assert inspect.iscoroutinefunction(getattr(store, method_name))

    asyncio.run(_run())


def test_rate_limit_middleware_truly_awaits_async_store_methods() -> None:
    """Phase 2B Step 1: Middleware and auth-user enforcement genuinely await async store coroutines."""
    engine, override_get_db = _setup_change_password_test_db()
    try:
        user_id, valid_jwt = _register_and_login_pw_user(
            override_get_db,
            email="phase2b.async.await@example.com",
        )

        class _AsyncHopStore:
            def __init__(self) -> None:
                self.ingress_awaited = 0
                self.user_awaited = 0

            async def check_and_record_request(
                self, *, primary_key: str, acct_key: str | None, requests_per_minute: int
            ) -> RateLimitDecision:
                await asyncio.sleep(0)
                self.ingress_awaited += 1
                return RateLimitDecision(allowed=True)

            async def check_and_record_authenticated_user(
                self, *, user_key: str, requests_per_minute: int
            ) -> RateLimitDecision:
                await asyncio.sleep(0)
                self.user_awaited += 1
                assert user_key == f"pw-user:{user_id}"
                return RateLimitDecision(allowed=True)

            async def ping(self) -> bool:
                await asyncio.sleep(0)
                return True

            async def close(self) -> None:
                await asyncio.sleep(0)

        async_store = _AsyncHopStore()
        assert isinstance(async_store, RateLimitStore)

        async_app = FastAPI()
        async_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=5,
            enabled=True,
            store=async_store,
        )
        async_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        async_app.dependency_overrides[get_db] = override_get_db

        with TestClient(async_app) as client:
            resp = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {valid_jwt}"},
                json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
            )
            assert resp.status_code == 400
            assert async_store.ingress_awaited == 1
            assert async_store.user_awaited == 1
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_rate_limit_middleware_custom_store_injection_and_rejection() -> None:
    """Phase 2A: RateLimitMiddleware delegates cleanly to any custom RateLimitStore."""
    engine, override_get_db = _setup_change_password_test_db()
    try:
        user_id, valid_jwt = _register_and_login_pw_user(
            override_get_db,
            email="phase2a.store@example.com",
        )

        class _SelectiveDenyStore:
            def __init__(self) -> None:
                self.ingress_calls: list[tuple[str, str | None]] = []
                self.user_calls: list[str] = []
                self.deny_ingress = False
                self.deny_user = False

            async def check_and_record_request(
                self, *, primary_key: str, acct_key: str | None, requests_per_minute: int
            ) -> RateLimitDecision:
                self.ingress_calls.append((primary_key, acct_key))
                if self.deny_ingress:
                    return RateLimitDecision(
                        allowed=False,
                        status_code=503,
                        detail="Rate limiting service temporarily unavailable.",
                        retry_after="60",
                    )
                return RateLimitDecision(allowed=True)

            async def check_and_record_authenticated_user(
                self, *, user_key: str, requests_per_minute: int
            ) -> RateLimitDecision:
                self.user_calls.append(user_key)
                if self.deny_user:
                    return RateLimitDecision(
                        allowed=False,
                        status_code=503,
                        detail="Rate limiting service temporarily unavailable.",
                        retry_after="60",
                    )
                return RateLimitDecision(allowed=True)

            async def ping(self) -> bool:
                return True

            async def close(self) -> None:
                return None

        custom_store = _SelectiveDenyStore()
        assert isinstance(custom_store, RateLimitStore)

        test_app = FastAPI()
        test_app.add_middleware(
            RateLimitMiddleware,
            requests_per_minute=5,
            enabled=True,
            store=custom_store,
        )
        test_app.include_router(api_router, prefix=settings.API_V1_PREFIX)
        test_app.dependency_overrides[get_db] = override_get_db

        with TestClient(test_app) as client:
            limiter = _find_rate_limiter(test_app)
            for attr in ("requests", "account_requests", "_ip_account_quotas"):
                with pytest.raises(AttributeError):
                    getattr(limiter, attr)

            # 1. Allowed ingress + allowed post-auth user -> hits endpoint (400 wrong password)
            ok_resp = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {valid_jwt}"},
                json={"current_password": "Wrong", "new_password": "NewStrongPass@456"},
            )
            assert ok_resp.status_code == 400
            assert custom_store.user_calls == [f"pw-user:{user_id}"]

            # 2. Denied post-auth user -> 503 with Retry-After before password verification runs
            custom_store.deny_user = True
            denied_user = client.put(
                "/api/v1/users/me/change-password",
                headers={"Authorization": f"Bearer {valid_jwt}"},
                json={"current_password": "StrongPass@123", "new_password": "NewStrongPass@456"},
            )
            assert denied_user.status_code == 503
            assert denied_user.json() == {"detail": "Rate limiting service temporarily unavailable."}
            assert denied_user.headers["Retry-After"] == "60"

            # 3. Denied ingress -> 503 with Retry-After before downstream endpoint or auth runs
            custom_store.deny_ingress = True
            denied_ingress = client.post("/api/v1/bns/ask", json={"question": "Section 103"})
            assert denied_ingress.status_code == 503
            assert denied_ingress.headers["Retry-After"] == "60"
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
