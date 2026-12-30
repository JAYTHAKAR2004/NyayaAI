"""Focused offline and gated PostgreSQL tests for M2-04 Unit 2A-4 DocumentWorkerV2."""

from __future__ import annotations

import asyncio
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
import logging
import os
import threading
import time
import uuid

import pytest
from sqlalchemy import create_engine, delete, event, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import hash_password
from app.db.base import Base
import app.models  # noqa: F401
from app.models.document import Document
from app.models.user import User
from app.services import document_worker_v2 as worker_v2
from app.services.document_worker import (
    DocumentWorkerProtocol,
    claim_document_job,
    complete_document_job,
)
from app.services.document_worker_v2 import (
    ClaimedDocumentJob,
    DOCUMENT_WORKER_LEADER_LOCK_ID,
    DocumentJobResult,
    DocumentWorkerV2,
    PostgresAdvisoryLeaderLock,
    claim_document_job_snapshot,
    recover_one_stale_job,
    recover_stale_jobs_per_document,
    scan_stale_uploaded_documents,
)


class _FakeLeaderLock:
    def __init__(self, *, can_acquire: bool = True, shared_state: dict[str, bool] | None = None):
        self.can_acquire = can_acquire
        self.shared_state = shared_state if shared_state is not None else {"held": False}
        self.owned = False
        self.release_calls = 0

    def try_acquire(self) -> bool:
        if not self.can_acquire or self.shared_state["held"]:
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


def _make_sqlite_db(db_path=None):
    if db_path is None:
        engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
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


def _seed_user(db) -> User:
    user = User(
        full_name="Worker V2 Tester",
        email=f"w2-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


def _seed_doc(
    db,
    user_id: uuid.UUID,
    *,
    status: str = "uploaded",
    attempts: int = 0,
    key_version: str = "v1",
    started_at: datetime | None = None,
    updated_at: datetime | None = None,
    created_at: datetime | None = None,
) -> Document:
    now = datetime.now(timezone.utc)
    doc = Document(
        user_id=user_id,
        original_filename="secret_exhibit.pdf",
        content_type="application/pdf",
        file_extension=".pdf",
        size_bytes=2048,
        sha256_checksum="b" * 64,
        storage_backend="local",
        storage_key=f"objects/aa/bb/{uuid.uuid4().hex}_{uuid.uuid4().hex}.enc",
        is_encrypted=True,
        encryption_algorithm="AES-256-GCM",
        encryption_key_version=key_version,
        file_encryption_nonce="AAAAAAAAAAAAAAAA",
        processing_status=status,
        processing_attempts=attempts,
        processing_started_at=started_at,
        created_at=created_at or now,
        updated_at=updated_at or now,
    )
    db.add(doc)
    db.flush()
    return doc


def test_frozen_claim_snapshot_validation_and_redaction():
    snap = ClaimedDocumentJob(
        document_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        complaint_id=None,
        expected_attempt=1,
        claimed_status="processing",
        encryption_key_version="v2",
        storage_key="objects/aa/bb/sensitive_key.enc",
        file_encryption_nonce="SECRET_NONCE_123",
        sha256_checksum="c" * 64,
        size_bytes=1234,
        content_type="application/pdf",
        file_extension=".pdf",
    )
    with pytest.raises(FrozenInstanceError):
        snap.expected_attempt = 2  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        snap.encryption_key_version = "v1"  # type: ignore[misc]

    rendered = repr(snap)
    assert "sensitive_key.enc" not in rendered
    assert "SECRET_NONCE_123" not in rendered
    assert ("c" * 64) not in rendered

    with pytest.raises(ValueError):
        ClaimedDocumentJob(
            document_id=snap.document_id,
            user_id=snap.user_id,
            complaint_id=None,
            expected_attempt=0,
            claimed_status="processing",
            encryption_key_version="v1",
            storage_key="objects/aa/bb/k.enc",
            file_encryption_nonce="AAAAAAAAAAAAAAAA",
            sha256_checksum="d" * 64,
            size_bytes=10,
            content_type="application/pdf",
            file_extension=".pdf",
        )


def test_atomic_claim_snapshot_attempt_fencing_and_stale_worker_protection():
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="uploaded", attempts=0, key_version="v1")
            db.commit()
            doc_id = doc.id

        # First claim succeeds and returns exact immutable snapshot.
        with SessionLocal() as db1:
            snap1 = claim_document_job_snapshot(db1, doc_id, max_attempts=3)
            assert snap1 is not None
            assert snap1.expected_attempt == 1
            assert snap1.claimed_status == "processing"
            assert snap1.encryption_key_version == "v1"

        # Second claim while processing fails atomically.
        with SessionLocal() as db2:
            assert claim_document_job_snapshot(db2, doc_id, max_attempts=3) is None

        # Simulate stale recovery + newer attempt 2 claiming row with rotated key v2.
        stale_now = datetime.now(timezone.utc) + timedelta(minutes=10)
        outcome = recover_one_stale_job(
            SessionLocal,
            stale_after_seconds=300,
            max_attempts=3,
            now=stale_now,
        )
        assert outcome is not None and outcome.action == "requeued"

        with SessionLocal() as db_rot:
            row = db_rot.get(Document, doc_id)
            assert row is not None
            row.encryption_key_version = "v2"
            db_rot.commit()

        with SessionLocal() as db3:
            snap2 = claim_document_job_snapshot(db3, doc_id, max_attempts=3, now=stale_now)
            assert snap2 is not None
            assert snap2.expected_attempt == 2
            assert snap2.encryption_key_version == "v2"

        # Stale worker holding snap1 (attempt 1) cannot complete or fail attempt 2.
        with SessionLocal() as db_stale:
            assert (
                complete_document_job(
                    db_stale,
                    doc_id,
                    expected_attempt=snap1.expected_attempt,
                    extraction_method="pymupdf_text",
                    encryption_key_version=snap1.encryption_key_version,
                )
                is False
            )
            worker = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=lambda *_a: None,  # type: ignore[arg-type]
                leadership=_FakeLeaderLock(),
            )
            assert (
                worker._mark_failed_sync(doc_id, snap1.expected_attempt, "stale fail") is False
            )

        with SessionLocal() as db_check:
            after = db_check.get(Document, doc_id)
            assert after is not None
            assert after.processing_status == "processing"
            assert after.processing_attempts == 2
            assert after.encryption_key_version == "v2"
    finally:
        engine.dispose()


