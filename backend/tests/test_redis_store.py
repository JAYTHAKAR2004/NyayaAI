"""Focused mocked unit and simulated tests for Phase 2B Step 2.2C (`RedisRateLimitStore`).

All Redis operations, Lua executions, timeouts, OOMs, and CROSSSLOT failures are
mocked/simulated in Python; no live Redis 7.4 integration is claimed or run.
"""

from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.core.rate_limit import RateLimitDecision, RateLimitStore
from app.core.redis_client import RedisClientManager
from app.core.redis_lua import (
    RedisRateLimitScriptError,
    extract_cluster_hash_tag,
)
from app.core.redis_registry import (
    BOUNDED_SLIDING_WINDOW_LUA_SCRIPT,
    DEFAULT_MAX_ACCOUNT_KEYS,
    DEFAULT_MAX_TRACKED_KEYS,
    GHOST_PRUNE_LUA_SCRIPT,
    build_bounded_rate_limit_keys,
    build_registry_key,
)
from app.core.redis_store import (
    DEFAULT_MAX_ACCOUNTS_PER_IP,
    LOGIN_RATE_LIMIT_LUA_SCRIPT,
    RedisRateLimitStore,
    build_ip_quota_key,
    build_login_rate_limit_keys,
    parse_login_rate_limit_response,
)
from app.main import RateLimitMiddleware


class _FakeAsyncPool:
    def __init__(self, url: str, **kwargs) -> None:
        self.url = url
        self.kwargs = kwargs
        self.aclose_calls = 0

    async def aclose(self) -> None:
        self.aclose_calls += 1


