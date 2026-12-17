"""Focused mocked tests for Phase 2B Step 2.2B: Redis bounded registries & capacity management.

All Redis script calls and key/ZSET state are mocked/simulated in Python; no live Redis
server or integration test coverage is claimed in Step 2.2B.
"""

from __future__ import annotations

import asyncio
import logging
import traceback

import pytest

from app.core.rate_limit import RateLimitDecision
from app.core.redis_lua import (
    DEFAULT_KEY_PREFIX,
    RedisRateLimitExecutionError,
    RedisRateLimitScriptError,
    extract_cluster_hash_tag,
)
from app.core.redis_registry import (
    BOUNDED_SLIDING_WINDOW_LUA_SCRIPT,
    DEFAULT_MAX_ACCOUNT_KEYS,
    DEFAULT_MAX_TRACKED_KEYS,
    GHOST_PRUNE_LUA_SCRIPT,
    RedisBoundedRegistryManager,
    RedisRegistryResult,
    RegistryCleanupResult,
    build_bounded_rate_limit_keys,
    build_registry_key,
    parse_bounded_registry_response,
    parse_ghost_prune_response,
    validate_registry_kind,
)


class _SimulatedRegistryRedisServer:
    """Mocked Python simulator for Redis Cluster ZSETs, PTTL, INCR, and OOM failure injection."""

    def __init__(self, *, initial_now_ms: int = 1_700_000_000_000) -> None:
        self.now_ms = initial_now_ms
        self.zsets: dict[str, dict[str, int]] = {}
        self.ttls_ms: dict[str, int] = {}
        self.counters: dict[str, int] = {}
        self.registered_scripts: list[str] = []
        self.oom_on_next_bucket_zadd = False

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
        bucket = self.zsets.get(key)
        if bucket is None:
            return
        for m in [member for member, score in bucket.items() if score <= cutoff_ms]:
            del bucket[m]
        if not bucket:
            self.zsets.pop(key, None)
            self.ttls_ms.pop(key, None)

    async def zrange(self, key: str, start: int, end: int) -> list[bytes]:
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

        if script == BOUNDED_SLIDING_WINDOW_LUA_SCRIPT:

            async def _run_bounded(*, keys: list[str], args: list[object]) -> list[int]:
                bucket_key, seq_key, registry_key = keys
                limit = int(args[0])  # type: ignore[arg-type]
                window_ms = int(args[1])  # type: ignore[arg-type]
                max_keys = int(args[2])  # type: ignore[arg-type]
                bucket_member = str(args[3])

                now_ms = server.now_ms
                cutoff_ms = now_ms - window_ms

                def _reconcile_bucket_ttl(b_key: str, newest_ms: int) -> None:
                    rem = max(1, (newest_ms + window_ms) - now_ms)
                    b_pttl = server._pttl(b_key)
                    if b_pttl < 0 or b_pttl != rem:
                        server.ttls_ms[b_key] = rem

                def _reconcile_registry_ttl(r_key: str, min_req_ms: int) -> None:
                    target = min_req_ms
                    r_zset = server.zsets.get(r_key, {})
                    if r_zset:
                        max_ms = max(r_zset.values())
                        rem = max(1, (max_ms + window_ms) - now_ms)
                        if rem > target:
                            target = rem
                    target = max(1, target)
                    r_pttl = server._pttl(r_key)
                    if r_pttl < 0 or r_pttl < target:
                        server.ttls_ms[r_key] = target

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
                existing_newest_ms = max(bucket.values()) if bucket else None
                if existing_newest_ms is not None:
                    _reconcile_bucket_ttl(bucket_key, existing_newest_ms)

                if not in_registry:
                    if reg_count >= max_keys:
                        if active_count > 0 and existing_newest_ms is not None:
                            _reconcile_registry_ttl(registry_key, 1)
                        return [-1, 60, active_count, reg_count, now_ms]
                    if active_count > 0 and existing_newest_ms is not None:
                        server.zsets.setdefault(registry_key, {})[bucket_member] = existing_newest_ms
                        orphan_rem = max(1, (existing_newest_ms + window_ms) - now_ms)
                        _reconcile_registry_ttl(registry_key, orphan_rem)
                        in_registry = True
                        reg_count = len(server.zsets[registry_key])

                if active_count >= limit:
                    oldest_ms = min(bucket.values()) if bucket else now_ms
                    rem_ms = max(1, (oldest_ms + window_ms) - now_ms)
                    retry_after = max(1, (rem_ms + 999) // 1000)
                    if existing_newest_ms is not None:
                        server.zsets.setdefault(registry_key, {})[bucket_member] = existing_newest_ms
                        _reconcile_registry_ttl(registry_key, max(1, (existing_newest_ms + window_ms) - now_ms))
                    reg_count = len(server.zsets.get(registry_key, {}))
                    return [0, retry_after, active_count, reg_count, now_ms]

                # Allowed write path (registry first -> seq -> bucket)
                server.zsets.setdefault(registry_key, {})[bucket_member] = now_ms
                _reconcile_registry_ttl(registry_key, window_ms)

                if server.oom_on_next_bucket_zadd:
                    server.oom_on_next_bucket_zadd = False
                    raise RuntimeError("OOM command not allowed when used memory > 'maxmemory'")

                seq = server.counters.get(seq_key, 0) + 1
                server.counters[seq_key] = seq
                server.ttls_ms[seq_key] = window_ms * 2

                member = f"{now_ms}:{seq}"
                server.zsets.setdefault(bucket_key, {})[member] = now_ms
                server.ttls_ms[bucket_key] = window_ms

                return [1, 0, active_count + 1, len(server.zsets[registry_key]), now_ms]

            return _run_bounded

        if script == GHOST_PRUNE_LUA_SCRIPT:

            async def _run_prune(*, keys: list[str], args: list[object]) -> list[int]:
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
                        b_pttl = server._pttl(b_key)
                        if b_pttl < 0 or b_pttl != rem:
                            server.ttls_ms[b_key] = rem
                        reg = server.zsets.get(registry_key, {})
                        if member in reg:
                            reg[member] = newest_ms
                        if rem > max_active_remaining:
                            max_active_remaining = rem

                reg = server.zsets.get(registry_key, {})
                if reg:
                    top_ms = max(reg.values())
                    top_rem = max(1, (top_ms + window_ms) - now_ms)
                    if top_rem > max_active_remaining:
                        max_active_remaining = top_rem
                if max_active_remaining > 0:
                    r_pttl = server._pttl(registry_key)
                    if r_pttl < 0 or r_pttl < max_active_remaining:
                        server.ttls_ms[registry_key] = max_active_remaining

                return [removed_ghosts, len(server.zsets.get(registry_key, {})), now_ms]

            return _run_prune

        raise AssertionError("Unexpected Lua script registered")


def test_registry_keys_cluster_hash_slot_and_defaults():
    """Primary and account registries share the exact Cluster hash slot and enforce bounds."""
    assert DEFAULT_MAX_TRACKED_KEYS == 10_000
    assert DEFAULT_MAX_ACCOUNT_KEYS == 5_000
    assert validate_registry_kind("primary") == "primary"
    assert validate_registry_kind("account") == "account"

    with pytest.raises(RedisRateLimitScriptError):
        validate_registry_kind("other")  # type: ignore[arg-type]

    for kind in ("primary", "account"):
        b_key, s_key, r_key = build_bounded_rate_limit_keys(
            "auth-ip:198.51.100.1",
            kind=kind,  # type: ignore[arg-type]
            key_prefix="prod:{edge_rl}:v2",
        )
        assert r_key == f"prod:{{edge_rl}}:v2:reg:{kind}"
        assert (
            extract_cluster_hash_tag(b_key)
            == extract_cluster_hash_tag(s_key)
            == extract_cluster_hash_tag(r_key)
            == "edge_rl"
        )

    assert build_registry_key("primary") == f"{DEFAULT_KEY_PREFIX}:reg:primary"
    assert build_registry_key("account") == f"{DEFAULT_KEY_PREFIX}:reg:account"


def test_primary_and_account_registries_capacity_boundaries_and_fail_closed():
    """Primary and account registries stay independent, enforce caps, and never evict active buckets."""
    sim = _SimulatedRegistryRedisServer(initial_now_ms=100_000)
    mgr = RedisBoundedRegistryManager(
        sim,
        max_tracked_keys=3,
        max_account_keys=2,
        timeout_seconds=0.5,
    )
    assert mgr.max_tracked_keys == 3
    assert mgr.max_account_keys == 2

    async def _run() -> None:
        # Fill primary capacity (3/3)
        for idx in range(3):
            res = await mgr.evaluate_bounded(
                kind="primary",
                bucket_id=f"auth-ip:10.0.0.{idx}",
                requests_per_minute=2,
            )
            assert res.decision.allowed is True
            assert res.capacity_exhausted is False
            assert res.registry_count == idx + 1

        # 4th primary key fails closed (503 / Retry-After: 60), active buckets untouched
        cap_primary = await mgr.evaluate_bounded(
            kind="primary",
            bucket_id="auth-ip:10.0.0.99",
            requests_per_minute=2,
        )
        assert cap_primary.capacity_exhausted is True
        assert cap_primary.decision == RateLimitDecision(
            allowed=False,
            status_code=503,
            detail="Rate limiting service capacity reached. Please retry shortly.",
            retry_after="60",
        )
        assert cap_primary.registry_count == 3
        assert build_bounded_rate_limit_keys("auth-ip:10.0.0.99", kind="primary")[0] not in sim.zsets

        # Existing active primary bucket still works cleanly while at capacity
        existing_ok = await mgr.evaluate_bounded(
            kind="primary",
            bucket_id="auth-ip:10.0.0.0",
            requests_per_minute=2,
        )
        assert existing_ok.decision.allowed is True
        assert existing_ok.active_count == 2

        existing_429 = await mgr.evaluate_bounded(
            kind="primary",
            bucket_id="auth-ip:10.0.0.0",
            requests_per_minute=2,
        )
        assert existing_429.capacity_exhausted is False
        assert existing_429.decision.allowed is False
        assert existing_429.decision.status_code == 429

        # Account registry (cap=2) is completely isolated from full primary registry
        a1 = await mgr.evaluate_bounded(kind="account", bucket_id="auth-acct:hash1", requests_per_minute=2)
        a2 = await mgr.evaluate_bounded(kind="account", bucket_id="auth-acct:hash2", requests_per_minute=2)
        a3_cap = await mgr.evaluate_bounded(kind="account", bucket_id="auth-acct:hash3", requests_per_minute=2)
        assert a1.decision.allowed and a1.registry_count == 1
        assert a2.decision.allowed and a2.registry_count == 2
        assert a3_cap.capacity_exhausted is True
        assert a3_cap.decision.status_code == 503
        assert a3_cap.decision.retry_after == "60"

        # After 60_000 ms, expired registry members are evicted automatically allowing new keys
        sim.advance_ms(60_000)
        reclaimed = await mgr.evaluate_bounded(
            kind="primary",
            bucket_id="auth-ip:10.0.0.99",
            requests_per_minute=2,
        )
        assert reclaimed.decision.allowed is True
        assert reclaimed.registry_count == 1

    asyncio.run(_run())


def test_ghost_removal_orphan_recovery_and_oom_partial_write_recovery():
    """Ghost members are removed, orphan active buckets are recovered without eviction, and OOM ghosts heal."""
    sim = _SimulatedRegistryRedisServer(initial_now_ms=200_000)
    mgr = RedisBoundedRegistryManager(sim, max_tracked_keys=2, max_account_keys=2)

    async def _run() -> None:
        # 1. Fill registry with two primary buckets
        await mgr.evaluate_bounded(kind="primary", bucket_id="ip:ghost_self", requests_per_minute=5)
        await mgr.evaluate_bounded(kind="primary", bucket_id="ip:active_1", requests_per_minute=5)

        # Simulate ghost_self's bucket disappearing externally while registry still holds it
        ghost_b_key, _, reg_key = build_bounded_rate_limit_keys("ip:ghost_self", kind="primary")
        del sim.zsets[ghost_b_key]
        sim.ttls_ms.pop(ghost_b_key, None)

        # Sweep identifies and prunes ghost_self, freeing 1 slot without touching ip:active_1
        cleanup = await mgr.sweep_ghost_members(kind="primary", batch_size=10)
        assert cleanup == RegistryCleanupResult(removed_ghosts=1, registry_count=1, now_ms=200_000)
        assert "ip:ghost_self" not in sim.zsets[reg_key]
        assert "ip:active_1" in sim.zsets[reg_key]

        # 2. Same-bucket ghost self-healing during evaluate_bounded
        await mgr.evaluate_bounded(kind="primary", bucket_id="ip:other_ghost", requests_per_minute=5)
        other_b_key, _, _ = build_bounded_rate_limit_keys("ip:other_ghost", kind="primary")
        del sim.zsets[other_b_key]
        # Registry has active_1 + other_ghost (count=2 == max_keys), querying other_ghost purges it & re-admits cleanly
        healed = await mgr.evaluate_bounded(kind="primary", bucket_id="ip:other_ghost", requests_per_minute=5)
        assert healed.decision.allowed is True
        assert healed.registry_count == 2

        # 3. Orphan bucket reconciliation when capacity permits
        orphan_b_key, _, _ = build_bounded_rate_limit_keys("ip:orphan", kind="primary")
        del sim.zsets[other_b_key]
        await mgr.sweep_ghost_members(kind="primary", batch_size=10)
        # Seed active orphan bucket missing from registry with a stale/missing TTL (-1)
        sim.zsets[orphan_b_key] = {"195000:99": 195_000}
        sim.ttls_ms.pop(orphan_b_key, None)
        recovered = await mgr.evaluate_bounded(kind="primary", bucket_id="ip:orphan", requests_per_minute=5)
        assert recovered.decision.allowed is True
        assert recovered.active_count == 2
        assert recovered.registry_count == 2
        assert "ip:orphan" in sim.zsets[reg_key]

        # 4. Orphan bucket when registry is FULL fails closed WITHOUT deleting the active orphan bucket
        full_orphan_b, _, _ = build_bounded_rate_limit_keys("ip:full_orphan", kind="primary")
        sim.zsets[full_orphan_b] = {"199000:101": 199_000}
        sim.ttls_ms[full_orphan_b] = 59_000
        cap_orphan = await mgr.evaluate_bounded(kind="primary", bucket_id="ip:full_orphan", requests_per_minute=5)
        assert cap_orphan.capacity_exhausted is True
        assert cap_orphan.decision.status_code == 503
        # Active orphan bucket must NOT be deleted or evicted to make room
        assert full_orphan_b in sim.zsets and len(sim.zsets[full_orphan_b]) == 1

        # 5. OOM partial write after ZADD registry_key leaves bounded ghost that heals on sweep
        sim2 = _SimulatedRegistryRedisServer(initial_now_ms=300_000)
        oom_mgr = RedisBoundedRegistryManager(sim2, max_tracked_keys=1, max_account_keys=1)
        sim2.oom_on_next_bucket_zadd = True
        with pytest.raises(RedisRateLimitExecutionError, match="RuntimeError"):
            await oom_mgr.evaluate_bounded(kind="primary", bucket_id="ip:oom_partial", requests_per_minute=2)

        oom_reg_key = build_registry_key("primary")
        # Registry was bounded and given TTL even on OOM
        assert sim2.ttls_ms[oom_reg_key] == 60_000
        # Unrelated caller fails closed conservatively while ghost hasn't been swept yet
        blocked = await oom_mgr.evaluate_bounded(kind="primary", bucket_id="ip:another", requests_per_minute=2)
        assert blocked.capacity_exhausted is True
        # Ghost sweep frees the OOM slot (and ZREM requires zero extra memory)
        swept = await oom_mgr.sweep_ghost_members(kind="primary", batch_size=10)
        assert swept.removed_ghosts == 1
        assert swept.registry_count == 0
        # Now another bucket succeeds cleanly
        ok_after_oom = await oom_mgr.evaluate_bounded(kind="primary", bucket_id="ip:another", requests_per_minute=2)
        assert ok_after_oom.decision.allowed is True

    asyncio.run(_run())


def test_ttl_reconciliation_unrelated_buckets_short_pttl_and_rejected_windows():
    """Registry TTL never shrinks due to shorter buckets; prematurely short bucket PTTL is repaired."""
    sim = _SimulatedRegistryRedisServer(initial_now_ms=500_000)
    mgr = RedisBoundedRegistryManager(sim, max_tracked_keys=10, window_ms=60_000)

    async def _run() -> None:
        reg_key = build_registry_key("primary")
        b_short, _, _ = build_bounded_rate_limit_keys("ip:short", kind="primary")
        b_long, _, _ = build_bounded_rate_limit_keys("ip:long", kind="primary")

        # 1. Bucket B ('ip:short') receives 1 request (limit=1) at t = 500_000 (expires 560_000)
        await mgr.evaluate_bounded(kind="primary", bucket_id="ip:short", requests_per_minute=1)
        assert sim.ttls_ms[reg_key] == 60_000

        # 2. Advance 40_000 ms (t = 540_000): ip:short has 20_000 ms left; ip:long starts fresh (60_000 ms left)
        sim.advance_ms(40_000)
        await mgr.evaluate_bounded(kind="primary", bucket_id="ip:long", requests_per_minute=5)
        assert sim.ttls_ms[b_short] == 20_000
        assert sim.ttls_ms[b_long] == 60_000
        assert sim.ttls_ms[reg_key] == 60_000

        # 3. Advance 5_000 ms (t = 545_000): ip:short has 15_000 left; ip:long has 55_000 left.
        #    Corrupt ip:short PTTL prematurely short (3_000 ms) AND hit ip:short with a rejected request.
        sim.advance_ms(5_000)
        sim.ttls_ms[b_short] = 3_000
        rejected = await mgr.evaluate_bounded(kind="primary", bucket_id="ip:short", requests_per_minute=1)
        assert rejected.decision.allowed is False
        assert rejected.decision.status_code == 429
        assert rejected.decision.retry_after == "15"
        # Prematurely short bucket PTTL was repaired to exact remaining lifetime (15_000), NOT extended to 60_000!
        assert sim.ttls_ms[b_short] == 15_000
        # Unrelated longer bucket ip:long keeps registry TTL at >= 55_000 (NEVER shortened to 15_000!)
        assert sim.ttls_ms[reg_key] == 55_000

        # Also verify ghost_prune corrects prematurely short PTTL on ip:long without shortening registry TTL
        sim.ttls_ms[b_long] = 2_000
        await mgr.prune_ghost_members(kind="primary", candidate_bucket_ids=["ip:short", "ip:long"])
        assert sim.ttls_ms[b_long] == 55_000
        assert sim.ttls_ms[reg_key] == 55_000

    asyncio.run(_run())


def test_concurrent_registration_errors_timeouts_and_malformed_responses(caplog):
    """Concurrent registration respects exact capacity; errors, timeouts, and malformed payloads fail cleanly."""
    sim = _SimulatedRegistryRedisServer(initial_now_ms=700_000)
    worker_1 = RedisBoundedRegistryManager(sim, max_tracked_keys=3, max_account_keys=2, timeout_seconds=0.5)
    worker_2 = RedisBoundedRegistryManager(sim, max_tracked_keys=3, max_account_keys=2, timeout_seconds=0.5)

    async def _run() -> None:
        results = await asyncio.gather(
            worker_1.evaluate_bounded(kind="primary", bucket_id="ip:c1", requests_per_minute=5),
            worker_2.evaluate_bounded(kind="primary", bucket_id="ip:c2", requests_per_minute=5),
            worker_1.evaluate_bounded(kind="primary", bucket_id="ip:c3", requests_per_minute=5),
            worker_2.evaluate_bounded(kind="primary", bucket_id="ip:c4", requests_per_minute=5),
            worker_1.evaluate_bounded(kind="primary", bucket_id="ip:c5", requests_per_minute=5),
        )
        allowed = [r for r in results if r.decision.allowed]
        exhausted = [r for r in results if r.capacity_exhausted]
        assert len(allowed) == 3
        assert len(exhausted) == 2
        assert all(r.decision.status_code == 503 and r.decision.retry_after == "60" for r in exhausted)
        assert len(sim.zsets[build_registry_key("primary")]) == 3

    asyncio.run(_run())

    # Malformed bounded response parsing
    valid_allow = parse_bounded_registry_response([1, 0, 1, 1, 1000], requests_per_minute=5, max_keys=10)
    assert isinstance(valid_allow, RedisRegistryResult)
    assert valid_allow.decision.allowed is True
    assert parse_ghost_prune_response([2, 5, 1000]) == RegistryCleanupResult(2, 5, 1000)

    for bad_res in (
        None,
        [1, 0, 1],
        [True, 0, 1, 1, 1000],
        [2, 0, 1, 1, 1000],
        [1, 1, 1, 1, 1000],
        [1, 0, 6, 1, 1000],
        [1, 0, 1, 11, 1000],
        [0, 0, 5, 1, 1000],
        [0, 5, 4, 1, 1000],
        [-1, 0, 0, 10, 1000],
        [-1, 60, 0, 9, 1000],
    ):
        with pytest.raises(RedisRateLimitScriptError):
            parse_bounded_registry_response(bad_res, requests_per_minute=5, max_keys=10)

    for bad_prune in (None, [0, 1], [-1, 1, 1000], [0, -1, 1000], [0, 1, 0]):
        with pytest.raises(RedisRateLimitScriptError):
            parse_ghost_prune_response(bad_prune)

    # Redis errors, timeouts, and credential redaction
    raw_url = "rediss://svc:RegCapSecret_55@redis.nyayaai.internal:6380/0?auth=QTok"

    class _ErrClient:
        def register_script(self, script: str):
            async def _boom(**_):
                raise ConnectionError(f"Lost {raw_url} password='RegCapSecret_55'")

            return _boom

        async def zrange(self, *a, **kw):
            raise ConnectionError(f"ZRANGE lost {raw_url}")

    err_mgr = RedisBoundedRegistryManager(_ErrClient(), timeout_seconds=0.1, redis_url=raw_url)

    class _TimeoutClient:
        def register_script(self, script: str):
            async def _hang(**_):
                await asyncio.sleep(0.2)
                return [1, 0, 1, 1, 1000]

            return _hang

    timeout_mgr = RedisBoundedRegistryManager(_TimeoutClient(), timeout_seconds=0.02, redis_url=raw_url)

    async def _err_run() -> None:
        with caplog.at_level(logging.WARNING, logger="app.core.redis_registry"):
            with pytest.raises(RedisRateLimitExecutionError) as exc1:
                await err_mgr.evaluate_bounded(kind="primary", bucket_id="ip:1.1.1.1", requests_per_minute=5)
            assert "RegCapSecret_55" not in str(exc1.value)
            assert "RegCapSecret_55" not in traceback.format_exc()

            with pytest.raises(RedisRateLimitExecutionError):
                await err_mgr.prune_ghost_members(kind="account", candidate_bucket_ids=["acct:h1"])

            with pytest.raises(RedisRateLimitExecutionError):
                await err_mgr.sweep_ghost_members(kind="primary")

            with pytest.raises(RedisRateLimitExecutionError, match="TimeoutError"):
                await timeout_mgr.evaluate_bounded(kind="primary", bucket_id="ip:1.1.1.2", requests_per_minute=5)

    asyncio.run(_err_run())

    for record in caplog.records:
        for secret in (raw_url, "RegCapSecret_55", "QTok", "svc"):
            assert secret not in record.getMessage()
            assert secret not in str(getattr(record, "detail", ""))
