"""Foundational atomic Redis Lua sliding-window engine for NyayaAI (Phase 2B Step 2.2A).

This module provides the Redis Cluster-safe Lua script, key builders, strict response
parser, and async script wrapper returning `RateLimitDecision`. It does not implement
`RateLimitStore`, registries, per-IP account quotas, or FastAPI middleware wiring.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Any

from fastapi import status

from app.core.rate_limit import RateLimitDecision, WINDOW_SECONDS
from app.core.redis_client import (
    RedisClientError,
    RedisConnectionError,
    format_safe_redis_target,
    sanitize_redis_error,
)

logger = logging.getLogger(__name__)

DEFAULT_KEY_PREFIX = "nyayaai:{rl}:v1"
DEFAULT_WINDOW_MS = int(WINDOW_SECONDS * 1000)

_INT_STR_RE = re.compile(r"^-?[0-9]+$")


class RedisRateLimitScriptError(RedisClientError):
    """Raised when Redis sliding-window keys, arguments, or Lua responses are invalid."""


class RedisRateLimitExecutionError(RedisConnectionError):
    """Raised when executing the Redis sliding-window script fails or times out."""


# Exact boundary parity with `InMemoryRateLimitStore` (`ts > now - WINDOW_SECONDS`):
# - Redis `ZREMRANGEBYSCORE key -inf cutoff_ms` removes scores <= cutoff_ms (inclusive).
# - Thus an event stored at score `now_ms` expires when `now_ms_later - now_ms >= window_ms`
#   (i.e. score == cutoff_ms is expired; score > cutoff_ms remains active).
# - Rejected requests are never added via ZADD and do not increment `seq_key`.
# - Unique members use `tostring(now_ms) .. ":" .. tostring(seq)` via atomic `INCR`,
#   preventing same-millisecond ZSET member collisions across concurrent workers.
SLIDING_WINDOW_LUA_SCRIPT = """
local bucket_key = KEYS[1]
local seq_key = KEYS[2]

local limit = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])

if not limit or limit <= 0 or math.floor(limit) ~= limit then
    return redis.error_reply("ERR invalid rate limit")
end
if not window_ms or window_ms <= 0 or math.floor(window_ms) ~= window_ms then
    return redis.error_reply("ERR invalid window_ms")
end

local t = redis.call("TIME")
local now_sec = tonumber(t[1])
local now_usec = tonumber(t[2])
local now_ms = now_sec * 1000 + math.floor(now_usec / 1000)
local cutoff_ms = now_ms - window_ms

redis.call("ZREMRANGEBYSCORE", bucket_key, "-inf", cutoff_ms)

local active_count = redis.call("ZCARD", bucket_key)

if active_count >= limit then
    local oldest = redis.call("ZRANGE", bucket_key, 0, 0, "WITHSCORES")
    local oldest_ms = now_ms
    if oldest and #oldest >= 2 then
        local parsed_oldest = tonumber(oldest[2])
        if parsed_oldest then
            oldest_ms = parsed_oldest
        end
    end

    local remaining_ms = (oldest_ms + window_ms) - now_ms
    if remaining_ms < 1 then
        remaining_ms = 1
    end
    local retry_after_sec = math.floor((remaining_ms + 999) / 1000)
    if retry_after_sec < 1 then
        retry_after_sec = 1
    end

    local newest = redis.call("ZRANGE", bucket_key, -1, -1, "WITHSCORES")
    if newest and #newest >= 2 then
        local newest_ms = tonumber(newest[2])
        if newest_ms then
            local newest_remaining_ms = (newest_ms + window_ms) - now_ms
            if newest_remaining_ms < 1 then
                newest_remaining_ms = 1
            end
            local b_pttl = redis.call("PTTL", bucket_key)
            if b_pttl < 0 or b_pttl < newest_remaining_ms then
                redis.call("PEXPIRE", bucket_key, newest_remaining_ms)
            end
        end
    end

    return { 0, retry_after_sec, active_count, now_ms }
end

local seq = redis.call("INCR", seq_key)
local member = tostring(now_ms) .. ":" .. tostring(seq)

