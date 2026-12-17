"""Redis-backed distributed RateLimitStore implementation (Phase 2B Step 2.2C).

Integrates `RedisClientManager`, the atomic Lua sliding-window engine, bounded primary
and account registries, and shared Redis Cluster-safe per-IP distinct-account quotas
satisfying `app.core.rate_limit.RateLimitStore` without falling back to in-memory storage.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import math
from typing import Any

from fastapi import status

from app.core.rate_limit import RateLimitDecision
from app.core.redis_client import (
    RedisClientError,
    RedisClientManager,
    close_redis_client,
    format_safe_redis_target,
    ping_redis,
    sanitize_redis_error,
)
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
from app.core.redis_registry import (
    DEFAULT_GHOST_CLEANUP_BATCH_SIZE,
    DEFAULT_MAX_ACCOUNT_KEYS,
    DEFAULT_MAX_TRACKED_KEYS,
    RedisBoundedRegistryManager,
    RegistryKind,
    build_registry_key,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_ACCOUNTS_PER_IP = 10
DEFAULT_GHOST_SWEEP_MAX_BATCHES = 4
DEFAULT_RETRY_AFTER_503 = "60"
_SERVICE_UNAVAILABLE_DETAIL = "Rate limiting service temporarily unavailable. Please retry shortly."
_CAPACITY_REACHED_DETAIL = "Rate limiting service capacity reached. Please retry shortly."


@dataclass(frozen=True, slots=True)
class _LoginLuaOutcome:
    decision: RateLimitDecision
    exhausted_registry: RegistryKind | None


# Atomic 6-key Redis Cluster-safe login evaluation script combining:
# - Primary bucket & bounded primary registry (`max_tracked_keys = 10_000`)
# - Account bucket & bounded account registry (`max_account_keys = 5_000`)
# - Shared per-IP distinct-account ZSET quota (`max_accounts_per_ip = 10`)
#
# KEYS[1] = primary_bucket_key   (e.g. nyayaai:{rl}:v1:bucket:auth-ip:<ip>)
# KEYS[2] = account_bucket_key   (e.g. nyayaai:{rl}:v1:bucket:auth-acct:<hash>)
# KEYS[3] = seq_key              (e.g. nyayaai:{rl}:v1:seq)
# KEYS[4] = primary_registry_key (e.g. nyayaai:{rl}:v1:reg:primary)
# KEYS[5] = account_registry_key (e.g. nyayaai:{rl}:v1:reg:account)
# KEYS[6] = ip_quota_key         (e.g. nyayaai:{rl}:v1:ipquota:<primary_bucket_id>)
#
# ARGV[1] = requests_per_minute (> 0)
# ARGV[2] = window_ms (> 0)
# ARGV[3] = max_tracked_keys (> 0)
# ARGV[4] = max_account_keys (> 0)
# ARGV[5] = max_accounts_per_ip (> 0)
# ARGV[6] = primary_member (non-empty)
# ARGV[7] = acct_member (non-empty)
#
# Returns 5-element array: { status_flag, retry_after_sec, active_count, reg_count, now_ms }
#   status_flag =  1 -> allowed (recorded atomically)
#   status_flag =  0 -> rate-limited 429 (not recorded; TTLs reconciled cleanly)
#   status_flag = -1 -> primary registry capacity exhausted (503 candidate)
#   status_flag = -2 -> account registry capacity exhausted (503 candidate)
LOGIN_RATE_LIMIT_LUA_SCRIPT = """
local primary_bucket = KEYS[1]
local account_bucket = KEYS[2]
local seq_key = KEYS[3]
local primary_registry = KEYS[4]
local account_registry = KEYS[5]
local ip_quota_key = KEYS[6]

local limit = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local max_primary_keys = tonumber(ARGV[3])
local max_account_keys = tonumber(ARGV[4])
local max_accounts_per_ip = tonumber(ARGV[5])
local primary_member = ARGV[6]
local acct_member = ARGV[7]

if not limit or limit <= 0 or math.floor(limit) ~= limit then
    return redis.error_reply("ERR invalid rate limit")
end
if not window_ms or window_ms <= 0 or math.floor(window_ms) ~= window_ms then
    return redis.error_reply("ERR invalid window_ms")
end
if not max_primary_keys or max_primary_keys <= 0 or math.floor(max_primary_keys) ~= max_primary_keys then
    return redis.error_reply("ERR invalid max_primary_keys")