def test_per_document_recovery_and_never_calls_phase1_recover_stale_jobs(monkeypatch):
    import app.services.document_worker as phase1_worker

    def _forbidden_multi_row_recovery(*_args, **_kwargs):
        raise AssertionError("Phase 2 worker must never invoke Phase 1 recover_stale_jobs()")

    monkeypatch.setattr(phase1_worker, "recover_stale_jobs", _forbidden_multi_row_recovery)

    engine, SessionLocal = _make_sqlite_db()
    try:
        base_time = datetime.now(timezone.utc) - timedelta(minutes=20)
        fresh_time = datetime.now(timezone.utc) - timedelta(seconds=10)
        with SessionLocal() as db:
            user = _seed_user(db)
            d_requeue = _seed_doc(
                db, user.id, status="processing", attempts=1, started_at=base_time, created_at=base_time
            )
            d_fail = _seed_doc(
                db, user.id, status="processing", attempts=3, started_at=base_time, created_at=base_time
            )
            d_active = _seed_doc(
                db, user.id, status="processing", attempts=1, started_at=fresh_time, created_at=fresh_time
            )
            d_uploaded_stale = _seed_doc(
                db, user.id, status="uploaded", attempts=0, updated_at=base_time, created_at=base_time
            )
            db.commit()
            ids = (d_requeue.id, d_fail.id, d_active.id, d_uploaded_stale.id)

        outcomes = recover_stale_jobs_per_document(
            SessionLocal,
            stale_after_seconds=300,
            max_attempts=3,
            max_batch=10,
        )
        by_id = {o.document_id: o.action for o in outcomes}
        assert by_id == {ids[0]: "requeued", ids[1]: "failed"}

        with SessionLocal() as db:
            assert db.get(Document, ids[0]).processing_status == "uploaded"  # type: ignore[union-attr]
            assert db.get(Document, ids[1]).processing_status == "failed"  # type: ignore[union-attr]
            assert db.get(Document, ids[2]).processing_status == "processing"  # type: ignore[union-attr]
            stale_uploaded = scan_stale_uploaded_documents(
                db, stale_after_seconds=300, max_attempts=3, limit=10
            )
            # ids[0] was just requeued (updated_at ~= now), so it is not yet stale.
            assert ids[0] not in stale_uploaded
            assert ids[3] in stale_uploaded
            assert ids[1] not in stale_uploaded
            assert ids[2] not in stale_uploaded

            future_stale_uploaded = scan_stale_uploaded_documents(
                db,
                stale_after_seconds=300,
                max_attempts=3,
                limit=10,
                now=datetime.now(timezone.utc) + timedelta(seconds=301),
            )
            assert ids[0] in future_stale_uploaded
            assert ids[3] in future_stale_uploaded
            assert ids[1] not in future_stale_uploaded
            assert ids[2] not in future_stale_uploaded
    finally:
        engine.dispose()


