import asyncio
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
import hashlib
import ipaddress
import json
import time
from uuid import UUID

import jwt
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import ClientDisconnect

from app.api.v1.router import api_router
from app.core.config import Settings, settings
from app.core.jwt import decode_access_token
from app.core.security import get_dummy_password_hash

_AUTH_RATE_LIMITED_PREFIXES = (
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/users/me/change-password",
)
_LLM_RATE_LIMITED_PREFIXES = (
    "/api/v1/complaints/chat",
    "/api/v1/constitution/ask",
    "/api/v1/bns/ask",
)

_MAX_INSPECTED_BODY_BYTES = 8192
_MAX_INSPECTED_ASGI_MESSAGES = 64


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Bounded in-memory sliding-window rate limiter for auth and LLM-backed endpoints."""

    def __init__(
        self,
        app,
        requests_per_minute: int = 30,
        enabled: bool = True,
        trusted_proxies: list[str] | None = None,
        max_tracked_keys: int = 10_000,
        cleanup_interval_seconds: float = 30.0,
        max_account_keys: int | None = None,
        max_accounts_per_ip: int = 10,
        capacity_cleanup_cooldown_seconds: float | None = None,
    ):
        super().__init__(app)
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")
        if max_tracked_keys <= 0:
            raise ValueError("max_tracked_keys must be positive.")
        if max_accounts_per_ip <= 0:
            raise ValueError("max_accounts_per_ip must be positive.")

        self.requests_per_minute = int(requests_per_minute)
        self.enabled = bool(enabled)
        self.max_tracked_keys = int(max_tracked_keys)
        self.max_account_keys = (
            int(max_account_keys)
            if max_account_keys is not None
            else max(1, self.max_tracked_keys // 2)
        )
        self.max_accounts_per_ip = int(max_accounts_per_ip)
        self.cleanup_interval_seconds = max(1.0, float(cleanup_interval_seconds))
        self.capacity_cleanup_cooldown_seconds = (
            max(1.0, float(capacity_cleanup_cooldown_seconds))
            if capacity_cleanup_cooldown_seconds is not None
            else max(1.0, min(self.cleanup_interval_seconds, 5.0))
        )
        self.trusted_proxies = set(trusted_proxies or [])
        self._trusted_networks, self._trusted_exact_hosts = self._parse_trusted_proxies(
            trusted_proxies or []
        )
        # Primary store: IP and verified-user buckets (bounded to max_tracked_keys)
        self.requests: OrderedDict[str, list[float]] = OrderedDict()
        # Isolated store: hashed login account buckets + bounded per-IP unseen-account quotas
        self.account_requests: OrderedDict[str, list[float]] = OrderedDict()
        self._ip_account_quotas: dict[str, dict[str, float]] = {}
        self._lock = asyncio.Lock()
        self._last_cleanup: float = 0.0

    @staticmethod
    def _normalize_ip(
        raw_host: str | None,
    ) -> tuple[ipaddress.IPv4Address | ipaddress.IPv6Address | None, str]:
        cleaned = (raw_host or "").strip()
        if not cleaned:
            return None, "unknown"
        try:
            addr = ipaddress.ip_address(cleaned)
        except ValueError:
            return None, cleaned
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
            addr = addr.ipv4_mapped
        return addr, str(addr)

    @staticmethod
    def _parse_trusted_proxies(
        entries: list[str],
    ) -> tuple[tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...], frozenset[str]]:
        networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        exact_hosts: set[str] = set()
        for raw in entries:
            cleaned = (raw or "").strip()
            if not cleaned:
                continue
            try:
                net = ipaddress.ip_network(cleaned, strict=False)
                if (
                    isinstance(net, ipaddress.IPv6Network)
                    and net.prefixlen == 128
                    and net.network_address.ipv4_mapped is not None
                ):
                    net = ipaddress.ip_network(f"{net.network_address.ipv4_mapped}/32")
                networks.append(net)
            except ValueError:
                # Preserve non-IP hostnames safely if configured without failing startup.
                exact_hosts.add(cleaned)
        return tuple(networks), frozenset(exact_hosts)

    def _is_trusted_proxy(self, host: str | None) -> bool:
        if not host or not host.strip():
            return False
        raw_cleaned = host.strip()
        addr, normalized = self._normalize_ip(raw_cleaned)
        if normalized in self._trusted_exact_hosts or raw_cleaned in self._trusted_exact_hosts:
            return True
        if addr is None:
            return False
        return any(addr.version == net.version and addr in net for net in self._trusted_networks)

    @staticmethod
    def _verify_bearer_subject(request: Request) -> str | None:
        """Return verified JWT `sub` UUID only when signature, `sub`, and `exp` validate."""
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            return None
        parts = auth_header.split(None, 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        token = parts[1].strip()
        if not token:
            return None

        try:
            payload = decode_access_token(token)
            if not isinstance(payload, dict):
                return None
            # Explicitly require `exp` and valid UUID `sub` so non-expiring or malformed
            # tokens cannot claim a custom rate-limit bucket.
            if payload.get("exp") is None or "sub" not in payload:
                return None
            user_id = UUID(str(payload["sub"]))
            return str(user_id)
        except (jwt.InvalidTokenError, ValueError, TypeError):
            # Catch InvalidTokenError (all client token/signature/claim failures) while
            # letting non-token PyJWTError server misconfigurations (e.g. InvalidKeyError) surface.
            return None

    async def _extract_login_account_key(self, request: Request) -> str | None:
        """Inspect up to 8192 bytes / 64 ASGI messages safely and hash normalized login email."""
        if request.method.upper() != "POST" or not request.url.path.startswith("/api/v1/auth/login"):
            return None
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                if int(content_length) > _MAX_INSPECTED_BODY_BYTES or int(content_length) < 0:
                    return None
            except ValueError:
                return None

        # Fast path when Starlette already cached `_body` on this request.
        cached_body = getattr(request, "_body", None)
        if cached_body is not None:
            body = cached_body
            if not body or len(body) > _MAX_INSPECTED_BODY_BYTES:
                return None
        else:
            original_receive = request._receive
            buffered_messages: deque[dict] = deque()
            chunks: list[bytes] = []
            total_bytes = 0
            limit_exceeded = False
            reached_eof = False
            committed_body = False

            try:
                while True:
                    msg = await original_receive()
                    buffered_messages.append(msg)
                    msg_type = msg.get("type")

                    if msg_type == "http.disconnect":
                        request._is_disconnected = True
                        raise ClientDisconnect()

                    if msg_type == "http.request":
                        chunk = msg.get("body", b"")
                        if chunk:
                            chunks.append(chunk)
                            total_bytes += len(chunk)
                        if total_bytes > _MAX_INSPECTED_BODY_BYTES:
                            limit_exceeded = True
                            break
                        if not msg.get("more_body", False):
                            reached_eof = True
                            break

                    if len(buffered_messages) >= _MAX_INSPECTED_ASGI_MESSAGES:
                        limit_exceeded = True
                        break

                if not limit_exceeded and reached_eof:
                    body = b"".join(chunks)
                    request._body = body
                    request._stream_consumed = False
                    committed_body = True
                else:
                    return None
            finally:
                # Guarantee any already-consumed messages stay buffered ahead of original_receive
                # even on early exit, chunk-count/size limit, disconnect, exception, or cancel.
                if not committed_body and buffered_messages:
                    async def _prefix_replay_receive():
                        if buffered_messages:
                            return buffered_messages.popleft()
                        return await original_receive()

                    request._receive = _prefix_replay_receive
                    request._stream_consumed = False

            if not body:
                return None

        try:
            parsed = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return None
        if not isinstance(parsed, dict):
            return None
        raw_email = parsed.get("email")
        if not isinstance(raw_email, str):
            return None
        norm_email = raw_email.strip().lower()
        if not norm_email or len(norm_email) > 320:
            return None
        digest = hashlib.sha256(f"auth-login:{norm_email}".encode("utf-8")).hexdigest()[:32]
        return f"auth-acct:{digest}"

    async def _get_client_keys(self, request: Request) -> tuple[str, str | None]:
        """Return (primary_key, optional_login_account_key) for the request path."""
        path = request.url.path
        client_ip = self._get_client_ip(request)

        # Auth endpoints NEVER trust Authorization headers as rate-limit identity.
        if any(path.startswith(p) for p in _AUTH_RATE_LIMITED_PREFIXES):
            acct_key = await self._extract_login_account_key(request)
            return f"auth-ip:{client_ip}", acct_key

        # LLM endpoints only bucket by user ID after full cryptographic JWT verification.
        verified_sub = self._verify_bearer_subject(request)
        if verified_sub is not None:
            return f"user:{verified_sub}", None
        return f"ip:{client_ip}", None

    def _get_client_ip(self, request: Request) -> str:
        """Resolve normalized client IP, walking right-to-left across verified trusted proxies."""
        raw_peer = request.client.host if request.client and request.client.host else None
        _, peer_host = self._normalize_ip(raw_peer)
        if not self._is_trusted_proxy(peer_host):
            return peer_host

        forwarded_values = request.headers.getlist("x-forwarded-for")
        if not forwarded_values:
            return peer_host

        hops = [
            hop.strip()
            for header_val in forwarded_values
            for hop in header_val.split(",")
            if hop.strip()
        ]
        if not hops:
            return peer_host

        for raw_hop in reversed(hops):
            try:
                parsed_hop = ipaddress.ip_address(raw_hop)
            except ValueError:
                # Reject malformed forwarded addresses rather than trusting spoofed strings.
                return peer_host
            if isinstance(parsed_hop, ipaddress.IPv6Address) and parsed_hop.ipv4_mapped is not None:
                parsed_hop = parsed_hop.ipv4_mapped
            normalized_hop = str(parsed_hop)
            if self._is_trusted_proxy(normalized_hop):
                continue
            return normalized_hop

        return peer_host

    def _is_rate_limited_endpoint(self, path: str) -> bool:
        """Check if endpoint should be rate limited."""
        return any(
            path.startswith(p)
            for p in (*_LLM_RATE_LIMITED_PREFIXES, *_AUTH_RATE_LIMITED_PREFIXES)
        )

    @staticmethod
    def _prune_store(store: OrderedDict[str, list[float]], minute_ago: float) -> list[str]:
        expired: list[str] = []
        for key, timestamps in store.items():
            valid = [ts for ts in timestamps if ts > minute_ago]
            if valid:
                store[key] = valid
            else:
                expired.append(key)
        for key in expired:
            del store[key]
        return expired

    def _prune_ip_account_quotas(self, minute_ago: float) -> None:
        empty_ips: list[str] = []
        for pkey, acct_times in self._ip_account_quotas.items():
            stale = [akey for akey, ts in acct_times.items() if ts <= minute_ago]
            for akey in stale:
                del acct_times[akey]
            if not acct_times:
                empty_ips.append(pkey)
        for pkey in empty_ips:
            del self._ip_account_quotas[pkey]

    def _maybe_cleanup(self, now: float) -> None:
        elapsed_since_cleanup = now - self._last_cleanup
        at_capacity = (
            len(self.requests) >= self.max_tracked_keys
            or len(self.account_requests) >= self.max_account_keys
        )
        if (
            elapsed_since_cleanup >= self.cleanup_interval_seconds
            or (at_capacity and elapsed_since_cleanup >= self.capacity_cleanup_cooldown_seconds)
        ):
            self._cleanup_expired(now)

    def _check_bucket_limit(
        self,
        store: OrderedDict[str, list[float]],
        key: str,
        now: float,
    ) -> tuple[list[float], tuple[str, str] | None]:
        minute_ago = now - 60.0
        valid = [ts for ts in store.get(key, []) if ts > minute_ago]
        if len(valid) >= self.requests_per_minute:
            if valid:
                store[key] = valid
                store.move_to_end(key)
            oldest = min(valid) if valid else now
            retry_after = str(int(max(1, oldest + 60.0 - now)))
            return valid, (
                f"Rate limit exceeded. Maximum {self.requests_per_minute} requests per minute.",
                retry_after,
            )
        return valid, None

    async def enforce_authenticated_user_limit(self, user_key: str) -> None:
        """Enforce bounded per-user sliding-window limit after full authentication."""
        if not self.enabled:
            return

        async with self._lock:
            now = time.monotonic()
            self._maybe_cleanup(now)

            if user_key not in self.requests and len(self.requests) >= self.max_tracked_keys:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit capacity reached. Please retry shortly.",
                    headers={"Retry-After": "60"},
                )

            valid, error = self._check_bucket_limit(self.requests, user_key, now)
            if error is not None:
                detail, retry_after = error
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=detail,
                    headers={"Retry-After": retry_after},
                )

            self.requests[user_key] = [*valid, now]
            self.requests.move_to_end(user_key)

    def _cleanup_expired(self, now: float) -> None:
        """Remove expired entries from primary/account buckets and prune IP account quotas."""
        minute_ago = now - 60.0
        expired_primary = self._prune_store(self.requests, minute_ago)
        for pkey in expired_primary:
            self._ip_account_quotas.pop(pkey, None)
        self._prune_store(self.account_requests, minute_ago)
        self._prune_ip_account_quotas(minute_ago)
        self._last_cleanup = now

    def _resolve_account_bucket_key(
        self, primary_key: str, acct_key: str, now: float
    ) -> str | None:
        """Select account bucket while bounding per-IP distinct emails & global account storage.

        Returns None when per-IP quota or global account capacity is full so the request falls
        back to IP-only rate limiting rather than cross-user shared overflow buckets.
        """
        minute_ago = now - 60.0
        ip_accounts = self._ip_account_quotas.get(primary_key)
        if ip_accounts is not None:
            stale = [akey for akey, ts in ip_accounts.items() if ts <= minute_ago]
            for akey in stale:
                del ip_accounts[akey]
            if not ip_accounts:
                del self._ip_account_quotas[primary_key]
                ip_accounts = None

        if acct_key in self.account_requests:
            if ip_accounts is not None and acct_key in ip_accounts:
                ip_accounts[acct_key] = now
            return acct_key

        if ip_accounts is not None and len(ip_accounts) >= self.max_accounts_per_ip:
            return None

        if len(self.account_requests) >= self.max_account_keys:
            return None

        self._ip_account_quotas.setdefault(primary_key, {})[acct_key] = now
        return acct_key

    async def dispatch(self, request: Request, call_next):
        if not self.enabled or not self._is_rate_limited_endpoint(request.url.path):
            return await call_next(request)

        try:
            primary_key, acct_key = await self._get_client_keys(request)
        except ClientDisconnect:
            return JSONResponse(
                status_code=499,
                content={"detail": "Client disconnected before completing request."},
            )

        async with self._lock:
            now = time.monotonic()
            self._maybe_cleanup(now)

            # Fail closed on unseen primary keys if primary store remains full after cleanup
            # so active buckets cannot be evicted and storage stays strictly bounded.
            if primary_key not in self.requests and len(self.requests) >= self.max_tracked_keys:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Rate limit capacity reached. Please retry shortly."
                    },
                    headers={"Retry-After": "60"},
                )

            primary_valid, primary_error = self._check_bucket_limit(self.requests, primary_key, now)
            if primary_error is not None:
                detail, retry_after = primary_error
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": detail},
                    headers={"Retry-After": retry_after},
                )

            resolved_acct_key: str | None = None
            acct_valid: list[float] = []
            if acct_key is not None:
                resolved_acct_key = self._resolve_account_bucket_key(primary_key, acct_key, now)
            if resolved_acct_key is not None:
                acct_valid, acct_error = self._check_bucket_limit(
                    self.account_requests, resolved_acct_key, now
                )
                if acct_error is not None:
                    detail, retry_after = acct_error
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content={"detail": detail},
                        headers={"Retry-After": retry_after},
                    )

            self.requests[primary_key] = [*primary_valid, now]
            self.requests.move_to_end(primary_key)
            if resolved_acct_key is not None:
                self.account_requests[resolved_acct_key] = [*acct_valid, now]
                self.account_requests.move_to_end(resolved_acct_key)

        request.state._rate_limiter = self
        return await call_next(request)


def create_app(app_settings: Settings = settings) -> FastAPI:
    """Create configured FastAPI application with environment-appropriate security controls."""
    is_production = app_settings.ENVIRONMENT == "production"
    cors_origins = list(app_settings.BACKEND_CORS_ORIGINS)
    if is_production and any(
        (origin or "").strip() == "*" or "*" in (origin or "")
        for origin in cors_origins
    ):
        raise ValueError(
            "Wildcard CORS origins are prohibited when credentials are enabled in production."
        )

    @asynccontextmanager
    async def _lifespan(_application: FastAPI):
        if app_settings.ENVIRONMENT != "test":
            get_dummy_password_hash()
        yield

    application = FastAPI(
        title=app_settings.APP_NAME,
        description="AI-Powered Indian Legal Assistance Platform",
        version=app_settings.APP_VERSION,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
        lifespan=_lifespan,
    )

    # Configure CORS
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Add rate limiting middleware (disabled in test environment)
    application.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=30,
        enabled=app_settings.ENVIRONMENT != "test",
        trusted_proxies=app_settings.TRUSTED_PROXIES,
    )

    # Register versioned API routes
    application.include_router(
        api_router,
        prefix=app_settings.API_V1_PREFIX,
    )

    @application.get("/", tags=["Root"])
    async def root():
        payload = {
            "message": "Welcome to NyayaAI API",
            "version": app_settings.APP_VERSION,
        }
        if not is_production:
            payload["documentation"] = "/docs"
        return payload

    return application


rate_limit_enabled = settings.ENVIRONMENT != "test"
app = create_app(settings)
