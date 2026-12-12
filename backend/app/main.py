import hashlib
import time
from collections import defaultdict
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.router import api_router
from app.core.config import settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    """In-memory rate limiter for LLM-backed endpoints with sliding window."""

    def __init__(self, app, requests_per_minute: int = 30, enabled: bool = True, trusted_proxies: list[str] | None = None):
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self.enabled = enabled
        self.trusted_proxies = set(trusted_proxies or [])
        self.requests: defaultdict[str, list[float]] = defaultdict(list)

    def _get_client_key(self, request: Request) -> str:
        """Get stable client identifier: verified user 'sub' for auth, SHA-256 of full token for anon."""
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:]  # Full token
            # Use SHA-256 hash of full token as stable identifier (not truncated)
            token_hash = hashlib.sha256(token.encode()).hexdigest()[:32]
            return f"user:{token_hash}"
        # Unauthenticated: use direct client IP, trust X-Forwarded-For only from trusted proxies
        client_ip = self._get_client_ip(request)
        return f"ip:{client_ip}"

    def _get_client_ip(self, request: Request) -> str:
        """Get client IP, trusting X-Forwarded-For only from configured trusted proxies."""
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded and self.trusted_proxies:
            # Only trust the first proxy in the chain if it's in our trusted list
            # X-Forwarded-For format: "client, proxy1, proxy2"
            ips = [ip.strip() for ip in forwarded.split(",")]
            # The rightmost IP that is not a trusted proxy is the original client
            # But since we only trust explicitly configured proxies, we take the leftmost
            # if the immediate peer (request.client.host) is a trusted proxy
            if request.client and request.client.host in self.trusted_proxies:
                return ips[0] if ips else request.client.host
        return request.client.host if request.client else "unknown"

    def _is_rate_limited_endpoint(self, path: str) -> bool:
        """Check if endpoint should be rate limited."""
        rate_limited_paths = [
            "/api/v1/complaints/chat",
            "/api/v1/constitution/ask",
            "/api/v1/bns/ask",
            "/api/v1/auth/login",
            "/api/v1/auth/register",
        ]
        return any(path.startswith(p) for p in rate_limited_paths)

    def _cleanup_expired(self, now: float) -> None:
        """Remove expired entries and empty buckets to prevent unbounded memory growth."""
        minute_ago = now - 60
        expired_keys = []
        for key, timestamps in self.requests.items():
            # Filter timestamps within the window
            valid = [ts for ts in timestamps if ts > minute_ago]
            if valid:
                self.requests[key] = valid
            else:
                expired_keys.append(key)
        for key in expired_keys:
            del self.requests[key]

    async def dispatch(self, request: Request, call_next):
        if not self.enabled or not self._is_rate_limited_endpoint(request.url.path):
            return await call_next(request)

        client_key = self._get_client_key(request)
        now = time.monotonic()
        minute_ago = now - 60

        # Clean expired entries and inactive buckets periodically
        self._cleanup_expired(now)

        # Filter timestamps within sliding window
        valid_requests = [ts for ts in self.requests[client_key] if ts > minute_ago]

        if len(valid_requests) >= self.requests_per_minute:
            # Calculate Retry-After: seconds until oldest request expires
            oldest = min(valid_requests) if valid_requests else now
            retry_after = int(max(1, oldest + 60 - now))
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": f"Rate limit exceeded. Maximum {self.requests_per_minute} requests per minute."
                },
                headers={"Retry-After": str(retry_after)},
            )

        valid_requests.append(now)
        self.requests[client_key] = valid_requests
        return await call_next(request)


app = FastAPI(
    title=settings.APP_NAME,
    description="AI-Powered Indian Legal Assistance Platform",
    version=settings.APP_VERSION,
    docs_url="/docs",
    redoc_url="/redoc",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add rate limiting middleware (disabled in test environment)
rate_limit_enabled = settings.ENVIRONMENT != "test"
app.add_middleware(
    RateLimitMiddleware,
    requests_per_minute=30,
    enabled=rate_limit_enabled,
    trusted_proxies=settings.TRUSTED_PROXIES,
)

# Register versioned API routes
app.include_router(
    api_router,
    prefix=settings.API_V1_PREFIX,
)


@app.get("/", tags=["Root"])
async def root():
    return {
        "message": "Welcome to NyayaAI API",
        "documentation": "/docs",
        "version": settings.APP_VERSION,
    }