end
if not max_account_keys or max_account_keys <= 0 or math.floor(max_account_keys) ~= max_account_keys then
    return redis.error_reply("ERR invalid max_account_keys")
end
if not max_accounts_per_ip or max_accounts_per_ip <= 0 or math.floor(max_accounts_per_ip) ~= max_accounts_per_ip then
    return redis.error_reply("ERR invalid max_accounts_per_ip")
end
if not primary_member or primary_member == "" then
    return redis.error_reply("ERR invalid primary_member")
end
if not acct_member or acct_member == "" then
    return redis.error_reply("ERR invalid acct_member")
end

local t = redis.call("TIME")
local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local cutoff_ms = now_ms - window_ms

local function reconcile_zset_ttl(z_key, newest_ms)
    local rem = (newest_ms + window_ms) - now_ms
    if rem < 1 then
        rem = 1
    end
    local pttl = redis.call("PTTL", z_key)
    if pttl < 0 or pttl ~= rem then
        redis.call("PEXPIRE", z_key, rem)
    end
    return rem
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

local function calc_retry_after(b_key)
    local oldest = redis.call("ZRANGE", b_key, 0, 0, "WITHSCORES")
    local oldest_ms = now_ms
    if oldest and #oldest >= 2 then
        local parsed = tonumber(oldest[2])
        if parsed then
            oldest_ms = parsed
        end
    end
    local rem_ms = (oldest_ms + window_ms) - now_ms
    if rem_ms < 1 then
        rem_ms = 1
    end
    local retry_sec = math.floor((rem_ms + 999) / 1000)
    if retry_sec < 1 then
        retry_sec = 1
    end
    return retry_sec
end

-- 1. Primary cleanup, ghost check, orphan reconciliation, and limit check.
redis.call("ZREMRANGEBYSCORE", primary_registry, "-inf", cutoff_ms)
redis.call("ZREMRANGEBYSCORE", primary_bucket, "-inf", cutoff_ms)

local p_active = redis.call("ZCARD", primary_bucket)
local p_in_reg = redis.call("ZSCORE", primary_registry, primary_member)
if p_active == 0 and p_in_reg then
    redis.call("ZREM", primary_registry, primary_member)
    p_in_reg = false
end

local p_reg_count = redis.call("ZCARD", primary_registry)
local p_newest_ms = nil
if p_active > 0 then
    local top_p = redis.call("ZRANGE", primary_bucket, -1, -1, "WITHSCORES")
    if top_p and #top_p >= 2 then
        p_newest_ms = tonumber(top_p[2])
    end
    if p_newest_ms then
        reconcile_zset_ttl(primary_bucket, p_newest_ms)
    end
end

if not p_in_reg then
    if p_reg_count >= max_primary_keys then
        if p_active > 0 and p_newest_ms then
            reconcile_registry_ttl(primary_registry, 1)
        end
        return { -1, 60, p_active, p_reg_count, now_ms }
    end
    if p_active > 0 and p_newest_ms then
        redis.call("ZADD", primary_registry, p_newest_ms, primary_member)
        local orphan_rem = (p_newest_ms + window_ms) - now_ms
        if orphan_rem < 1 then
            orphan_rem = 1
        end
        reconcile_registry_ttl(primary_registry, orphan_rem)
        p_in_reg = p_newest_ms
        p_reg_count = redis.call("ZCARD", primary_registry)
    end
end

if p_active >= limit then
    local retry_sec = calc_retry_after(primary_bucket)
    if p_newest_ms then
        redis.call("ZADD", primary_registry, p_newest_ms, primary_member)
        local rem = (p_newest_ms + window_ms) - now_ms
        if rem < 1 then
            rem = 1
        end
        reconcile_registry_ttl(primary_registry, rem)
    end
    p_reg_count = redis.call("ZCARD", primary_registry)
    return { 0, retry_sec, p_active, p_reg_count, now_ms }
end

-- 2. Account registry cleanup, per-IP distinct-account quota, and account limit check.
redis.call("ZREMRANGEBYSCORE", account_registry, "-inf", cutoff_ms)
redis.call("ZREMRANGEBYSCORE", account_bucket, "-inf", cutoff_ms)
redis.call("ZREMRANGEBYSCORE", ip_quota_key, "-inf", cutoff_ms)