def test_processor_exception_invalid_result_and_key_version_mismatch_use_fresh_session(
    tmp_path, caplog
):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_errors.db")
    caplog.set_level(logging.WARNING)
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            d_err = _seed_doc(db, user.id, status="uploaded")
            d_bad_key = _seed_doc(db, user.id, status="uploaded", key_version="v2")
            d_bad_type = _seed_doc(db, user.id, status="uploaded")
            db.commit()
            err_id, bad_key_id, bad_type_id = d_err.id, d_bad_key.id, d_bad_type.id

        class _Proc:
            def process_claimed_job(self, job: ClaimedDocumentJob, _cancel: threading.Event):
                if job.document_id == err_id:
                    raise RuntimeError("SECRET_PLAINTEXT_MUST_NOT_LEAK")
                if job.document_id == bad_key_id:
                    return DocumentJobResult(
                        extraction_method="pymupdf_text",
                        encryption_key_version="v1",  # stale mismatch against v2!
                    )
                return {"not": "a DocumentJobResult"}  # type: ignore[return-value]

        async def _run():
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=_Proc(),
                leadership=_FakeLeaderLock(),
                max_concurrent_jobs=1,
            )
            assert isinstance(w, DocumentWorkerProtocol)
            await w.startup()
            for did in (err_id, bad_key_id, bad_type_id):
                assert await w.enqueue(did) is True
            for _ in range(150):
                if w.pending_count() == 0:
                    break
                await asyncio.sleep(0.02)
            assert w.pending_count() == 0
            await w.shutdown(timeout_seconds=2.0)

        asyncio.run(_run())

        with SessionLocal() as db:
            for did in (err_id, bad_key_id, bad_type_id):
                row = db.get(Document, did)
                assert row is not None
                assert row.processing_status == "failed"
            assert db.get(Document, bad_key_id).encryption_key_version == "v2"  # type: ignore[union-attr]
            assert "SECRET_PLAINTEXT" not in (db.get(Document, err_id).processing_error or "")  # type: ignore[union-attr]

        assert "SECRET_PLAINTEXT_MUST_NOT_LEAK" not in caplog.text
    finally:
        engine.dispose()


def test_cancellation_holds_semaphore_until_executor_thread_finishes_on_event_loop(tmp_path):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_cancel.db")
    entered = threading.Event()
    release_thread = threading.Event()
    thread_exited = threading.Event()

    class _BlockingProc:
        def process_claimed_job(self, job: ClaimedDocumentJob, cancel_event: threading.Event):
            entered.set()
            release_thread.wait(timeout=5.0)
            thread_exited.set()
            return DocumentJobResult(extraction_method="pymupdf_text")

    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="queued")
            db.commit()
            doc_id = doc.id

        async def _run():
            lock = _FakeLeaderLock()
            assert lock.try_acquire() is True
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=_BlockingProc(),
                leadership=lock,
                max_concurrent_jobs=1,
            )
            w._leader = True
            w._running = True
            w._accepting = True
            w._exec_sem = asyncio.Semaphore(1)
            w._queue = asyncio.Queue(maxsize=4)

            task = asyncio.create_task(w._execute_job(doc_id))
            deadline = time.monotonic() + 2.0
            while not entered.is_set():
                assert time.monotonic() < deadline, "Worker thread did not enter processor"
                await asyncio.sleep(0.01)

            # Cancel coroutine while thread is still blocked!
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

            # Semaphore MUST still be held (value == 0) while thread is running,
            # and re-enqueueing the same active document MUST be rejected.
            assert w._exec_sem._value == 0
            assert not thread_exited.is_set()
            assert await w.enqueue(doc_id) is False

            # Let thread finish; event-loop done_callback must release semaphore.
            release_thread.set()
            for _ in range(200):
                if w._exec_sem._value == 1:
                    break
                await asyncio.sleep(0.01)

            assert thread_exited.is_set()
            assert w._exec_sem._value == 1
            assert w.pending_count() == 0
            await w.shutdown(timeout_seconds=1.0)

        asyncio.run(_run())

        with SessionLocal() as db:
            row = db.get(Document, doc_id)
            assert row is not None
            assert row.processing_status == "uploaded"
    finally:
        release_thread.set()
        engine.dispose()


def test_timeout_and_shutdown_with_active_thread_keep_semaphore_and_redact_result(tmp_path):
    res = DocumentJobResult(
        extraction_method="pymupdf_text",
        page_count=2,
        ocr_applied=False,
        extracted_text_encrypted="SUPER_SECRET_CIPHERTEXT_BLOB",
        text_encryption_nonce="SECRET_TEXT_NONCE",
        encryption_key_version="v1",
    )
    rendered = repr(res)
    assert "SUPER_SECRET_CIPHERTEXT_BLOB" not in rendered
    assert "SECRET_TEXT_NONCE" not in rendered
    assert "has_text=True" in rendered

    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_timeout.db")
    entered = threading.Event()
    release_thread = threading.Event()
    saw_cancel = threading.Event()

    class _SlowProc:
        def process_claimed_job(self, job: ClaimedDocumentJob, cancel_event: threading.Event):
            entered.set()
            if cancel_event.wait(timeout=5.0):
                saw_cancel.set()
            release_thread.wait(timeout=5.0)
            return DocumentJobResult(extraction_method="pymupdf_text")

    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="uploaded")
            db.commit()
            doc_id = doc.id

        async def _run():
            lock = _FakeLeaderLock()
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=_SlowProc(),
                leadership=lock,
                max_concurrent_jobs=1,
                job_timeout_seconds=0.1,
            )
            await w.startup()
            assert await w.enqueue(doc_id) is True

            deadline = time.monotonic() + 2.0
            while not entered.is_set():
                assert time.monotonic() < deadline, "Worker thread did not start"
                await asyncio.sleep(0.01)

            deadline = time.monotonic() + 2.0
            while not saw_cancel.is_set():
                assert time.monotonic() < deadline, "Timeout did not signal cooperative cancel"
                await asyncio.sleep(0.01)

            assert w._exec_sem is not None
            assert w._exec_sem._value == 0

            # Shutdown while thread is still blocked must exit cleanly and release leadership.
            await w.shutdown(timeout_seconds=0.1)
            assert w.is_running() is False
            assert w.is_leader() is False
            assert lock.release_calls >= 1

            # Late thread exit must not raise even after shutdown cleared self._exec_sem.
            release_thread.set()
            await asyncio.sleep(0.1)

        asyncio.run(_run())

        with SessionLocal() as db:
            row = db.get(Document, doc_id)
            assert row is not None
            assert row.processing_status == "failed"
            assert "timed out" in (row.processing_error or "").lower()
    finally:
        release_thread.set()
        engine.dispose()


