"""Bounded Redis primary and account bucket registries (Phase 2B Step 2.2B).

Implements Cluster-safe Lua scripts and Python helpers for bounded primary
(`max_tracked_keys = 10_000`) and account (`max_account_keys = 5_000`) registries,
expired/ghost pruning, orphan reconciliation, strict TTL invariants, and fail-closed
capacity enforcement. Does not implement `RedisRateLimitStore`, per-IP account
quotas, or FastAPI middleware/lifespan integration.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
import logging
import math
from typing import Any, Literal

from fastapi import status

from app.core.rate_limit import RateLimitDecision
from app.core.redis_client import format_safe_redis_target, sanitize_redis_error
from app.core.redis_lua import (
    DEFAULT_KEY_PREFIX,
    DEFAULT_WINDOW_MS,
    RedisRateLimitExecutionError,
    RedisRateLimitScriptError,
    _parse_strict_int,
    _validate_positive_int,
    build_sliding_window_keys,
    extract_cluster_hash_tag,
    validate_redis_key_prefix,
)

logger = logging.getLogger(__name__)

RegistryKind = Literal["primary", "account"]

DEFAULT_MAX_TRACKED_KEYS = 10_000
DEFAULT_MAX_ACCOUNT_KEYS = 5_000
DEFAULT_GHOST_CLEANUP_BATCH_SIZE = 64
CAPACITY_RETRY_AFTER_SECONDS = 60

_VALID_REGISTRY_KINDS = frozenset({"primary", "account"})


@dataclass(frozen=True, slots=True)
class RedisRegistryResult:
    """Structured outcome from atomic bounded registry + sliding-window evaluation."""

    decision: RateLimitDecision
    capacity_exhausted: bool
    active_count: int
    registry_count: int
    now_ms: int


@dataclass(frozen=True, slots=True)
class RegistryCleanupResult:
    """Structured outcome from Cluster-safe registry ghost pruning."""

    removed_ghosts: int
    registry_count: int
    now_ms: int


# Atomic single-request bounded registry + sliding-window Lua script.
# KEYS[1] = bucket ZSET key (e.g. nyayaai:{rl}:v1:bucket:<id>)
# KEYS[2] = monotonic sequence key (e.g. nyayaai:{rl}:v1:seq)
# KEYS[3] = registry ZSET key (e.g. nyayaai:{rl}:v1:reg:primary|account)
# ARGV[1] = requests_per_minute limit (> 0)
# ARGV[2] = window_ms (> 0, e.g. 60000)
# ARGV[3] = max_keys capacity (> 0, e.g. 10000 or 5000)
# ARGV[4] = bucket_member identifier inside registry (non-empty string)
#
# Returns 5-element array: { status_flag, retry_after_sec, active_count, reg_count, now_ms }
#   status_flag =  1 -> allowed (recorded)
#   status_flag =  0 -> rate-limited 429 (not recorded; TTL reconciled without extending window)
#   status_flag = -1 -> capacity exhausted (fail-closed; active buckets never deleted/evicted)
BOUNDED_SLIDING_WINDOW_LUA_SCRIPT = """
local bucket_key = KEYS[1]
local seq_key = KEYS[2]
local registry_key = KEYS[3]

local limit = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_keys = tonumber(ARGV[3])
local bucket_member = ARGV[4]

if not limit or limit <= 0 or math.floor(limit) ~= limit then
    return redis.error_reply("ERR invalid rate limit")
end
if not window_ms or window_ms <= 0 or math.floor(window_ms) ~= window_ms then
    return redis.error_reply("ERR invalid window_ms")
end
if not max_keys or max_keys <= 0 or math.floor(max_keys) ~= max_keys then
    return redis.error_reply("ERR invalid max_keys")
end
if not bucket_member or bucket_member == "" then
    return redis.error_reply("ERR invalid bucket_member")
end

local t = redis.call("TIME")
local now_sec = tonumber(t[1])
local now_usec = tonumber(t[2])
local now_ms = now_sec * 1000 + math.floor(now_usec / 1000)
local cutoff_ms = now_ms - window_ms