class _SimulatedStoreRedisServer:
    """Mocked Python simulator implementing bounded registry, ghost prune, and 6-key login Lua scripts."""

    def __init__(self, *, initial_now_ms: int = 1_700_000_000_000) -> None:
        self.now_ms = initial_now_ms
        self.zsets: dict[str, dict[str, int]] = {}
        self.ttls_ms: dict[str, int] = {}
        self.counters: dict[str, int] = {}
        self.registered_scripts: list[str] = []
        self.script_invocations: list[tuple[str, list[str], list[object]]] = []
        self.zrange_calls: list[tuple[str, int, int]] = []
        self.ping_result: bool = True
        self.ping_exception: Exception | None = None
        self.aclose_calls = 0
        self.forced_script_exception: Exception | None = None
        self.forced_raw_response: object | None = None
        self.script_delay_seconds: float = 0.0
        self.connection_pool = _FakeAsyncPool("redis://localhost:6379/0")

    def advance_ms(self, delta_ms: int) -> None:
        self.now_ms += delta_ms
        expired: list[str] = []
        for k, ttl in list(self.ttls_ms.items()):
            if ttl <= 0:
                continue
            rem = ttl - delta_ms
            if rem <= 0:
                expired.append(k)
            else:
                self.ttls_ms[k] = rem
        for k in expired:
            self.ttls_ms.pop(k, None)
            self.zsets.pop(k, None)
            self.counters.pop(k, None)

    def _pttl(self, key: str) -> int:
        if key not in self.zsets and key not in self.counters:
            return -2
        return self.ttls_ms.get(key, -1)

    def _prune_zset(self, key: str, cutoff_ms: int) -> None:
        zset = self.zsets.get(key)
        if zset is None:
            return
        for member in [m for m, score in zset.items() if score <= cutoff_ms]:
            del zset[member]
        if not zset:
            self.zsets.pop(key, None)
            self.ttls_ms.pop(key, None)

    async def ping(self) -> bool:
        if self.ping_exception is not None:
            raise self.ping_exception
        return self.ping_result

    async def aclose(self) -> None:
        self.aclose_calls += 1

    async def zrange(self, key: str, start: int, end: int) -> list[bytes]:
        self.zrange_calls.append((key, start, end))
        zset = self.zsets.get(key, {})
        ordered = [m for m, _ in sorted(zset.items(), key=lambda kv: (kv[1], kv[0]))]
        if end == -1:
            sliced = ordered[start:]
        else:
            sliced = ordered[start : end + 1]
        return [m.encode("utf-8") for m in sliced]

    def register_script(self, script: str):
        self.registered_scripts.append(script)
        server = self

        def _reconcile_zset_ttl(z_key: str, newest_ms: int, window_ms: int) -> None:
            rem = max(1, (newest_ms + window_ms) - server.now_ms)
            b_pttl = server._pttl(z_key)
            if b_pttl < 0 or b_pttl != rem:
                server.ttls_ms[z_key] = rem

        def _reconcile_registry_ttl(r_key: str, min_req_ms: int, window_ms: int) -> None:
            target = min_req_ms
            r_zset = server.zsets.get(r_key, {})
            if r_zset:
                max_ms = max(r_zset.values())
                rem = max(1, (max_ms + window_ms) - server.now_ms)
                if rem > target:
                    target = rem
            target = max(1, target)
            r_pttl = server._pttl(r_key)
            if r_pttl < 0 or r_pttl < target:
                server.ttls_ms[r_key] = target

        if script == BOUNDED_SLIDING_WINDOW_LUA_SCRIPT:

            async def _run_bounded(*, keys: list[str], args: list[object]) -> object:
                server.script_invocations.append(("bounded", list(keys), list(args)))
                if server.script_delay_seconds > 0:
                    await asyncio.sleep(server.script_delay_seconds)
                if server.forced_script_exception is not None:
                    raise server.forced_script_exception
                if server.forced_raw_response is not None:
                    return server.forced_raw_response

                bucket_key, seq_key, registry_key = keys
                limit = int(args[0])  # type: ignore[arg-type]
                window_ms = int(args[1])  # type: ignore[arg-type]
                max_keys = int(args[2])  # type: ignore[arg-type]
                bucket_member = str(args[3])
                now_ms = server.now_ms
                cutoff_ms = now_ms - window_ms

                server._prune_zset(registry_key, cutoff_ms)
                server._prune_zset(bucket_key, cutoff_ms)

                bucket = server.zsets.get(bucket_key, {})
                registry = server.zsets.get(registry_key, {})
                active_count = len(bucket)
                in_registry = bucket_member in registry

                if active_count == 0 and in_registry:
                    del registry[bucket_member]
                    if not registry:
                        server.zsets.pop(registry_key, None)
                        server.ttls_ms.pop(registry_key, None)
                    in_registry = False

                reg_count = len(server.zsets.get(registry_key, {}))
                newest_ms = max(bucket.values()) if bucket else None
                if newest_ms is not None:
                    _reconcile_zset_ttl(bucket_key, newest_ms, window_ms)

                if not in_registry:
                    if reg_count >= max_keys:
                        if active_count > 0 and newest_ms is not None:
                            _reconcile_registry_ttl(registry_key, 1, window_ms)
                        return [-1, 60, active_count, reg_count, now_ms]
                    if active_count > 0 and newest_ms is not None:
                        server.zsets.setdefault(registry_key, {})[bucket_member] = newest_ms
                        _reconcile_registry_ttl(
                            registry_key, max(1, (newest_ms + window_ms) - now_ms), window_ms
                        )
                        reg_count = len(server.zsets[registry_key])

                if active_count >= limit:
                    oldest_ms = min(bucket.values()) if bucket else now_ms
                    rem_ms = max(1, (oldest_ms + window_ms) - now_ms)
                    retry_after = max(1, (rem_ms + 999) // 1000)
                    if newest_ms is not None:
                        server.zsets.setdefault(registry_key, {})[bucket_member] = newest_ms
                        _reconcile_registry_ttl(
                            registry_key, max(1, (newest_ms + window_ms) - now_ms), window_ms
                        )
                    return [0, retry_after, active_count, len(server.zsets.get(registry_key, {})), now_ms]

                server.zsets.setdefault(registry_key, {})[bucket_member] = now_ms
                _reconcile_registry_ttl(registry_key, window_ms, window_ms)

                seq = server.counters.get(seq_key, 0) + 1
                server.counters[seq_key] = seq
                server.ttls_ms[seq_key] = window_ms * 2

                member = f"{now_ms}:{seq}"
                server.zsets.setdefault(bucket_key, {})[member] = now_ms
                server.ttls_ms[bucket_key] = window_ms
                return [1, 0, active_count + 1, len(server.zsets[registry_key]), now_ms]

            return _run_bounded

        if script == GHOST_PRUNE_LUA_SCRIPT:

            async def _run_prune(*, keys: list[str], args: list[object]) -> object:
                server.script_invocations.append(("prune", list(keys), list(args)))
                registry_key = keys[0]
                window_ms = int(args[0])  # type: ignore[arg-type]
                now_ms = server.now_ms
                cutoff_ms = now_ms - window_ms

                server._prune_zset(registry_key, cutoff_ms)
                removed_ghosts = 0
                max_active_remaining = 0

                for i in range(len(keys) - 1):
                    b_key = keys[i + 1]
                    member = str(args[i + 1])
                    server._prune_zset(b_key, cutoff_ms)
                    bucket = server.zsets.get(b_key, {})
                    if not bucket:
                        reg = server.zsets.get(registry_key, {})
                        if member in reg:
                            del reg[member]
                            removed_ghosts += 1
                            if not reg:
                                server.zsets.pop(registry_key, None)
                                server.ttls_ms.pop(registry_key, None)
                    else:
                        newest_ms = max(bucket.values())
                        rem = max(1, (newest_ms + window_ms) - now_ms)
                        _reconcile_zset_ttl(b_key, newest_ms, window_ms)
                        reg = server.zsets.get(registry_key, {})
                        if member in reg:
                            reg[member] = newest_ms
                        max_active_remaining = max(max_active_remaining, rem)

                reg = server.zsets.get(registry_key, {})
                if reg:
                    top_ms = max(reg.values())
                    max_active_remaining = max(
                        max_active_remaining, max(1, (top_ms + window_ms) - now_ms)
                    )
                if max_active_remaining > 0:
                    r_pttl = server._pttl(registry_key)
                    if r_pttl < 0 or r_pttl < max_active_remaining:
                        server.ttls_ms[registry_key] = max_active_remaining

                return [removed_ghosts, len(server.zsets.get(registry_key, {})), now_ms]

            return _run_prune

        if script == LOGIN_RATE_LIMIT_LUA_SCRIPT:

            async def _run_login(*, keys: list[str], args: list[object]) -> object:
                server.script_invocations.append(("login", list(keys), list(args)))
                if server.script_delay_seconds > 0:
                    await asyncio.sleep(server.script_delay_seconds)
                if server.forced_script_exception is not None:
                    raise server.forced_script_exception
                if server.forced_raw_response is not None:
                    return server.forced_raw_response

                p_bucket_k, a_bucket_k, seq_key, p_reg_k, a_reg_k, ip_quota_k = keys
                limit = int(args[0])  # type: ignore[arg-type]
                window_ms = int(args[1])  # type: ignore[arg-type]
                max_p = int(args[2])  # type: ignore[arg-type]
                max_a = int(args[3])  # type: ignore[arg-type]
                max_per_ip = int(args[4])  # type: ignore[arg-type]
                p_member = str(args[5])
                a_member = str(args[6])

                now_ms = server.now_ms
                cutoff_ms = now_ms - window_ms

                # 1. Primary checks
                server._prune_zset(p_reg_k, cutoff_ms)
                server._prune_zset(p_bucket_k, cutoff_ms)

                p_bucket = server.zsets.get(p_bucket_k, {})
                p_reg = server.zsets.get(p_reg_k, {})
                p_active = len(p_bucket)
                p_in_reg = p_member in p_reg
                if p_active == 0 and p_in_reg:
                    del p_reg[p_member]
                    if not p_reg:
                        server.zsets.pop(p_reg_k, None)
                        server.ttls_ms.pop(p_reg_k, None)
                    p_in_reg = False

                p_reg_count = len(server.zsets.get(p_reg_k, {}))
                p_newest_ms = max(p_bucket.values()) if p_bucket else None
                if p_newest_ms is not None:
                    _reconcile_zset_ttl(p_bucket_k, p_newest_ms, window_ms)

                if not p_in_reg:
                    if p_reg_count >= max_p:
                        if p_active > 0 and p_newest_ms is not None:
                            _reconcile_registry_ttl(p_reg_k, 1, window_ms)
                        return [-1, 60, p_active, p_reg_count, now_ms]
                    if p_active > 0 and p_newest_ms is not None:
                        server.zsets.setdefault(p_reg_k, {})[p_member] = p_newest_ms
                        _reconcile_registry_ttl(
                            p_reg_k, max(1, (p_newest_ms + window_ms) - now_ms), window_ms
                        )
                        p_in_reg = True
                        p_reg_count = len(server.zsets[p_reg_k])

                if p_active >= limit:
                    oldest_ms = min(p_bucket.values()) if p_bucket else now_ms
                    rem_ms = max(1, (oldest_ms + window_ms) - now_ms)
                    retry_sec = max(1, (rem_ms + 999) // 1000)
                    if p_newest_ms is not None:
                        server.zsets.setdefault(p_reg_k, {})[p_member] = p_newest_ms
                        _reconcile_registry_ttl(
                            p_reg_k, max(1, (p_newest_ms + window_ms) - now_ms), window_ms
                        )
                    return [0, retry_sec, p_active, len(server.zsets.get(p_reg_k, {})), now_ms]

                # 2. Account + IP quota checks
                server._prune_zset(a_reg_k, cutoff_ms)
                server._prune_zset(a_bucket_k, cutoff_ms)
                server._prune_zset(ip_quota_k, cutoff_ms)

                ip_quota = server.zsets.get(ip_quota_k, {})
                quota_count = len(ip_quota)
                if quota_count > 0:
                    _reconcile_zset_ttl(ip_quota_k, max(ip_quota.values()), window_ms)

                a_bucket = server.zsets.get(a_bucket_k, {})
                a_reg = server.zsets.get(a_reg_k, {})
                a_active = len(a_bucket)
                a_in_reg = a_member in a_reg
                if a_active == 0 and a_in_reg:
                    del a_reg[a_member]
                    if not a_reg:
                        server.zsets.pop(a_reg_k, None)
                        server.ttls_ms.pop(a_reg_k, None)
                    a_in_reg = False

                a_reg_count = len(server.zsets.get(a_reg_k, {}))
                a_newest_ms = max(a_bucket.values()) if a_bucket else None
                if a_newest_ms is not None:
                    _reconcile_zset_ttl(a_bucket_k, a_newest_ms, window_ms)

                in_ip_quota = a_member in ip_quota
                use_account = False
                write_ip_quota = False

                if a_active > 0 or a_in_reg:
                    if not a_in_reg:
                        if a_reg_count >= max_a:
                            if a_active > 0 and a_newest_ms is not None:
                                _reconcile_registry_ttl(a_reg_k, 1, window_ms)
                            return [-2, 60, a_active, a_reg_count, now_ms]
                        if a_active > 0 and a_newest_ms is not None:
                            server.zsets.setdefault(a_reg_k, {})[a_member] = a_newest_ms
                            _reconcile_registry_ttl(
                                a_reg_k, max(1, (a_newest_ms + window_ms) - now_ms), window_ms
                            )
                            a_in_reg = True
                            a_reg_count = len(server.zsets[a_reg_k])
                    use_account = True
                    if in_ip_quota:
                        write_ip_quota = True
                else:
                    if quota_count < max_per_ip or in_ip_quota:
                        if a_reg_count >= max_a:
                            return [-2, 60, 0, a_reg_count, now_ms]
                        use_account = True
                        write_ip_quota = True

                if use_account and a_active >= limit:
                    oldest_a_ms = min(a_bucket.values()) if a_bucket else now_ms
                    rem_a_ms = max(1, (oldest_a_ms + window_ms) - now_ms)
                    retry_a_sec = max(1, (rem_a_ms + 999) // 1000)
                    if a_newest_ms is not None:
                        server.zsets.setdefault(a_reg_k, {})[a_member] = a_newest_ms
                        _reconcile_registry_ttl(
                            a_reg_k, max(1, (a_newest_ms + window_ms) - now_ms), window_ms
                        )
                    return [0, retry_a_sec, a_active, len(server.zsets.get(a_reg_k, {})), now_ms]

                # 3. Commit primary + optional account/quota
                server.zsets.setdefault(p_reg_k, {})[p_member] = now_ms
                _reconcile_registry_ttl(p_reg_k, window_ms, window_ms)

                p_seq = server.counters.get(seq_key, 0) + 1
                server.counters[seq_key] = p_seq
                server.ttls_ms[seq_key] = window_ms * 2
                server.zsets.setdefault(p_bucket_k, {})[f"{now_ms}:{p_seq}"] = now_ms
                server.ttls_ms[p_bucket_k] = window_ms

                if use_account:
                    server.zsets.setdefault(a_reg_k, {})[a_member] = now_ms
                    _reconcile_registry_ttl(a_reg_k, window_ms, window_ms)

                    if write_ip_quota:
                        server.zsets.setdefault(ip_quota_k, {})[a_member] = now_ms
                        server.ttls_ms[ip_quota_k] = window_ms

                    a_seq = server.counters.get(seq_key, 0) + 1
                    server.counters[seq_key] = a_seq
                    server.ttls_ms[seq_key] = window_ms * 2
                    server.zsets.setdefault(a_bucket_k, {})[f"{now_ms}:{a_seq}"] = now_ms
                    server.ttls_ms[a_bucket_k] = window_ms

                return [1, 0, p_active + 1, len(server.zsets[p_reg_k]), now_ms]

            return _run_login

        raise AssertionError("Unexpected Lua script")


def _hashed_acct(email: str) -> str:
    norm = email.strip().lower()
    return f"auth-acct:{hashlib.sha256(f'auth-login:{norm}'.encode('utf-8')).hexdigest()[:32]}"


def test_redis_store_protocol_construction_and_cluster_keys():
    """RedisRateLimitStore satisfies RateLimitStore protocol, validates bounds, and aligns Cluster hash tags."""
    with pytest.raises(ValueError, match="client_manager or client"):
        RedisRateLimitStore()

    sim = _SimulatedStoreRedisServer()
    with pytest.raises(ValueError, match="not both"):
        mgr = RedisClientManager(
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY="dev-secret-only",
                DATABASE_URL="sqlite:///:memory:",
                RATE_LIMIT_BACKEND="redis",
                REDIS_URL="redis://:DevPass@localhost:6379/0",
            )
        )
        RedisRateLimitStore(client_manager=mgr, client=sim)

    store = RedisRateLimitStore(client=sim)
    assert isinstance(store, RateLimitStore)
    assert store.max_tracked_keys == DEFAULT_MAX_TRACKED_KEYS
    assert store.max_account_keys == DEFAULT_MAX_ACCOUNT_KEYS
    assert store.max_accounts_per_ip == DEFAULT_MAX_ACCOUNTS_PER_IP
    for m_name in (
        "check_and_record_request",
        "check_and_record_authenticated_user",
        "ping",
        "close",
    ):
        assert inspect.iscoroutinefunction(getattr(store, m_name))

    # All 6 login keys share the exact same Cluster hash slot
    login_keys = build_login_rate_limit_keys(
        primary_key="auth-ip:2001:db8::1",
        acct_key=_hashed_acct("alice@example.com"),
        key_prefix="prod:{edge_rl}:v2",
    )
    assert len(login_keys) == 6
    assert {extract_cluster_hash_tag(k) for k in login_keys} == {"edge_rl"}
    assert "alice@example.com" not in "|".join(login_keys)
    assert build_ip_quota_key("auth-ip:198.51.100.1") == "nyayaai:{rl}:v1:ipquota:auth-ip:198.51.100.1"

    # Invalid caller args raise ValueError (parity with InMemoryRateLimitStore)
    async def _bad_args() -> None:
        for bad_rpm in (0, -1, True):
            with pytest.raises(ValueError, match="requests_per_minute"):
                await store.check_and_record_request(
                    primary_key="auth-ip:1.1.1.1",
                    acct_key=None,
                    requests_per_minute=bad_rpm,
                )
            with pytest.raises(ValueError, match="requests_per_minute"):
                await store.check_and_record_authenticated_user(
                    user_key="user:123",
                    requests_per_minute=bad_rpm,
                )
        with pytest.raises(ValueError, match="primary_key"):
            await store.check_and_record_request(primary_key=" ", acct_key=None, requests_per_minute=5)
        with pytest.raises(ValueError, match="user_key"):
            await store.check_and_record_authenticated_user(user_key="", requests_per_minute=5)

    asyncio.run(_bad_args())


def test_primary_user_fallback_and_429_parity_across_buckets():
    """Verify auth-ip, user:{sub}, ip:{ip} buckets, account 429 isolation, and no raw email storage."""
    sim = _SimulatedStoreRedisServer(initial_now_ms=500_000)
    store = RedisRateLimitStore(client=sim)

    async def _run() -> None:
        # 1. Auth-IP bucket (acct_key=None e.g. /register)
        assert (await store.check_and_record_request(primary_key="auth-ip:198.51.100.5", acct_key=None, requests_per_minute=2)).allowed is True
        assert (await store.check_and_record_request(primary_key="auth-ip:198.51.100.5", acct_key=None, requests_per_minute=2)).allowed is True
        d_429 = await store.check_and_record_request(primary_key="auth-ip:198.51.100.5", acct_key=None, requests_per_minute=2)
        assert d_429 == RateLimitDecision(
            allowed=False,
            status_code=429,
            detail="Rate limit exceeded. Maximum 2 requests per minute.",
            retry_after="60",
        )

        # 2. LLM authenticated user bucket (user:{sub}) & unauthenticated ip:{ip} fallback
        assert (await store.check_and_record_request(primary_key="user:550e8400-e29b-41d4-a716-446655440000", acct_key=None, requests_per_minute=1)).allowed is True
        assert (await store.check_and_record_request(primary_key="user:550e8400-e29b-41d4-a716-446655440000", acct_key=None, requests_per_minute=1)).status_code == 429
        assert (await store.check_and_record_request(primary_key="ip:203.0.113.8", acct_key=None, requests_per_minute=1)).allowed is True
        assert (await store.check_and_record_request(primary_key="ip:203.0.113.8", acct_key=None, requests_per_minute=1)).status_code == 429

        # 3. Post-auth user bucket (pw-user:{sub})
        assert (await store.check_and_record_authenticated_user(user_key="pw-user:u-123", requests_per_minute=1)).allowed is True
        pw_429 = await store.check_and_record_authenticated_user(user_key="pw-user:u-123", requests_per_minute=1)
        assert pw_429.allowed is False and pw_429.status_code == 429

        # 4. Login account 429 across distinct IPs must NOT pollute the second IP's primary bucket!
        target_email = "Victim.User@Example.com"
        acct = _hashed_acct(target_email)
        assert (await store.check_and_record_request(primary_key="auth-ip:198.51.100.20", acct_key=acct, requests_per_minute=1)).allowed is True

        # Second IP tries the already-exhausted target account -> 429 on account, primary IP2 stays clean!
        d_acct_429 = await store.check_and_record_request(primary_key="auth-ip:198.51.100.21", acct_key=acct, requests_per_minute=1)
        assert d_acct_429.status_code == 429
        ip21_bucket, _ = build_bounded_rate_limit_keys("auth-ip:198.51.100.21", kind="primary")[:2]
        assert ip21_bucket not in sim.zsets

        # Raw email must never appear anywhere in Redis keys or members
        all_keys_and_members = list(sim.zsets.keys()) + [m for z in sim.zsets.values() for m in z.keys()]
        for item in all_keys_and_members:
            assert "victim.user" not in item.lower()

    asyncio.run(_run())


def test_distinct_account_quota_repeated_accounts_nat_expiry_and_concurrency():
    """Verify max 10 per-IP quota, repeated-account reuse, NAT independent expiry, and concurrent safety."""
    sim = _SimulatedStoreRedisServer(initial_now_ms=1_000_000)
    store = RedisRateLimitStore(
        client=sim,
        max_tracked_keys=200,
        max_account_keys=200,
        max_accounts_per_ip=10,
    )

    async def _run() -> None:
        nat_ip = "auth-ip:203.0.113.50"
        quota_key = build_ip_quota_key(nat_ip)
        acct_reg_key = build_registry_key("account")

        # 1. Concurrently submit 15 distinct unseen emails from 1 IP -> strictly 10 enter quota & account_reg;
        #    all 15 pass IP limit (requests_per_minute=50) because overflow falls back to IP-only without eviction.
        emails = [_hashed_acct(f"concurrent-{i}@corp.example") for i in range(15)]
        decisions = await asyncio.gather(
            *[
                store.check_and_record_request(primary_key=nat_ip, acct_key=acct, requests_per_minute=50)
                for acct in emails
            ]
        )
        assert all(d.allowed for d in decisions)
        assert len(sim.zsets[quota_key]) == 10
        assert len(sim.zsets[acct_reg_key]) == 10
        first_10_members = set(sim.zsets[quota_key].keys())

        # 2. Repeated requests for already-known account do NOT consume another slot or evict any entry
        known_acct = next(iter(first_10_members))
        rep = await store.check_and_record_request(primary_key=nat_ip, acct_key=known_acct, requests_per_minute=50)
        assert rep.allowed is True
        assert set(sim.zsets[quota_key].keys()) == first_10_members

        # 3. Account active from an unrelated IP ('known elsewhere') uses its account bucket without consuming
        #    another distinct-account quota slot on that unrelated IP!
        other_ip = "auth-ip:198.51.100.88"
        res_other = await store.check_and_record_request(primary_key=other_ip, acct_key=known_acct, requests_per_minute=50)
        assert res_other.allowed is True
        assert build_ip_quota_key(other_ip) not in sim.zsets

        # 4. Advance 50s and send non-login traffic on nat_ip (keeps primary active in primary_reg)
        sim.advance_ms(50_000)
        assert (await store.check_and_record_request(primary_key=nat_ip, acct_key=None, requests_per_minute=50)).allowed is True

        # Advance 11s more (total 61s since step 1 -> step 1 account quotas expired while step 2 known_acct at t=1_000_000 expired too)
        sim.advance_ms(11_000)
        # Fresh unseen accounts behind same busy NAT IP are admitted cleanly again!
        fresh_decs = [
            await store.check_and_record_request(
                primary_key=nat_ip,
                acct_key=_hashed_acct(f"fresh-nat-{i}@corp.example"),
                requests_per_minute=50,
            )
            for i in range(10)
        ]
        assert all(d.allowed for d in fresh_decs)
        assert len(sim.zsets[quota_key]) == 10

    asyncio.run(_run())


def test_registry_capacity_ghost_cleanup_single_retry_and_active_protection():
    """Capacity exhaustion runs bounded ghost cleanup + at most 1 retry; true saturation fails closed 503."""
    sim = _SimulatedStoreRedisServer(initial_now_ms=2_000_000)
    store = RedisRateLimitStore(
        client=sim,
        max_tracked_keys=5,
        max_account_keys=3,
        max_accounts_per_ip=10,
        ghost_sweep_batch_size=2,
        max_ghost_sweep_batches=4,
    )

    async def _run() -> None:
        # 1. Fill primary registry (5/5) where oldest two (0, 1) stay active and index 2 becomes a ghost
        for i in range(5):
            d = await store.check_and_record_request(
                primary_key=f"auth-ip:10.0.1.{i}", acct_key=None, requests_per_minute=3
            )
            assert d.allowed is True

        ghost_b_key = build_bounded_rate_limit_keys("auth-ip:10.0.1.2", kind="primary")[0]
        del sim.zsets[ghost_b_key]

        # Batch size is 2 -> batch 1 scans ranks 0..1 (0 ghosts), batch 2 scans ranks 2..3 (removes rank 2 ghost!),
        # then retries ONCE and admits auth-ip:10.0.1.99 cleanly while leaving active buckets untouched!
        admitted = await store.check_and_record_request(
            primary_key="auth-ip:10.0.1.99", acct_key=None, requests_per_minute=3
        )
        assert admitted.allowed is True
        for active_idx in (0, 1, 3, 4, 99):
            b_k = build_bounded_rate_limit_keys(f"auth-ip:10.0.1.{active_idx}", kind="primary")[0]
            assert b_k in sim.zsets

        # 2. All 5 slots are now genuinely active (zero ghosts) -> sweep stops boundedly and returns 503 Retry-After: 60
        sim.script_invocations.clear()
        saturated = await store.check_and_record_request(
            primary_key="auth-ip:10.0.1.100", acct_key=None, requests_per_minute=3
        )
        assert saturated == RateLimitDecision(
            allowed=False,
            status_code=503,
            detail="Rate limiting service capacity reached. Please retry shortly.",
            retry_after="60",
        )
        # Only 1 initial bounded call + 3 bounded prune batches (sizes 2+2+1=5), NO retry since no ghost freed!
        kinds_ran = [name for name, _, _ in sim.script_invocations]
        assert kinds_ran == ["bounded", "prune", "prune", "prune"]

        # 3. Verify at-most-once retry both when sweep frees 0 slots (freed=False) AND when
        #    freed=True triggers 1 retry whose slot is concurrently refilled before retry runs
        limited_sweep_store = RedisRateLimitStore(
            client=sim,
            max_tracked_keys=5,
            max_account_keys=3,
            ghost_sweep_batch_size=2,
            max_ghost_sweep_batches=1,
        )
        ghost_rank3 = build_bounded_rate_limit_keys("auth-ip:10.0.1.3", kind="primary")[0]
        del sim.zsets[ghost_rank3]
        sim.script_invocations.clear()
        # With max_batches=1 and batch_size=2, ranks 0..1 have no ghosts -> bounded sweep stops, returns 503 directly!
        cap_503 = await limited_sweep_store.check_and_record_request(
            primary_key="auth-ip:10.0.1.101", acct_key=None, requests_per_minute=3
        )
        assert cap_503.status_code == 503 and cap_503.retry_after == "60"
        assert [n for n, _, _ in sim.script_invocations] == ["bounded", "prune"]

        # Now delete rank 0 ghost so freed=True, but refill the freed slot on the first prune
        # to simulate a racing writer occupying the slot before the single retry runs -> 503 with 1 retry only.
        ghost_rank0 = build_bounded_rate_limit_keys("auth-ip:10.0.1.0", kind="primary")[0]
        del sim.zsets[ghost_rank0]
        orig_register = sim.register_script

        refill_hook_fired = False
        orig_bounded = store._ensure_bound()[0]._bounded_script  # already bound cleanly

        async def _refilling_retry_check():
            nonlocal refill_hook_fired
            reg_mgr = store._ensure_bound()[0]
            orig_prune = reg_mgr._prune_script

            async def _prune_with_concurrent_refill(*, keys, args):
                nonlocal refill_hook_fired
                res = await orig_prune(keys=keys, args=args)
                if not refill_hook_fired:
                    refill_hook_fired = True
                    # Racing worker claims the freed slot before our retry executes
                    p_reg_k = build_registry_key("primary")
                    race_b = build_bounded_rate_limit_keys("auth-ip:10.0.1.250", kind="primary")[0]
                    sim.zsets[race_b] = {f"{sim.now_ms}:999": sim.now_ms}
                    sim.ttls_ms[race_b] = 60_000
                    sim.zsets.setdefault(p_reg_k, {})["auth-ip:10.0.1.250"] = sim.now_ms
                return res

            reg_mgr._prune_script = _prune_with_concurrent_refill
            sim.script_invocations.clear()
            reexhausted = await store.check_and_record_request(
                primary_key="auth-ip:10.0.1.102", acct_key=None, requests_per_minute=3
            )
            assert reexhausted.status_code == 503 and reexhausted.retry_after == "60"
            assert refill_hook_fired is True
            # Initial bounded (-1) -> 1 prune (freed=True) -> 1 single retry bounded (-1), NO second sweep!
            assert [n for n, _, _ in sim.script_invocations] == ["bounded", "prune", "bounded"]
            reg_mgr._prune_script = orig_prune

        await _refilling_retry_check()
        _ = (orig_register, orig_bounded)

        # Clean up temporary rank-3 ghost & racing entry so step 4 starts from predictable state
        del sim.zsets[build_bounded_rate_limit_keys("auth-ip:10.0.1.250", kind="primary")[0]]
        del sim.zsets[build_registry_key("primary")]["auth-ip:10.0.1.250"]
        del sim.zsets[build_registry_key("primary")]["auth-ip:10.0.1.3"]

        # 4. Account registry capacity exhaustion (3/3) triggers account ghost sweep -> 1 retry -> admits if freed, else 503
        #    First clear rank 3 ghost in primary using unlimited batches so primary has space
        assert (await store.check_and_record_request(primary_key="auth-ip:10.0.1.55", acct_key=None, requests_per_minute=5)).allowed is True
        for i in range(3):
            res = await store.check_and_record_request(
                primary_key="auth-ip:10.0.1.0",
                acct_key=_hashed_acct(f"acct-cap-{i}@example.com"),
                requests_per_minute=5,
            )
            assert res.allowed is True

        # Account 4 on primary 10.0.1.1 -> account registry is 3/3 active -> fails closed 503 Retry-After: 60
        acct_sat = await store.check_and_record_request(
            primary_key="auth-ip:10.0.1.1",
            acct_key=_hashed_acct("acct-overflow@example.com"),
            requests_per_minute=5,
        )
        assert acct_sat.status_code == 503 and acct_sat.retry_after == "60"

        # Now delete one account bucket (ghost at rank 0 of reg:account) and verify store recovers cleanly
        acct0_b = build_bounded_rate_limit_keys(_hashed_acct("acct-cap-0@example.com"), kind="account")[0]
        del sim.zsets[acct0_b]
        acct_recovered = await store.check_and_record_request(
            primary_key="auth-ip:10.0.1.1",
            acct_key=_hashed_acct("acct-overflow@example.com"),
            requests_per_minute=5,
        )
        assert acct_recovered.allowed is True

    asyncio.run(_run())


def test_failures_timeouts_oom_crossslot_malformed_responses_and_lifecycle(caplog):
    """Redis failures, timeouts, OOM, CROSSSLOT, and malformed payloads fail closed 503 without secret leaks."""
    secret_url = "rediss://svc_rl:SuperStoreSecret_99!@redis.nyayaai.internal:6380/0?token=QTok"

    # Malformed login response parser direct check
    for bad in (
        None,
        [1, 0, 1],
        [True, 0, 1, 1, 1000],
        [5, 0, 1, 1, 1000],
        [1, 2, 1, 1, 1000],
        [1, 0, 6, 1, 1000],
        [1, 0, 1, 11, 1000],
        [0, 0, 5, 1, 1000],
        [0, 10, 4, 1, 1000],
        [-1, 60, 0, 9, 1000],
        [-2, 60, 0, 4, 1000],
    ):
        with pytest.raises(RedisRateLimitScriptError):
            parse_login_rate_limit_response(
                bad, requests_per_minute=5, max_tracked_keys=10, max_account_keys=5
            )

    sim = _SimulatedStoreRedisServer(initial_now_ms=3_000_000)

    class _FakeMod:
        class ConnectionPool:
            @staticmethod
            def from_url(url: str, **kwargs):
                return sim.connection_pool

        @staticmethod
        def Redis(*, connection_pool):
            return sim

    cfg = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="NyayaAI_Prod_Secret_9f4b8a7c2e1d6034_Key!",
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=secret_url,
        REDIS_TIMEOUT_SECONDS=0.05,
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser-sandbox.internal:8090",
        PARSER_SIDECAR_TOKEN="ProdSidecar_TestTok_9f4b8a7c2e1d6034!",
    )

    async def _run() -> None:
        mgr = RedisClientManager(cfg, redis_module=_FakeMod)
        store = RedisRateLimitStore(client_manager=mgr, timeout_seconds=0.05)

        # Uninitialized manager fails closed with 503 (never falls back to memory!) and ping=False
        assert await store.ping() is False
        uninit = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.1", acct_key=None, requests_per_minute=5
        )
        assert uninit.status_code == 503 and uninit.retry_after == "60"

        await mgr.startup(verify_ping=True)
        assert await store.ping() is True
        assert (
            await store.check_and_record_request(
                primary_key="auth-ip:198.51.100.1", acct_key=None, requests_per_minute=5
            )
        ).allowed is True

        # Inject OOM, CROSSSLOT, malformed Lua response, and timeout -> all fail closed 503 without leaks
        with caplog.at_level(logging.WARNING):
            sim.forced_script_exception = RuntimeError(
                f"OOM command not allowed when used memory > 'maxmemory' for {secret_url}"
            )
            d_oom = await store.check_and_record_request(
                primary_key="auth-ip:198.51.100.2",
                acct_key=_hashed_acct("oom@example.com"),
                requests_per_minute=5,
            )
            assert d_oom.status_code == 503 and d_oom.retry_after == "60"

            sim.forced_script_exception = RuntimeError(
                f"CROSSSLOT Keys in request don't hash to the same slot ({secret_url})"
            )
            d_cross = await store.check_and_record_authenticated_user(
                user_key="pw-user:abc", requests_per_minute=5
            )
            assert d_cross.status_code == 503 and d_cross.retry_after == "60"

            sim.forced_script_exception = None
            sim.forced_raw_response = ["corrupted", "payload"]
            d_malformed = await store.check_and_record_request(
                primary_key="auth-ip:198.51.100.3",
                acct_key=_hashed_acct("bad@example.com"),
                requests_per_minute=5,
            )
            assert d_malformed.status_code == 503 and d_malformed.retry_after == "60"

            sim.forced_raw_response = None
            sim.script_delay_seconds = 0.25
            d_timeout = await store.check_and_record_request(
                primary_key="auth-ip:198.51.100.4",
                acct_key=_hashed_acct("slow@example.com"),
                requests_per_minute=5,
            )
            assert d_timeout.status_code == 503 and d_timeout.retry_after == "60"
            sim.script_delay_seconds = 0.0

        # Ping failure returns False without leaks; close is idempotent and leaves store fail-closed
        sim.ping_exception = ConnectionError(f"Connection lost to {secret_url}")
        assert await store.ping() is False

        await store.close()
        await store.close()
        assert sim.aclose_calls == 1
        assert sim.connection_pool.aclose_calls == 1

        after_close = await store.check_and_record_request(
            primary_key="auth-ip:198.51.100.5", acct_key=None, requests_per_minute=5
        )
        assert after_close.status_code == 503 and after_close.retry_after == "60"

    asyncio.run(_run())

    for record in caplog.records:
        for secret in (secret_url, "SuperStoreSecret_99!", "QTok", "svc_rl"):
            assert secret not in record.getMessage()
            assert secret not in str(getattr(record, "detail", ""))
            assert secret not in str(getattr(record, "redis_target", ""))