def test_leadership_exclusivity_loss_stops_claims_and_rejects_sqlite_advisory_lock(tmp_path):
    with pytest.raises(ValueError):
        PostgresAdvisoryLeaderLock("sqlite://")

    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_leader.db")
    shared = {"held": False}
    lock1 = _FakeLeaderLock(shared_state=shared)
    lock2 = _FakeLeaderLock(shared_state=shared)

    class _NoopProc:
        def process_claimed_job(self, job: ClaimedDocumentJob, _cancel: threading.Event):
            return DocumentJobResult(extraction_method="pymupdf_text")

    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="uploaded")
            db.commit()
            doc_id = doc.id

        async def _run():
            w1 = DocumentWorkerV2(
                session_factory=SessionLocal, processor=_NoopProc(), leadership=lock1
            )
            w2 = DocumentWorkerV2(
                session_factory=SessionLocal, processor=_NoopProc(), leadership=lock2
            )
            await w1.startup()
            await w2.startup()
            assert w1.is_leader() is True
            assert w2.is_leader() is False
            assert w2.is_running() is False
            assert await w2.enqueue(doc_id) is False

            # Simulate connection loss on w1 -> stops further claims & allows w2 after release.
            shared["held"] = False
            assert await w1.enqueue(doc_id) is False
            assert w1.is_leader() is False
            await w1.shutdown()

            await w2.startup()
            assert w2.is_leader() is True
            await w2.shutdown()
            assert lock1.release_calls >= 1
            assert lock2.release_calls >= 1

        asyncio.run(_run())
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# Real PostgreSQL integration tests (skipped cleanly when TEST_DATABASE_URL is unset)
# ---------------------------------------------------------------------------

_PG_TEST_URL = os.environ.get("TEST_DATABASE_URL", "")
_pg_only = pytest.mark.skipif(
    not _PG_TEST_URL.startswith("postgresql"),
    reason="TEST_DATABASE_URL PostgreSQL instance unavailable; PG concurrency semantics NOT verified.",
)


@_pg_only
def test_postgres_advisory_leader_lock_mutual_exclusion():
    lock_id = DOCUMENT_WORKER_LEADER_LOCK_ID
    l1 = PostgresAdvisoryLeaderLock(_PG_TEST_URL, lock_id=lock_id)
    l2 = PostgresAdvisoryLeaderLock(_PG_TEST_URL, lock_id=lock_id)
    try:
        assert l1.try_acquire() is True
        assert l1.verify_held() is True
        assert l2.try_acquire() is False
        l1.release()
        assert l2.try_acquire() is True
        assert l2.verify_held() is True
    finally:
        l1.release()
        l2.release()


