"""Async Redis client factory and connection lifecycle foundation for NyayaAI."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
import inspect
import logging
import math
import re
from typing import Any
from urllib.parse import unquote, urlparse

from pydantic import SecretStr

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

DEFAULT_REDIS_MAX_CONNECTIONS = 50
DEFAULT_REDIS_HEALTH_CHECK_INTERVAL = 30

_URL_USERINFO_RE = re.compile(r"(?i)([a-z][a-z0-9+.-]*://)(?:(?!://)[^\s'\"`<>/?#])+@")
_REDIS_URL_QUERY_RE = re.compile(r"(?i)(rediss?://[^\s'\"`<>?#]+)\?[^\s'\"`<>#]+")
_KV_SECRET_RE = re.compile(
    r"""(?ix)
    (['"]?)
    \b(password|passwd|pwd|auth|secret|token|redis_url)\b
    \1
    (\s*[:=]\s*)
    (?:(["'])(?:\\.|(?!\4).)*(?:\4|$)|[^\s,;'\"&}\])]+)
    """
)


class RedisClientError(RuntimeError):
    """Base error for Redis client configuration, connectivity, and lifecycle failures."""


class RedisConfigurationError(RedisClientError):
    """Raised when Redis configuration or package prerequisites are invalid or incomplete."""


class RedisConnectionError(RedisClientError):
    """Raised when Redis client creation or connectivity verification fails."""


def _get_redis_asyncio() -> Any:
    """Import redis.asyncio lazily so memory-only test environments do not fail on import."""
    try:
        import redis.asyncio as aioredis
    except ImportError as exc:
        raise RedisConfigurationError(
            "The 'redis' package (redis==5.2.1) is required when Redis rate limiting is configured."
        ) from exc
    return aioredis


def _extract_secret_fragments(redis_url: str | None) -> tuple[str, ...]:
    """Collect raw and unquoted URL credential substrings for error sanitization."""
    if not redis_url:
        return ()
    fragments: list[str] = [redis_url]
    try:
        parsed = urlparse(redis_url)
    except ValueError:
        return tuple(fragments)

    for item in (parsed.password, parsed.username):
        if item:
            fragments.append(item)
            decoded = unquote(item)
            if decoded and decoded != item:
                fragments.append(decoded)
    # Longest first prevents partial substring matches from leaving remnants.
    return tuple(sorted(set(fragments), key=len, reverse=True))


def sanitize_redis_error(
    error: BaseException | str,
    *,
    redis_url: str | None = None,
    extra_secrets: Iterable[str | None] = (),
    max_len: int = 240,
) -> str:
    """Strip DSNs, embedded userinfo, and passwords from Redis diagnostic messages."""
    text = str(error or "")
    secrets_to_scrub: list[str] = list(_extract_secret_fragments(redis_url))
    for secret in extra_secrets:
        if secret:
            secrets_to_scrub.append(secret)
    for secret in sorted(set(secrets_to_scrub), key=len, reverse=True):
        if secret in text:
            text = text.replace(secret, "[REDACTED]")

    text = _URL_USERINFO_RE.sub(r"\1[REDACTED]@", text)
    text = _REDIS_URL_QUERY_RE.sub(r"\1?[REDACTED]", text)
    text = _KV_SECRET_RE.sub(r"\1\2\1\3[REDACTED]", text)
    text = " ".join(text.split())
    if len(text) > max_len:
        text = text[: max_len - 3].rstrip() + "..."
    return text


def format_safe_redis_target(redis_url: str | None) -> str:
    """Return scheme://host[:port][/db] without credentials or query parameters."""
    if not redis_url:
        return "<unconfigured>"
    try:
        parsed = urlparse(redis_url)
        port = parsed.port
    except ValueError:
        return "<redacted-redis-url>"

    scheme = (parsed.scheme or "").lower()
    host = parsed.hostname
    if not scheme or not host:
        return "<redacted-redis-url>"

    rendered_host = f"[{host}]" if ":" in host else host
    port_suffix = f":{port}" if port is not None else ""
    path = parsed.path if parsed.path and parsed.path != "/" else ""
    return f"{scheme}://{rendered_host}{port_suffix}{path}"


def extract_redis_url(app_settings: Settings) -> str:
    """Extract and validate REDIS_URL from Settings without leaking secret values."""
    redis_url_value = app_settings.REDIS_URL
    if redis_url_value is None:
        raise RedisConfigurationError(
            "REDIS_URL is required when configuring the Redis client."
        )

    if isinstance(redis_url_value, SecretStr):
        raw_url = redis_url_value.get_secret_value().strip()
    elif isinstance(redis_url_value, str):
        raw_url = redis_url_value.strip()
    else:
        raise RedisConfigurationError("REDIS_URL must be a valid SecretStr or URL string.")

    if not raw_url:
        raise RedisConfigurationError(
            "REDIS_URL is required when configuring the Redis client."
        )

    try:
        parsed = urlparse(raw_url)
        port = parsed.port
    except ValueError as exc:
        raise RedisConfigurationError(
            "REDIS_URL is malformed or contains an invalid port."
        ) from exc

    scheme = (parsed.scheme or "").lower()
    if scheme not in ("redis", "rediss") or not parsed.hostname:
        raise RedisConfigurationError(
            "REDIS_URL must be a valid redis:// or rediss:// URL with a hostname."
        )

    if port is not None and (port < 1 or port > 65535):
        raise RedisConfigurationError(
            "REDIS_URL port must be between 1 and 65535."
        )

    if app_settings.ENVIRONMENT == "production" and scheme != "rediss":
        raise RedisConfigurationError(
            "Production Redis client configuration requires a TLS-encrypted rediss:// REDIS_URL."
        )

    return raw_url


def _validate_positive_timeout(timeout_seconds: float) -> float:
    if isinstance(timeout_seconds, bool) or not math.isfinite(timeout_seconds) or timeout_seconds <= 0.0:
        raise RedisConfigurationError("REDIS_TIMEOUT_SECONDS must be a positive finite number.")
    return float(timeout_seconds)


def _validate_max_connections(max_connections: int) -> int:
    if isinstance(max_connections, bool) or not isinstance(max_connections, int) or max_connections <= 0:
        raise RedisConfigurationError("max_connections must be a positive integer.")
    return max_connections


async def _close_pool_safely(
    pool: Any,
    *,
    safe_target: str = "<redis>",
    redis_url: str | None = None,
) -> None:
    if pool is None:
        return
    try:
        aclose = getattr(pool, "aclose", None)
        if callable(aclose):
            result = aclose()
            if inspect.isawaitable(result):
                await result
            return
        disconnect = getattr(pool, "disconnect", None)
        if callable(disconnect):
            result = disconnect()
            if inspect.isawaitable(result):
                await result
    except Exception as exc:
        logger.warning(
            "Error closing Redis connection pool cleanly",
            extra={
                "redis_target": safe_target,
                "error_type": type(exc).__name__,
                "detail": sanitize_redis_error(exc, redis_url=redis_url),
            },
        )


async def create_redis_client(
    app_settings: Settings = settings,
    *,
    max_connections: int = DEFAULT_REDIS_MAX_CONNECTIONS,
    decode_responses: bool = False,
    health_check_interval: int = DEFAULT_REDIS_HEALTH_CHECK_INTERVAL,
    redis_module: Any | None = None,
) -> Any:
    """Create an async Redis client backed by a bounded ConnectionPool.

    Note: The caller (or RedisClientManager) owns lifecycle cleanup via `close_redis_client`.
    """
    raw_url = extract_redis_url(app_settings)
    timeout = _validate_positive_timeout(app_settings.REDIS_TIMEOUT_SECONDS)
    pool_limit = _validate_max_connections(max_connections)
    safe_target = format_safe_redis_target(raw_url)
    aioredis = redis_module if redis_module is not None else _get_redis_asyncio()

    pool: Any = None
    try:
        pool = aioredis.ConnectionPool.from_url(
            raw_url,
            max_connections=pool_limit,
            socket_timeout=timeout,
            socket_connect_timeout=timeout,
            health_check_interval=health_check_interval,
            decode_responses=decode_responses,
        )
        client = aioredis.Redis(connection_pool=pool)
    except Exception as exc:
        await _close_pool_safely(pool, safe_target=safe_target, redis_url=raw_url)
        sanitized = sanitize_redis_error(exc, redis_url=raw_url)
        logger.warning(
            "Failed to initialize async Redis client",
            extra={
                "redis_target": safe_target,
                "error_type": type(exc).__name__,
                "detail": sanitized,
            },
        )
        raise RedisConnectionError(
            f"Unable to initialize Redis client for {safe_target}: {type(exc).__name__}."
        ) from None

    return client


async def ping_redis(
    client: Any,
    *,
    timeout_seconds: float | None = None,
    raise_on_error: bool = False,
    redis_url: str | None = None,
) -> bool:
    """Verify Redis connectivity with PING without leaking credentials on failure."""
    if client is None:
        if raise_on_error:
            raise RedisConnectionError("Redis client is not initialized.")
        return False

    validated_timeout = (
        _validate_positive_timeout(timeout_seconds) if timeout_seconds is not None else None
    )

    try:
        ping_coro = client.ping()
        if validated_timeout is not None:
            result = await asyncio.wait_for(ping_coro, timeout=validated_timeout)
        else:
            result = await ping_coro
    except Exception as exc:
        sanitized = sanitize_redis_error(exc, redis_url=redis_url)
        safe_target = format_safe_redis_target(redis_url)
        logger.warning(
            "Redis PING failed",
            extra={
                "redis_target": safe_target,
                "error_type": type(exc).__name__,
                "detail": sanitized,
            },
        )
        if raise_on_error:
            raise RedisConnectionError(
                f"Redis PING failed for {safe_target}: {type(exc).__name__}."
            ) from None
        return False

    ok = bool(result)
    if not ok:
        safe_target = format_safe_redis_target(redis_url)
        logger.warning(
            "Redis PING returned negative response",
            extra={"redis_target": safe_target},
        )
        if raise_on_error:
            raise RedisConnectionError(f"Redis PING failed for {safe_target}.")
    return ok


async def close_redis_client(
    client: Any | None,
    *,
    pool: Any | None = None,
    redis_url: str | None = None,
) -> None:
    """Idempotently close an async Redis client and its underlying connection pool.

    Ownership contract: assumes a dedicated 1:1 client/pool pair as created by
    `create_redis_client()` or `RedisClientManager`. When `pool` is omitted, this
    function resolves and disconnects `client.connection_pool`; do not pass a client
    whose pool is intentionally shared across unrelated sibling clients.
    """
    if client is None and pool is None:
        return

    resolved_pool = pool if pool is not None else getattr(client, "connection_pool", None)
    safe_target = format_safe_redis_target(redis_url) if redis_url else "<redis>"

    if client is not None:
        try:
            aclose = getattr(client, "aclose", None)
            if callable(aclose):
                result = aclose()
                if inspect.isawaitable(result):
                    await result
            else:
                close_fn = getattr(client, "close", None)
                if callable(close_fn):
                    result = close_fn()
                    if inspect.isawaitable(result):
                        await result
        except Exception as exc:
            logger.warning(
                "Error closing async Redis client",
                extra={
                    "redis_target": safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitize_redis_error(exc, redis_url=redis_url),
                },
            )

    if resolved_pool is not None:
        await _close_pool_safely(resolved_pool, safe_target=safe_target, redis_url=redis_url)


class RedisClientManager:
    """Manages serialized startup, readiness PING, and idempotent shutdown for a dedicated Redis client."""

    def __init__(
        self,
        app_settings: Settings = settings,
        *,
        max_connections: int = DEFAULT_REDIS_MAX_CONNECTIONS,
        decode_responses: bool = False,
        health_check_interval: int = DEFAULT_REDIS_HEALTH_CHECK_INTERVAL,
        redis_module: Any | None = None,
    ) -> None:
        self._settings = app_settings
        self._max_connections = _validate_max_connections(max_connections)
        self._decode_responses = decode_responses
        self._health_check_interval = health_check_interval
        self._redis_module = redis_module
        self._client: Any | None = None
        self._safe_target: str = "<unconfigured>"
        self._lock = asyncio.Lock()

    @property
    def client(self) -> Any | None:
        """Return the verified active async Redis client, or None if closed/uninitialized."""
        return self._client

    @property
    def safe_target(self) -> str:
        """Return credential-free Redis endpoint description."""
        return self._safe_target

    def _get_raw_url_if_available(self) -> str | None:
        redis_url_value = self._settings.REDIS_URL
        if redis_url_value is None:
            return None
        if isinstance(redis_url_value, SecretStr):
            return redis_url_value.get_secret_value()
        if isinstance(redis_url_value, str):
            return redis_url_value
        return None

    async def startup(self, *, verify_ping: bool = True) -> Any:
        """Create the Redis client and optionally verify connectivity via PING.

        Serialized with `close()`. Keeps newly created clients local until verification
        passes and rolls back client/pool cleanup if initialization or PING fails.
        """
        async with self._lock:
            if self._client is not None:
                return self._client

            raw_url = extract_redis_url(self._settings)
            self._safe_target = format_safe_redis_target(raw_url)
            local_client = await create_redis_client(
                self._settings,
                max_connections=self._max_connections,
                decode_responses=self._decode_responses,
                health_check_interval=self._health_check_interval,
                redis_module=self._redis_module,
            )

            if verify_ping:
                try:
                    await ping_redis(
                        local_client,
                        timeout_seconds=self._settings.REDIS_TIMEOUT_SECONDS,
                        raise_on_error=True,
                        redis_url=raw_url,
                    )
                except BaseException:
                    await close_redis_client(local_client, redis_url=raw_url)
                    raise

            self._client = local_client
            return self._client

    async def ping(self) -> bool:
        """Check Redis connectivity using PING; never switches to in-memory fallback."""
        client = self._client
        if client is None:
            return False
        raw_url = self._get_raw_url_if_available()
        return await ping_redis(
            client,
            timeout_seconds=self._settings.REDIS_TIMEOUT_SECONDS,
            raise_on_error=False,
            redis_url=raw_url,
        )

    async def close(self) -> None:
        """Close managed client and pool safely; serialized with startup and safe repeatedly."""
        async with self._lock:
            client = self._client
            self._client = None
            raw_url = self._get_raw_url_if_available()
            await close_redis_client(client, redis_url=raw_url)