def test_middleware_end_to_end_compatibility_with_redis_store():
    """RateLimitMiddleware delegates cleanly to RedisRateLimitStore for 200, 429, and fail-closed 503."""
    sim = _SimulatedStoreRedisServer(initial_now_ms=4_000_000)
    store = RedisRateLimitStore(client=sim)
    downstream_hits = 0

    app = FastAPI()
    app.add_middleware(
        RateLimitMiddleware,
        requests_per_minute=2,
        enabled=True,
        store=store,
    )

    @app.post("/api/v1/auth/login")
    async def _login_stub():
        nonlocal downstream_hits
        downstream_hits += 1
        return {"ok": True}

    with TestClient(app) as client:
        r1 = client.post("/api/v1/auth/login", json={"email": "mw.user@example.com", "password": "pw"})
        r2 = client.post("/api/v1/auth/login", json={"email": "mw.user@example.com", "password": "pw"})
        r3 = client.post("/api/v1/auth/login", json={"email": "mw.user@example.com", "password": "pw"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        assert r3.headers["Retry-After"] == "60"
        assert downstream_hits == 2

        # Redis failure fails closed 503 without executing protected endpoint
        sim.forced_script_exception = ConnectionError("Redis unreachable")
        r4 = client.post("/api/v1/auth/login", json={"email": "other@example.com", "password": "pw"})
        assert r4.status_code == 503
        assert r4.headers["Retry-After"] == "60"
        assert downstream_hits == 2