def test_od21_expected_key_version_cas_blocks_stale_completion_and_validates():
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="uploaded", attempts=0, key_version="v1")
            db.commit()
            doc_id = doc.id

        with SessionLocal() as db_claim:
            snap = claim_document_job_snapshot(db_claim, doc_id, max_attempts=3)
            assert snap is not None
            assert snap.expected_attempt == 1
            assert snap.encryption_key_version == "v1"

        # Validation checks on invalid expected_key_version inputs.
        with SessionLocal() as db_val:
            with pytest.raises(ValueError):
                complete_document_job(
                    db_val,
                    doc_id,
                    expected_attempt=1,
                    expected_key_version="",
                )
            with pytest.raises(ValueError):
                complete_document_job(
                    db_val,
                    doc_id,
                    expected_attempt=1,
                    encryption_key_version="v1",
                    expected_key_version="v2",
                )

        # Simulate concurrent rotation to v2 while row is still processing at attempt 1.
        with SessionLocal() as db_rot:
            row = db_rot.get(Document, doc_id)
            assert row is not None
            row.encryption_key_version = "v2"
            row.storage_key = f"objects/11/22/{uuid.uuid4().hex}_{uuid.uuid4().hex}.enc"
            row.file_encryption_nonce = "ROTATED_NONCE_V2"
            rotated_key = row.storage_key
            db_rot.commit()

        # Direct complete_document_job with expected_key_version='v1' MUST fail & rollback
        # whether encryption_key_version is 'v1' or None.
        with SessionLocal() as db_stale:
            assert (
                complete_document_job(
                    db_stale,
                    doc_id,
                    expected_attempt=1,
                    extraction_method="pymupdf_text",
                    extracted_text_encrypted="STALE_V1_TEXT",
                    text_encryption_nonce="STALE_NONCE_V1",
                    encryption_key_version="v1",
                    expected_key_version="v1",
                )
                is False
            )
            assert (
                complete_document_job(
                    db_stale,
                    doc_id,
                    expected_attempt=1,
                    extraction_method="pymupdf_text",
                    extracted_text_encrypted="STALE_V1_TEXT",
                    text_encryption_nonce="STALE_NONCE_V1",
                    encryption_key_version=None,
                    expected_key_version="v1",
                )
                is False
            )

        # DocumentWorkerV2._complete_job_sync must also reject stale completion cleanly.
        worker = DocumentWorkerV2(
            session_factory=SessionLocal,
            processor=lambda *_a: None,  # type: ignore[arg-type]
            leadership=_FakeLeaderLock(),
        )
        assert (
            worker._complete_job_sync(
                snap,
                DocumentJobResult(
                    extraction_method="pymupdf_text",
                    extracted_text_encrypted="STALE_V1_TEXT",
                    text_encryption_nonce="STALE_NONCE_V1",
                    encryption_key_version="v1",
                ),
            )
            is False
        )

        # Verify rotated metadata was completely untouched.
        with SessionLocal() as db_check:
            after = db_check.get(Document, doc_id)
            assert after is not None
            assert after.processing_status == "processing"
            assert after.processing_attempts == 1
            assert after.encryption_key_version == "v2"
            assert after.storage_key == rotated_key
            assert after.file_encryption_nonce == "ROTATED_NONCE_V2"
            assert after.extracted_text_encrypted is None
            assert after.text_encryption_nonce is None

        # Matching expected_key_version='v2' succeeds atomically.
        with SessionLocal() as db_ok:
            assert (
                complete_document_job(
                    db_ok,
                    doc_id,
                    expected_attempt=1,
                    extraction_method="pymupdf_text",
                    extracted_text_encrypted="VALID_V2_TEXT",
                    text_encryption_nonce="VALID_NONCE_V2",
                    encryption_key_version="v2",
                    expected_key_version="v2",
                )
                is True
            )
    finally:
        engine.dispose()


def test_startup_recovery_failure_releases_leadership_and_allows_retry(monkeypatch):
    engine, SessionLocal = _make_sqlite_db()
    lock = _FakeLeaderLock()
    calls = {"n": 0}
    real_recover = worker_v2.recover_stale_jobs_per_document

    def _flaky_recover(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient recovery db outage")
        return real_recover(*args, **kwargs)

    monkeypatch.setattr(worker_v2, "recover_stale_jobs_per_document", _flaky_recover)

    class _NoopProc:
        def process_claimed_job(self, job: ClaimedDocumentJob, _cancel: threading.Event):
            return DocumentJobResult(extraction_method="pymupdf_text")

    try:
        async def _run():
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=_NoopProc(),
                leadership=lock,
            )
            with pytest.raises(RuntimeError, match="transient recovery db outage"):
                await w.startup()

            assert w.is_leader() is False
            assert w.is_running() is False
            assert lock.owned is False
            assert lock.release_calls == 1

            # Retry startup succeeds cleanly once DB recovers.
            await w.startup()
            assert w.is_leader() is True
            assert w.is_running() is True
            await w.shutdown()
            assert lock.release_calls == 2

        asyncio.run(_run())
    finally:
        engine.dispose()


def test_cancel_while_waiting_on_semaphore_releases_claimed_document(tmp_path):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_sem_cancel.db")
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="queued")
            db.commit()
            doc_id = doc.id

        async def _run():
            lock = _FakeLeaderLock()
            assert lock.try_acquire() is True
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=lambda *_a: None,  # type: ignore[arg-type]
                leadership=lock,
                max_concurrent_jobs=1,
            )
            w._leader = True
            w._running = True
            w._accepting = True
            # Exhaust semaphore to simulate a lingering blocked OS thread.
            w._exec_sem = asyncio.Semaphore(0)
            w._queue = asyncio.Queue(maxsize=4)
            w._pending_ids.add(doc_id)

            task = asyncio.create_task(w._execute_job(doc_id))
            deadline = time.monotonic() + 2.0
            while True:
                with SessionLocal() as db_poll:
                    row = db_poll.get(Document, doc_id)
                    if row is not None and row.processing_status == "processing":
                        break
                assert time.monotonic() < deadline, "Job was not claimed before semaphore wait"
                await asyncio.sleep(0.01)

            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

            assert doc_id not in w._pending_ids
            w._leader = False
            w._running = False
            w._accepting = False
            lock.release()

        asyncio.run(_run())

        with SessionLocal() as db:
            row = db.get(Document, doc_id)
            assert row is not None
            assert row.processing_status == "uploaded"
            assert row.processing_attempts == 1
    finally:
        engine.dispose()


