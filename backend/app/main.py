import asyncio
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager
import hashlib
import ipaddress
import json
import logging
import time
from uuid import UUID

import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import ClientDisconnect

from app.api.v1.router import api_router
from app.core.config import Settings, settings
from app.core.jwt import decode_access_token
from app.core.document_admission import DocumentAdmissionController
from app.core.document_metrics import DocumentObservability
from app.core.rate_limit import InMemoryRateLimitStore, RateLimitDecision, RateLimitStore
from app.core.redis_client import (
    RedisClientManager,
    RedisConnectionError,
    format_safe_redis_target,
    sanitize_redis_error,
)
from app.core.redis_store import RedisRateLimitStore
from app.core.security import get_dummy_password_hash
from app.db.session import SessionLocal
from app.services.document_crypto import DocumentCryptoError, DocumentKeyring
from app.services.document_parser import (
    DockerContainerSandboxParser,
    DocumentParserSandboxProtocol,
    SidecarParserClient,
    SubprocessIsolatedParser,
    TesseractCliOcrService,
)
from app.services.document_processor import NyayaDocumentJobProcessor
from app.services.document_storage_service import LocalPrivateStorageService
from app.services.document_worker import DocumentWorkerProtocol
from app.services.document_worker_v2 import (
    ClaimedDocumentJobProcessor,
    DocumentWorkerV2,
    PostgresAdvisoryLeaderLock,
    WorkerLeadershipProtocol,
)

logger = logging.getLogger(__name__)

_AUTH_RATE_LIMITED_PREFIXES = (
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/users/me/change-password",
)
_LLM_RATE_LIMITED_PREFIXES = (
    "/api/v1/complaints/chat",
    "/api/v1/constitution/ask",
    "/api/v1/bns/ask",
    "/api/v1/retrieval/search",
    "/api/v1/retrieval/answer",
)

_MAX_INSPECTED_BODY_BYTES = 8192
_MAX_INSPECTED_ASGI_MESSAGES = 64

_ALLOWED_CORS_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
_ALLOWED_CORS_HEADERS = [
    "Authorization",
    "Content-Type",
    "Idempotency-Key",
    "X-Correlation-ID",
    "Accept",
    "Origin",
]
_EXPOSED_CORS_HEADERS = ["X-Correlation-ID", "Retry-After"]


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach baseline HTTP security headers across all FastAPI responses."""

    def __init__(self, app, *, enable_hsts: bool = False):
        super().__init__(app)
        self.enable_hsts = bool(enable_hsts)

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if self.enable_hsts:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware enforcing IP, login-account, and verified-user limits via a RateLimitStore."""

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
        store: RateLimitStore | None = None,
    ):
        super().__init__(app)
        if requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")

        self.requests_per_minute = int(requests_per_minute)
        self.enabled = bool(enabled)
        self.trusted_proxies = set(trusted_proxies or [])
        self._trusted_networks, self._trusted_exact_hosts = self._parse_trusted_proxies(
            trusted_proxies or []
        )

        if store is None:
            self.store: RateLimitStore = InMemoryRateLimitStore(
                max_tracked_keys=max_tracked_keys,
                cleanup_interval_seconds=cleanup_interval_seconds,
                max_account_keys=max_account_keys,
                max_accounts_per_ip=max_accounts_per_ip,
                capacity_cleanup_cooldown_seconds=capacity_cleanup_cooldown_seconds,
                time_fn=lambda: time.monotonic(),
                on_cleanup=lambda now: self._cleanup_expired(now),
            )
        else:
            self.store = store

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

    @property
    def requests(self):
        if isinstance(self.store, InMemoryRateLimitStore):
            return self.store.requests
        raise AttributeError("In-memory 'requests' store is not exposed by this RateLimitStore")

    @property
    def account_requests(self):
        if isinstance(self.store, InMemoryRateLimitStore):
            return self.store.account_requests
        raise AttributeError(
            "In-memory 'account_requests' store is not exposed by this RateLimitStore"
        )

    @property
    def _ip_account_quotas(self):
        if isinstance(self.store, InMemoryRateLimitStore):
            return self.store._ip_account_quotas
        raise AttributeError(
            "In-memory '_ip_account_quotas' store is not exposed by this RateLimitStore"
        )

    def _cleanup_expired(self, now: float) -> None:
        if isinstance(self.store, InMemoryRateLimitStore):
            self.store._cleanup_expired(now)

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

    async def enforce_authenticated_user_limit(self, user_key: str) -> None:
        """Enforce bounded per-user sliding-window limit after full authentication."""
        if not self.enabled:
            return

        decision = await self.store.check_and_record_authenticated_user(
            user_key=user_key,
            requests_per_minute=self.requests_per_minute,
        )
        if not decision.allowed:
            headers = {"Retry-After": decision.retry_after} if decision.retry_after else None
            raise HTTPException(
                status_code=decision.status_code,
                detail=decision.detail,
                headers=headers,
            )

    @staticmethod
    def _decision_to_response(decision: RateLimitDecision) -> JSONResponse:
        headers = {"Retry-After": decision.retry_after} if decision.retry_after else None
        return JSONResponse(
            status_code=decision.status_code,
            content={"detail": decision.detail},
            headers=headers,
        )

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

        decision = await self.store.check_and_record_request(
            primary_key=primary_key,
            acct_key=acct_key,
            requests_per_minute=self.requests_per_minute,
        )
        if not decision.allowed:
            return self._decision_to_response(decision)

        request.state._rate_limiter = self
        return await call_next(request)