local quota_count = redis.call("ZCARD", ip_quota_key)
if quota_count > 0 then
    local top_q = redis.call("ZRANGE", ip_quota_key, -1, -1, "WITHSCORES")
    if top_q and #top_q >= 2 then
        local q_newest_ms = tonumber(top_q[2])
        if q_newest_ms then
            reconcile_zset_ttl(ip_quota_key, q_newest_ms)
        end
    end
end

local a_active = redis.call("ZCARD", account_bucket)
local a_in_reg = redis.call("ZSCORE", account_registry, acct_member)
if a_active == 0 and a_in_reg then
    redis.call("ZREM", account_registry, acct_member)
    a_in_reg = false
end

local a_reg_count = redis.call("ZCARD", account_registry)
local a_newest_ms = nil
if a_active > 0 then
    local top_a = redis.call("ZRANGE", account_bucket, -1, -1, "WITHSCORES")
    if top_a and #top_a >= 2 then
        a_newest_ms = tonumber(top_a[2])
    end
    if a_newest_ms then
        reconcile_zset_ttl(account_bucket, a_newest_ms)
    end
end

local in_ip_quota = redis.call("ZSCORE", ip_quota_key, acct_member)
local use_account_bucket = false
local write_ip_quota = false

if a_active > 0 or a_in_reg then
    -- Known active account: never consumes a new distinct-account quota slot.
    if not a_in_reg then
        if a_reg_count >= max_account_keys then
            if a_active > 0 and a_newest_ms then
                reconcile_registry_ttl(account_registry, 1)
            end
            return { -2, 60, a_active, a_reg_count, now_ms }
        end
        if a_active > 0 and a_newest_ms then
            redis.call("ZADD", account_registry, a_newest_ms, acct_member)
            local orphan_rem = (a_newest_ms + window_ms) - now_ms
            if orphan_rem < 1 then
                orphan_rem = 1
            end
            reconcile_registry_ttl(account_registry, orphan_rem)
            a_in_reg = a_newest_ms
            a_reg_count = redis.call("ZCARD", account_registry)
        end
    end
    use_account_bucket = true
    if in_ip_quota then
        write_ip_quota = true
    end
else
    -- Unseen account: enforce per-IP quota (falls back to IP-only when IP quota >= max_accounts_per_ip).
    if quota_count < max_accounts_per_ip or in_ip_quota then
        if a_reg_count >= max_account_keys then
            return { -2, 60, 0, a_reg_count, now_ms }
        end
        use_account_bucket = true
        write_ip_quota = true
    end
end

if use_account_bucket and a_active >= limit then
    local retry_sec = calc_retry_after(account_bucket)
    if a_newest_ms then
        redis.call("ZADD", account_registry, a_newest_ms, acct_member)
        local rem = (a_newest_ms + window_ms) - now_ms
        if rem < 1 then
            rem = 1
        end
        reconcile_registry_ttl(account_registry, rem)
    end
    a_reg_count = redis.call("ZCARD", account_registry)
    return { 0, retry_sec, a_active, a_reg_count, now_ms }
end

-- 3. Commit primary (and optional account + quota) writes atomically in OOM-safe order.
redis.call("ZADD", primary_registry, now_ms, primary_member)
reconcile_registry_ttl(primary_registry, window_ms)

local p_seq = redis.call("INCR", seq_key)
redis.call("PEXPIRE", seq_key, window_ms * 2)

local p_ev = tostring(now_ms) .. ":" .. tostring(p_seq)
redis.call("ZADD", primary_bucket, now_ms, p_ev)
redis.call("PEXPIRE", primary_bucket, window_ms)

if use_account_bucket then
    redis.call("ZADD", account_registry, now_ms, acct_member)
    reconcile_registry_ttl(account_registry, window_ms)

    if write_ip_quota then
        redis.call("ZADD", ip_quota_key, now_ms, acct_member)
        redis.call("PEXPIRE", ip_quota_key, window_ms)
    end

    local a_seq = redis.call("INCR", seq_key)
    redis.call("PEXPIRE", seq_key, window_ms * 2)

    local a_ev = tostring(now_ms) .. ":" .. tostring(a_seq)
    redis.call("ZADD", account_bucket, now_ms, a_ev)
    redis.call("PEXPIRE", account_bucket, window_ms)
end