local function reconcile_bucket_ttl(b_key, newest_ms)
    local remaining_ms = (newest_ms + window_ms) - now_ms
    if remaining_ms < 1 then
        remaining_ms = 1
    end
    local b_pttl = redis.call("PTTL", b_key)
    if b_pttl < 0 or b_pttl ~= remaining_ms then
        redis.call("PEXPIRE", b_key, remaining_ms)
    end
    return remaining_ms
end

local function reconcile_registry_ttl(r_key, min_required_ms)
    local target_ttl = min_required_ms
    local top = redis.call("ZRANGE", r_key, -1, -1, "WITHSCORES")
    if top and #top >= 2 then
        local max_ms = tonumber(top[2])
        if max_ms then
            local rem = (max_ms + window_ms) - now_ms
            if rem < 1 then
                rem = 1
            end
            if rem > target_ttl then
                target_ttl = rem
            end
        end
    end
    if target_ttl < 1 then
        target_ttl = 1
    end
    local r_pttl = redis.call("PTTL", r_key)
    if r_pttl < 0 or r_pttl < target_ttl then
        redis.call("PEXPIRE", r_key, target_ttl)
    end
end

-- 1. Evict expired registry members (newest active event <= cutoff_ms means all events expired).
redis.call("ZREMRANGEBYSCORE", registry_key, "-inf", cutoff_ms)

-- 2. Evict expired events in the target bucket.
redis.call("ZREMRANGEBYSCORE", bucket_key, "-inf", cutoff_ms)

local active_count = redis.call("ZCARD", bucket_key)
local in_registry = redis.call("ZSCORE", registry_key, bucket_member)

-- 3. Remove ghost registry member when its bucket has no active events.
if active_count == 0 and in_registry then
    redis.call("ZREM", registry_key, bucket_member)
    in_registry = false
end

local reg_count = redis.call("ZCARD", registry_key)

-- 4. Compute newest active event timestamp if bucket already holds active events.
local existing_newest_ms = nil
if active_count > 0 then
    local newest = redis.call("ZRANGE", bucket_key, -1, -1, "WITHSCORES")
    if newest and #newest >= 2 then
        existing_newest_ms = tonumber(newest[2])
    end
    if existing_newest_ms then
        reconcile_bucket_ttl(bucket_key, existing_newest_ms)
    end
end

-- 5. Enforce bounded registry capacity BEFORE allowing writes; handle orphans safely.
if not in_registry then
    if reg_count >= max_keys then
        -- Fail closed: never exceed max_keys and never delete an active/orphan bucket.
        if active_count > 0 and existing_newest_ms then
            reconcile_registry_ttl(registry_key, 1)
        end
        return { -1, 60, active_count, reg_count, now_ms }
    end
    if active_count > 0 and existing_newest_ms then
        -- Reconcile orphan bucket back into registry within available capacity.
        redis.call("ZADD", registry_key, existing_newest_ms, bucket_member)
        local orphan_rem = (existing_newest_ms + window_ms) - now_ms
        if orphan_rem < 1 then
            orphan_rem = 1
        end
        reconcile_registry_ttl(registry_key, orphan_rem)
        in_registry = existing_newest_ms
        reg_count = redis.call("ZCARD", registry_key)
    end
end

-- 6. Check bucket sliding-window request limit.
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

    if existing_newest_ms then
        redis.call("ZADD", registry_key, existing_newest_ms, bucket_member)
        local newest_rem = (existing_newest_ms + window_ms) - now_ms
        if newest_rem < 1 then
            newest_rem = 1
        end
        reconcile_registry_ttl(registry_key, newest_rem)
    end

    reg_count = redis.call("ZCARD", registry_key)
    return { 0, retry_after_sec, active_count, reg_count, now_ms }
end

-- 7. Allowed write path: update registry first so OOM never creates uncounted active buckets,
--    always setting PEXPIRE immediately on each written key.
redis.call("ZADD", registry_key, now_ms, bucket_member)
reconcile_registry_ttl(registry_key, window_ms)

local seq = redis.call("INCR", seq_key)
redis.call("PEXPIRE", seq_key, window_ms * 2)