def build_document_parser(app_settings: Settings) -> DocumentParserSandboxProtocol:
    """Resolve and validate the configured isolated document parser backend (zero globals).

    Backend selection rules:
    - Production (``ENVIRONMENT='production'``): MUST explicitly set ``PARSER_BACKEND='sidecar'``
      with valid ``PARSER_SIDECAR_URL`` and ``PARSER_SIDECAR_TOKEN``; never falls back to
      ``docker_cli`` or ``subprocess``.
    - Non-production ``sidecar``: requires valid ``PARSER_SIDECAR_URL`` & ``PARSER_SIDECAR_TOKEN``.
    - Non-production ``docker_cli``: uses single-shot hardened ``DockerContainerSandboxParser``.
    - Non-production ``subprocess``: uses isolated child Python subprocess.
    - Non-production ``auto``: uses ``sidecar`` when ``PARSER_SIDECAR_URL`` is set, else
      ``docker_cli`` when ready, else ``subprocess``.
    """
    is_production = app_settings.ENVIRONMENT == "production"
    backend = app_settings.PARSER_BACKEND

    if is_production and backend != "sidecar":
        raise ValueError(
            "Production requires explicit PARSER_BACKEND='sidecar'; "
            "fallback to docker_cli or subprocess is prohibited."
        )

    if backend == "sidecar":
        return SidecarParserClient.from_settings(app_settings)

    if backend == "docker_cli":
        return DockerContainerSandboxParser()

    if backend == "subprocess":
        return SubprocessIsolatedParser()

    # Non-production backend == "auto"
    if app_settings.PARSER_SIDECAR_URL:
        return SidecarParserClient.from_settings(app_settings)
    container_sandbox = DockerContainerSandboxParser()
    if container_sandbox.capabilities().sandbox_production_ready:
        return container_sandbox
    return SubprocessIsolatedParser()


