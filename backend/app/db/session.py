"""SQLAlchemy engine and session factory with environment-driven PostgreSQL controls (P-02).

Timeout and pool settings default to ``None`` (unset) because production deployment capacity,
PostgreSQL major version, and concurrency profiles have not yet been validated.

Important distinction (v4.0 §6.5):
- ``statement_timeout``, ``idle_in_transaction_session_timeout``, and ``lock_timeout`` are
  PostgreSQL **server-side** timeouts passed via libpq ``options`` for ghost-transaction fencing.
- ``tcp_user_timeout`` is a **client-side** libpq TCP socket option and is NOT equivalent to a
  server-side PostgreSQL timeout.

Non-PostgreSQL dialects (such as SQLite in offline tests) never receive PostgreSQL-specific
``connect_args`` or pool sizing parameters.
"""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, settings


def _is_postgresql_url(database_url: str) -> bool:
    """Return True if ``database_url`` targets PostgreSQL without leaking credentials on error."""
    try:
        parsed = make_url(database_url)
    except (ArgumentError, ValueError, TypeError):
        return False
    return parsed.get_backend_name() == "postgresql"


def build_engine_kwargs(app_settings: Settings) -> dict[str, object]:
    """Build SQLAlchemy ``create_engine`` keyword arguments from ``app_settings``."""
    kwargs: dict[str, object] = {
        "pool_pre_ping": True,
    }
    if not _is_postgresql_url(app_settings.DATABASE_URL):
        return kwargs

    if app_settings.DB_POOL_SIZE is not None:
        kwargs["pool_size"] = app_settings.DB_POOL_SIZE
    if app_settings.DB_MAX_OVERFLOW is not None:
        kwargs["max_overflow"] = app_settings.DB_MAX_OVERFLOW

    pg_options: list[str] = []
    if app_settings.DB_STATEMENT_TIMEOUT_MS is not None:
        pg_options.append(f"-c statement_timeout={app_settings.DB_STATEMENT_TIMEOUT_MS}")
    if app_settings.DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS is not None:
        pg_options.append(
            f"-c idle_in_transaction_session_timeout={app_settings.DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS}"
        )
    if app_settings.DB_LOCK_TIMEOUT_MS is not None:
        pg_options.append(f"-c lock_timeout={app_settings.DB_LOCK_TIMEOUT_MS}")

    connect_args: dict[str, object] = {}
    if pg_options:
        connect_args["options"] = " ".join(pg_options)
    if app_settings.DB_TCP_USER_TIMEOUT_MS is not None:
        connect_args["tcp_user_timeout"] = app_settings.DB_TCP_USER_TIMEOUT_MS
    if connect_args:
        kwargs["connect_args"] = connect_args

    return kwargs


engine = create_engine(
    settings.DATABASE_URL,
    **build_engine_kwargs(settings),
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