local member = tostring(now_ms) .. ":" .. tostring(seq)
redis.call("ZADD", bucket_key, now_ms, member)
redis.call("PEXPIRE", bucket_key, window_ms)

local final_reg_count = redis.call("ZCARD", registry_key)
return { 1, 0, active_count + 1, final_reg_count, now_ms }
""".strip()


# Cluster-safe ghost pruning script using ONLY statically declared KEYS[].
# KEYS[1] = registry_key
# KEYS[2..N+1] = explicit candidate bucket keys sharing the same hash slot
# ARGV[1] = window_ms
# ARGV[2..N+1] = corresponding bucket_member IDs matching KEYS[2..N+1]
GHOST_PRUNE_LUA_SCRIPT = """
local registry_key = KEYS[1]
local window_ms = tonumber(ARGV[1])

if not window_ms or window_ms <= 0 or math.floor(window_ms) ~= window_ms then
    return redis.error_reply("ERR invalid window_ms")
end

local key_count = #KEYS - 1
if (#ARGV - 1) ~= key_count then
    return redis.error_reply("ERR mismatched bucket keys and members")
end

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local cutoff_ms = now_ms - window_ms

redis.call("ZREMRANGEBYSCORE", registry_key, "-inf", cutoff_ms)

local removed_ghosts = 0
local max_active_remaining = 0

for i = 1, key_count do
    local b_key = KEYS[i + 1]
    local member = ARGV[i + 1]
    redis.call("ZREMRANGEBYSCORE", b_key, "-inf", cutoff_ms)
    local b_count = redis.call("ZCARD", b_key)
    if b_count == 0 then
        local removed = redis.call("ZREM", registry_key, member)
        removed_ghosts = removed_ghosts + removed
    else
        local newest = redis.call("ZRANGE", b_key, -1, -1, "WITHSCORES")
        if newest and #newest >= 2 then
            local newest_ms = tonumber(newest[2])
            if newest_ms then
                local rem = (newest_ms + window_ms) - now_ms
                if rem < 1 then
                    rem = 1
                end
                local b_pttl = redis.call("PTTL", b_key)
                if b_pttl < 0 or b_pttl ~= rem then
                    redis.call("PEXPIRE", b_key, rem)
                end
                if redis.call("ZSCORE", registry_key, member) then
                    redis.call("ZADD", registry_key, newest_ms, member)
                end
                if rem > max_active_remaining then
                    max_active_remaining = rem
                end
            end
        end
    end
end

local top = redis.call("ZRANGE", registry_key, -1, -1, "WITHSCORES")
if top and #top >= 2 then
    local top_ms = tonumber(top[2])
    if top_ms then
        local top_rem = (top_ms + window_ms) - now_ms
        if top_rem < 1 then
            top_rem = 1
        end
        if top_rem > max_active_remaining then
            max_active_remaining = top_rem
        end
    end
end

if max_active_remaining > 0 then
    local r_pttl = redis.call("PTTL", registry_key)
    if r_pttl < 0 or r_pttl < max_active_remaining then
        redis.call("PEXPIRE", registry_key, max_active_remaining)
    end
end

local reg_count = redis.call("ZCARD", registry_key)
return { removed_ghosts, reg_count, now_ms }
""".strip()


def validate_registry_kind(kind: str) -> RegistryKind:
    """Validate registry namespace ('primary' or 'account')."""
    if not isinstance(kind, str) or kind not in _VALID_REGISTRY_KINDS:
        raise RedisRateLimitScriptError(
            f"Invalid registry kind {kind!r}; expected one of {sorted(_VALID_REGISTRY_KINDS)}."
        )
    return kind  # type: ignore[return-value]


def build_registry_key(
    kind: RegistryKind,
    *,
    key_prefix: str = DEFAULT_KEY_PREFIX,
) -> str:
    """Build Cluster-safe primary or account registry ZSET key."""
    validated_kind = validate_registry_kind(kind)
    prefix = validate_redis_key_prefix(key_prefix)
    return f"{prefix}:reg:{validated_kind}"


def build_bounded_rate_limit_keys(
    bucket_id: str,
    *,
    kind: RegistryKind,
    key_prefix: str = DEFAULT_KEY_PREFIX,
) -> tuple[str, str, str]:
    """Build `(bucket_key, seq_key, registry_key)` sharing one Redis Cluster hash slot."""
    bucket_key, seq_key = build_sliding_window_keys(bucket_id, key_prefix=key_prefix)
    registry_key = build_registry_key(kind, key_prefix=key_prefix)

    tags = {
        extract_cluster_hash_tag(bucket_key),
        extract_cluster_hash_tag(seq_key),
        extract_cluster_hash_tag(registry_key),
    }
    if None in tags or len(tags) != 1:
        raise RedisRateLimitScriptError(
            "Generated bounded rate-limit keys do not share the same Redis Cluster hash tag."
        )
    return bucket_key, seq_key, registry_key


def parse_bounded_registry_response(
    raw_result: Any,
    *,
    requests_per_minute: int,
    max_keys: int,
) -> RedisRegistryResult:
    """Validate the 5-element bounded registry Lua response and map to `RedisRegistryResult`."""
    limit = _validate_positive_int(requests_per_minute, name="requests_per_minute")
    capacity = _validate_positive_int(max_keys, name="max_keys")

    if not isinstance(raw_result, (list, tuple)) or len(raw_result) != 5:
        raise RedisRateLimitScriptError(
            "Malformed bounded registry Lua response: expected a 5-element sequence."
        )

    status_flag = _parse_strict_int(raw_result[0], field_name="status_flag")
    retry_after_sec = _parse_strict_int(raw_result[1], field_name="retry_after_seconds")
    active_count = _parse_strict_int(raw_result[2], field_name="active_count")
    registry_count = _parse_strict_int(raw_result[3], field_name="registry_count")
    now_ms = _parse_strict_int(raw_result[4], field_name="now_ms")

    if now_ms <= 0:
        raise RedisRateLimitScriptError(
            "Malformed bounded registry Lua response: now_ms must be positive."
        )
    if active_count < 0 or registry_count < 0:
        raise RedisRateLimitScriptError(
            "Malformed bounded registry Lua response: counts must be non-negative."
        )

    if status_flag == 1:
        if retry_after_sec != 0:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: allowed response must have retry_after == 0."
            )
        if active_count < 1 or active_count > limit:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: allowed active_count out of bounds."
            )
        if registry_count < 1 or registry_count > capacity:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: allowed registry_count out of bounds."
            )
        return RedisRegistryResult(
            decision=RateLimitDecision(
                allowed=True,
                status_code=status.HTTP_200_OK,
                detail=None,
                retry_after=None,
            ),
            capacity_exhausted=False,
            active_count=active_count,
            registry_count=registry_count,
            now_ms=now_ms,
        )

    if status_flag == 0:
        if retry_after_sec < 1:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: denied response must have retry_after >= 1."
            )
        if active_count < limit:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: denied active_count below limit."
            )
        if registry_count < 1 or registry_count > capacity:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: denied registry_count out of bounds."
            )
        return RedisRegistryResult(
            decision=RateLimitDecision(
                allowed=False,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded. Maximum {limit} requests per minute.",
                retry_after=str(retry_after_sec),
            ),
            capacity_exhausted=False,
            active_count=active_count,
            registry_count=registry_count,
            now_ms=now_ms,
        )

    if status_flag == -1:
        if retry_after_sec < 1:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: capacity response must have retry_after >= 1."
            )
        if registry_count < capacity:
            raise RedisRateLimitScriptError(
                "Malformed bounded registry Lua response: capacity exhausted with registry below max_keys."
            )
        return RedisRegistryResult(
            decision=RateLimitDecision(
                allowed=False,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Rate limiting service capacity reached. Please retry shortly.",
                retry_after=str(retry_after_sec),
            ),
            capacity_exhausted=True,
            active_count=active_count,
            registry_count=registry_count,
            now_ms=now_ms,
        )

    raise RedisRateLimitScriptError(
        "Malformed bounded registry Lua response: status_flag must be -1, 0, or 1."
    )


def parse_ghost_prune_response(raw_result: Any) -> RegistryCleanupResult:
    """Validate the 3-element ghost-pruning Lua response."""
    if not isinstance(raw_result, (list, tuple)) or len(raw_result) != 3:
        raise RedisRateLimitScriptError(
            "Malformed ghost-prune Lua response: expected a 3-element sequence."
        )

    removed_ghosts = _parse_strict_int(raw_result[0], field_name="removed_ghosts")
    registry_count = _parse_strict_int(raw_result[1], field_name="registry_count")
    now_ms = _parse_strict_int(raw_result[2], field_name="now_ms")

    if removed_ghosts < 0 or registry_count < 0 or now_ms <= 0:
        raise RedisRateLimitScriptError(
            "Malformed ghost-prune Lua response: invalid non-negative or timestamp bounds."
        )
    return RegistryCleanupResult(
        removed_ghosts=removed_ghosts,
        registry_count=registry_count,
        now_ms=now_ms,
    )


def _decode_redis_member(raw_member: Any) -> str:
    if isinstance(raw_member, bytes):
        try:
            text = raw_member.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise RedisRateLimitScriptError(
                "Invalid UTF-8 bytes in Redis registry member."
            ) from exc
    elif isinstance(raw_member, str):
        text = raw_member
    else:
        raise RedisRateLimitScriptError("Unexpected non-string Redis registry member.")
    cleaned = text.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise RedisRateLimitScriptError("Invalid whitespace or empty Redis registry member.")
    return cleaned


class RedisBoundedRegistryManager:
    """Cluster-safe bounded primary/account registry operations backed by Lua scripts."""

    def __init__(
        self,
        client: Any,
        *,
        key_prefix: str = DEFAULT_KEY_PREFIX,
        window_ms: int = DEFAULT_WINDOW_MS,
        max_tracked_keys: int = DEFAULT_MAX_TRACKED_KEYS,
        max_account_keys: int = DEFAULT_MAX_ACCOUNT_KEYS,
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
        self._max_tracked_keys = _validate_positive_int(
            max_tracked_keys, name="max_tracked_keys"
        )
        self._max_account_keys = _validate_positive_int(
            max_account_keys, name="max_account_keys"
        )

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
            self._bounded_script = client.register_script(BOUNDED_SLIDING_WINDOW_LUA_SCRIPT)
            self._prune_script = client.register_script(GHOST_PRUNE_LUA_SCRIPT)
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._redis_url)
            logger.warning(
                "Failed to register Redis bounded registry Lua scripts",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Unable to register Redis bounded registry scripts: {type(exc).__name__}."
            ) from None

    @property
    def max_tracked_keys(self) -> int:
        return self._max_tracked_keys

    @property
    def max_account_keys(self) -> int:
        return self._max_account_keys

    def capacity_for(self, kind: RegistryKind) -> int:
        validated = validate_registry_kind(kind)
        return self._max_tracked_keys if validated == "primary" else self._max_account_keys

    async def _await_with_timeout(self, coro: Any) -> Any:
        if self._timeout_seconds is not None:
            return await asyncio.wait_for(coro, timeout=self._timeout_seconds)
        return await coro

    async def evaluate_bounded(
        self,
        *,
        kind: RegistryKind,
        bucket_id: str,
        requests_per_minute: int,
    ) -> RedisRegistryResult:
        """Atomically enforce registry capacity, sliding-window limit, and TTL invariants."""
        validated_kind = validate_registry_kind(kind)
        limit = _validate_positive_int(requests_per_minute, name="requests_per_minute")
        max_keys = self.capacity_for(validated_kind)

        bucket_key, seq_key, registry_key = build_bounded_rate_limit_keys(
            bucket_id,
            kind=validated_kind,
            key_prefix=self._key_prefix,
        )
        cleaned_member = bucket_id.strip()

        keys = [bucket_key, seq_key, registry_key]
        args = [limit, self._window_ms, max_keys, cleaned_member]

        try:
            raw_result = await self._await_with_timeout(
                self._bounded_script(keys=keys, args=args)
            )
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._redis_url)
            logger.warning(
                "Redis bounded registry evaluation failed",
                extra={
                    "redis_target": self._safe_target,
                    "registry_kind": validated_kind,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Redis bounded registry evaluation failed for {self._safe_target}: {type(exc).__name__}."
            ) from None

        return parse_bounded_registry_response(
            raw_result,
            requests_per_minute=limit,
            max_keys=max_keys,
        )

    async def prune_ghost_members(
        self,
        *,
        kind: RegistryKind,
        candidate_bucket_ids: Sequence[str],
    ) -> RegistryCleanupResult:
        """Prune expired and ghost registry entries across explicitly declared Cluster keys."""
        validated_kind = validate_registry_kind(kind)
        registry_key = build_registry_key(validated_kind, key_prefix=self._key_prefix)
        registry_tag = extract_cluster_hash_tag(registry_key)

        deduped_ids: list[str] = []
        seen: set[str] = set()
        bucket_keys: list[str] = []
        for raw_id in candidate_bucket_ids:
            if not isinstance(raw_id, str):
                raise RedisRateLimitScriptError("candidate_bucket_ids must contain strings only.")
            cleaned = raw_id.strip()
            if not cleaned or any(ch.isspace() for ch in cleaned):
                raise RedisRateLimitScriptError(
                    "candidate_bucket_ids entries must be non-empty and whitespace-free."
                )
            if cleaned in seen:
                continue
            seen.add(cleaned)
            b_key, _ = build_sliding_window_keys(cleaned, key_prefix=self._key_prefix)
            if extract_cluster_hash_tag(b_key) != registry_tag:
                raise RedisRateLimitScriptError(
                    "Candidate bucket keys must share the registry Cluster hash slot."
                )
            deduped_ids.append(cleaned)
            bucket_keys.append(b_key)

        keys = [registry_key, *bucket_keys]
        args: list[Any] = [self._window_ms, *deduped_ids]

        try:
            raw_result = await self._await_with_timeout(
                self._prune_script(keys=keys, args=args)
            )
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._redis_url)
            logger.warning(
                "Redis registry ghost pruning failed",
                extra={
                    "redis_target": self._safe_target,
                    "registry_kind": validated_kind,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Redis registry ghost pruning failed for {self._safe_target}: {type(exc).__name__}."
            ) from None

        return parse_ghost_prune_response(raw_result)

    async def sweep_ghost_members(
        self,
        *,
        kind: RegistryKind,
        start: int = 0,
        batch_size: int = DEFAULT_GHOST_CLEANUP_BATCH_SIZE,
    ) -> RegistryCleanupResult:
        """Read a bounded slice of registry candidates via ZRANGE and prune expired/ghost entries atomically."""
        validated_kind = validate_registry_kind(kind)
        if isinstance(start, bool) or not isinstance(start, int) or start < 0:
            raise RedisRateLimitScriptError("start must be a non-negative integer.")
        validated_batch = _validate_positive_int(batch_size, name="batch_size")
        registry_key = build_registry_key(validated_kind, key_prefix=self._key_prefix)

        if not callable(getattr(self._client, "zrange", None)):
            raise RedisRateLimitScriptError(
                "client must expose a callable zrange() method for sweep_ghost_members."
            )

        try:
            raw_members = await self._await_with_timeout(
                self._client.zrange(registry_key, start, start + validated_batch - 1)
            )
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._redis_url)
            logger.warning(
                "Redis registry sweep ZRANGE failed",
                extra={
                    "redis_target": self._safe_target,
                    "registry_kind": validated_kind,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Redis registry sweep failed for {self._safe_target}: {type(exc).__name__}."
            ) from None

        if not isinstance(raw_members, (list, tuple)):
            raise RedisRateLimitScriptError(
                "Malformed ZRANGE response while sweeping Redis registry."
            )

        candidate_ids = [_decode_redis_member(m) for m in raw_members]
        return await self.prune_ghost_members(
            kind=validated_kind,
            candidate_bucket_ids=candidate_ids,
        )