def create_app(
    app_settings: Settings = settings,
    *,
    document_worker: DocumentWorkerProtocol | None = None,
    document_processor: ClaimedDocumentJobProcessor | None = None,
    document_worker_leadership: WorkerLeadershipProtocol | None = None,
    document_session_factory: Callable[[], Session] | None = None,
    document_parser: DocumentParserSandboxProtocol | None = None,
) -> FastAPI:
    """Create configured FastAPI application with environment-appropriate security controls."""
    if document_worker is not None and document_processor is not None:
        raise ValueError("Pass at most one of document_worker or document_processor.")

    is_production = app_settings.ENVIRONMENT == "production"
    cors_origins = list(app_settings.BACKEND_CORS_ORIGINS)
    if is_production and any(
        (origin or "").strip() == "*" or "*" in (origin or "")
        for origin in cors_origins
    ):
        raise ValueError(
            "Wildcard CORS origins are prohibited when credentials are enabled in production."
        )

    redis_manager: RedisClientManager | None = None
    rate_limit_store: RateLimitStore | None = None
    if app_settings.RATE_LIMIT_BACKEND == "redis":
        redis_manager = RedisClientManager(app_settings)
        rate_limit_store = RedisRateLimitStore(
            client_manager=redis_manager,
            key_prefix=app_settings.REDIS_KEY_PREFIX,
            timeout_seconds=app_settings.REDIS_TIMEOUT_SECONDS,
        )

    document_metrics = DocumentObservability()
    document_admission: DocumentAdmissionController | None = None
    if redis_manager is not None:
        document_admission = DocumentAdmissionController(
            client_manager=redis_manager,
            global_limit=max(1, app_settings.DOCUMENT_MAX_CONCURRENT_JOBS * 4),
            per_user_limit=max(1, app_settings.DOCUMENT_MAX_CONCURRENT_JOBS),
            timeout_seconds=app_settings.REDIS_TIMEOUT_SECONDS,
        )

    document_storage: LocalPrivateStorageService | None = None
    document_keyring: DocumentKeyring | None = None
    owned_parser_client: DocumentParserSandboxProtocol | None = None
    active_parser: DocumentParserSandboxProtocol | None = document_parser
    document_worker_instance: DocumentWorkerProtocol | None = document_worker

    # Fail closed immediately in production or when explicit sidecar backend config is invalid.
    if document_parser is None and (is_production or app_settings.PARSER_BACKEND == "sidecar"):
        owned_parser_client = build_document_parser(app_settings)
        active_parser = owned_parser_client

    if (
        document_worker_instance is None
        and document_processor is None
        and app_settings.ENVIRONMENT != "test"
        and app_settings.DOCUMENT_ENCRYPTION_KEY is not None
        and app_settings.DATABASE_URL.startswith("postgresql")
    ):
        try:
            document_keyring = DocumentKeyring.from_settings(app_settings)
            document_storage = LocalPrivateStorageService(
                app_settings.DOCUMENT_STORAGE_DIR,
                require_production_safe=is_production,
            )
            if active_parser is None:
                owned_parser_client = build_document_parser(app_settings)
                active_parser = owned_parser_client
            document_processor = NyayaDocumentJobProcessor(
                storage=document_storage,
                keyring=document_keyring,
                parser=active_parser,
                ocr_service=TesseractCliOcrService(tesseract_cmd=app_settings.TESSERACT_CMD),
                enable_ocr=app_settings.DOCUMENT_ENABLE_OCR,
                ocr_languages=app_settings.DOCUMENT_OCR_LANGUAGES,
                ocr_timeout_seconds=app_settings.DOCUMENT_OCR_TIMEOUT_SECONDS,
                max_file_size_bytes=app_settings.DOCUMENT_MAX_FILE_SIZE_BYTES,
                max_pdf_pages=app_settings.DOCUMENT_MAX_PDF_PAGES,
                max_image_pixels=app_settings.DOCUMENT_MAX_IMAGE_PIXELS,
                metrics=document_metrics,
            )
        except DocumentCryptoError as exc:
            if owned_parser_client is not None and hasattr(owned_parser_client, "close"):
                owned_parser_client.close()
                owned_parser_client = None
            logger.warning(
                "Document worker auto-wiring skipped: encryption keyring invalid",
                extra={"error_type": type(exc).__name__},
            )

    if document_worker_instance is None and document_processor is not None:
        leadership = (
            document_worker_leadership
            if document_worker_leadership is not None
            else PostgresAdvisoryLeaderLock(app_settings.DATABASE_URL)
        )
        document_worker_instance = DocumentWorkerV2(
            session_factory=document_session_factory or SessionLocal,
            processor=document_processor,
            leadership=leadership,
            max_concurrent_jobs=app_settings.DOCUMENT_MAX_CONCURRENT_JOBS,
            max_queued_jobs=app_settings.DOCUMENT_MAX_QUEUED_JOBS,
            stale_after_seconds=app_settings.DOCUMENT_STALE_JOB_SECONDS,
            max_attempts=app_settings.DOCUMENT_MAX_PROCESSING_ATTEMPTS,
            job_timeout_seconds=app_settings.DOCUMENT_OCR_TIMEOUT_SECONDS,
        )
    elif document_worker_instance is None and app_settings.ENVIRONMENT != "test":
        logger.info(
            "DocumentWorkerV2 not started: no ClaimedDocumentJobProcessor configured"
        )

    @asynccontextmanager
    async def _lifespan(application: FastAPI):
        if rate_limit_store is not None and redis_manager is not None:
            raw_url = redis_manager._get_raw_url_if_available()
            safe_target = format_safe_redis_target(raw_url)
            try:
                await redis_manager.startup(verify_ping=True)
            except RedisConnectionError as exc:
                # Keep liveness independent while failing readiness (503) and endpoints closed (503).
                logger.warning(
                    "Redis rate-limit store unavailable during startup; continuing in fail-closed state",
                    extra={
                        "redis_target": safe_target,
                        "error_type": type(exc).__name__,
                        "detail": sanitize_redis_error(exc, redis_url=raw_url),
                    },
                )
            except BaseException:
                await rate_limit_store.close()
                raise

        application.state.redis_lifespan_active = True
        worker_startup_attempted = False
        try:
            if app_settings.ENVIRONMENT != "test":
                get_dummy_password_hash()
            if document_worker_instance is not None:
                if application.state.document_worker_lifespan_active:
                    logger.warning(
                        "DocumentWorkerV2 already active; skipping duplicate startup"
                    )
                else:
                    worker_startup_attempted = True
                    await document_worker_instance.startup()
                    application.state.document_worker_lifespan_active = True
            yield
        finally:
            application.state.document_worker_lifespan_active = False
            application.state.redis_lifespan_active = False
            try:
                if document_worker_instance is not None and worker_startup_attempted:
                    await document_worker_instance.shutdown()
            except Exception as shutdown_exc:
                logger.warning(
                    "DocumentWorkerV2 shutdown raised an error",
                    extra={"error_type": type(shutdown_exc).__name__},
                )
            finally:
                try:
                    if owned_parser_client is not None and hasattr(owned_parser_client, "close"):
                        await asyncio.to_thread(owned_parser_client.close)
                except Exception as close_exc:
                    logger.warning(
                        "Parser client shutdown raised an error",
                        extra={"error_type": type(close_exc).__name__},
                    )
                finally:
                    if rate_limit_store is not None:
                        await rate_limit_store.close()

    application = FastAPI(
        title=app_settings.APP_NAME,
        description="AI-Powered Indian Legal Assistance Platform",
        version=app_settings.APP_VERSION,
        docs_url=None if is_production else "/docs",
        redoc_url=None if is_production else "/redoc",
        openapi_url=None if is_production else "/openapi.json",
        lifespan=_lifespan,
    )
    application.state.app_settings = app_settings
    application.state.rate_limit_backend = app_settings.RATE_LIMIT_BACKEND
    application.state.redis_client_manager = redis_manager
    application.state.rate_limit_store = rate_limit_store
    application.state.redis_lifespan_active = False
    application.state.document_worker = document_worker_instance
    application.state.document_worker_lifespan_active = False
    application.state.document_storage = document_storage
    application.state.document_keyring = document_keyring
    application.state.document_admission = document_admission
    application.state.document_metrics = document_metrics
    application.state.parser_client = active_parser

    # Configure CORS with explicit method/header allowlists
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=_ALLOWED_CORS_METHODS,
        allow_headers=_ALLOWED_CORS_HEADERS,
        expose_headers=_EXPOSED_CORS_HEADERS,
    )

    # Add baseline HTTP security response headers
    application.add_middleware(
        SecurityHeadersMiddleware,
        enable_hsts=is_production,
    )

    # Add rate limiting middleware (disabled in test environment)
    application.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=30,
        enabled=app_settings.ENVIRONMENT != "test",
        trusted_proxies=app_settings.TRUSTED_PROXIES,
        store=rate_limit_store,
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
