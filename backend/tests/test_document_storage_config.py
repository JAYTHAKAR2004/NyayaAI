"""Focused configuration tests for OD-16 retention and P-02 PostgreSQL session settings."""

from __future__ import annotations

from pydantic import ValidationError
import pytest

from app.core.config import Settings
from app.db.session import build_engine_kwargs


def _make_settings(**overrides) -> Settings:
    base = {
        "JWT_SECRET_KEY": "UnitTest_Secret_Key_For_Storage_Config_9f8e7d6c5b4a",
        "DATABASE_URL": "sqlite://",
        "ENVIRONMENT": "test",
    }
    base.update(overrides)
    return Settings(**base)


def test_od16_retention_defaults_and_validation():
    s = _make_settings()
    assert s.DOCUMENT_IDEMPOTENCY_TTL_SECONDS == 604800  # 7 days
    assert s.DOCUMENT_INTENT_AUDIT_TTL_SECONDS == 7776000  # 90 days

    custom = _make_settings(
        DOCUMENT_IDEMPOTENCY_TTL_SECONDS="86400",
        DOCUMENT_INTENT_AUDIT_TTL_SECONDS="2592000",
    )
    assert custom.DOCUMENT_IDEMPOTENCY_TTL_SECONDS == 86400
    assert custom.DOCUMENT_INTENT_AUDIT_TTL_SECONDS == 2592000

    for bad_value in (0, -1, True, False, "abc", ""):
        with pytest.raises(ValidationError):
            _make_settings(DOCUMENT_IDEMPOTENCY_TTL_SECONDS=bad_value)
        with pytest.raises(ValidationError):
            _make_settings(DOCUMENT_INTENT_AUDIT_TTL_SECONDS=bad_value)


def test_p02_db_settings_defaults_env_loading_and_validation():
    s = _make_settings()
    # Production numbers are NOT invented — all optional settings default to None.
    assert s.DB_POOL_SIZE is None
    assert s.DB_MAX_OVERFLOW is None
    assert s.DB_STATEMENT_TIMEOUT_MS is None
    assert s.DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS is None
    assert s.DB_LOCK_TIMEOUT_MS is None
    assert s.DB_TCP_USER_TIMEOUT_MS is None

    # Empty string env placeholders normalize to None.
    blank = _make_settings(
        DB_POOL_SIZE="  ",
        DB_MAX_OVERFLOW="",
        DB_STATEMENT_TIMEOUT_MS="",
        DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS="",
        DB_LOCK_TIMEOUT_MS="",
        DB_TCP_USER_TIMEOUT_MS="",
    )
    assert blank.DB_POOL_SIZE is None
    assert blank.DB_MAX_OVERFLOW is None
    assert blank.DB_STATEMENT_TIMEOUT_MS is None

    # Valid explicit values including DB_MAX_OVERFLOW=0.
    configured = _make_settings(
        DB_POOL_SIZE="5",
        DB_MAX_OVERFLOW="0",
        DB_STATEMENT_TIMEOUT_MS="15000",
        DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS="30000",
        DB_LOCK_TIMEOUT_MS="5000",
        DB_TCP_USER_TIMEOUT_MS="20000",
    )
    assert configured.DB_POOL_SIZE == 5
    assert configured.DB_MAX_OVERFLOW == 0
    assert configured.DB_STATEMENT_TIMEOUT_MS == 15000
    assert configured.DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS == 30000
    assert configured.DB_LOCK_TIMEOUT_MS == 5000
    assert configured.DB_TCP_USER_TIMEOUT_MS == 20000

    for field in (
        "DB_POOL_SIZE",
        "DB_STATEMENT_TIMEOUT_MS",
        "DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS",
        "DB_LOCK_TIMEOUT_MS",
        "DB_TCP_USER_TIMEOUT_MS",
    ):
        for bad in (0, -10, True, "bad"):
            with pytest.raises(ValidationError):
                _make_settings(**{field: bad})

    for bad_overflow in (-1, False, "bad"):
        with pytest.raises(ValidationError):
            _make_settings(DB_MAX_OVERFLOW=bad_overflow)


def test_build_engine_kwargs_sqlite_vs_postgresql_and_redaction():
    # SQLite MUST never receive PostgreSQL-only connect_args or pool sizing options.
    sqlite_settings = _make_settings(
        DATABASE_URL="sqlite:///./test.db",
        DB_POOL_SIZE=10,
        DB_MAX_OVERFLOW=5,
        DB_STATEMENT_TIMEOUT_MS=10000,
        DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS=20000,
        DB_LOCK_TIMEOUT_MS=3000,
        DB_TCP_USER_TIMEOUT_MS=15000,
    )
    assert build_engine_kwargs(sqlite_settings) == {"pool_pre_ping": True}

    # PostgreSQL receives server-side options AND client-side tcp_user_timeout distinctly.
    pg_settings = _make_settings(
        DATABASE_URL="postgresql+psycopg://app:supersecret@db.example:5432/nyayaai",
        DB_POOL_SIZE=8,
        DB_MAX_OVERFLOW=4,
        DB_STATEMENT_TIMEOUT_MS=10000,
        DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS=20000,
        DB_LOCK_TIMEOUT_MS=3000,
        DB_TCP_USER_TIMEOUT_MS=15000,
    )
    kwargs = build_engine_kwargs(pg_settings)
    assert kwargs["pool_pre_ping"] is True
    assert kwargs["pool_size"] == 8
    assert kwargs["max_overflow"] == 4
    connect_args = kwargs["connect_args"]
    assert isinstance(connect_args, dict)
    assert (
        connect_args["options"]
        == "-c statement_timeout=10000 -c idle_in_transaction_session_timeout=20000 -c lock_timeout=3000"
    )
    assert connect_args["tcp_user_timeout"] == 15000
    assert "supersecret" not in str(kwargs)

    # Unset PostgreSQL settings omit connect_args/pool sizing rather than inventing values.
    pg_unset = _make_settings(
        DATABASE_URL="postgresql+psycopg://app:supersecret@db.example:5432/nyayaai"
    )
    assert build_engine_kwargs(pg_unset) == {"pool_pre_ping": True}

    # Malformed URL fails safely without leaking input.
    bad_url = _make_settings(DATABASE_URL="not-a-valid-url://user:secret-pass")
    assert build_engine_kwargs(bad_url) == {"pool_pre_ping": True}
