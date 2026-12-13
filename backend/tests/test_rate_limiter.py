"""Offline security tests for RateLimitMiddleware (AUTH-01 & AUTH-02)."""

from __future__ import annotations

import asyncio
import hashlib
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
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.requests import ClientDisconnect

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.v1.router import api_router
from app.core.config import settings
from app.core.jwt import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import RateLimitMiddleware, rate_limit_enabled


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
            "method": "POST",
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
