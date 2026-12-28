"""Phase 2 DocumentWorkerProtocol worker with atomic claim snapshots and single-leader election (M2-04 Unit 2A-4).

Implements owner-approved OD-18 without modifying the Phase 1 worker module or its signatures:
- Single-leader election via a **dedicated** PostgreSQL session-level advisory lock
  (``pg_try_advisory_lock(DOCUMENT_WORKER_LEADER_LOCK_ID)`` on a non-pooled ``NullPool``
  AUTOCOMMIT connection — never a pooled connection, never ``pg_advisory_xact_lock``, never Redis).
- Atomic job claim via ``UPDATE ... RETURNING`` (P-22) returning an immutable frozen
  ``ClaimedDocumentJob`` snapshot built from the exact updated row tuple (no post-commit
  ``db.get()`` reload; carries ``expected_attempt`` and ``encryption_key_version``, P-07/P-20).
- Per-document stale-job recovery using ``FOR UPDATE SKIP LOCKED`` on PostgreSQL (1 txn/row,
  P-23) — **never** calls Phase 1 multi-row ``recover_stale_jobs()``.
- Stale ``uploaded`` document discovery scan (U-11), read-only and bounded.
- Event-loop-safe ``asyncio.Semaphore`` ownership (P-19): acquired on the event loop and
  released **strictly** in the executor future's ``done_callback`` on the event loop after
  the underlying thread has actually exited. Cancelling ``asyncio.to_thread()`` or a future
  does **not** forcibly terminate a blocked OS thread.
- Reuses Phase 1 ``mark_document_queued``, ``restore_queued_document``,
  ``complete_document_job(expected_attempt, expected_key_version=...)`` (OD-21 / P-07 CAS),
  ``mark_document_failed(expected_attempt)``, and ``release_cancelled_document(expected_attempt)``.

Out of scope for Unit 2A-4:
- Filesystem storage / publication (C-25/P-16/OD-15 remain separate empirical gates).
- Complaint ownership fencing during upload ``Txn F`` (P-24 — deferred to upload service).
- Redis distributed admission semaphores / per-user caps (C-28/OD-20).
- Full copy-on-write key rotation workflow (only the OD-21/P-07 completion CAS guard is wired here).
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import threading
from typing import Literal, Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import Engine, and_, create_engine, or_, select, text, update
from sqlalchemy.engine import Connection, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.models.document import DOCUMENT_EXTRACTION_METHODS, Document
from app.services.document_worker import (
    DocumentWorkerProtocol,
    complete_document_job,
    mark_document_failed,
    mark_document_queued,
    release_cancelled_document,
    restore_queued_document,
)

logger = logging.getLogger(__name__)

# ASCII "NYAYM204" encoded as a positive signed 64-bit integer for pg_try_advisory_lock(bigint).
# Dedicated namespace prevents collisions with unrelated application advisory locks.
DOCUMENT_WORKER_LEADER_LOCK_ID: int = 0x4E5941594D323034  # 5645616536368922676


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _is_postgresql_url(database_url: str) -> bool:
    try:
        return make_url(database_url).get_backend_name() == "postgresql"
    except (ArgumentError, ValueError, TypeError):
        return False


def _sanitize_error_message(prefix: str, exc: BaseException) -> str:
    msg = f"{prefix} ({type(exc).__name__})."
    return " ".join(msg.split())[:300]


@dataclass(frozen=True, slots=True)
class ClaimedDocumentJob:
    """Immutable snapshot returned atomically by ``UPDATE ... RETURNING`` during job claim.

    Contains actual Phase 1 ``Document`` field names and plain Python values — never an ORM
    instance tied to a closed session, and never encryption key material or plaintext.
    """

    document_id: UUID
    user_id: UUID
    complaint_id: UUID | None
    expected_attempt: int
    claimed_status: str
    encryption_key_version: str
    storage_key: str
    file_encryption_nonce: str
    sha256_checksum: str
    size_bytes: int
    content_type: str
    file_extension: str

    def __post_init__(self) -> None:
        if type(self.expected_attempt) is not int or self.expected_attempt <= 0:
            raise ValueError("expected_attempt must be a positive integer.")
        if self.claimed_status != "processing":
            raise ValueError("claimed_status must be 'processing'.")
        if type(self.size_bytes) is not int or self.size_bytes <= 0:
            raise ValueError("size_bytes must be a positive integer.")
        for field_name in (
            "encryption_key_version",
            "storage_key",
            "file_encryption_nonce",
            "sha256_checksum",
            "content_type",
            "file_extension",
        ):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"{field_name} must be a non-empty string.")

    def __repr__(self) -> str:
        # Redact storage_key, nonce, and checksum from logs/reprs.
        return (
            "ClaimedDocumentJob("
            f"document_id={self.document_id}, "
            f"expected_attempt={self.expected_attempt}, "
            f"claimed_status={self.claimed_status!r}, "
            f"encryption_key_version={self.encryption_key_version!r}, "
            f"file_extension={self.file_extension!r}, "
            f"size_bytes={self.size_bytes})"
        )


@dataclass(frozen=True, slots=True)
class DocumentJobResult:
    """Validated terminal output returned by a ``ClaimedDocumentJobProcessor``."""

    extraction_method: str
    page_count: int | None = None
    ocr_applied: bool = False
    extracted_text_encrypted: str | None = None
    text_encryption_nonce: str | None = None
    encryption_key_version: str | None = None

    def __repr__(self) -> str:
        # Redact encrypted payload and nonce.
        return (
            "DocumentJobResult("
            f"extraction_method={self.extraction_method!r}, "
            f"page_count={self.page_count!r}, "
            f"ocr_applied={self.ocr_applied!r}, "
            f"has_text={self.extracted_text_encrypted is not None}, "
            f"encryption_key_version={self.encryption_key_version!r})"
        )


@dataclass(frozen=True, slots=True)
class SingleRecoveryOutcome:
    """Outcome of recovering exactly one stale document in its own transaction."""

    document_id: UUID
    action: Literal["requeued", "failed"]
    attempts: int


@runtime_checkable
class ClaimedDocumentJobProcessor(Protocol):
    """Processor contract receiving only an immutable snapshot (no DB Session, no ORM row).

    Structurally prevents intermediate ``UPDATE documents`` mutations prior to the single
    attempt-fenced ``complete_document_job(expected_attempt=job.expected_attempt)`` call.
    """

    def process_claimed_job(
        self,
        job: ClaimedDocumentJob,
        cancel_event: threading.Event,
    ) -> DocumentJobResult:
        """Execute extraction/OCR for ``job`` cooperatively respecting ``cancel_event``."""
        ...


@runtime_checkable
class WorkerLeadershipProtocol(Protocol):
    """Session-level single-leader election contract for worker polling and recovery."""

    def try_acquire(self) -> bool:
        """Attempt to acquire exclusive worker leadership without blocking."""
        ...

    def verify_held(self) -> bool:
        """Return True only if leadership is still held on its live dedicated connection."""
        ...

    def release(self) -> None:
        """Release leadership and close the dedicated connection idempotently."""
        ...


class PostgresAdvisoryLeaderLock:
    """Dedicated-connection PostgreSQL session-level advisory lock (OD-18).

    Uses a private ``NullPool`` engine with ``AUTOCOMMIT`` isolation so the lock connection
    is **never** shared with or returned to the application connection pool, and the lock
    is session-scoped (``pg_try_advisory_lock``) rather than transaction-scoped.
    """

    def __init__(
        self,
        database_url: str,
        *,
        lock_id: int = DOCUMENT_WORKER_LEADER_LOCK_ID,
    ) -> None:
        if not _is_postgresql_url(database_url):
            raise ValueError("PostgresAdvisoryLeaderLock requires a PostgreSQL database URL.")
        if type(lock_id) is not int or lock_id <= 0:
            raise ValueError("lock_id must be a positive signed 64-bit integer.")
        self._database_url = database_url
        self._lock_id = lock_id
        self._engine: Engine | None = None
        self._conn: Connection | None = None
        self._held = False
        self._mu = threading.Lock()

    @property
    def lock_id(self) -> int:
        return self._lock_id

    def try_acquire(self) -> bool:
        with self._mu:
            if self._held:
                if self._conn is not None:
                    try:
                        if self._conn.execute(text("SELECT 1")).scalar_one() == 1:
                            return True
                    except Exception as exc:
                        logger.warning(
                            "Worker leadership connection lost prior to re-acquire",
                            extra={"error_type": type(exc).__name__},
                        )
                self._held = False
            self._close_locked()
            engine = create_engine(
                self._database_url,
                poolclass=NullPool,
                isolation_level="AUTOCOMMIT",
                pool_pre_ping=False,
            )
            conn: Connection | None = None
            try:
                conn = engine.connect()
                acquired = bool(
                    conn.execute(
                        text("SELECT pg_try_advisory_lock(:lock_id)"),
                        {"lock_id": self._lock_id},
                    ).scalar_one()
                )
            except Exception as exc:
                logger.warning(
                    "Worker leadership lock acquisition failed",
                    extra={"error_type": type(exc).__name__},
                )
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
                engine.dispose()
                return False

            if not acquired:
                try:
                    conn.close()
                finally:
                    engine.dispose()
                return False

            self._engine = engine
            self._conn = conn
            self._held = True
            return True

    def verify_held(self) -> bool:
        with self._mu:
            if not self._held or self._conn is None:
                return False
            try:
                result = self._conn.execute(text("SELECT 1")).scalar_one()
                if result != 1:
                    self._held = False
                    self._close_locked()
                    return False
                return True
            except Exception as exc:
                logger.warning(
                    "Worker leadership connection lost",
                    extra={"error_type": type(exc).__name__},
                )
                self._held = False
                self._close_locked()
                return False

    def release(self) -> None:
        with self._mu:
            conn = self._conn
            was_held = self._held
            self._held = False
            if was_held and conn is not None:
                try:
                    conn.execute(
                        text("SELECT pg_advisory_unlock(:lock_id)"),
                        {"lock_id": self._lock_id},
                    )
                except Exception as exc:
                    logger.warning(
                        "Worker leadership unlock raised during release",
                        extra={"error_type": type(exc).__name__},
                    )
            self._close_locked()

    def _close_locked(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
        if self._engine is not None:
            try:
                self._engine.dispose()
            except Exception:
                pass
            self._engine = None


def _validate_job_result(result: object, job: ClaimedDocumentJob) -> DocumentJobResult:
    """Validate processor output and guard against stale key-version downgrade (P-07)."""
    if not isinstance(result, DocumentJobResult):
        raise TypeError("Processor must return a DocumentJobResult instance.")
    if result.extraction_method not in DOCUMENT_EXTRACTION_METHODS:
        raise ValueError("Unsupported extraction_method returned by processor.")
    if result.page_count is not None and (type(result.page_count) is not int or result.page_count < 0):
        raise ValueError("page_count must be None or a non-negative integer.")
    if type(result.ocr_applied) is not bool:
        raise ValueError("ocr_applied must be a boolean.")
    if (
        result.encryption_key_version is not None
        and result.encryption_key_version != job.encryption_key_version
    ):
        raise ValueError(
            "Processor returned encryption_key_version differing from claimed snapshot."
        )
    if (result.extracted_text_encrypted is None) != (result.text_encryption_nonce is None):
        raise ValueError(
            "extracted_text_encrypted and text_encryption_nonce must both be set or both be None."
        )
    return result


def claim_document_job_snapshot(
    db: Session,
    document_id: UUID,
    *,
    max_attempts: int = 3,
    now: datetime | None = None,
) -> ClaimedDocumentJob | None:
    """Atomically claim a document via ``UPDATE ... RETURNING`` (P-22).

    Constructs the immutable ``ClaimedDocumentJob`` strictly from the post-update row tuple
    returned by the ``UPDATE`` statement **before** committing — no post-commit ORM reload.
    """
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive.")
    ts = _as_utc(now) if now is not None else _utc_now()

    stmt = (
        update(Document)
        .where(
            Document.id == document_id,
            Document.processing_status.in_(("uploaded", "queued")),
            Document.processing_attempts < max_attempts,
        )
        .values(
            processing_status="processing",
            processing_started_at=ts,
            processing_attempts=Document.processing_attempts + 1,
            processing_error=None,
            updated_at=ts,
        )
        .returning(
            Document.id,
            Document.user_id,
            Document.complaint_id,
            Document.processing_attempts,
            Document.processing_status,
            Document.encryption_key_version,
            Document.storage_key,
            Document.file_encryption_nonce,
            Document.sha256_checksum,
            Document.size_bytes,
            Document.content_type,
            Document.file_extension,
        )
    )

    try:
        row = db.execute(stmt).one_or_none()
        if row is None:
            db.rollback()
            return None
        snapshot = ClaimedDocumentJob(
            document_id=row[0],
            user_id=row[1],
            complaint_id=row[2],
            expected_attempt=int(row[3]),
            claimed_status=row[4],
            encryption_key_version=row[5],
            storage_key=row[6],
            file_encryption_nonce=row[7],
            sha256_checksum=row[8],
            size_bytes=int(row[9]),
            content_type=row[10],
            file_extension=row[11],
        )
        db.commit()
        return snapshot
    except Exception:
        db.rollback()
        raise


def recover_one_stale_job(
    session_factory: Callable[[], Session],
    *,
    stale_after_seconds: int = 300,
    max_attempts: int = 3,
    exclude_ids: frozenset[UUID] = frozenset(),
    now: datetime | None = None,
) -> SingleRecoveryOutcome | None:
    """Recover strictly one stale ``queued`` or ``processing`` document in its own transaction (P-23).

    Uses ``FOR UPDATE SKIP LOCKED`` on PostgreSQL with deterministic ordering
    ``(created_at ASC, id ASC)``. Never calls Phase 1 multi-row ``recover_stale_jobs()``.
    """
    if stale_after_seconds <= 0:
        raise ValueError("stale_after_seconds must be positive.")
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive.")

    ts = _as_utc(now) if now is not None else _utc_now()
    cutoff = ts - timedelta(seconds=stale_after_seconds)

    stale_processing_cond = and_(
        Document.processing_status == "processing",
        or_(
            Document.processing_started_at.is_(None),
            Document.processing_started_at < cutoff,
        ),
    )
    stale_queued_cond = and_(
        Document.processing_status == "queued",
        or_(
            Document.updated_at.is_(None),
            Document.updated_at < cutoff,
        ),
    )

    with session_factory() as db:
        try:
            select_stmt = (
                select(
                    Document.id,
                    Document.processing_status,
                    Document.processing_attempts,
                )
                .where(or_(stale_processing_cond, stale_queued_cond))
                .order_by(Document.created_at.asc(), Document.id.asc())
                .limit(1)
            )
            if exclude_ids:
                select_stmt = select_stmt.where(Document.id.not_in(exclude_ids))
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                select_stmt = select_stmt.with_for_update(skip_locked=True)

            candidate = db.execute(select_stmt).one_or_none()
            if candidate is None:
                db.rollback()
                return None

            doc_id, status, attempts = candidate[0], candidate[1], int(candidate[2])
            status_cond = stale_processing_cond if status == "processing" else stale_queued_cond

            if attempts < max_attempts:
                result = db.execute(
                    update(Document)
                    .where(
                        Document.id == doc_id,
                        status_cond,
                        Document.processing_attempts == attempts,
                        Document.processing_attempts < max_attempts,
                    )
                    .values(
                        processing_status="uploaded",
                        processing_started_at=None,
                        processing_error="Previous processing run was interrupted before completion.",
                        updated_at=ts,
                    )
                )
                action: Literal["requeued", "failed"] = "requeued"
            else:
                result = db.execute(
                    update(Document)
                    .where(
                        Document.id == doc_id,
                        status_cond,
                        Document.processing_attempts == attempts,
                        Document.processing_attempts >= max_attempts,
                    )
                    .values(
                        processing_status="failed",
                        processing_started_at=None,
                        processed_at=ts,
                        processing_error="Processing interrupted and maximum retry attempts exceeded.",
                        updated_at=ts,
                    )
                )
                action = "failed"

            if result.rowcount != 1:
                db.rollback()
                return None

            db.commit()
            return SingleRecoveryOutcome(
                document_id=doc_id,
                action=action,
                attempts=attempts,
            )
        except Exception:
            db.rollback()
            raise


def recover_stale_jobs_per_document(
    session_factory: Callable[[], Session],
    *,
    stale_after_seconds: int = 300,
    max_attempts: int = 3,
    max_batch: int = 32,
    now: datetime | None = None,
) -> tuple[SingleRecoveryOutcome, ...]:
    """Recover up to ``max_batch`` stale documents, each in its own isolated transaction."""
    if max_batch <= 0:
        raise ValueError("max_batch must be positive.")

    outcomes: list[SingleRecoveryOutcome] = []
    seen_ids: set[UUID] = set()
    for _ in range(max_batch):
        outcome = recover_one_stale_job(
            session_factory,
            stale_after_seconds=stale_after_seconds,
            max_attempts=max_attempts,
            exclude_ids=frozenset(seen_ids),
            now=now,
        )
        if outcome is None:
            break
        seen_ids.add(outcome.document_id)
        outcomes.append(outcome)
    return tuple(outcomes)


def scan_stale_uploaded_documents(
    db: Session,
    *,
    stale_after_seconds: int = 300,
    max_attempts: int = 3,
    limit: int = 32,
    now: datetime | None = None,
) -> tuple[UUID, ...]:
    """Read-only bounded scan for documents left in ``uploaded`` state (U-11).

    Does not touch the filesystem, mutate rows, or mark documents processed. Callers pass
    returned IDs through concurrency-safe ``enqueue()``.
    """
    if stale_after_seconds <= 0:
        raise ValueError("stale_after_seconds must be positive.")
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive.")
    if limit <= 0:
        raise ValueError("limit must be positive.")

    ts = _as_utc(now) if now is not None else _utc_now()
    cutoff = ts - timedelta(seconds=stale_after_seconds)

    rows = db.execute(
        select(Document.id)
        .where(
            Document.processing_status == "uploaded",
            Document.processing_attempts < max_attempts,
            or_(
                Document.updated_at.is_(None),
                Document.updated_at < cutoff,
            ),
        )
        .order_by(Document.updated_at.asc(), Document.id.asc())
        .limit(limit)
    ).scalars().all()
    return tuple(rows)


class DocumentWorkerV2(DocumentWorkerProtocol):
    """Phase 2 single-leader bounded worker conforming to Phase 1 ``DocumentWorkerProtocol``.

    Key concurrency guarantees:
    - Holds a session-level PostgreSQL advisory lock (or injected ``WorkerLeadershipProtocol``)
      before starting recovery, scanning, or job claims; stops immediately if leadership is lost.
    - Claims jobs exclusively via ``claim_document_job_snapshot()`` (``UPDATE ... RETURNING``).
    - Recovers stale jobs strictly one document per transaction via ``recover_stale_jobs_per_document()``.
    - Acquires ``self._exec_sem`` strictly on the event loop and releases it strictly inside
      the executor future's ``done_callback`` on the event loop after the thread returns (P-19).
    - Note: cancelling a coroutine or timing out cannot forcibly stop a blocked OS thread.
    """

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        processor: ClaimedDocumentJobProcessor,
        leadership: WorkerLeadershipProtocol,
        max_concurrent_jobs: int = 2,
        max_queued_jobs: int = 32,
        stale_after_seconds: int = 300,
        max_attempts: int = 3,
        job_timeout_seconds: float = 30.0,
        recovery_batch_size: int = 32,
        uploaded_scan_limit: int = 32,
    ) -> None:
        if max_concurrent_jobs <= 0:
            raise ValueError("max_concurrent_jobs must be positive.")
        if max_queued_jobs < max_concurrent_jobs:
            raise ValueError("max_queued_jobs must be >= max_concurrent_jobs.")
        if stale_after_seconds <= 0:
            raise ValueError("stale_after_seconds must be positive.")
        if max_attempts <= 0:
            raise ValueError("max_attempts must be positive.")
        if job_timeout_seconds <= 0.0:
            raise ValueError("job_timeout_seconds must be positive.")
        if recovery_batch_size <= 0 or uploaded_scan_limit <= 0:
            raise ValueError("Batch limits must be positive.")

        self._session_factory = session_factory
        self._processor = processor
        self._leadership = leadership
        self._max_concurrent_jobs = max_concurrent_jobs
        self._max_queued_jobs = max_queued_jobs
        self._stale_after_seconds = stale_after_seconds
        self._max_attempts = max_attempts
        self._job_timeout_seconds = float(job_timeout_seconds)
        self._recovery_batch_size = recovery_batch_size
        self._uploaded_scan_limit = uploaded_scan_limit

        self._queue: asyncio.Queue[UUID | None] | None = None
        self._exec_sem: asyncio.Semaphore | None = None
        self._enqueue_lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()
        self._pending_ids: set[UUID] = set()
        self._active_futures: dict[UUID, asyncio.Future[None]] = {}
        self._active_cancel_events: dict[UUID, threading.Event] = {}
        self._worker_tasks: list[asyncio.Task[None]] = []
        self._running = False
        self._accepting = False
        self._leader = False

    def is_running(self) -> bool:
        return self._running and self._accepting and self._leader

    def is_leader(self) -> bool:
        return self._leader

    def pending_count(self) -> int:
        return len(self._pending_ids)

    def _verify_leadership_or_stop(self) -> bool:
        if not self._leader:
            return False
        if not self._leadership.verify_held():
            logger.warning("DocumentWorkerV2 lost leadership; halting new claims")
            self._leader = False
            self._accepting = False
            return False
        return True

    def _mark_queued_sync(self, document_id: UUID) -> bool:
        with self._session_factory() as db:
            return mark_document_queued(
                db,
                document_id,
                max_attempts=self._max_attempts,
            )

    def _restore_queued_sync(self, document_id: UUID) -> bool:
        with self._session_factory() as db:
            return restore_queued_document(db, document_id)

    def _restore_queued_batch_sync(self, document_ids: list[UUID]) -> None:
        for doc_id in document_ids:
            with self._session_factory() as db:
                restore_queued_document(db, doc_id)

    def _claim_snapshot_sync(self, document_id: UUID) -> ClaimedDocumentJob | None:
        with self._session_factory() as db:
            return claim_document_job_snapshot(
                db,
                document_id,
                max_attempts=self._max_attempts,
            )

    def _mark_failed_sync(
        self,
        document_id: UUID,
        expected_attempt: int,
        error_message: str,
    ) -> bool:
        with self._session_factory() as db:
            return mark_document_failed(
                db,
                document_id,
                error_message=error_message,
                expected_attempt=expected_attempt,
                expected_statuses=("processing",),
            )

    def _release_cancelled_sync(self, document_id: UUID, expected_attempt: int) -> str | None:
        with self._session_factory() as db:
            return release_cancelled_document(
                db,
                document_id,
                expected_attempt=expected_attempt,
                max_attempts=self._max_attempts,
            )

    def _complete_job_sync(self, job: ClaimedDocumentJob, result: DocumentJobResult) -> bool:
        with self._session_factory() as db:
            applied = complete_document_job(
                db,
                job.document_id,
                expected_attempt=job.expected_attempt,
                extraction_method=result.extraction_method,
                page_count=result.page_count,
                ocr_applied=result.ocr_applied,
                extracted_text_encrypted=result.extracted_text_encrypted,
                text_encryption_nonce=result.text_encryption_nonce,
                # Only echo encryption_key_version if explicitly returned and already validated == claimed.
                encryption_key_version=result.encryption_key_version,
                # OD-21 / P-07: atomic SQL CAS ensures rotated rows are never overwritten by stale workers.
                expected_key_version=job.encryption_key_version,
            )
            if not applied:
                logger.warning(
                    "Document job completion fenced out (attempt or key version mismatch)",
                    extra={
                        "document_id": str(job.document_id),
                        "expected_attempt": job.expected_attempt,
                        "expected_key_version": job.encryption_key_version,
                    },
                )
            return applied

    def _scan_uploaded_sync(self) -> tuple[UUID, ...]:
        with self._session_factory() as db:
            return scan_stale_uploaded_documents(
                db,
                stale_after_seconds=self._stale_after_seconds,
                max_attempts=self._max_attempts,
                limit=self._uploaded_scan_limit,
            )

    def _run_processor_attempt_sync(
        self,
        job: ClaimedDocumentJob,
        cancel_event: threading.Event,
    ) -> None:
        """Execute processor with zero DB session held and commit strictly via fresh sessions."""
        if cancel_event.is_set():
            return
        try:
            raw_result = self._processor.process_claimed_job(job, cancel_event)
            validated = _validate_job_result(raw_result, job)
        except Exception as exc:
            logger.warning(
                "Document job processing failed",
                extra={
                    "document_id": str(job.document_id),
                    "expected_attempt": job.expected_attempt,
                    "error_type": type(exc).__name__,
                },
            )
            if not cancel_event.is_set():
                try:
                    self._mark_failed_sync(
                        job.document_id,
                        job.expected_attempt,
                        _sanitize_error_message("Document processing failed", exc),
                    )
                except Exception as fail_exc:
                    logger.warning(
                        "Failed to record terminal failure state",
                        extra={
                            "document_id": str(job.document_id),
                            "expected_attempt": job.expected_attempt,
                            "error_type": type(fail_exc).__name__,
                        },
                    )
            return

        if cancel_event.is_set():
            return

        try:
            self._complete_job_sync(job, validated)
        except Exception as exc:
            logger.warning(
                "Failed to persist completed document job",
                extra={
                    "document_id": str(job.document_id),
                    "expected_attempt": job.expected_attempt,
                    "error_type": type(exc).__name__,
                },
            )
            if not cancel_event.is_set():
                try:
                    self._mark_failed_sync(
                        job.document_id,
                        job.expected_attempt,
                        _sanitize_error_message("Document completion failed", exc),
                    )
                except Exception:
                    pass

    async def startup(self) -> None:
        async with self._lifecycle_lock:
            if self._running:
                return
            acquired = await asyncio.to_thread(self._leadership.try_acquire)
            if not acquired:
                logger.info("DocumentWorkerV2 did not acquire leader lock; remaining inactive")
                self._leader = False
                self._accepting = False
                self._running = False
                return

            self._leader = True
            self._queue = asyncio.Queue(maxsize=self._max_queued_jobs)
            self._exec_sem = asyncio.Semaphore(self._max_concurrent_jobs)
            self._running = True
            self._accepting = True

            try:
                outcomes = await asyncio.to_thread(
                    recover_stale_jobs_per_document,
                    self._session_factory,
                    stale_after_seconds=self._stale_after_seconds,
                    max_attempts=self._max_attempts,
                    max_batch=self._recovery_batch_size,
                )
                stale_uploaded = await asyncio.to_thread(self._scan_uploaded_sync)

                self._worker_tasks = [
                    asyncio.create_task(self._worker_loop())
                    for _ in range(self._max_concurrent_jobs)
                ]

                candidate_ids: list[UUID] = [
                    o.document_id for o in outcomes if o.action == "requeued"
                ]
                seen = set(candidate_ids)
                for doc_id in stale_uploaded:
                    if doc_id not in seen:
                        candidate_ids.append(doc_id)
                        seen.add(doc_id)

                for doc_id in candidate_ids:
                    if not self.is_running():
                        break
                    await self.enqueue(doc_id)
            except BaseException:
                # Never leak the advisory leader lock or leave _running=True on startup failure/cancel.
                self._accepting = False
                self._running = False
                self._leader = False
                tasks = list(self._worker_tasks)
                self._worker_tasks.clear()
                for task in tasks:
                    if not task.done():
                        task.cancel()
                if tasks:
                    try:
                        await asyncio.wait_for(
                            asyncio.gather(*tasks, return_exceptions=True),
                            timeout=1.0,
                        )
                    except (TimeoutError, BaseException):
                        pass
                unprocessed_queued: list[UUID] = []
                if self._queue is not None:
                    while not self._queue.empty():
                        try:
                            item = self._queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        self._queue.task_done()
                        if item is not None:
                            unprocessed_queued.append(item)
                if unprocessed_queued:
                    try:
                        await asyncio.to_thread(
                            self._restore_queued_batch_sync,
                            unprocessed_queued,
                        )
                    except Exception as restore_exc:
                        logger.warning(
                            "Failed to restore queued documents after startup error",
                            extra={"error_type": type(restore_exc).__name__},
                        )
                self._queue = None
                self._exec_sem = None
                self._pending_ids.clear()
                try:
                    await asyncio.to_thread(self._leadership.release)
                except Exception as rel_exc:
                    logger.warning(
                        "Failed to release leadership after startup error",
                        extra={"error_type": type(rel_exc).__name__},
                    )
                raise

    async def enqueue(self, document_id: UUID) -> bool:
        loop = asyncio.get_running_loop()
        async with self._enqueue_lock:
            if not self.is_running() or self._queue is None:
                return False
            if document_id in self._active_futures:
                return False
            if document_id in self._pending_ids:
                return True
            if self._queue.full():
                return False
            if not await asyncio.to_thread(self._verify_leadership_or_stop):
                return False

            mark_future = loop.run_in_executor(None, self._mark_queued_sync, document_id)
            try:
                queued_in_db = await asyncio.shield(mark_future)
            except asyncio.CancelledError:
                try:
                    if await mark_future:
                        await asyncio.to_thread(self._restore_queued_sync, document_id)
                except Exception:
                    pass
                raise

            if not queued_in_db:
                return False

            try:
                if not self.is_running() or self._queue is None or self._queue.full():
                    await asyncio.to_thread(self._restore_queued_sync, document_id)
                    return False
                self._queue.put_nowait(document_id)
                self._pending_ids.add(document_id)
                return True
            except BaseException:
                try:
                    await asyncio.to_thread(self._restore_queued_sync, document_id)
                except Exception:
                    pass
                raise

    async def _execute_job(self, document_id: UUID) -> None:
        assert self._exec_sem is not None
        if not await asyncio.to_thread(self._verify_leadership_or_stop):
            await asyncio.to_thread(self._restore_queued_sync, document_id)
            self._pending_ids.discard(document_id)
            return

        loop = asyncio.get_running_loop()
        claim_future = loop.run_in_executor(None, self._claim_snapshot_sync, document_id)
        try:
            claimed = await asyncio.shield(claim_future)
        except asyncio.CancelledError:
            try:
                claimed_on_cancel = await claim_future
                if claimed_on_cancel is not None:
                    await asyncio.to_thread(
                        self._release_cancelled_sync,
                        document_id,
                        claimed_on_cancel.expected_attempt,
                    )
            except Exception:
                pass
            self._pending_ids.discard(document_id)
            raise

        if claimed is None:
            self._pending_ids.discard(document_id)
            return

        # P-19: Acquire semaphore on the event loop; release ONLY in executor done_callback
        # on the event loop once the underlying OS thread has genuinely finished.
        try:
            await self._exec_sem.acquire()
        except asyncio.CancelledError:
            try:
                await asyncio.to_thread(
                    self._release_cancelled_sync,
                    document_id,
                    claimed.expected_attempt,
                )
            except Exception:
                pass
            self._pending_ids.discard(document_id)
            raise
        sem = self._exec_sem
        released = False
        cancel_event = threading.Event()
        self._active_cancel_events[document_id] = cancel_event

        try:
            exec_future = loop.run_in_executor(
                None,
                self._run_processor_attempt_sync,
                claimed,
                cancel_event,
            )
        except BaseException:
            self._active_cancel_events.pop(document_id, None)
            self._pending_ids.discard(document_id)
            sem.release()
            try:
                await asyncio.to_thread(
                    self._release_cancelled_sync,
                    document_id,
                    claimed.expected_attempt,
                )
            except Exception:
                pass
            raise

        self._active_futures[document_id] = exec_future

        def _on_executor_done(fut: asyncio.Future[None]) -> None:
            nonlocal released
            if not released:
                released = True
                sem.release()
            if self._active_futures.get(document_id) is fut:
                self._active_futures.pop(document_id, None)
            if self._active_cancel_events.get(document_id) is cancel_event:
                self._active_cancel_events.pop(document_id, None)
            self._pending_ids.discard(document_id)

        exec_future.add_done_callback(_on_executor_done)

        try:
            await asyncio.wait_for(
                asyncio.shield(exec_future),
                timeout=self._job_timeout_seconds,
            )
        except TimeoutError:
            cancel_event.set()
            logger.warning(
                "DocumentJob timed out; signaling cooperative cancel",
                extra={
                    "document_id": str(document_id),
                    "expected_attempt": claimed.expected_attempt,
                },
            )
            await asyncio.to_thread(
                self._mark_failed_sync,
                document_id,
                claimed.expected_attempt,
                "Document processing timed out.",
            )
        except asyncio.CancelledError:
            cancel_event.set()
            try:
                await asyncio.to_thread(
                    self._release_cancelled_sync,
                    document_id,
                    claimed.expected_attempt,
                )
            except Exception:
                pass
            raise

    async def _worker_loop(self) -> None:
        assert self._queue is not None
        while self._running:
            try:
                item = await self._queue.get()
            except asyncio.CancelledError:
                break

            try:
                if item is None:
                    return
                await self._execute_job(item)
            except asyncio.CancelledError:
                if item is not None:
                    self._pending_ids.discard(item)
                raise
            except Exception as exc:
                if item is not None:
                    self._pending_ids.discard(item)
                logger.warning(
                    "Unexpected error in DocumentWorkerV2 loop",
                    extra={
                        "document_id": str(item) if item is not None else None,
                        "error_type": type(exc).__name__,
                    },
                )
            finally:
                if self._queue is not None:
                    self._queue.task_done()

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        if timeout_seconds < 0.0:
            raise ValueError("timeout_seconds must be non-negative.")

        async with self._lifecycle_lock:
            if not self._running and not self._worker_tasks and not self._leader:
                self._accepting = False
                self._pending_ids.clear()
                self._queue = None
                return

            self._accepting = False

            unprocessed_queued: list[UUID] = []
            async with self._enqueue_lock:
                if self._queue is not None:
                    while not self._queue.empty():
                        try:
                            item = self._queue.get_nowait()
                        except asyncio.QueueEmpty:
                            break
                        self._queue.task_done()
                        if item is not None:
                            unprocessed_queued.append(item)
                            self._pending_ids.discard(item)

                    if self._worker_tasks:
                        for _ in range(len(self._worker_tasks)):
                            try:
                                self._queue.put_nowait(None)
                            except asyncio.QueueFull:
                                break

            if unprocessed_queued:
                await asyncio.to_thread(self._restore_queued_batch_sync, unprocessed_queued)

            if self._worker_tasks:
                try:
                    await asyncio.wait_for(
                        asyncio.gather(*self._worker_tasks, return_exceptions=True),
                        timeout=timeout_seconds,
                    )
                except TimeoutError:
                    for cancel_ev in list(self._active_cancel_events.values()):
                        cancel_ev.set()
                    for task in self._worker_tasks:
                        if not task.done():
                            task.cancel()
                    try:
                        await asyncio.wait_for(
                            asyncio.gather(*self._worker_tasks, return_exceptions=True),
                            timeout=1.0,
                        )
                    except TimeoutError:
                        pass
                self._worker_tasks.clear()

            # Wait briefly for any shielded executor threads still winding down.
            active_futs = list(self._active_futures.values())
            if active_futs:
                for cancel_ev in list(self._active_cancel_events.values()):
                    cancel_ev.set()
                try:
                    await asyncio.wait_for(
                        asyncio.gather(*active_futs, return_exceptions=True),
                        timeout=min(timeout_seconds, 2.0),
                    )
                except TimeoutError:
                    logger.warning(
                        "DocumentWorkerV2 shutdown completed while executor thread(s) still running",
                        extra={"active_threads": len(self._active_futures)},
                    )

            self._running = False
            self._leader = False
            self._queue = None
            self._exec_sem = None
            self._pending_ids.clear()
            await asyncio.to_thread(self._leadership.release)
