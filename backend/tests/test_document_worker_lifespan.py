"""Focused FastAPI lifespan integration tests for DocumentWorkerV2."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import threading
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import Base
import app.models  # noqa: F401
from app.main import create_app
from app.models.document import Document
from app.models.user import User
from app.services import document_worker_v2 as worker_v2
from app.services.document_worker_v2 import (
    ClaimedDocumentJob,
    DocumentJobResult,
    DocumentWorkerV2,
)


class _RecordingWorker:
    def __init__(
        self,
        *,
        fail_startup: BaseException | None = None,
        fail_shutdown: BaseException | None = None,
        events: list[str] | None = None,
        name: str = "worker",
    ) -> None:
        self.fail_startup = fail_startup
        self.fail_shutdown = fail_shutdown
        self.events = events if events is not None else []
        self.name = name
        self.startup_calls = 0
        self.shutdown_calls = 0
        self._running = False

    async def startup(self) -> None:
        self.startup_calls += 1
        self.events.append(f"{self.name}:startup")
        if self.fail_startup is not None:
            raise self.fail_startup
        self._running = True

    async def enqueue(self, _document_id: uuid.UUID) -> bool:
        return self._running

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        self.shutdown_calls += 1
        self.events.append(f"{self.name}:shutdown")
        self._running = False
        if self.fail_shutdown is not None:
            raise self.fail_shutdown

    def pending_count(self) -> int:
        return 0

    def is_running(self) -> bool:
        return self._running


class _FakeLeaderLock:
    def __init__(self, *, shared_state: dict[str, bool] | None = None) -> None:
        self.shared_state = shared_state if shared_state is not None else {"held": False}
        self.owned = False
        self.release_calls = 0

    def try_acquire(self) -> bool:
        if self.shared_state["held"]:
            return False
        self.shared_state["held"] = True
        self.owned = True
        return True

    def verify_held(self) -> bool:
        return self.owned and self.shared_state["held"]

    def release(self) -> None:
        self.release_calls += 1
        if self.owned:
            self.owned = False
            self.shared_state["held"] = False


class _NoopProcessor:
    def process_claimed_job(
        self, _job: ClaimedDocumentJob, _cancel_event: threading.Event
    ) -> DocumentJobResult:
        return DocumentJobResult(extraction_method="pymupdf_text")


def _test_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "ENVIRONMENT": "test",
        "JWT_SECRET_KEY": "test-lifespan-secret-only-not-prod",
        "DATABASE_URL": "sqlite:///:memory:",
        "RATE_LIMIT_BACKEND": "memory",
        "REDIS_URL": None,
        "DOCUMENT_MAX_CONCURRENT_JOBS": 1,
        "DOCUMENT_MAX_QUEUED_JOBS": 4,
        "DOCUMENT_STALE_JOB_SECONDS": 60,
        "DOCUMENT_MAX_PROCESSING_ATTEMPTS": 3,
        "DOCUMENT_OCR_TIMEOUT_SECONDS": 15.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _make_file_sqlite_db(db_path):
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine, sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _seed_stale_uploaded_doc(db) -> uuid.UUID:
    user = User(
        full_name="Lifespan Tester",
        email=f"life-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.flush()
    old = datetime.now(timezone.utc) - timedelta(minutes=10)
    doc = Document(
        user_id=user.id,
        original_filename="exhibit.pdf",
        content_type="application/pdf",
        file_extension=".pdf",
        size_bytes=512,
        sha256_checksum="a" * 64,
        storage_backend="local",
        storage_key=f"objects/aa/bb/{uuid.uuid4().hex}_{uuid.uuid4().hex}.enc",
        is_encrypted=True,
        encryption_algorithm="AES-256-GCM",
        encryption_key_version="v1",
        file_encryption_nonce="AAAAAAAAAAAAAAAA",
        processing_status="uploaded",
        processing_attempts=0,
        created_at=old,
        updated_at=old,
    )
    db.add(doc)
    db.commit()
    return doc.id


def test_worker_starts_and_shuts_down_with_lifespan_and_existing_resources_preserved():
    worker = _RecordingWorker()
    application = create_app(_test_settings(), document_worker=worker)

    assert application.state.document_worker is worker
    assert application.state.document_worker_lifespan_active is False
    assert application.state.redis_lifespan_active is False

    with TestClient(application) as client:
        assert worker.startup_calls == 1
        assert worker.shutdown_calls == 0
        assert worker.is_running() is True
        assert application.state.document_worker_lifespan_active is True
        assert application.state.redis_lifespan_active is True

        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "healthy"

    assert worker.shutdown_calls == 1
    assert worker.is_running() is False
    assert application.state.document_worker_lifespan_active is False
    assert application.state.redis_lifespan_active is False


def test_default_app_without_processor_leaves_worker_disabled():
    application = create_app(_test_settings())
    assert application.state.document_worker is None

    with TestClient(application) as client:
        assert application.state.document_worker_lifespan_active is False
        assert application.state.redis_lifespan_active is True
        assert client.get("/api/v1/health").status_code == 200

    assert application.state.redis_lifespan_active is False


def test_create_app_rejects_both_worker_and_processor_and_non_pg_default_lock():
    with pytest.raises(ValueError, match="at most one"):
        create_app(
            _test_settings(),
            document_worker=_RecordingWorker(),
            document_processor=_NoopProcessor(),
        )

    # Without an injected leadership double, SQLite DATABASE_URL must fail fast.
    with pytest.raises(ValueError, match="PostgreSQL"):
        create_app(
            _test_settings(DATABASE_URL="sqlite:///:memory:"),
            document_processor=_NoopProcessor(),
        )


def test_duplicate_startup_while_active_is_skipped():
    worker = _RecordingWorker()
    application = create_app(_test_settings(), document_worker=worker)

    async def _run():
        async with application.router.lifespan_context(application):
            assert worker.startup_calls == 1
            assert application.state.document_worker_lifespan_active is True
            async with application.router.lifespan_context(application):
                assert worker.startup_calls == 1
                assert worker.shutdown_calls == 0
            # Inner duplicate entry must not have shut down the owning worker.
            assert worker.shutdown_calls == 0
        assert worker.shutdown_calls == 1
        assert application.state.document_worker_lifespan_active is False

    asyncio.run(_run())


def test_worker_startup_failure_propagates_and_cleans_up_worker_and_redis(monkeypatch):
    events: list[str] = []
    worker = _RecordingWorker(
        fail_startup=RuntimeError("worker startup boom"),
        events=events,
    )
    redis_settings = _test_settings(
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="redis://localhost:6379/0",
    )
    application = create_app(redis_settings, document_worker=worker)
    redis_manager = application.state.redis_client_manager
    rate_limit_store = application.state.rate_limit_store

    async def _fake_redis_startup(*, verify_ping: bool = True):
        events.append("redis:startup")

    async def _fake_redis_close():
        events.append("redis:close")

    monkeypatch.setattr(redis_manager, "startup", _fake_redis_startup)
    monkeypatch.setattr(rate_limit_store, "close", _fake_redis_close)

    with pytest.raises(RuntimeError, match="worker startup boom"):
        with TestClient(application):
            pytest.fail("Lifespan should not yield after worker startup failure")

    assert events == ["redis:startup", "worker:startup", "worker:shutdown", "redis:close"]
    assert application.state.document_worker_lifespan_active is False
    assert application.state.redis_lifespan_active is False


def test_partial_startup_failure_with_real_worker_v2_restores_docs_and_releases_lock(
    tmp_path, monkeypatch
):
    engine, SessionLocal = _make_file_sqlite_db(tmp_path / "lifespan_partial.db")
    lock = _FakeLeaderLock()
    try:
        with SessionLocal() as db:
            doc_id = _seed_stale_uploaded_doc(db)

        application = create_app(
            _test_settings(),
            document_processor=_NoopProcessor(),
            document_worker_leadership=lock,
            document_session_factory=SessionLocal,
        )
        worker = application.state.document_worker
        assert isinstance(worker, DocumentWorkerV2)

        def _boom(*_args, **_kwargs):
            raise RuntimeError("recovery exploded during app startup")

        monkeypatch.setattr(worker_v2, "recover_stale_jobs_per_document", _boom)

        with pytest.raises(RuntimeError, match="recovery exploded during app startup"):
            with TestClient(application):
                pytest.fail("Lifespan must propagate worker startup error")

        assert worker.is_leader() is False
        assert worker.is_running() is False
        assert lock.owned is False
        assert lock.release_calls >= 1
        assert application.state.document_worker_lifespan_active is False

        with SessionLocal() as db_after:
            row = db_after.get(Document, doc_id)
            assert row is not None
            assert row.processing_status == "uploaded"
    finally:
        engine.dispose()


def test_shutdown_runs_on_app_exception_and_when_worker_shutdown_fails(monkeypatch):
    events: list[str] = []
    worker = _RecordingWorker(
        fail_shutdown=RuntimeError("shutdown boom"),
        events=events,
    )
    redis_settings = _test_settings(
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="redis://localhost:6379/0",
    )
    application = create_app(redis_settings, document_worker=worker)
    redis_manager = application.state.redis_client_manager
    rate_limit_store = application.state.rate_limit_store

    async def _fake_redis_startup(*, verify_ping: bool = True):
        events.append("redis:startup")

    async def _fake_redis_close():
        events.append("redis:close")

    monkeypatch.setattr(redis_manager, "startup", _fake_redis_startup)
    monkeypatch.setattr(rate_limit_store, "close", _fake_redis_close)

    async def _run():
        with pytest.raises(RuntimeError, match="request body boom"):
            async with application.router.lifespan_context(application):
                raise RuntimeError("request body boom")

    asyncio.run(_run())

    assert events == ["redis:startup", "worker:startup", "worker:shutdown", "redis:close"]
    assert application.state.document_worker_lifespan_active is False
    assert application.state.redis_lifespan_active is False


def test_two_app_instances_do_not_share_worker_state(tmp_path):
    engine, SessionLocal = _make_file_sqlite_db(tmp_path / "lifespan_multi.db")
    shared = {"held": False}
    lock1 = _FakeLeaderLock(shared_state=shared)
    lock2 = _FakeLeaderLock(shared_state=shared)
    try:
        app1 = create_app(
            _test_settings(DOCUMENT_MAX_CONCURRENT_JOBS=1, DOCUMENT_MAX_QUEUED_JOBS=8),
            document_processor=_NoopProcessor(),
            document_worker_leadership=lock1,
            document_session_factory=SessionLocal,
        )
        app2 = create_app(
            _test_settings(DOCUMENT_MAX_CONCURRENT_JOBS=2, DOCUMENT_MAX_QUEUED_JOBS=16),
            document_processor=_NoopProcessor(),
            document_worker_leadership=lock2,
            document_session_factory=SessionLocal,
        )
        w1 = app1.state.document_worker
        w2 = app2.state.document_worker
        assert isinstance(w1, DocumentWorkerV2)
        assert isinstance(w2, DocumentWorkerV2)
        assert w1 is not w2
        assert w1._max_concurrent_jobs == 1
        assert w2._max_concurrent_jobs == 2
        assert w1._max_queued_jobs == 8
        assert w2._max_queued_jobs == 16

        with TestClient(app1):
            assert w1.is_leader() is True
            assert w1.is_running() is True
            with TestClient(app2):
                # Single-leader election preserved across independent app instances.
                assert w2.is_leader() is False
                assert w2.is_running() is False
                assert app2.state.document_worker_lifespan_active is True

        assert w1.is_running() is False
        assert w1.is_leader() is False
        assert lock1.release_calls == 1
        assert app1.state.document_worker_lifespan_active is False
        assert app2.state.document_worker_lifespan_active is False
    finally:
        engine.dispose()