redis.call("ZADD", bucket_key, now_ms, member)
redis.call("PEXPIRE", bucket_key, window_ms)
redis.call("PEXPIRE", seq_key, window_ms * 2)

return { 1, 0, active_count + 1, now_ms }
""".strip()


def extract_cluster_hash_tag(key: str) -> str | None:
    """Return the effective Redis Cluster hash tag (`{tag}`) from a Redis key."""
    start = key.find("{")
    if start == -1:
        return None
    end = key.find("}", start + 1)
    if end == -1 or end <= start + 1:
        return None
    return key[start + 1 : end]


def validate_redis_key_prefix(key_prefix: str) -> str:
    """Ensure the Redis key prefix is non-empty, whitespace-free, and has a valid hash tag."""
    if not isinstance(key_prefix, str):
        raise RedisRateLimitScriptError("key_prefix must be a string.")
    cleaned = key_prefix.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise RedisRateLimitScriptError("key_prefix must be a non-empty string without whitespace.")
    if extract_cluster_hash_tag(cleaned) is None:
        raise RedisRateLimitScriptError(
            "key_prefix must contain a non-empty Redis Cluster hash tag (e.g. 'nyayaai:{rl}:v1')."
        )
    return cleaned


def build_sliding_window_keys(
    bucket_id: str,
    *,
    key_prefix: str = DEFAULT_KEY_PREFIX,
) -> tuple[str, str]:
    """Build deterministic `(bucket_key, seq_key)` sharing the same Redis Cluster hash slot."""
    prefix = validate_redis_key_prefix(key_prefix)
    if not isinstance(bucket_id, str):
        raise RedisRateLimitScriptError("bucket_id must be a string.")
    cleaned_bucket = bucket_id.strip()
    if not cleaned_bucket or any(ch.isspace() for ch in cleaned_bucket):
        raise RedisRateLimitScriptError("bucket_id must be non-empty and contain no whitespace.")

    bucket_key = f"{prefix}:bucket:{cleaned_bucket}"
    seq_key = f"{prefix}:seq"

    if extract_cluster_hash_tag(bucket_key) != extract_cluster_hash_tag(seq_key):
        raise RedisRateLimitScriptError(
            "Generated sliding-window keys do not share the same Redis Cluster hash tag."
        )
    return bucket_key, seq_key


def _validate_positive_int(value: Any, *, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise RedisRateLimitScriptError(f"{name} must be a positive integer.")
    return value


def _parse_strict_int(value: Any, *, field_name: str) -> int:
    if isinstance(value, bool):
        raise RedisRateLimitScriptError(
            f"Malformed Redis Lua response field '{field_name}': boolean not allowed."
        )
    if isinstance(value, int):
        return value
    if isinstance(value, bytes):
        try:
            text = value.decode("ascii")
        except UnicodeDecodeError as exc:
            raise RedisRateLimitScriptError(
                f"Malformed Redis Lua response field '{field_name}': invalid bytes."
            ) from exc
    elif isinstance(value, str):
        text = value
    else:
        raise RedisRateLimitScriptError(
            f"Malformed Redis Lua response field '{field_name}': expected integer."
        )

    stripped = text.strip()
    if not _INT_STR_RE.match(stripped):
        raise RedisRateLimitScriptError(
            f"Malformed Redis Lua response field '{field_name}': non-integer value."
        )
    return int(stripped)


def parse_sliding_window_response(
    raw_result: Any,
    *,
    requests_per_minute: int,
) -> RateLimitDecision:
    """Validate the 4-element Lua response and convert it into a `RateLimitDecision`."""
    limit = _validate_positive_int(requests_per_minute, name="requests_per_minute")

    if not isinstance(raw_result, (list, tuple)) or len(raw_result) != 4:
        raise RedisRateLimitScriptError(
            "Malformed Redis Lua response: expected a 4-element sequence."
        )

    allowed_flag = _parse_strict_int(raw_result[0], field_name="allowed")
    retry_after_sec = _parse_strict_int(raw_result[1], field_name="retry_after_seconds")
    active_count = _parse_strict_int(raw_result[2], field_name="active_count")
    now_ms = _parse_strict_int(raw_result[3], field_name="now_ms")

    if now_ms <= 0:
        raise RedisRateLimitScriptError(
            "Malformed Redis Lua response: now_ms must be positive."
        )
    if active_count < 0:
        raise RedisRateLimitScriptError(
            "Malformed Redis Lua response: active_count must be non-negative."
        )

    if allowed_flag == 1:
        if retry_after_sec != 0:
            raise RedisRateLimitScriptError(
                "Malformed Redis Lua response: allowed response must have retry_after == 0."
            )
        if active_count < 1 or active_count > limit:
            raise RedisRateLimitScriptError(
                "Malformed Redis Lua response: allowed active_count out of bounds."
            )
        return RateLimitDecision(
            allowed=True,
            status_code=status.HTTP_200_OK,
            detail=None,
            retry_after=None,
        )

    if allowed_flag == 0:
        if retry_after_sec < 1:
            raise RedisRateLimitScriptError(
                "Malformed Redis Lua response: denied response must have retry_after >= 1."
            )
        if active_count < limit:
            raise RedisRateLimitScriptError(
                "Malformed Redis Lua response: denied active_count below limit."
            )
        return RateLimitDecision(
            allowed=False,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Maximum {limit} requests per minute.",
            retry_after=str(retry_after_sec),
        )

    raise RedisRateLimitScriptError(
        "Malformed Redis Lua response: allowed indicator must be 0 or 1."
    )


class RedisSlidingWindowEngine:
    """Async helper registering and executing the atomic Redis Lua sliding-window script."""

    def __init__(
        self,
        client: Any,
        *,
        key_prefix: str = DEFAULT_KEY_PREFIX,
        window_ms: int = DEFAULT_WINDOW_MS,
        timeout_seconds: float | None = None,
        redis_url: str | None = None,
    ) -> None:
        if client is None or not callable(getattr(client, "register_script", None)):
            raise RedisRateLimitScriptError(
                "client must expose a callable register_script(script) method."
            )
        self._client = client
        self._key_prefix = validate_redis_key_prefix(key_prefix)
        self._window_ms = _validate_positive_int(window_ms, name="window_ms")
        if timeout_seconds is not None:
            if (
                isinstance(timeout_seconds, bool)
                or not isinstance(timeout_seconds, (int, float))
                or not math.isfinite(float(timeout_seconds))
                or float(timeout_seconds) <= 0.0
            ):
                raise RedisRateLimitScriptError(
                    "timeout_seconds must be a positive finite number."
                )
            self._timeout_seconds: float | None = float(timeout_seconds)
        else:
            self._timeout_seconds = None
        self._redis_url = redis_url
        self._safe_target = (
            format_safe_redis_target(redis_url) if redis_url else "<redis>"
        )

        try:
            self._script = client.register_script(SLIDING_WINDOW_LUA_SCRIPT)
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._redis_url)
            logger.warning(
                "Failed to register Redis sliding-window Lua script",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Unable to register Redis sliding-window script: {type(exc).__name__}."
            ) from None

    @property
    def key_prefix(self) -> str:
        """Return validated Redis key prefix."""
        return self._key_prefix

    @property
    def window_ms(self) -> int:
        """Return sliding-window duration in milliseconds."""
        return self._window_ms

    @property
    def script(self) -> Any:
        """Return the registered AsyncScript callable."""
        return self._script

    async def evaluate(
        self,
        *,
        bucket_id: str,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Atomically evaluate and record a single sliding-window bucket request."""
        limit = _validate_positive_int(requests_per_minute, name="requests_per_minute")
        bucket_key, seq_key = build_sliding_window_keys(
            bucket_id, key_prefix=self._key_prefix
        )

        keys = [bucket_key, seq_key]
        args = [limit, self._window_ms]

        try:
            coro = self._script(keys=keys, args=args)
            if self._timeout_seconds is not None:
                raw_result = await asyncio.wait_for(coro, timeout=self._timeout_seconds)
            else:
                raw_result = await coro
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._redis_url)
            logger.warning(
                "Redis sliding-window script execution failed",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Redis sliding-window script execution failed for {self._safe_target}: {type(exc).__name__}."
            ) from None

        return parse_sliding_window_response(raw_result, requests_per_minute=limit)
