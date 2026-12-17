"""Focused mocked unit and boundary-simulation tests for Phase 2B Step 2.2A.

All Redis script calls and Redis state are mocked/simulated in Python; no live Redis
server or integration test coverage is claimed in Step 2.2A.
"""

from __future__ import annotations

import asyncio
import logging
import math
import traceback

import pytest

from app.core.rate_limit import RateLimitDecision
from app.core.redis_lua import (
    DEFAULT_KEY_PREFIX,
    DEFAULT_WINDOW_MS,
    SLIDING_WINDOW_LUA_SCRIPT,
    RedisRateLimitExecutionError,
    RedisRateLimitScriptError,
    RedisSlidingWindowEngine,
    build_sliding_window_keys,
    extract_cluster_hash_tag,
    parse_sliding_window_response,
    validate_redis_key_prefix,
)


class _FakeRedisServerSimulator:
    """Deterministic Python simulator of the Redis ZSET/TIME/INCR state machine used by SLIDING_WINDOW_LUA_SCRIPT."""

    def __init__(self, *, initial_now_ms: int = 1_700_000_000_000) -> None:
        self.now_ms = initial_now_ms
        self.zsets: dict[str, dict[str, int]] = {}
        self.ttls_ms: dict[str, int] = {}
        self.counters: dict[str, int] = {}
        self.registered_scripts: list[str] = []
        self.recorded_invocations: list[tuple[list[str], list[int]]] = []

    def advance_ms(self, delta_ms: int) -> None:
        self.now_ms += delta_ms
        expired_keys: list[str] = []
        for k, ttl in list(self.ttls_ms.items()):
            remaining = ttl - delta_ms
            if remaining <= 0:
                expired_keys.append(k)
            else:
                self.ttls_ms[k] = remaining
        for k in expired_keys:
            self.ttls_ms.pop(k, None)
            self.zsets.pop(k, None)
            self.counters.pop(k, None)

    def register_script(self, script: str):
        self.registered_scripts.append(script)
        server = self

        async def _run_script(*, keys: list[str], args: list[int]) -> list[int]:
            server.recorded_invocations.append((list(keys), list(args)))
            bucket_key, seq_key = keys
            limit, window_ms = int(args[0]), int(args[1])

            cutoff_ms = server.now_ms - window_ms
            bucket = server.zsets.setdefault(bucket_key, {})

            # ZREMRANGEBYSCORE bucket_key -inf cutoff_ms (inclusive)
            for member in [m for m, score in bucket.items() if score <= cutoff_ms]:
                del bucket[member]

            active_count = len(bucket)
            if active_count >= limit:
                oldest_ms = min(bucket.values()) if bucket else server.now_ms
                remaining_ms = max(1, (oldest_ms + window_ms) - server.now_ms)
                retry_after_sec = max(1, (remaining_ms + 999) // 1000)

                if bucket:
                    newest_ms = max(bucket.values())
                    newest_remaining_ms = max(1, (newest_ms + window_ms) - server.now_ms)
                    b_pttl = server.ttls_ms.get(bucket_key, -1 if bucket_key in server.zsets else -2)
                    if b_pttl < 0 or b_pttl < newest_remaining_ms:
                        server.ttls_ms[bucket_key] = newest_remaining_ms

                return [0, retry_after_sec, active_count, server.now_ms]

            seq = server.counters.get(seq_key, 0) + 1
            server.counters[seq_key] = seq
            member = f"{server.now_ms}:{seq}"
            bucket[member] = server.now_ms
            server.ttls_ms[bucket_key] = window_ms
            server.ttls_ms[seq_key] = window_ms * 2

            return [1, 0, active_count + 1, server.now_ms]

        return _run_script


class _SpyScriptClient:
    def __init__(self, *, handler=None, register_exc: Exception | None = None) -> None:
        self.register_calls: list[str] = []
        self.invocations: list[tuple[list[str], list[int]]] = []
        self.handler = handler
        self.register_exc = register_exc

    def register_script(self, script: str):
        self.register_calls.append(script)
        if self.register_exc is not None:
            raise self.register_exc
        spy = self

        async def _call(*, keys: list[str], args: list[int]):
            spy.invocations.append((list(keys), list(args)))
            if callable(spy.handler):
                res = spy.handler(keys=keys, args=args)
                if asyncio.iscoroutine(res):
                    return await res
                return res
            return [1, 0, 1, 1_700_000_000_000]

        return _call


def test_lua_script_contains_required_atomic_redis_commands():
    """Verify the Lua script source relies on TIME, inclusive cutoff ZREMRANGEBYSCORE, INCR, and TTL invariants."""
    for expected in (
        'redis.call("TIME")',
        'redis.call("ZREMRANGEBYSCORE", bucket_key, "-inf", cutoff_ms)',
        'redis.call("ZCARD", bucket_key)',
        'redis.call("ZRANGE", bucket_key, 0, 0, "WITHSCORES")',
        'redis.call("ZRANGE", bucket_key, -1, -1, "WITHSCORES")',
        'redis.call("PTTL", bucket_key)',
        'redis.call("INCR", seq_key)',
        'tostring(now_ms) .. ":" .. tostring(seq)',
        'redis.call("ZADD", bucket_key, now_ms, member)',
        'redis.call("PEXPIRE", bucket_key, window_ms)',
        'redis.call("PEXPIRE", seq_key, window_ms * 2)',
    ):
        assert expected in SLIDING_WINDOW_LUA_SCRIPT


def test_key_builder_cluster_hash_slot_and_validation():
    """Bucket and sequence keys preserve exact hash slot tags and reject invalid inputs."""
    assert extract_cluster_hash_tag("nyayaai:{rl}:v1") == "rl"
    assert extract_cluster_hash_tag("nyayaai:{}:v1") is None
    assert extract_cluster_hash_tag("nyayaai:v1") is None

    assert validate_redis_key_prefix("  nyayaai:{custom}:v2  ") == "nyayaai:{custom}:v2"

    b_key, s_key = build_sliding_window_keys("auth-ip:198.51.100.1")
    assert b_key == f"{DEFAULT_KEY_PREFIX}:bucket:auth-ip:198.51.100.1"
    assert s_key == f"{DEFAULT_KEY_PREFIX}:seq"
    assert extract_cluster_hash_tag(b_key) == extract_cluster_hash_tag(s_key) == "rl"

    cb_key, cs_key = build_sliding_window_keys("pw-user:abc", key_prefix="prod:{rate_limit}:v3")
    assert cb_key == "prod:{rate_limit}:v3:bucket:pw-user:abc"
    assert cs_key == "prod:{rate_limit}:v3:seq"
    assert extract_cluster_hash_tag(cb_key) == extract_cluster_hash_tag(cs_key) == "rate_limit"

    for bad_prefix in ("", "   ", "nyayaai:v1", "nyayaai:{}:v1", "nyayaai {rl}", 123):
        with pytest.raises(RedisRateLimitScriptError):
            validate_redis_key_prefix(bad_prefix)  # type: ignore[arg-type]

    for bad_bucket in ("", "   ", "bad key", "line\nbreak", 99):
        with pytest.raises(RedisRateLimitScriptError):
            build_sliding_window_keys(bad_bucket)  # type: ignore[arg-type]


def test_script_registration_deterministic_keys_args_and_decisions():
    """Engine registers script once, passes deterministic keys/args, and converts allow/deny results."""
    raw_url = "rediss://svc:RegSecret88@redis.internal:6380/0"

    # Registration failure scrubs credentials
    broken_client = _SpyScriptClient(register_exc=RuntimeError(f"Register failed on {raw_url}"))
    with pytest.raises(RedisRateLimitExecutionError) as reg_exc:
        RedisSlidingWindowEngine(broken_client, redis_url=raw_url)
    assert "RegSecret88" not in str(reg_exc.value)
    assert "RegSecret88" not in traceback.format_exc()

    # Invalid engine constructor arguments fail cleanly
    with pytest.raises(RedisRateLimitScriptError):
        RedisSlidingWindowEngine(None)
    with pytest.raises(RedisRateLimitScriptError):
        RedisSlidingWindowEngine(_SpyScriptClient(), window_ms=0)
    with pytest.raises(RedisRateLimitScriptError):
        RedisSlidingWindowEngine(_SpyScriptClient(), timeout_seconds=float("nan"))

    # Script registration + deterministic KEYS/ARGV ordering
    responses = iter(
        [
            [1, 0, 1, 1_700_000_000_000],
            [b"0", b"42", b"5", b"1700000018000"],
        ]
    )
    spy = _SpyScriptClient(handler=lambda **_: next(responses))
    engine = RedisSlidingWindowEngine(
        spy,
        key_prefix="nyayaai:{rl}:v1",
        window_ms=DEFAULT_WINDOW_MS,
        timeout_seconds=0.5,
        redis_url=raw_url,
    )
    assert spy.register_calls == [SLIDING_WINDOW_LUA_SCRIPT]
    assert engine.key_prefix == "nyayaai:{rl}:v1"
    assert engine.window_ms == 60_000

    async def _run() -> None:
        allow_dec = await engine.evaluate(bucket_id="auth-ip:203.0.113.5", requests_per_minute=5)
        assert allow_dec == RateLimitDecision(allowed=True, status_code=200, detail=None, retry_after=None)

        deny_dec = await engine.evaluate(bucket_id="auth-ip:203.0.113.5", requests_per_minute=5)
        assert deny_dec == RateLimitDecision(
            allowed=False,
            status_code=429,
            detail="Rate limit exceeded. Maximum 5 requests per minute.",
            retry_after="42",
        )

    asyncio.run(_run())

    assert spy.invocations == [
        (["nyayaai:{rl}:v1:bucket:auth-ip:203.0.113.5", "nyayaai:{rl}:v1:seq"], [5, 60_000]),
        (["nyayaai:{rl}:v1:bucket:auth-ip:203.0.113.5", "nyayaai:{rl}:v1:seq"], [5, 60_000]),
    ]


def test_parse_sliding_window_response_rejects_malformed_payloads():
    """Parser rejects non-4-tuple, boolean, non-integer, out-of-range, and inconsistent Lua results."""
    assert parse_sliding_window_response(("1", "0", "3", "1700000000000"), requests_per_minute=10) == RateLimitDecision(
        allowed=True
    )
    assert parse_sliding_window_response([0, 15, 10, 1700000000000], requests_per_minute=10) == RateLimitDecision(
        allowed=False,
        status_code=429,
        detail="Rate limit exceeded. Maximum 10 requests per minute.",
        retry_after="15",
    )

    malformed_samples: list[object] = [
        None,
        "OK",
        b"1",
        {"allowed": 1},
        [1, 0, 1],
        [1, 0, 1, 1000, 99],
        [True, 0, 1, 1000],
        [1, False, 1, 1000],
        [2, 0, 1, 1000],
        [-1, 1, 1, 1000],
        ["1.5", "0", "1", "1000"],
        [b"\xff", b"0", b"1", b"1000"],
        [1, 5, 1, 1000],       # allowed with non-zero retry_after
        [1, 0, 0, 1000],       # allowed with zero count
        [1, 0, 6, 1000],       # allowed exceeding limit=5
        [0, 0, 5, 1000],       # denied with retry_after < 1
        [0, 10, 4, 1000],      # denied with active_count < limit=5
        [1, 0, 1, 0],          # non-positive now_ms
        [1, 0, -1, 1000],      # negative active_count
    ]
    for bad in malformed_samples:
        with pytest.raises(RedisRateLimitScriptError):
            parse_sliding_window_response(bad, requests_per_minute=5)


def test_redis_exceptions_timeouts_and_credential_redaction(caplog):
    """Execution errors and timeouts raise sanitized RedisRateLimitExecutionError without exposing secrets."""
    raw_url = "rediss://admin:LuaExecSecret_99@redis.nyayaai.internal:6380/0?token=QuerySecret"

    # 1. Driver exception containing URL and password
    err_spy = _SpyScriptClient(
        handler=lambda **_: (_ for _ in ()).throw(
            ConnectionError(f"Socket error against {raw_url} password='LuaExecSecret_99'")
        )
    )
    err_engine = RedisSlidingWindowEngine(err_spy, timeout_seconds=0.2, redis_url=raw_url)

    # 2. Stalled execution hits timeout_seconds guard
    async def _slow_handler(**_):
        await asyncio.sleep(0.2)
        return [1, 0, 1, 1_700_000_000_000]

    timeout_spy = _SpyScriptClient(handler=_slow_handler)
    timeout_engine = RedisSlidingWindowEngine(timeout_spy, timeout_seconds=0.02, redis_url=raw_url)

    async def _run() -> None:
        with caplog.at_level(logging.WARNING, logger="app.core.redis_lua"):
            with pytest.raises(RedisRateLimitExecutionError) as exec_exc:
                await err_engine.evaluate(bucket_id="auth-ip:10.0.0.1", requests_per_minute=5)
            rendered = str(exec_exc.value)
            tb = traceback.format_exc()
            assert "rediss://redis.nyayaai.internal:6380/0" in rendered
            for secret in (raw_url, "LuaExecSecret_99", "QuerySecret", "admin"):
                assert secret not in rendered
                assert secret not in tb

            with pytest.raises(RedisRateLimitExecutionError, match="TimeoutError"):
                await timeout_engine.evaluate(bucket_id="auth-ip:10.0.0.2", requests_per_minute=5)

    asyncio.run(_run())

    for record in caplog.records:
        for secret in (raw_url, "LuaExecSecret_99", "QuerySecret", "admin"):
            assert secret not in record.getMessage()
            assert secret not in str(getattr(record, "redis_target", ""))
            assert secret not in str(getattr(record, "detail", ""))


def test_simulated_sliding_window_boundaries_unique_members_and_concurrency():
    """Simulated ZSET/TIME/INCR tests verify boundary cutoffs, unique members, limit=1, and concurrency."""
    sim = _FakeRedisServerSimulator(initial_now_ms=10_000)
    worker_a = RedisSlidingWindowEngine(sim, window_ms=60_000)
    worker_b = RedisSlidingWindowEngine(sim, window_ms=60_000)

    async def _run() -> None:
        bucket = "auth-ip:198.51.100.77"
        bucket_key, seq_key = build_sliding_window_keys(bucket)

        # 1. Limit of 1 + first request in empty bucket
        d1 = await worker_a.evaluate(bucket_id=bucket, requests_per_minute=1)
        assert d1 == RateLimitDecision(allowed=True)
        assert list(sim.zsets[bucket_key].items()) == [("10000:1", 10_000)]

        # 2. Immediate follow-up in same ms -> denied, retry_after=60, NOT recorded
        d_denied_same_ms = await worker_b.evaluate(bucket_id=bucket, requests_per_minute=1)
        assert d_denied_same_ms.allowed is False
        assert d_denied_same_ms.status_code == 429
        assert d_denied_same_ms.retry_after == "60"
        assert len(sim.zsets[bucket_key]) == 1
        assert sim.counters[seq_key] == 1  # Rejected request did not increment seq

        # 3. Retry-after at 30_000 ms elapsed -> remaining 30_000 ms -> retry_after="30", TTL not extended
        sim.advance_ms(30_000)  # now_ms = 40_000
        d_mid = await worker_a.evaluate(bucket_id=bucket, requests_per_minute=1)
        assert d_mid.allowed is False
        assert d_mid.retry_after == "30"
        assert sim.ttls_ms[bucket_key] == 30_000

        # 4. Just BEFORE expiration (59_999 ms elapsed -> remaining 1 ms -> denied, retry_after="1")
        sim.advance_ms(29_999)  # now_ms = 69_999; cutoff = 9_999 < 10_000
        d_just_before = await worker_a.evaluate(bucket_id=bucket, requests_per_minute=1)
        assert d_just_before.allowed is False
        assert d_just_before.retry_after == "1"
        assert len(sim.zsets[bucket_key]) == 1

        # 5. Exactly AT expiration boundary (60_000 ms elapsed -> cutoff == 10_000 -> expired & allowed!)
        sim.advance_ms(1)  # now_ms = 70_000; cutoff = 10_000 == score(10_000)
        d_exact_boundary = await worker_b.evaluate(bucket_id=bucket, requests_per_minute=1)
        assert d_exact_boundary.allowed is True
        assert list(sim.zsets[bucket_key].items()) == [("70000:2", 70_000)]

        # 6. Just AFTER expiration boundary (60_001 ms after 70_000 -> cutoff = 70_001 > 70_000)
        sim.advance_ms(60_001)  # now_ms = 130_001; cutoff = 70_001
        d_just_after = await worker_a.evaluate(bucket_id=bucket, requests_per_minute=1)
        assert d_just_after.allowed is True
        assert list(sim.zsets[bucket_key].items()) == [("130001:3", 130_001)]

        # 7. Concurrent multi-worker requests in the exact same millisecond -> unique members & exact cap
        concurrent_bucket = "auth-ip:203.0.113.99"
        cb_key, _ = build_sliding_window_keys(concurrent_bucket)
        decisions = await asyncio.gather(
            worker_a.evaluate(bucket_id=concurrent_bucket, requests_per_minute=4),
            worker_b.evaluate(bucket_id=concurrent_bucket, requests_per_minute=4),
            worker_a.evaluate(bucket_id=concurrent_bucket, requests_per_minute=4),
            worker_b.evaluate(bucket_id=concurrent_bucket, requests_per_minute=4),
            worker_a.evaluate(bucket_id=concurrent_bucket, requests_per_minute=4),
            worker_b.evaluate(bucket_id=concurrent_bucket, requests_per_minute=4),
        )
        allowed_count = sum(1 for d in decisions if d.allowed)
        denied_count = sum(1 for d in decisions if not d.allowed)
        assert allowed_count == 4
        assert denied_count == 2
        assert len(sim.zsets[cb_key]) == 4
        assert len(set(sim.zsets[cb_key].keys())) == 4
        assert all(m.startswith("130001:") for m in sim.zsets[cb_key].keys())

    asyncio.run(_run())


def test_step_22a_gap_closures_subsecond_retry_seq_ttl_error_reply_and_pttl():
    """Close Step 2.2A LOW test gaps: sub-second Retry-After ceiling, seq TTL expiry, error_reply, and PTTL repair."""
    # 1. Lua script explicitly includes redis.error_reply validation guards for limit and window_ms
    assert 'return redis.error_reply("ERR invalid rate limit")' in SLIDING_WINDOW_LUA_SCRIPT
    assert 'return redis.error_reply("ERR invalid window_ms")' in SLIDING_WINDOW_LUA_SCRIPT

    # Script ResponseError on invalid arguments propagates as sanitized RedisRateLimitExecutionError
    err_reply_spy = _SpyScriptClient(
        handler=lambda **_: (_ for _ in ()).throw(ValueError("ERR invalid rate limit"))
    )
    err_reply_engine = RedisSlidingWindowEngine(err_reply_spy)

    sim = _FakeRedisServerSimulator(initial_now_ms=20_000)
    # Enhance simulator bucket PTTL reconciliation to mirror `if b_pttl < 0 or b_pttl < newest_remaining_ms`
    sim_engine = RedisSlidingWindowEngine(sim, window_ms=60_000)

    async def _run() -> None:
        with pytest.raises(RedisRateLimitExecutionError, match="ValueError"):
            await err_reply_engine.evaluate(bucket_id="auth-ip:198.51.100.1", requests_per_minute=5)

        b_key, s_key = build_sliding_window_keys("auth-ip:198.51.100.20")
        await sim_engine.evaluate(bucket_id="auth-ip:198.51.100.20", requests_per_minute=1)
        assert sim.ttls_ms[b_key] == 60_000
        assert sim.ttls_ms[s_key] == 120_000

        # Sub-second ceiling boundaries:
        # 500 ms elapsed -> 59_500 ms remaining -> ceil = 60s
        sim.advance_ms(500)
        d_half_sec = await sim_engine.evaluate(bucket_id="auth-ip:198.51.100.20", requests_per_minute=1)
        assert d_half_sec.allowed is False
        assert d_half_sec.retry_after == "60"

        # 58_999 ms total elapsed -> 1_001 ms remaining -> ceil = 2s
        sim.advance_ms(58_499)
        # Also simulate prematurely short PTTL before rejection and confirm repair to 1_001 ms
        sim.ttls_ms[b_key] = 200
        # Trigger reconciliation via simulated script evaluation:
        # note _FakeRedisServerSimulator computes newest_remaining_ms and restores if b_pttl < newest_remaining_ms
        d_1001 = await sim_engine.evaluate(bucket_id="auth-ip:198.51.100.20", requests_per_minute=1)
        assert d_1001.allowed is False
        assert d_1001.retry_after == "2"
        assert sim.ttls_ms[b_key] == 1_001

        # 59_000 ms total elapsed -> 1_000 ms remaining -> ceil = 1s
        sim.advance_ms(1)
        d_1000 = await sim_engine.evaluate(bucket_id="auth-ip:198.51.100.20", requests_per_minute=1)
        assert d_1000.allowed is False
        assert d_1000.retry_after == "1"

        # Sequence key outlives bucket expiration (at 61s total) and expires cleanly at 120s idle
        sim.advance_ms(2_000)  # total elapsed from initial write = 61_000 ms (> 60s, < 120s)
        assert b_key not in sim.zsets
        assert s_key in sim.counters
        assert sim.ttls_ms[s_key] == 59_000

        sim.advance_ms(59_000)  # total elapsed = 120_000 ms == 2 * window_ms
        assert s_key not in sim.counters

    asyncio.run(_run())

