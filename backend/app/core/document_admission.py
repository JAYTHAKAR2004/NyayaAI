"""Distributed Redis Lua admission control for M2-04 document jobs (C-28 / OD-20).

Reuses the existing ``RedisClientManager`` and Redis Cluster hash-tag conventions from
``app.core.redis_lua`` — zero duplicate Redis connection architecture.

Guarantees:
- Atomic acquire / renew / release via Redis Lua scripts using Redis server ``TIME``.
- ZSET lease scores ensure crashed workers self-expire without permanently leaking slots.
- Enforces global concurrency cap, per-user concurrency cap, and duplicate-token rejection.
- **Fail-closed:** Redis timeout, disconnect, or script errors raise
  ``DocumentAdmissionUnavailableError`` (HTTP 503) — never silently fall back to unlimited
  admission.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from typing import Any
from uuid import UUID

from app.core.redis_client import (
    RedisClientError,
    RedisClientManager,
    format_safe_redis_target,
    sanitize_redis_error,
)
from app.core.redis_lua import extract_cluster_hash_tag, validate_redis_key_prefix

logger = logging.getLogger(__name__)

DEFAULT_DOC_ADMISSION_PREFIX = "nyayaai:{docadm}:v1"


class DocumentAdmissionError(RedisClientError):
    """Base error for distributed document admission control."""


class DocumentAdmissionConfigError(DocumentAdmissionError):
    """Raised when admission limits, tokens, or key prefixes are invalid."""


class DocumentAdmissionUnavailableError(DocumentAdmissionError):
    """Raised when Redis is unavailable or Lua execution fails (fail-closed -> HTTP 503)."""


# KEYS: [global_zset, user_zset]
# ARGV: [token, global_limit, user_limit, lease_ms]
# Returns: {allowed (0|1), reason_code, global_active, user_active, retry_after_sec}
#   reason_code: 0=ok, 1=duplicate, 2=global_limit, 3=user_limit
DOCUMENT_ADMISSION_ACQUIRE_LUA = """
local gkey = KEYS[1]
local ukey = KEYS[2]
local token = ARGV[1]
local glimit = tonumber(ARGV[2])
local ulimit = tonumber(ARGV[3])
local lease_ms = tonumber(ARGV[4])

if not token or token == "" then
    return redis.error_reply("ERR invalid admission token")
end
if not glimit or glimit <= 0 or math.floor(glimit) ~= glimit then
    return redis.error_reply("ERR invalid global limit")
end
if not ulimit or ulimit <= 0 or math.floor(ulimit) ~= ulimit then
    return redis.error_reply("ERR invalid user limit")
end
if not lease_ms or lease_ms <= 0 or math.floor(lease_ms) ~= lease_ms then
    return redis.error_reply("ERR invalid lease_ms")
end

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

redis.call("ZREMRANGEBYSCORE", gkey, "-inf", now_ms)
redis.call("ZREMRANGEBYSCORE", ukey, "-inf", now_ms)

if redis.call("ZSCORE", gkey, token) or redis.call("ZSCORE", ukey, token) then
    return { 0, 1, redis.call("ZCARD", gkey), redis.call("ZCARD", ukey), 1 }
end

local gcount = redis.call("ZCARD", gkey)
local ucount = redis.call("ZCARD", ukey)

if gcount >= glimit then
    return { 0, 2, gcount, ucount, 1 }
end
if ucount >= ulimit then
    return { 0, 3, gcount, ucount, 1 }
end

local expiry_ms = now_ms + lease_ms
local ttl_ms = lease_ms * 2

redis.call("ZADD", gkey, expiry_ms, token)
redis.call("ZADD", ukey, expiry_ms, token)
redis.call("PEXPIRE", gkey, ttl_ms)
redis.call("PEXPIRE", ukey, ttl_ms)

return { 1, 0, gcount + 1, ucount + 1, 0 }
""".strip()

# KEYS: [global_zset, user_zset]
# ARGV: [token, lease_ms]
# Returns: 1 if renewed (still present & unexpired), 0 if missing/expired.
DOCUMENT_ADMISSION_RENEW_LUA = """
local gkey = KEYS[1]
local ukey = KEYS[2]
local token = ARGV[1]
local lease_ms = tonumber(ARGV[2])

if not token or token == "" then
    return redis.error_reply("ERR invalid admission token")
end
if not lease_ms or lease_ms <= 0 or math.floor(lease_ms) ~= lease_ms then
    return redis.error_reply("ERR invalid lease_ms")
end

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)

redis.call("ZREMRANGEBYSCORE", gkey, "-inf", now_ms)
redis.call("ZREMRANGEBYSCORE", ukey, "-inf", now_ms)

if not redis.call("ZSCORE", gkey, token) or not redis.call("ZSCORE", ukey, token) then
    return 0
end

local expiry_ms = now_ms + lease_ms
local ttl_ms = lease_ms * 2
redis.call("ZADD", gkey, expiry_ms, token)
redis.call("ZADD", ukey, expiry_ms, token)
redis.call("PEXPIRE", gkey, ttl_ms)
redis.call("PEXPIRE", ukey, ttl_ms)
return 1
""".strip()

# KEYS: [global_zset, user_zset]
# ARGV: [token]
# Returns: count removed from global ZSET (0 or 1); fully idempotent.
DOCUMENT_ADMISSION_RELEASE_LUA = """
local gkey = KEYS[1]
local ukey = KEYS[2]
local token = ARGV[1]

