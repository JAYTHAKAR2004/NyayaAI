"""Focused tests for Phase 2B Step 2.1: async Redis client lifecycle & credential safety.

All Redis connections are mocked; no live Redis integration is claimed or run in Step 2.1.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import traceback
import types

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.redis_client import (
    DEFAULT_REDIS_HEALTH_CHECK_INTERVAL,
    DEFAULT_REDIS_MAX_CONNECTIONS,
    RedisClientManager,
    RedisConfigurationError,
    RedisConnectionError,
    close_redis_client,
    create_redis_client,
    extract_redis_url,
    format_safe_redis_target,
    ping_redis,
    sanitize_redis_error,
)

_VALID_PROD_SECRET = "NyayaAI_Prod_Secret_9f4b8a7c2e1d6034_Key!"


class _FakePool:
    def __init__(self, url: str, **kwargs) -> None:
        self.url = url
        self.kwargs = kwargs
        self.aclose_calls = 0
        self.disconnect_calls = 0
        self.close_exception: Exception | None = None

    async def aclose(self) -> None:
        self.aclose_calls += 1
        if self.close_exception is not None:
            raise self.close_exception

    async def disconnect(self) -> None:
        self.disconnect_calls += 1
        if self.close_exception is not None:
            raise self.close_exception


class _FakeAsyncRedisClient:
    def __init__(self, *, connection_pool: _FakePool) -> None:
        self.connection_pool = connection_pool
        self.ping_calls = 0
        self.ping_result: object = True
        self.ping_exception: Exception | None = None
        self.ping_delay: float = 0.0
        self.aclose_calls = 0
        self.aclose_exception: Exception | None = None

    async def ping(self) -> object:
        self.ping_calls += 1
        if self.ping_delay > 0:
            await asyncio.sleep(self.ping_delay)
        if self.ping_exception is not None:
            raise self.ping_exception
        return self.ping_result

    async def aclose(self) -> None:
        self.aclose_calls += 1
        if self.aclose_exception is not None:
            raise self.aclose_exception


class _FakeRedisAsyncioModule:
    def __init__(self, *, init_exception: Exception | None = None) -> None:
        self.created_pools: list[_FakePool] = []
        self.created_clients: list[_FakeAsyncRedisClient] = []
        self.init_exception = init_exception

        outer = self

        class _ConnectionPoolFactory:
            @staticmethod
            def from_url(url: str, **kwargs) -> _FakePool:
                pool = _FakePool(url, **kwargs)
                outer.created_pools.append(pool)
                return pool

        def _redis_factory(*, connection_pool: _FakePool) -> _FakeAsyncRedisClient:
            if outer.init_exception is not None:
                raise outer.init_exception
            client = _FakeAsyncRedisClient(connection_pool=connection_pool)
            outer.created_clients.append(client)
            return client

        self.ConnectionPool = _ConnectionPoolFactory
        self.Redis = _redis_factory


def _make_dev_redis_settings(
    *,
    redis_url: str | SecretStr | None = "redis://:RedisDevSecret_91@nyayaai-redis:6379/0",
    timeout_seconds: float = 0.75,
) -> Settings:
    return Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis" if redis_url else "memory",
        REDIS_URL=redis_url,
        REDIS_TIMEOUT_SECONDS=timeout_seconds,
    )


def test_missing_and_invalid_redis_url_fail_explicitly_without_memory_fallback():
    """Missing, blank, malformed, or insecure production REDIS_URL fails explicitly."""
    default_dev = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
    )
    assert default_dev.RATE_LIMIT_BACKEND == "memory"
    assert default_dev.REDIS_URL is None

    for missing in (None, "", "   ", SecretStr("   ")):
        cfg = Settings.model_construct(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="redis",
            REDIS_URL=missing,
            REDIS_TIMEOUT_SECONDS=0.5,
        )
        with pytest.raises(RedisConfigurationError, match="REDIS_URL is required"):
            extract_redis_url(cfg)

    insecure_prod = Settings.model_construct(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=SecretStr("redis://:ProdLeakTok88@redis.internal:6379/0"),
        REDIS_TIMEOUT_SECONDS=0.5,
    )
    with pytest.raises(RedisConfigurationError, match="rediss://") as exc_info:
        extract_redis_url(insecure_prod)
    assert "ProdLeakTok88" not in str(exc_info.value)

    async def _run() -> None:
        fake_mod = _FakeRedisAsyncioModule()
        with pytest.raises(RedisConfigurationError, match="REDIS_URL is required"):
            await create_redis_client(default_dev, redis_module=fake_mod)
        assert fake_mod.created_pools == []
        assert fake_mod.created_clients == []

    asyncio.run(_run())


def test_secretstr_extraction_and_redis_client_factory_configuration(monkeypatch):
    """Client factory unwraps SecretStr, configures bounded pool/timeouts, and supports redis.asyncio import."""
    raw_url = "rediss://nyaya_svc:ProdSecret_42%40@redis.nyayaai.internal:6380/0"
    prod_settings = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=raw_url,
        REDIS_TIMEOUT_SECONDS=1.25,
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser-sandbox.internal:8090",
        PARSER_SIDECAR_TOKEN="ProdSidecar_TestTok_9f4b8a7c2e1d6034!",
    )

    assert extract_redis_url(prod_settings) == raw_url
    assert format_safe_redis_target(raw_url) == "rediss://redis.nyayaai.internal:6380/0"

    fake_aioredis = _FakeRedisAsyncioModule()
    fake_pkg = types.ModuleType("redis")
    fake_pkg.asyncio = fake_aioredis  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "redis", fake_pkg)
    monkeypatch.setitem(sys.modules, "redis.asyncio", fake_aioredis)  # type: ignore[arg-type]

    async def _run() -> None:
        client = await create_redis_client(prod_settings, max_connections=25, decode_responses=True)
        assert len(fake_aioredis.created_pools) == 1
        assert len(fake_aioredis.created_clients) == 1

        pool = fake_aioredis.created_pools[0]
        assert pool.url == raw_url
        assert pool.kwargs == {
            "max_connections": 25,
            "socket_timeout": 1.25,
            "socket_connect_timeout": 1.25,
            "health_check_interval": DEFAULT_REDIS_HEALTH_CHECK_INTERVAL,
            "decode_responses": True,
        }
        assert client.connection_pool is pool

        default_client = await create_redis_client(prod_settings, redis_module=fake_aioredis)
        assert default_client.connection_pool.kwargs["max_connections"] == DEFAULT_REDIS_MAX_CONNECTIONS
        assert default_client.connection_pool.kwargs["decode_responses"] is False

        await close_redis_client(client)
        await close_redis_client(default_client)

    asyncio.run(_run())


def test_invalid_pool_or_timeout_and_missing_package_fail_explicitly(monkeypatch):
    """Invalid bounds or uninstalled redis package raise RedisConfigurationError explicitly."""
    dev_settings = _make_dev_redis_settings()
    fake_aioredis = _FakeRedisAsyncioModule()

    async def _run() -> None:
        for bad_max in (0, -5, True):
            with pytest.raises(RedisConfigurationError, match="max_connections"):
                await create_redis_client(dev_settings, max_connections=bad_max, redis_module=fake_aioredis)

        bad_timeout_cfg = dev_settings.model_copy(update={"REDIS_TIMEOUT_SECONDS": 0.0})
        with pytest.raises(RedisConfigurationError, match="REDIS_TIMEOUT_SECONDS"):
            await create_redis_client(bad_timeout_cfg, redis_module=fake_aioredis)

        monkeypatch.setitem(sys.modules, "redis", None)  # type: ignore[arg-type]
        monkeypatch.setitem(sys.modules, "redis.asyncio", None)  # type: ignore[arg-type]
        with pytest.raises(RedisConfigurationError, match="redis==5.2.1"):
            await create_redis_client(dev_settings)

    asyncio.run(_run())


def test_successful_and_failed_ping_with_timeout_and_credential_redaction(caplog):
    """PING verifies connectivity, honors timeouts, and scrubs all credentials from errors/logs."""
    secret_pw = "TokXYZ#Secret@1"
    raw_url = f"rediss://svc_user:TokXYZ%23Secret%401@redis.nyayaai.internal:6380/0?ssl=true"
    cfg = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=raw_url,
        REDIS_TIMEOUT_SECONDS=0.05,
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser-sandbox.internal:8090",
        PARSER_SIDECAR_TOKEN="ProdSidecar_TestTok_9f4b8a7c2e1d6034!",
    )
    fake_aioredis = _FakeRedisAsyncioModule()

    async def _run() -> None:
        client = await create_redis_client(cfg, redis_module=fake_aioredis)

        # 1. Successful PING
        client.ping_result = True
        assert await ping_redis(client, timeout_seconds=0.05, redis_url=raw_url) is True
        assert client.ping_calls == 1

        # 2. Failed PING (exception leaking DSN + unquoted password) -> False in probe mode
        client.ping_exception = ConnectionError(
            f"AUTH failed against {raw_url} with password={secret_pw}"
        )
        with caplog.at_level(logging.WARNING, logger="app.core.redis_client"):
            assert await ping_redis(client, timeout_seconds=0.05, raise_on_error=False, redis_url=raw_url) is False

        # 3. Failed PING -> RedisConnectionError with raise_on_error=True and no traceback cause leak
        with pytest.raises(RedisConnectionError) as exc_info:
            await ping_redis(client, timeout_seconds=0.05, raise_on_error=True, redis_url=raw_url)
        rendered_exc = str(exc_info.value)
        rendered_tb = traceback.format_exc()
        assert "rediss://redis.nyayaai.internal:6380/0" in rendered_exc
        for sensitive in (raw_url, "TokXYZ%23Secret%401", secret_pw, "svc_user", "ssl=true"):
            assert sensitive not in rendered_exc
            assert sensitive not in rendered_tb

        # 4. Stalled PING hits timeout_seconds guard
        client.ping_exception = None
        client.ping_delay = 0.2
        assert await ping_redis(client, timeout_seconds=0.02, raise_on_error=False, redis_url=raw_url) is False

        # 5. Falsy PING response returns False / raises cleanly when strict
        client.ping_delay = 0.0
        client.ping_result = False
        assert await ping_redis(client, raise_on_error=False, redis_url=raw_url) is False
        with pytest.raises(RedisConnectionError):
            await ping_redis(client, raise_on_error=True, redis_url=raw_url)

        await close_redis_client(client)

    asyncio.run(_run())

    for record in caplog.records:
        for sensitive in (raw_url, "TokXYZ%23Secret%401", secret_pw, "svc_user", "ssl=true"):
            assert sensitive not in record.getMessage()
            assert sensitive not in str(getattr(record, "redis_target", ""))
            assert sensitive not in str(getattr(record, "detail", ""))


def test_safe_and_repeated_cleanup_including_partial_startup_failure(caplog):
    """Startup rollback and repeated cleanup are idempotent and redact pool teardown secrets."""
    secret_pw = "PartialFailSecret88"
    raw_url = f"redis://admin:{secret_pw}@nyayaai-redis:6379/0"
    cfg = _make_dev_redis_settings(redis_url=raw_url, timeout_seconds=0.2)

    async def _run() -> None:
        # 1. Safe no-op cleanup on None
        await close_redis_client(None)
        await close_redis_client(None, pool=None)

        # 2. Partial failure during Redis(...) construction still closes created pool and hides secrets
        ctor_fail_mod = _FakeRedisAsyncioModule(
            init_exception=RuntimeError(f"Socket init error for {raw_url}")
        )
        with pytest.raises(RedisConnectionError) as ctor_exc:
            await create_redis_client(cfg, redis_module=ctor_fail_mod)
        assert len(ctor_fail_mod.created_pools) == 1
        assert ctor_fail_mod.created_pools[0].aclose_calls == 1
        assert secret_pw not in str(ctor_exc.value)
        assert raw_url not in str(ctor_exc.value)

        # 3. Manager partial failure during startup PING closes client + pool before raising
        ping_fail_mod = _FakeRedisAsyncioModule()
        manager = RedisClientManager(cfg, max_connections=10, redis_module=ping_fail_mod)

        # Inject a client whose ping fails once Redis(...) constructs it
        orig_redis_factory = ping_fail_mod.Redis

        def _failing_ping_client(*, connection_pool: _FakePool) -> _FakeAsyncRedisClient:
            c = orig_redis_factory(connection_pool=connection_pool)
            c.ping_exception = OSError(f"Connection refused for {raw_url}")
            return c

        ping_fail_mod.Redis = _failing_ping_client  # type: ignore[method-assign]

        with pytest.raises(RedisConnectionError) as startup_exc:
            await manager.startup(verify_ping=True)
        assert manager.client is None
        assert manager.safe_target == "redis://nyayaai-redis:6379/0"
        assert len(ping_fail_mod.created_clients) == 1
        assert ping_fail_mod.created_clients[0].aclose_calls == 1
        assert ping_fail_mod.created_pools[0].aclose_calls == 1
        assert secret_pw not in str(startup_exc.value)
        assert await manager.ping() is False

        # Repeated close after partial startup failure is safe
        await manager.close()
        await manager.close()

        # 4. Successful startup, repeated close, and exception-resilient cleanup
        ok_mod = _FakeRedisAsyncioModule()
        ok_manager = RedisClientManager(cfg, max_connections=15, redis_module=ok_mod)
        active_client = await ok_manager.startup(verify_ping=True)
        assert active_client is ok_manager.client
        assert await ok_manager.ping() is True

        active_client.aclose_exception = RuntimeError(f"Already disconnected {raw_url}")
        ok_mod.created_pools[0].close_exception = RuntimeError(f"Pool shutdown error {raw_url}")
        with caplog.at_level(logging.WARNING, logger="app.core.redis_client"):
            await ok_manager.close()
            await ok_manager.close()
            await close_redis_client(active_client)
            await close_redis_client(active_client)

        assert ok_manager.client is None
        # Second ok_manager.close() is a no-op because _client is cleared; direct close calls still close pool safely.
        assert ok_mod.created_pools[0].aclose_calls == 3

        # 5. Client close fails with non-pool error -> pool cleanup still executes cleanly
        isolated_pool = _FakePool("redis://user:PoolFailSecret@localhost:6379/0")
        isolated_client = _FakeAsyncRedisClient(connection_pool=isolated_pool)
        isolated_client.aclose_exception = RuntimeError("client close boom")
        await close_redis_client(isolated_client, redis_url="redis://user:PoolFailSecret@localhost:6379/0")
        assert isolated_client.aclose_calls == 1
        assert isolated_pool.aclose_calls == 1

        # 6. Fallback .close() and .disconnect() when .aclose is unavailable
        class _LegacyPool:
            def __init__(self) -> None:
                self.disconnect_calls = 0

            async def disconnect(self) -> None:
                self.disconnect_calls += 1

        class _LegacyClient:
            def __init__(self, pool: _LegacyPool) -> None:
                self.connection_pool = pool
                self.close_calls = 0

            def close(self) -> None:
                self.close_calls += 1

        legacy_pool = _LegacyPool()
        legacy_client = _LegacyClient(legacy_pool)
        await close_redis_client(legacy_client)
        assert legacy_client.close_calls == 1
        assert legacy_pool.disconnect_calls == 1

    asyncio.run(_run())

    for record in caplog.records:
        assert secret_pw not in record.getMessage()
        assert raw_url not in str(getattr(record, "detail", ""))

    # Direct sanitizer unit checks
    cleaned = sanitize_redis_error(
        "failed connecting redis://user:Secret99@h:6379/0 password=Secret99 token=abc123",
        redis_url="redis://user:Secret99@h:6379/0",
    )
    assert "Secret99" not in cleaned
    assert "abc123" not in cleaned
    assert "[REDACTED]" in cleaned


def test_manager_concurrent_startup_close_and_ping_timeout_strict():
    """Concurrent startup/close are serialized, never publish unverified clients, and leak zero pools."""
    raw_url = "redis://admin:ConcurrentSecret88@nyayaai-redis:6379/0"
    cfg = _make_dev_redis_settings(redis_url=raw_url, timeout_seconds=0.5)
    short_timeout_cfg = _make_dev_redis_settings(redis_url=raw_url, timeout_seconds=0.04)

    async def _run() -> None:
        # 1. Two simultaneous successful startup() calls -> 1 pool, 1 client, 1 PING, no unverified exposure
        ok_mod = _FakeRedisAsyncioModule()
        orig_factory = ok_mod.Redis
        observed_client_during_ping: list[object] = []
        ping_entered = asyncio.Event()
        release_ping = asyncio.Event()
        ok_mgr = RedisClientManager(cfg, max_connections=12, redis_module=ok_mod)

        def _slow_ok_client(*, connection_pool: _FakePool) -> _FakeAsyncRedisClient:
            c = orig_factory(connection_pool=connection_pool)

            async def _ping_and_inspect() -> bool:
                c.ping_calls += 1
                # Manager must NOT publish self._client while PING is still in flight
                observed_client_during_ping.append(ok_mgr.client)
                ping_entered.set()
                await release_ping.wait()
                return True

            c.ping = _ping_and_inspect  # type: ignore[method-assign]
            return c

        ok_mod.Redis = _slow_ok_client  # type: ignore[method-assign]
        t1 = asyncio.create_task(ok_mgr.startup())
        await ping_entered.wait()
        t2 = asyncio.create_task(ok_mgr.startup())
        await asyncio.sleep(0)
        assert ok_mgr.client is None
        assert not t2.done()
        release_ping.set()
        c1, c2 = await asyncio.gather(t1, t2)
        assert c1 is c2
        assert ok_mgr.client is c1
        assert observed_client_during_ping == [None]
        assert len(ok_mod.created_pools) == 1
        assert len(ok_mod.created_clients) == 1
        assert c1.ping_calls == 1
        # Repeated startup after initialization returns existing verified client without new PING
        assert await ok_mgr.startup() is c1
        assert c1.ping_calls == 1
        await ok_mgr.close()
        await ok_mgr.close()
        assert ok_mod.created_pools[0].aclose_calls == 1

        # 2. Two simultaneous failing startup() calls -> neither returns a client, zero leaked pools/clients
        fail_mod = _FakeRedisAsyncioModule()
        orig_fail_factory = fail_mod.Redis

        def _slow_fail_client(*, connection_pool: _FakePool) -> _FakeAsyncRedisClient:
            c = orig_fail_factory(connection_pool=connection_pool)
            c.ping_delay = 0.01
            c.ping_exception = OSError(f"Refused {raw_url}")
            return c

        fail_mod.Redis = _slow_fail_client  # type: ignore[method-assign]
        fail_mgr = RedisClientManager(cfg, redis_module=fail_mod)
        r1, r2 = await asyncio.gather(fail_mgr.startup(), fail_mgr.startup(), return_exceptions=True)
        assert isinstance(r1, RedisConnectionError)
        assert isinstance(r2, RedisConnectionError)
        assert "ConcurrentSecret88" not in str(r1)
        assert "ConcurrentSecret88" not in str(r2)
        assert fail_mgr.client is None
        assert len(fail_mod.created_clients) == 2
        assert len(fail_mod.created_pools) == 2
        assert all(c.aclose_calls == 1 for c in fail_mod.created_clients)
        assert all(p.aclose_calls == 1 for p in fail_mod.created_pools)

        # 3. startup() concurrent with close() -> serialized, no deadlock, clean final close with zero leaks
        race_mod = _FakeRedisAsyncioModule()
        orig_race_factory = race_mod.Redis
        race_ping_entered = asyncio.Event()
        race_release_ping = asyncio.Event()

        def _slow_race_client(*, connection_pool: _FakePool) -> _FakeAsyncRedisClient:
            c = orig_race_factory(connection_pool=connection_pool)

            async def _gated_ping() -> bool:
                c.ping_calls += 1
                race_ping_entered.set()
                await race_release_ping.wait()
                return True

            c.ping = _gated_ping  # type: ignore[method-assign]
            return c

        race_mod.Redis = _slow_race_client  # type: ignore[method-assign]
        race_mgr = RedisClientManager(cfg, redis_module=race_mod)
        start_task = asyncio.create_task(race_mgr.startup())
        await race_ping_entered.wait()
        close_task = asyncio.create_task(race_mgr.close())
        await asyncio.sleep(0)
        assert not close_task.done()
        race_release_ping.set()
        res_start, res_close = await asyncio.gather(start_task, close_task)
        assert res_start is not None
        assert res_close is None
        assert race_mgr.client is None
        await race_mgr.close()
        assert len(race_mod.created_pools) == 1
        assert race_mod.created_pools[0].aclose_calls == 1
        assert race_mod.created_clients[0].aclose_calls == 1

        # 4. Strict PING timeout raises RedisConnectionError and startup() rolls back pool/client
        timeout_mod = _FakeRedisAsyncioModule()
        orig_timeout_factory = timeout_mod.Redis

        def _timeout_client(*, connection_pool: _FakePool) -> _FakeAsyncRedisClient:
            c = orig_timeout_factory(connection_pool=connection_pool)
            c.ping_delay = 0.2
            return c

        timeout_mod.Redis = _timeout_client  # type: ignore[method-assign]
        timeout_mgr = RedisClientManager(short_timeout_cfg, redis_module=timeout_mod)
        with pytest.raises(RedisConnectionError, match="TimeoutError"):
            await timeout_mgr.startup(verify_ping=True)
        assert timeout_mgr.client is None
        assert timeout_mod.created_clients[0].aclose_calls == 1
        assert timeout_mod.created_pools[0].aclose_calls == 1

        # Direct strict ping_redis timeout also raises RedisConnectionError
        direct_client = await create_redis_client(short_timeout_cfg, redis_module=timeout_mod)
        with pytest.raises(RedisConnectionError, match="TimeoutError"):
            await ping_redis(direct_client, timeout_seconds=0.02, raise_on_error=True, redis_url=raw_url)
        await close_redis_client(direct_client, redis_url=raw_url)

    asyncio.run(_run())


def test_comprehensive_credential_redaction_ipv6_and_malformed_inputs(caplog):
    """Sanitization handles quoted/dict secrets, unquoted @ userinfo, IPv6 hosts, and pool from_url errors."""
    cases = [
        ("password='TokSecret99' host='redis.internal'", ["TokSecret99"], ["redis.internal"]),
        ('password="TokSecret99" port=6379', ["TokSecret99"], ["port=6379"]),
        ("{'password': 'TokSecret99', 'host': 'localhost'}", ["TokSecret99"], ["localhost"]),
        ('{"token": "JwtSecret88", "host": "nyayaai-redis"}', ["JwtSecret88"], ["nyayaai-redis"]),
        ("auth=AuthSecret77 secret=SecretVal66 redis_url=redis://u:RawP@host:6379/0", ["AuthSecret77", "SecretVal66", "RawP"], ["host:6379"]),
        ("password='UnclosedSecret55 host=safe", ["UnclosedSecret55"], []),
        ('password="UnclosedDouble44', ["UnclosedDouble44"], []),
        ("failed on redis://u:p@ss@localhost:6379/0", ["u:p@ss", "p@ss"], ["localhost:6379"]),
        ("rediss://svc:Ipv6Sec_77@[::1]:6380/0?custom_tok=LeakQ", ["Ipv6Sec_77", "svc", "LeakQ"], ["[::1]:6380"]),
    ]
    for raw_text, forbidden, preserved in cases:
        cleaned = sanitize_redis_error(raw_text)
        for secret in forbidden:
            assert secret not in cleaned, f"{secret!r} leaked in {cleaned!r}"
        for expected in preserved:
            assert expected in cleaned, f"{expected!r} corrupted in {cleaned!r}"

    # IPv6 production URLs, percent-encoded secrets, and ConnectionPool.from_url error path
    ipv6_url = "rediss://svc_v6:Ipv6%40Pass%231@[2001:db8::1]:6380/2?auth=QueryTok"
    ipv6_cfg = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY=_VALID_PROD_SECRET,
        DATABASE_URL="sqlite:///:memory:",
        BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=ipv6_url,
        REDIS_TIMEOUT_SECONDS=0.5,
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser-sandbox.internal:8090",
        PARSER_SIDECAR_TOKEN="ProdSidecar_TestTok_9f4b8a7c2e1d6034!",
    )
    assert format_safe_redis_target(extract_redis_url(ipv6_cfg)) == "rediss://[2001:db8::1]:6380/2"

    class _FromUrlFailMod:
        class ConnectionPool:
            @staticmethod
            def from_url(url: str, **kwargs) -> None:
                raise ValueError(
                    f"ConnectionPool error for {url} password='Ipv6@Pass#1' token=\"QueryTok\""
                )

        Redis = _FakeAsyncRedisClient

    async def _run() -> None:
        with caplog.at_level(logging.WARNING, logger="app.core.redis_client"):
            with pytest.raises(RedisConnectionError) as exc_info:
                await create_redis_client(ipv6_cfg, redis_module=_FromUrlFailMod)
        rendered = str(exc_info.value)
        tb = traceback.format_exc()
        assert "rediss://[2001:db8::1]:6380/2" in rendered
        for sensitive in (ipv6_url, "Ipv6%40Pass%231", "Ipv6@Pass#1", "svc_v6", "QueryTok"):
            assert sensitive not in rendered
            assert sensitive not in tb

    asyncio.run(_run())

    for record in caplog.records:
        for sensitive in (ipv6_url, "Ipv6%40Pass%231", "Ipv6@Pass#1", "svc_v6", "QueryTok"):
            assert sensitive not in record.getMessage()
            assert sensitive not in str(getattr(record, "redis_target", ""))
            assert sensitive not in str(getattr(record, "detail", ""))