def test_startup_failure_after_partial_enqueue_restores_queued_docs_and_releases_lock(
    tmp_path, monkeypatch
):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_partial_startup.db")
    lock = _FakeLeaderLock()
    try:
        stale_ts = datetime.now(timezone.utc) - timedelta(minutes=20)
        with SessionLocal() as db:
            user = _seed_user(db)
            d1 = _seed_doc(db, user.id, status="uploaded", updated_at=stale_ts, created_at=stale_ts)
            d2 = _seed_doc(
                db,
                user.id,
                status="uploaded",
                updated_at=stale_ts + timedelta(seconds=1),
                created_at=stale_ts + timedelta(seconds=1),
            )
            d3 = _seed_doc(
                db,
                user.id,
                status="uploaded",
                updated_at=stale_ts + timedelta(seconds=2),
                created_at=stale_ts + timedelta(seconds=2),
            )
            db.commit()
            doc_ids = (d1.id, d2.id, d3.id)

        async def _run():
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=lambda *_a: None,  # type: ignore[arg-type]
                leadership=lock,
                max_concurrent_jobs=1,
            )

            # Hold the spawned worker task idle so d1 & d2 remain in self._queue as 'queued'
            # when the 3rd enqueue fails deterministically.
            parked = asyncio.Event()
            captured_tasks: list[asyncio.Task[None]] = []

            async def _parked_loop():
                current = asyncio.current_task()
                if current is not None:
                    captured_tasks.append(current)
                await parked.wait()

            monkeypatch.setattr(w, "_worker_loop", _parked_loop)

            real_enqueue = w.enqueue
            calls = {"n": 0}

            async def _fail_on_third(doc_id: uuid.UUID) -> bool:
                calls["n"] += 1
                if calls["n"] == 3:
                    # Confirm first two docs are genuinely queued in DB and in memory queue.
                    assert w.pending_count() == 2
                    with SessionLocal() as db_mid:
                        assert db_mid.get(Document, doc_ids[0]).processing_status == "queued"  # type: ignore[union-attr]
                        assert db_mid.get(Document, doc_ids[1]).processing_status == "queued"  # type: ignore[union-attr]
                    raise RuntimeError("injected enqueue outage")
                return await real_enqueue(doc_id)

            monkeypatch.setattr(w, "enqueue", _fail_on_third)

            with pytest.raises(RuntimeError, match="injected enqueue outage"):
                await w.startup()

            assert w.is_leader() is False
            assert w.is_running() is False
            assert w._accepting is False
            assert w._running is False
            assert w._leader is False
            assert w._queue is None
            assert w._exec_sem is None
            assert w._worker_tasks == []
            assert w.pending_count() == 0
            assert lock.owned is False
            assert lock.release_calls == 1
            assert len(captured_tasks) == 1
            assert captured_tasks[0].done() is True
            assert captured_tasks[0].cancelled() is True

        asyncio.run(_run())

        with SessionLocal() as db_after:
            for did in doc_ids:
                row = db_after.get(Document, did)
                assert row is not None
                assert row.processing_status == "uploaded"
                assert row.processing_attempts == 0
    finally:
        engine.dispose()


def test_executor_submission_failure_releases_claimed_doc_and_semaphore(tmp_path, monkeypatch):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "worker_v2_exec_fail.db")
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc = _seed_doc(db, user.id, status="queued", attempts=0, key_version="v1")
            db.commit()
            doc_id = doc.id

        async def _run():
            lock = _FakeLeaderLock()
            assert lock.try_acquire() is True
            w = DocumentWorkerV2(
                session_factory=SessionLocal,
                processor=lambda *_a: None,  # type: ignore[arg-type]
                leadership=lock,
                max_concurrent_jobs=1,
            )
            w._leader = True
            w._running = True
            w._accepting = True
            w._exec_sem = asyncio.Semaphore(1)
            w._queue = asyncio.Queue(maxsize=4)
            w._pending_ids.add(doc_id)

            loop = asyncio.get_running_loop()
            orig_run_in_executor = loop.run_in_executor

            def _reject_processor_submit(executor, func, *args):
                if getattr(func, "__self__", None) is w and getattr(func, "__name__", None) == "_run_processor_attempt_sync":
                    raise RuntimeError("executor rejected submission")
                return orig_run_in_executor(executor, func, *args)

            monkeypatch.setattr(loop, "run_in_executor", _reject_processor_submit)

            with pytest.raises(RuntimeError, match="executor rejected submission"):
                await w._execute_job(doc_id)

            assert w._exec_sem._value == 1
            assert doc_id not in w._pending_ids
            assert doc_id not in w._active_futures
            assert doc_id not in w._active_cancel_events
            lock.release()

        asyncio.run(_run())

        with SessionLocal() as db_after:
            row = db_after.get(Document, doc_id)
            assert row is not None
            assert row.processing_status == "uploaded"
            assert row.processing_attempts == 1
            assert row.processing_started_at is None
            # Stale completion attempt 1 must not transition a released 'uploaded' document.
            assert (
                complete_document_job(
                    db_after,
                    doc_id,
                    expected_attempt=1,
                    extraction_method="pymupdf_text",
                    expected_key_version="v1",
                )
                is False
            )
    finally:
        engine.dispose()