local removed = redis.call("ZREM", gkey, token)
redis.call("ZREM", ukey, token)
return removed
""".strip()

_REASON_MAP = {
    0: "ok",
    1: "duplicate",
    2: "global_limit",
    3: "user_limit",
}


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    """Result of an atomic distributed document admission attempt."""

    allowed: bool
    reason: str
    global_active: int
    user_active: int
    retry_after_seconds: int


def build_admission_keys(
    user_id: UUID,
    *,
    key_prefix: str = DEFAULT_DOC_ADMISSION_PREFIX,
) -> tuple[str, str]:
    """Build Redis Cluster hash-slot-aligned ``(global_key, user_key)``."""
    prefix = validate_redis_key_prefix(key_prefix)
    global_key = f"{prefix}:global"
    user_key = f"{prefix}:user:{user_id}"
    if extract_cluster_hash_tag(global_key) != extract_cluster_hash_tag(user_key):
        raise DocumentAdmissionConfigError(
            "Generated admission keys do not share the same Redis Cluster hash tag."
        )
    return global_key, user_key


def _validate_pos_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DocumentAdmissionConfigError(f"{name} must be a positive integer.")
    return value


class DocumentAdmissionController:
    """Atomic Redis Lua distributed admission controller reusing ``RedisClientManager``."""

    def __init__(
        self,
        *,
        client_manager: RedisClientManager,
        global_limit: int = 8,
        per_user_limit: int = 2,
        lease_ms: int = 30_000,
        key_prefix: str = DEFAULT_DOC_ADMISSION_PREFIX,
        timeout_seconds: float = 0.5,
    ) -> None:
        self._global_limit = _validate_pos_int(global_limit, "global_limit")
        self._per_user_limit = _validate_pos_int(per_user_limit, "per_user_limit")
        self._lease_ms = _validate_pos_int(lease_ms, "lease_ms")
        self._key_prefix = validate_redis_key_prefix(key_prefix)
        if timeout_seconds <= 0:
            raise DocumentAdmissionConfigError("timeout_seconds must be positive.")
        self._timeout_seconds = float(timeout_seconds)
        self._client_manager = client_manager

    async def _eval(self, script: str, keys: tuple[str, str], args: list[Any]) -> Any:
        raw_url = self._client_manager._get_raw_url_if_available()
        safe_target = format_safe_redis_target(raw_url)
        try:
            client = self._client_manager.client
            if client is None:
                client = await self._client_manager.startup(verify_ping=False)
            return await asyncio.wait_for(
                client.eval(script, len(keys), *keys, *args),
                timeout=self._timeout_seconds,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "Document admission Redis script failed; failing closed",
                extra={
                    "redis_target": safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitize_redis_error(exc, redis_url=raw_url),
                },
            )
            raise DocumentAdmissionUnavailableError(
                "Document admission control is temporarily unavailable."
            ) from exc

    async def acquire(self, *, user_id: UUID, token: str) -> AdmissionDecision:
        """Atomically acquire a distributed global + per-user admission slot (fail-closed)."""
        if not isinstance(token, str) or not token.strip():
            raise DocumentAdmissionConfigError("Admission token must be a non-empty string.")
        keys = build_admission_keys(user_id, key_prefix=self._key_prefix)
        raw = await self._eval(
            DOCUMENT_ADMISSION_ACQUIRE_LUA,
            keys,
            [token, self._global_limit, self._per_user_limit, self._lease_ms],
        )
        if not isinstance(raw, (list, tuple)) or len(raw) != 5:
            raise DocumentAdmissionUnavailableError("Malformed admission Lua response.")
        allowed = int(raw[0]) == 1
        reason = _REASON_MAP.get(int(raw[1]), "unknown")
        return AdmissionDecision(
            allowed=allowed,
            reason=reason,
            global_active=int(raw[2]),
            user_active=int(raw[3]),
            retry_after_seconds=int(raw[4]),
        )

    async def renew(self, *, user_id: UUID, token: str) -> bool:
        """Atomically renew an existing unexpired admission token lease."""
        if not isinstance(token, str) or not token.strip():
            raise DocumentAdmissionConfigError("Admission token must be a non-empty string.")
        keys = build_admission_keys(user_id, key_prefix=self._key_prefix)
        raw = await self._eval(
            DOCUMENT_ADMISSION_RENEW_LUA,
            keys,
            [token, self._lease_ms],
        )
        return int(raw) == 1

    async def release(self, *, user_id: UUID, token: str) -> bool:
        """Atomically release an admission token (idempotent)."""
        if not isinstance(token, str) or not token.strip():
            raise DocumentAdmissionConfigError("Admission token must be a non-empty string.")
        keys = build_admission_keys(user_id, key_prefix=self._key_prefix)
        raw = await self._eval(
            DOCUMENT_ADMISSION_RELEASE_LUA,
            keys,
            [token],
        )
        return int(raw) > 0