local final_p_reg = redis.call("ZCARD", primary_registry)
return { 1, 0, p_active + 1, final_p_reg, now_ms }
""".strip()


def build_ip_quota_key(
    primary_key: str,
    *,
    key_prefix: str = DEFAULT_KEY_PREFIX,
) -> str:
    """Build Redis Cluster-safe per-IP distinct-account quota key."""
    prefix = validate_redis_key_prefix(key_prefix)
    if not isinstance(primary_key, str):
        raise RedisRateLimitScriptError("primary_key must be a string.")
    cleaned = primary_key.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise RedisRateLimitScriptError("primary_key must be non-empty and whitespace-free.")
    return f"{prefix}:ipquota:{cleaned}"


def build_login_rate_limit_keys(
    *,
    primary_key: str,
    acct_key: str,
    key_prefix: str = DEFAULT_KEY_PREFIX,
) -> tuple[str, str, str, str, str, str]:
    """Build all 6 Cluster-slot-aligned keys for atomic login + quota evaluation."""
    primary_bucket, seq_key = build_sliding_window_keys(primary_key, key_prefix=key_prefix)
    account_bucket, _ = build_sliding_window_keys(acct_key, key_prefix=key_prefix)
    primary_registry = build_registry_key("primary", key_prefix=key_prefix)
    account_registry = build_registry_key("account", key_prefix=key_prefix)
    ip_quota = build_ip_quota_key(primary_key, key_prefix=key_prefix)

    keys = (
        primary_bucket,
        account_bucket,
        seq_key,
        primary_registry,
        account_registry,
        ip_quota,
    )
    tags = {extract_cluster_hash_tag(k) for k in keys}
    if None in tags or len(tags) != 1:
        raise RedisRateLimitScriptError(
            "Generated login rate-limit keys do not share the same Redis Cluster hash slot."
        )
    return keys


def parse_login_rate_limit_response(
    raw_result: Any,
    *,
    requests_per_minute: int,
    max_tracked_keys: int,
    max_account_keys: int,
) -> _LoginLuaOutcome:
    """Strictly validate the 5-element login Lua response."""
    limit = _validate_positive_int(requests_per_minute, name="requests_per_minute")
    primary_cap = _validate_positive_int(max_tracked_keys, name="max_tracked_keys")
    account_cap = _validate_positive_int(max_account_keys, name="max_account_keys")

    if not isinstance(raw_result, (list, tuple)) or len(raw_result) != 5:
        raise RedisRateLimitScriptError(
            "Malformed login Lua response: expected a 5-element sequence."
        )

    status_flag = _parse_strict_int(raw_result[0], field_name="status_flag")
    retry_after_sec = _parse_strict_int(raw_result[1], field_name="retry_after_seconds")
    active_count = _parse_strict_int(raw_result[2], field_name="active_count")
    registry_count = _parse_strict_int(raw_result[3], field_name="registry_count")
    now_ms = _parse_strict_int(raw_result[4], field_name="now_ms")

    if now_ms <= 0 or active_count < 0 or registry_count < 0:
        raise RedisRateLimitScriptError(
            "Malformed login Lua response: invalid non-negative or timestamp bounds."
        )

    if status_flag == 1:
        if retry_after_sec != 0 or active_count < 1 or active_count > limit:
            raise RedisRateLimitScriptError(
                "Malformed login Lua response: inconsistent allowed counts."
            )
        if registry_count < 1 or registry_count > primary_cap:
            raise RedisRateLimitScriptError(
                "Malformed login Lua response: allowed primary registry_count out of bounds."
            )
        return _LoginLuaOutcome(
            decision=RateLimitDecision(allowed=True, status_code=status.HTTP_200_OK),
            exhausted_registry=None,
        )

    if status_flag == 0:
        if retry_after_sec < 1 or active_count < limit:
            raise RedisRateLimitScriptError(
                "Malformed login Lua response: inconsistent rate-limited counts."
            )
        return _LoginLuaOutcome(
            decision=RateLimitDecision(
                allowed=False,
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded. Maximum {limit} requests per minute.",
                retry_after=str(retry_after_sec),
            ),
            exhausted_registry=None,
        )

    if status_flag == -1:
        if retry_after_sec < 1 or registry_count < primary_cap:
            raise RedisRateLimitScriptError(
                "Malformed login Lua response: primary capacity exhaustion inconsistent."
            )
        return _LoginLuaOutcome(
            decision=RateLimitDecision(
                allowed=False,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=_CAPACITY_REACHED_DETAIL,
                retry_after=str(retry_after_sec),
            ),
            exhausted_registry="primary",
        )

    if status_flag == -2:
        if retry_after_sec < 1 or registry_count < account_cap:
            raise RedisRateLimitScriptError(
                "Malformed login Lua response: account capacity exhaustion inconsistent."
            )
        return _LoginLuaOutcome(
            decision=RateLimitDecision(
                allowed=False,
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=_CAPACITY_REACHED_DETAIL,
                retry_after=str(retry_after_sec),
            ),
            exhausted_registry="account",
        )

    raise RedisRateLimitScriptError(
        "Malformed login Lua response: status_flag must be -2, -1, 0, or 1."
    )


def _fail_closed_503(*, detail: str = _SERVICE_UNAVAILABLE_DETAIL) -> RateLimitDecision:
    return RateLimitDecision(
        allowed=False,
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail=detail,
        retry_after=DEFAULT_RETRY_AFTER_503,
    )


def _validate_bucket_arg(value: Any, *, name: str) -> str:
    if not isinstance(value, str) or not value.strip() or any(ch.isspace() for ch in value.strip()):
        raise ValueError(f"{name} must be a non-empty string without whitespace.")
    return value.strip()


class RedisRateLimitStore:
    """Distributed fail-closed async RateLimitStore backed by Redis 7.4 Lua & bounded registries."""

    def __init__(
        self,
        *,
        client_manager: RedisClientManager | None = None,
        client: Any | None = None,
        key_prefix: str = DEFAULT_KEY_PREFIX,
        window_ms: int = DEFAULT_WINDOW_MS,
        max_tracked_keys: int = DEFAULT_MAX_TRACKED_KEYS,
        max_account_keys: int = DEFAULT_MAX_ACCOUNT_KEYS,
        max_accounts_per_ip: int = DEFAULT_MAX_ACCOUNTS_PER_IP,
        timeout_seconds: float | None = 0.5,
        ghost_sweep_batch_size: int = DEFAULT_GHOST_CLEANUP_BATCH_SIZE,
        max_ghost_sweep_batches: int = DEFAULT_GHOST_SWEEP_MAX_BATCHES,
        redis_url: str | None = None,
        owns_client: bool = False,
    ) -> None:
        if client_manager is None and client is None:
            raise ValueError("Either client_manager or client must be provided.")
        if client_manager is not None and client is not None:
            raise ValueError("Provide either client_manager or client, not both.")

        self._client_manager = client_manager
        self._direct_client = client
        self._owns_direct_client = bool(owns_client and client is not None)
        self._key_prefix = validate_redis_key_prefix(key_prefix)
        self._window_ms = _validate_positive_int(window_ms, name="window_ms")
        self._max_tracked_keys = _validate_positive_int(max_tracked_keys, name="max_tracked_keys")
        self._max_account_keys = _validate_positive_int(max_account_keys, name="max_account_keys")
        self._max_accounts_per_ip = _validate_positive_int(
            max_accounts_per_ip, name="max_accounts_per_ip"
        )
        self._ghost_sweep_batch_size = _validate_positive_int(
            ghost_sweep_batch_size, name="ghost_sweep_batch_size"
        )
        self._max_ghost_sweep_batches = _validate_positive_int(
            max_ghost_sweep_batches, name="max_ghost_sweep_batches"
        )

        if timeout_seconds is not None:
            if (
                isinstance(timeout_seconds, bool)
                or not isinstance(timeout_seconds, (int, float))
                or not math.isfinite(float(timeout_seconds))
                or float(timeout_seconds) <= 0.0
            ):
                raise ValueError("timeout_seconds must be a positive finite number.")
            self._timeout_seconds: float | None = float(timeout_seconds)
        else:
            self._timeout_seconds = None

        self._redis_url = redis_url
        if self._redis_url is None and self._client_manager is not None:
            self._redis_url = self._client_manager._get_raw_url_if_available()
        self._safe_target = (
            format_safe_redis_target(self._redis_url)
            if self._redis_url
            else (self._client_manager.safe_target if self._client_manager else "<redis>")
        )

        # Cached bindings keyed by client identity so lifecycle restarts re-register cleanly.
        self._bound_client_id: int | None = None
        self._registry_manager: RedisBoundedRegistryManager | None = None
        self._login_script: Any | None = None

    @property
    def max_tracked_keys(self) -> int:
        return self._max_tracked_keys

    @property
    def max_account_keys(self) -> int:
        return self._max_account_keys

    @property
    def max_accounts_per_ip(self) -> int:
        return self._max_accounts_per_ip

    def _active_client(self) -> Any | None:
        if self._client_manager is not None:
            return self._client_manager.client
        return self._direct_client

    def _refresh_redis_url(self) -> str | None:
        if self._client_manager is not None:
            raw = self._client_manager._get_raw_url_if_available()
            if raw:
                self._redis_url = raw
                self._safe_target = format_safe_redis_target(raw)
        return self._redis_url

    def _ensure_bound(self) -> tuple[RedisBoundedRegistryManager, Any]:
        active = self._active_client()
        if active is None:
            raise RedisClientError("Redis client is not initialized.")

        active_id = id(active)
        if (
            self._bound_client_id == active_id
            and self._registry_manager is not None
            and self._login_script is not None
        ):
            return self._registry_manager, self._login_script

        redis_url = self._refresh_redis_url()
        registry_mgr = RedisBoundedRegistryManager(
            active,
            key_prefix=self._key_prefix,
            window_ms=self._window_ms,
            max_tracked_keys=self._max_tracked_keys,
            max_account_keys=self._max_account_keys,
            timeout_seconds=self._timeout_seconds,
            redis_url=redis_url,
        )
        try:
            login_script = active.register_script(LOGIN_RATE_LIMIT_LUA_SCRIPT)
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=redis_url)
            logger.warning(
                "Failed to register Redis login rate-limit Lua script",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Unable to register Redis login rate-limit script: {type(exc).__name__}."
            ) from None

        self._bound_client_id = active_id
        self._registry_manager = registry_mgr
        self._login_script = login_script
        return registry_mgr, login_script

    async def _await_with_timeout(self, coro: Any) -> Any:
        if self._timeout_seconds is not None:
            return await asyncio.wait_for(coro, timeout=self._timeout_seconds)
        return await coro

    async def _sweep_registry_ghosts_bounded(
        self,
        registry_mgr: RedisBoundedRegistryManager,
        kind: RegistryKind,
    ) -> bool:
        """Sweep ghost entries in bounded batches without scanning unboundedly.

        Returns True when at least one slot became available (`removed_ghosts > 0` or
        `registry_count < capacity`).
        """
        capacity = registry_mgr.capacity_for(kind)
        batch_size = self._ghost_sweep_batch_size
        offset = 0

        for _ in range(self._max_ghost_sweep_batches):
            cleanup = await registry_mgr.sweep_ghost_members(
                kind=kind,
                start=offset,
                batch_size=batch_size,
            )
            if cleanup.removed_ghosts > 0 or cleanup.registry_count < capacity:
                return True
            offset += batch_size
            if offset >= cleanup.registry_count:
                break
        return False

    async def _evaluate_login_once(
        self,
        *,
        registry_mgr: RedisBoundedRegistryManager,
        login_script: Any,
        primary_key: str,
        acct_key: str,
        requests_per_minute: int,
    ) -> _LoginLuaOutcome:
        keys = build_login_rate_limit_keys(
            primary_key=primary_key,
            acct_key=acct_key,
            key_prefix=self._key_prefix,
        )
        args = [
            requests_per_minute,
            self._window_ms,
            self._max_tracked_keys,
            self._max_account_keys,
            self._max_accounts_per_ip,
            primary_key,
            acct_key,
        ]
        try:
            raw_result = await self._await_with_timeout(
                login_script(keys=list(keys), args=args)
            )
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._refresh_redis_url())
            logger.warning(
                "Redis login rate-limit script execution failed",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            raise RedisRateLimitExecutionError(
                f"Redis login rate-limit execution failed for {self._safe_target}: {type(exc).__name__}."
            ) from None

        return parse_login_rate_limit_response(
            raw_result,
            requests_per_minute=requests_per_minute,
            max_tracked_keys=self._max_tracked_keys,
            max_account_keys=self._max_account_keys,
        )

    async def _evaluate_primary_with_single_retry(
        self,
        *,
        bucket_id: str,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        try:
            registry_mgr, _ = self._ensure_bound()
            result = await registry_mgr.evaluate_bounded(
                kind="primary",
                bucket_id=bucket_id,
                requests_per_minute=requests_per_minute,
            )
            if not result.capacity_exhausted:
                return result.decision

            freed = await self._sweep_registry_ghosts_bounded(registry_mgr, "primary")
            if freed:
                retry_result = await registry_mgr.evaluate_bounded(
                    kind="primary",
                    bucket_id=bucket_id,
                    requests_per_minute=requests_per_minute,
                )
                return retry_result.decision

            return _fail_closed_503(detail=_CAPACITY_REACHED_DETAIL)
        except (RedisClientError, RedisRateLimitScriptError, RedisRateLimitExecutionError) as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._refresh_redis_url())
            logger.warning(
                "Redis primary rate-limit check failed closed",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            return _fail_closed_503()
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._refresh_redis_url())
            logger.warning(
                "Unexpected error in Redis primary rate-limit check; failing closed",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            return _fail_closed_503()

    async def check_and_record_request(
        self,
        *,
        primary_key: str,
        acct_key: str | None,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Evaluate ingress IP/user bucket (and optional login account + per-IP quota) atomically."""
        if isinstance(requests_per_minute, bool) or not isinstance(requests_per_minute, int) or requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")
        clean_primary = _validate_bucket_arg(primary_key, name="primary_key")

        if acct_key is None:
            return await self._evaluate_primary_with_single_retry(
                bucket_id=clean_primary,
                requests_per_minute=requests_per_minute,
            )

        clean_acct = _validate_bucket_arg(acct_key, name="acct_key")
        try:
            registry_mgr, login_script = self._ensure_bound()
            outcome = await self._evaluate_login_once(
                registry_mgr=registry_mgr,
                login_script=login_script,
                primary_key=clean_primary,
                acct_key=clean_acct,
                requests_per_minute=requests_per_minute,
            )
            if outcome.exhausted_registry is None:
                return outcome.decision

            freed = await self._sweep_registry_ghosts_bounded(
                registry_mgr, outcome.exhausted_registry
            )
            if freed:
                retry_outcome = await self._evaluate_login_once(
                    registry_mgr=registry_mgr,
                    login_script=login_script,
                    primary_key=clean_primary,
                    acct_key=clean_acct,
                    requests_per_minute=requests_per_minute,
                )
                return retry_outcome.decision

            return _fail_closed_503(detail=_CAPACITY_REACHED_DETAIL)
        except (RedisClientError, RedisRateLimitScriptError, RedisRateLimitExecutionError) as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._refresh_redis_url())
            logger.warning(
                "Redis login rate-limit check failed closed",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            return _fail_closed_503()
        except Exception as exc:
            sanitized = sanitize_redis_error(exc, redis_url=self._refresh_redis_url())
            logger.warning(
                "Unexpected error in Redis login rate-limit check; failing closed",
                extra={
                    "redis_target": self._safe_target,
                    "error_type": type(exc).__name__,
                    "detail": sanitized,
                },
            )
            return _fail_closed_503()

    async def check_and_record_authenticated_user(
        self,
        *,
        user_key: str,
        requests_per_minute: int,
    ) -> RateLimitDecision:
        """Enforce bounded per-user sliding-window limit after full authentication."""
        if isinstance(requests_per_minute, bool) or not isinstance(requests_per_minute, int) or requests_per_minute <= 0:
            raise ValueError("requests_per_minute must be positive.")
        clean_user = _validate_bucket_arg(user_key, name="user_key")
        return await self._evaluate_primary_with_single_retry(
            bucket_id=clean_user,
            requests_per_minute=requests_per_minute,
        )

    async def ping(self) -> bool:
        """Verify Redis connectivity using the client manager or direct client; never falls back."""
        if self._client_manager is not None:
            return await self._client_manager.ping()
        return await ping_redis(
            self._direct_client,
            timeout_seconds=self._timeout_seconds,
            raise_on_error=False,
            redis_url=self._redis_url,
        )

    async def close(self) -> None:
        """Idempotently close managed or owned Redis resources."""
        self._bound_client_id = None
        self._registry_manager = None
        self._login_script = None
        if self._client_manager is not None:
            await self._client_manager.close()
        elif self._owns_direct_client and self._direct_client is not None:
            client = self._direct_client
            self._direct_client = None
            await close_redis_client(client, redis_url=self._redis_url)