@_pg_only
def test_postgres_leadership_loss_via_terminated_backend():
    lock_id = DOCUMENT_WORKER_LEADER_LOCK_ID + 101
    l1 = PostgresAdvisoryLeaderLock(_PG_TEST_URL, lock_id=lock_id)
    l2 = PostgresAdvisoryLeaderLock(_PG_TEST_URL, lock_id=lock_id)
    admin_engine = create_engine(_PG_TEST_URL, isolation_level="AUTOCOMMIT")
    try:
        assert l1.try_acquire() is True
        assert l1.verify_held() is True
        assert l2.try_acquire() is False

        with admin_engine.connect() as conn:
            pid = conn.execute(
                text(
                    "SELECT pid FROM pg_locks "
                    "WHERE locktype = 'advisory' AND (classid::bigint << 32) | (objid::bigint & x'FFFFFFFF'::bigint) = :lid"
                ),
                {"lid": lock_id},
            ).scalar_one()
            conn.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})

        # l1 must detect connection death and fail closed; l2 can now acquire cleanly.
        assert l1.verify_held() is False
        assert l2.try_acquire() is True
        assert l2.verify_held() is True
        # Re-calling try_acquire on dead l1 must not steal or falsely return True.
        assert l1.try_acquire() is False
    finally:
        l1.release()
        l2.release()
        admin_engine.dispose()


@_pg_only
def test_postgres_concurrent_claim_and_skip_locked_recovery():
    engine = create_engine(_PG_TEST_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    created_user_id: uuid.UUID | None = None
    created_doc_ids: list[uuid.UUID] = []
    try:
        stale_ts = datetime.now(timezone.utc) - timedelta(minutes=20)
        with SessionLocal() as db:
            # Snapshot pre-existing active/stale rows so recovery checks remain isolated
            # even when executed against a shared or reused PostgreSQL database.
            preexisting_ids = frozenset(
                db.scalars(
                    select(Document.id).where(
                        Document.processing_status.in_(("processing", "queued"))
                    )
                ).all()
            )
            user = _seed_user(db)
            created_user_id = user.id
            doc_claim = _seed_doc(db, user.id, status="uploaded")
            doc_stale_1 = _seed_doc(
                db, user.id, status="processing", attempts=1, started_at=stale_ts, created_at=stale_ts
            )
            doc_stale_2 = _seed_doc(
                db,
                user.id,
                status="processing",
                attempts=1,
                started_at=stale_ts,
                created_at=stale_ts + timedelta(seconds=1),
            )
            created_doc_ids = [doc_claim.id, doc_stale_1.id, doc_stale_2.id]
            db.commit()
            claim_id, s1_id, s2_id = doc_claim.id, doc_stale_1.id, doc_stale_2.id

        # 1. Concurrent atomic claim with independent sessions + barrier.
        barrier = threading.Barrier(2)
        results: list[ClaimedDocumentJob | None] = []

        def _worker():
            with SessionLocal() as db:
                barrier.wait(timeout=5.0)
                results.append(claim_document_job_snapshot(db, claim_id, max_attempts=3))

        t1 = threading.Thread(target=_worker)
        t2 = threading.Thread(target=_worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        winners = [r for r in results if r is not None]
        assert len(winners) == 1
        assert winners[0].expected_attempt == 1

        # 2. Real FOR UPDATE SKIP LOCKED: session 1 locks doc_stale_1; session 2 skips it
        #    immediately (and ignores any pre-existing rows) to recover doc_stale_2.
        with SessionLocal() as holder:
            holder.execute(
                select(Document.id).where(Document.id == s1_id).with_for_update()
            ).one()
            start = time.monotonic()
            outcome = recover_one_stale_job(
                SessionLocal,
                stale_after_seconds=300,
                max_attempts=3,
                exclude_ids=preexisting_ids,
            )
            elapsed = time.monotonic() - start
            assert outcome is not None
            assert outcome.document_id == s2_id
            assert outcome.action == "requeued"
            assert elapsed < 2.0
            holder.rollback()

        with SessionLocal() as db_verify:
            assert db_verify.get(Document, s1_id).processing_status == "processing"  # type: ignore[union-attr]
            assert db_verify.get(Document, s2_id).processing_status == "uploaded"  # type: ignore[union-attr]
    finally:
        if created_doc_ids or created_user_id is not None:
            with SessionLocal() as db_cleanup:
                try:
                    if created_doc_ids:
                        db_cleanup.execute(
                            delete(Document).where(Document.id.in_(created_doc_ids))
                        )
                    if created_user_id is not None:
                        db_cleanup.execute(delete(User).where(User.id == created_user_id))
                    db_cleanup.commit()
                except Exception:
                    db_cleanup.rollback()
                    raise
        engine.dispose()


@_pg_only
def test_postgres_skip_locked_recovery_ignores_preexisting_stale_rows():
    """Regression test: exclude_ids isolates recovery tests from older stale rows."""
    engine = create_engine(_PG_TEST_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    created_user_id: uuid.UUID | None = None
    created_doc_ids: list[uuid.UUID] = []
    try:
        now = datetime.now(timezone.utc)
        sentinel_ts = now - timedelta(hours=2)
        stale_ts = now - timedelta(minutes=20)
        with SessionLocal() as db:
            preexisting_ids = frozenset(
                db.scalars(
                    select(Document.id).where(
                        Document.processing_status.in_(("processing", "queued"))
                    )
                ).all()
            )
            user = _seed_user(db)
            created_user_id = user.id
            sentinel = _seed_doc(
                db,
                user.id,
                status="processing",
                attempts=1,
                started_at=sentinel_ts,
                created_at=sentinel_ts,
            )
            doc_stale_1 = _seed_doc(
                db,
                user.id,
                status="processing",
                attempts=1,
                started_at=stale_ts,
                created_at=stale_ts,
            )
            doc_stale_2 = _seed_doc(
                db,
                user.id,
                status="processing",
                attempts=1,
                started_at=stale_ts,
                created_at=stale_ts + timedelta(seconds=1),
            )
            created_doc_ids = [sentinel.id, doc_stale_1.id, doc_stale_2.id]
            db.commit()
            sentinel_id, s1_id, s2_id = sentinel.id, doc_stale_1.id, doc_stale_2.id

        excluded = preexisting_ids | {sentinel_id}
        with SessionLocal() as holder:
            holder.execute(
                select(Document.id).where(Document.id == s1_id).with_for_update()
            ).one()
            outcome = recover_one_stale_job(
                SessionLocal,
                stale_after_seconds=300,
                max_attempts=3,
                exclude_ids=excluded,
            )
            assert outcome is not None
            assert outcome.document_id == s2_id
            assert outcome.action == "requeued"
            holder.rollback()

        with SessionLocal() as db_verify:
            assert db_verify.get(Document, sentinel_id).processing_status == "processing"  # type: ignore[union-attr]
            assert db_verify.get(Document, s1_id).processing_status == "processing"  # type: ignore[union-attr]
            assert db_verify.get(Document, s2_id).processing_status == "uploaded"  # type: ignore[union-attr]
    finally:
        if created_doc_ids or created_user_id is not None:
            with SessionLocal() as db_cleanup:
                try:
                    if created_doc_ids:
                        db_cleanup.execute(
                            delete(Document).where(Document.id.in_(created_doc_ids))
                        )
                    if created_user_id is not None:
                        db_cleanup.execute(delete(User).where(User.id == created_user_id))
                    db_cleanup.commit()
                except Exception:
                    db_cleanup.rollback()
                    raise
        engine.dispose()


@_pg_only
def test_postgres_od21_key_rotation_cas_rollback_and_cancellation():
    engine = create_engine(_PG_TEST_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            doc_rot = _seed_doc(db, user.id, status="uploaded", key_version="v1")
            doc_cancel = _seed_doc(db, user.id, status="uploaded", key_version="v1")
            db.commit()
            rot_id, cancel_id = doc_rot.id, doc_cancel.id

        # Claim doc_rot with v1.
        with SessionLocal() as s_worker:
            snap = claim_document_job_snapshot(s_worker, rot_id, max_attempts=3)
            assert snap is not None and snap.expected_attempt == 1 and snap.encryption_key_version == "v1"

        # Independent session rotates key_version to v2 while attempt 1 is still processing.
        with SessionLocal() as s_rot:
            r = s_rot.get(Document, rot_id)
            assert r is not None
            r.encryption_key_version = "v2"
            r.file_encryption_nonce = "PG_ROTATED_NONCE"
            s_rot.commit()

        # Stale worker attempts CAS completion with expected_key_version='v1' -> False, no corruption.
        with SessionLocal() as s_stale:
            assert (
                complete_document_job(
                    s_stale,
                    rot_id,
                    expected_attempt=snap.expected_attempt,
                    extraction_method="pymupdf_text",
                    extracted_text_encrypted="STALE_PG_CIPHERTEXT",
                    text_encryption_nonce="STALE_PG_NONCE",
                    encryption_key_version="v1",
                    expected_key_version="v1",
                )
                is False
            )

        with SessionLocal() as s_check:
            after = s_check.get(Document, rot_id)
            assert after is not None
            assert after.processing_status == "processing"
            assert after.encryption_key_version == "v2"
            assert after.file_encryption_nonce == "PG_ROTATED_NONCE"
            assert after.extracted_text_encrypted is None

        # Cancellation on real PG releases claimed row cleanly without affecting other attempts.
        with SessionLocal() as s_c:
            c_snap = claim_document_job_snapshot(s_c, cancel_id, max_attempts=3)
            assert c_snap is not None
        w = DocumentWorkerV2(
            session_factory=SessionLocal,
            processor=lambda *_a: None,  # type: ignore[arg-type]
            leadership=_FakeLeaderLock(),
        )
        assert w._release_cancelled_sync(cancel_id, c_snap.expected_attempt) == "requeued"
        with SessionLocal() as s_c_check:
            c_after = s_c_check.get(Document, cancel_id)
            assert c_after is not None
            assert c_after.processing_status == "uploaded"
            assert c_after.processing_attempts == 1
    finally:
        engine.dispose()
