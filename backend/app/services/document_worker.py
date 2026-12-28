"""Bounded single-process asyncio document worker and PostgreSQL-backed job lifecycle (M2-04 Phase 1).

MVP Deployment Constraint:
    `BoundedDocumentWorker` uses an in-process `asyncio.Queue` with PostgreSQL/SQLite acting as
    the authoritative job-state store and is designed for a single worker process per deployment.
    Multi-process or multi-replica deployments must disable duplicate in-process startup recovery
    or migrate dispatch to a dedicated external queue/worker implementing `DocumentWorkerProtocol`.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import inspect
import logging
import threading
from typing import Protocol, runtime_checkable
from uuid import UUID

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from app.models.document import DOCUMENT_EXTRACTION_METHODS, Document

logger = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True, slots=True)
class StaleJobRecoveryResult:
    """Summary of PostgreSQL/SQLite stale document jobs reconciled on worker startup."""

    requeue_ids: tuple[UUID, ...] = field(default_factory=tuple)
    failed_ids: tuple[UUID, ...] = field(default_factory=tuple)


@runtime_checkable
class DocumentJobProcessor(Protocol):
    """Synchronous extraction/OCR processor run inside a worker thread with a thread-local Session."""

    def process_document(self, db: Session, document_id: UUID) -> None:
        """Extract/OCR and persist result using the supplied thread-local Session."""
        ...


@runtime_checkable
class AsyncDocumentJobProcessor(Protocol):
    """Async processor contract: receives `session_factory` so sync DB calls stay off the event loop."""

    def process_document_async(
        self,
        document_id: UUID,
        *,
        session_factory: Callable[[], Session],
        cancel_event: threading.Event | None = None,
    ) -> Awaitable[None]:
        """Execute async document processing using short-lived sessions in `asyncio.to_thread`."""
        ...


@runtime_checkable
class DocumentWorkerProtocol(Protocol):
    """Pluggable bounded worker interface interchangeable with an external queue/worker later."""

    async def startup(self) -> None:
        """Recover interrupted DB jobs and start bounded worker dispatch."""
        ...

    async def enqueue(self, document_id: UUID) -> bool:
        """Mark a document queued and place it onto the bounded dispatch queue."""
        ...

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        """Stop accepting new jobs and gracefully drain or cancel active work."""
        ...

    def pending_count(self) -> int:
        """Return count of queued/in-flight job IDs."""
        ...

    def is_running(self) -> bool:
        """Return True while the worker is started and accepting work."""
        ...


def mark_document_queued(
    db: Session,
    document_id: UUID,
    *,
    max_attempts: int = 3,
    now: datetime | None = None,
) -> bool:
    """Atomically transition an uploaded or failed document to 'queued' if retries remain."""
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive.")
    ts = _as_utc(now) if now is not None else _utc_now()
    result = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.processing_status.in_(("uploaded", "failed")),
            Document.processing_attempts < max_attempts,
        )
        .values(
            processing_status="queued",
            processing_error=None,
            updated_at=ts,
        )
    )
    db.commit()
    return bool(result.rowcount == 1)


def restore_queued_document(
    db: Session,
    document_id: UUID,
    *,
    now: datetime | None = None,
) -> bool:
    """Atomically restore an unstarted 'queued' document back to 'uploaded' (e.g. during shutdown)."""
    ts = _as_utc(now) if now is not None else _utc_now()
    result = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.processing_status == "queued",
        )
        .values(
            processing_status="uploaded",
            processing_error=None,
            updated_at=ts,
        )
    )
    db.commit()
    return bool(result.rowcount == 1)


def claim_document_job(
    db: Session,
    document_id: UUID,
    *,
    max_attempts: int = 3,
    now: datetime | None = None,
) -> Document | None:
    """Atomically claim a queued/uploaded document job in the database and increment attempts."""
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive.")
    ts = _as_utc(now) if now is not None else _utc_now()
    result = db.execute(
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
    )
    if result.rowcount != 1:
        db.rollback()
        return None
    db.commit()
    return db.get(Document, document_id)


def complete_document_job(
    db: Session,
    document_id: UUID,
    *,
    expected_attempt: int,
    extraction_method: str | None = None,
    page_count: int | None = None,
    ocr_applied: bool | None = None,
    extracted_text_encrypted: str | None = None,
    text_encryption_nonce: str | None = None,
    encryption_key_version: str | None = None,
    expected_key_version: str | None = None,
    now: datetime | None = None,
) -> bool:
    """Fenced completion update: succeeds only if document is still 'processing' at expected_attempt.

    When ``expected_key_version`` is provided (OD-21 / P-07), the UPDATE also requires
    ``documents.encryption_key_version == expected_key_version`` atomically in SQL so a
    stale worker can never overwrite or attach stale-key text after a key rotation.
    """
    if expected_attempt <= 0:
        raise ValueError("expected_attempt must be positive.")
    if extraction_method is not None and extraction_method not in DOCUMENT_EXTRACTION_METHODS:
        raise ValueError(f"Unsupported extraction_method: {extraction_method!r}")
    if expected_key_version is not None:
        if not isinstance(expected_key_version, str) or not expected_key_version:
            raise ValueError("expected_key_version must be a non-empty string.")
        if (
            encryption_key_version is not None
            and encryption_key_version != expected_key_version
        ):
            raise ValueError(
                "encryption_key_version must match expected_key_version when both are supplied."
            )

    ts = _as_utc(now) if now is not None else _utc_now()
    values: dict[str, object] = {
        "processing_status": "processed",
        "processing_started_at": None,
        "processed_at": ts,
        "processing_error": None,
        "updated_at": ts,
    }
    if extraction_method is not None:
        values["extraction_method"] = extraction_method
    if page_count is not None:
        values["page_count"] = page_count
    if ocr_applied is not None:
        values["ocr_applied"] = ocr_applied
    if extracted_text_encrypted is not None:
        values["extracted_text_encrypted"] = extracted_text_encrypted
    if text_encryption_nonce is not None:
        values["text_encryption_nonce"] = text_encryption_nonce
    if encryption_key_version is not None:
        values["encryption_key_version"] = encryption_key_version

    conditions = [
        Document.id == document_id,
        Document.processing_status == "processing",
        Document.processing_attempts == expected_attempt,
    ]
    if expected_key_version is not None:
        conditions.append(Document.encryption_key_version == expected_key_version)

    result = db.execute(
        update(Document)
        .where(*conditions)
        .values(**values)
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.commit()
    return True


def mark_document_failed(
    db: Session,
    document_id: UUID,
    *,
    error_message: str,
    expected_attempt: int | None = None,
    expected_statuses: tuple[str, ...] = ("uploaded", "queued", "processing"),
    now: datetime | None = None,
) -> bool:
    """Transition a matching document to 'failed' with optional attempt fencing and sanitized error."""
    if expected_attempt is not None and expected_attempt <= 0:
        raise ValueError("expected_attempt must be positive.")
    ts = _as_utc(now) if now is not None else _utc_now()
    clean_error = " ".join((error_message or "Document processing failed.").split())[:300]

    conditions = [
        Document.id == document_id,
        Document.processing_status.in_(expected_statuses),
    ]
    if expected_attempt is not None:
        conditions.append(Document.processing_attempts == expected_attempt)

    result = db.execute(
        update(Document)
        .where(*conditions)
        .values(
            processing_status="failed",
            processing_started_at=None,
            processed_at=ts,
            processing_error=clean_error,
            updated_at=ts,
        )
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.commit()
    return True


def release_cancelled_document(
    db: Session,
    document_id: UUID,
    *,
    expected_attempt: int,
    max_attempts: int = 3,
    now: datetime | None = None,
) -> str | None:
    """Distinguish shutdown cancellation from timeout/failure while releasing a claimed job."""
    if expected_attempt <= 0:
        raise ValueError("expected_attempt must be positive.")
    if max_attempts <= 0:
        raise ValueError("max_attempts must be positive.")
    ts = _as_utc(now) if now is not None else _utc_now()

    if expected_attempt < max_attempts:
        result = db.execute(
            update(Document)
            .where(
                Document.id == document_id,
                Document.processing_status == "processing",
                Document.processing_attempts == expected_attempt,
                Document.processing_attempts < max_attempts,
            )
            .values(
                processing_status="uploaded",
                processing_started_at=None,
                processing_error="Document processing cancelled during worker shutdown.",
                updated_at=ts,
            )
        )
        if result.rowcount == 1:
            db.commit()
            return "requeued"
        db.rollback()
        return None

    result = db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.processing_status == "processing",
            Document.processing_attempts == expected_attempt,
            Document.processing_attempts >= max_attempts,
        )
        .values(
            processing_status="failed",
            processing_started_at=None,
            processed_at=ts,
            processing_error="Document processing cancelled during shutdown and maximum retry attempts exceeded.",
            updated_at=ts,
        )
    )
    if result.rowcount == 1:
        db.commit()
        return "failed"
    db.rollback()
    return None


def recover_stale_jobs(
    db: Session,
    *,
    stale_after_seconds: int = 300,
    max_attempts: int = 3,
    now: datetime | None = None,
) -> StaleJobRecoveryResult:
    """Atomically reconcile stale 'queued' and 'processing' jobs older than `stale_after_seconds`."""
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

    candidates = db.execute(
        select(Document.id, Document.processing_status, Document.processing_attempts)
        .where(or_(stale_processing_cond, stale_queued_cond))
        .order_by(Document.created_at.asc())
    ).all()

    requeue_ids: list[UUID] = []
    failed_ids: list[UUID] = []

    for doc_id, status, attempts in candidates:
        status_cond = stale_processing_cond if status == "processing" else stale_queued_cond
        if attempts < max_attempts:
            result = db.execute(
                update(Document)
                .where(
                    Document.id == doc_id,
                    status_cond,
                    Document.processing_attempts < max_attempts,
                )
                .values(
                    processing_status="uploaded",
                    processing_started_at=None,
                    processing_error="Previous processing run was interrupted before completion.",
                    updated_at=ts,
                )
            )
            if result.rowcount == 1:
                requeue_ids.append(doc_id)
        else:
            result = db.execute(
                update(Document)
                .where(
                    Document.id == doc_id,
                    status_cond,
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
            if result.rowcount == 1:
                failed_ids.append(doc_id)

    db.commit()
    return StaleJobRecoveryResult(
        requeue_ids=tuple(requeue_ids),
        failed_ids=tuple(failed_ids),
    )


class BoundedDocumentWorker:
    """Bounded single-process asyncio document worker keeping PostgreSQL as the state source of truth."""

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session],
        processor: (
            DocumentJobProcessor
            | AsyncDocumentJobProcessor
            | Callable[..., None | Awaitable[None]]
        ),
        max_concurrent_jobs: int = 2,
        max_queued_jobs: int = 32,
        stale_after_seconds: int = 300,
        max_attempts: int = 3,
        job_timeout_seconds: float = 30.0,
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

        self._session_factory = session_factory
        self._processor = processor
        self._max_concurrent_jobs = max_concurrent_jobs
        self._max_queued_jobs = max_queued_jobs
        self._stale_after_seconds = stale_after_seconds
        self._max_attempts = max_attempts
        self._job_timeout_seconds = float(job_timeout_seconds)

        self._queue: asyncio.Queue[UUID | None] | None = None
        self._enqueue_lock = asyncio.Lock()
        self._lifecycle_lock = asyncio.Lock()
        self._pending_ids: set[UUID] = set()
        self._active_sync_futures: dict[UUID, asyncio.Future[None]] = {}
        self._active_cancel_events: dict[UUID, threading.Event] = {}
        self._worker_tasks: list[asyncio.Task[None]] = []
        self._running = False
        self._accepting = False

    def is_running(self) -> bool:
        return self._running and self._accepting

    def pending_count(self) -> int:
        return len(self._pending_ids)

    def _run_recovery_sync(self) -> StaleJobRecoveryResult:
        with self._session_factory() as db:
            return recover_stale_jobs(
                db,
                stale_after_seconds=self._stale_after_seconds,
                max_attempts=self._max_attempts,
            )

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
        if not document_ids:
            return
        with self._session_factory() as db:
            for doc_id in document_ids:
                restore_queued_document(db, doc_id)

    def _claim_attempt_sync(self, document_id: UUID) -> int | None:
        with self._session_factory() as db:
            claimed = claim_document_job(
                db,
                document_id,
                max_attempts=self._max_attempts,
            )
            if claimed is None:
                return None
            return int(claimed.processing_attempts)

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

    def _verify_completion_sync(self, document_id: UUID, expected_attempt: int) -> None:
        with self._session_factory() as db:
            row = db.execute(
                select(Document.processing_status, Document.processing_attempts).where(
                    Document.id == document_id
                )
            ).one_or_none()
            if (
                row is not None
                and row[0] == "processing"
                and int(row[1]) == expected_attempt
            ):
                logger.warning(
                    "Document processor returned without transitioning job status",
                    extra={"document_id": str(document_id)},
                )
                mark_document_failed(
                    db,
                    document_id,
                    error_message="Document processor completed without transitioning job status.",
                    expected_attempt=expected_attempt,
                    expected_statuses=("processing",),
                )

    def _run_sync_processor_attempt(
        self,
        document_id: UUID,
        expected_attempt: int,
        cancel_event: threading.Event,
    ) -> None:
        if cancel_event.is_set():
            return

        proc_db = self._session_factory()
        try:
            if hasattr(self._processor, "process_document"):
                res = self._processor.process_document(proc_db, document_id)  # type: ignore[union-attr]
            else:
                res = self._processor(proc_db, document_id)  # type: ignore[operator]
            if inspect.isawaitable(res):
                raise TypeError(
                    "Sync worker path received an awaitable; implement AsyncDocumentJobProcessor instead."
                )
        except Exception as exc:
            try:
                proc_db.rollback()
            except Exception:
                pass
            logger.warning(
                "Document job processing failed",
                extra={"document_id": str(document_id), "error_type": type(exc).__name__},
            )
            if not cancel_event.is_set():
                with self._session_factory() as fail_db:
                    mark_document_failed(
                        fail_db,
                        document_id,
                        error_message=f"Document processing failed ({type(exc).__name__}).",
                        expected_attempt=expected_attempt,
                        expected_statuses=("processing",),
                    )
        finally:
            try:
                proc_db.rollback()
            except Exception:
                pass
            proc_db.close()

    def _resolve_async_invocation(
        self,
        document_id: UUID,
        cancel_event: threading.Event,
    ) -> Awaitable[None] | None:
        async_method = getattr(self._processor, "process_document_async", None)
        if inspect.iscoroutinefunction(async_method):
            return async_method(
                document_id,
                session_factory=self._session_factory,
                cancel_event=cancel_event,
            )

        sync_or_async_method = getattr(self._processor, "process_document", None)
        if inspect.iscoroutinefunction(sync_or_async_method):
            return sync_or_async_method(self._session_factory, document_id)

        if inspect.iscoroutinefunction(self._processor):
            return self._processor(self._session_factory, document_id)

        return None

    async def _execute_job(self, document_id: UUID) -> None:
        loop = asyncio.get_running_loop()
        claim_future = loop.run_in_executor(None, self._claim_attempt_sync, document_id)
        try:
            claimed_attempt = await asyncio.shield(claim_future)
        except asyncio.CancelledError:
            try:
                claimed_on_cancel = await claim_future
                if claimed_on_cancel is not None:
                    await asyncio.to_thread(
                        self._release_cancelled_sync,
                        document_id,
                        claimed_on_cancel,
                    )
            except Exception:
                pass
            raise
        finally:
            if claim_future.done():
                pass

        if claimed_attempt is None:
            self._pending_ids.discard(document_id)
            return

        cancel_event = threading.Event()
        self._active_cancel_events[document_id] = cancel_event
        try:
            async_awaitable = self._resolve_async_invocation(document_id, cancel_event)
            if async_awaitable is not None:
                try:
                    await asyncio.wait_for(async_awaitable, timeout=self._job_timeout_seconds)
                except TimeoutError:
                    cancel_event.set()
                    logger.warning(
                        "Async document job timed out",
                        extra={"document_id": str(document_id)},
                    )
                    await asyncio.to_thread(
                        self._mark_failed_sync,
                        document_id,
                        claimed_attempt,
                        "Document processing timed out.",
                    )
                except asyncio.CancelledError:
                    cancel_event.set()
                    try:
                        await asyncio.to_thread(
                            self._release_cancelled_sync,
                            document_id,
                            claimed_attempt,
                        )
                    except Exception:
                        pass
                    raise
                except Exception as exc:
                    logger.warning(
                        "Async document job processing failed",
                        extra={"document_id": str(document_id), "error_type": type(exc).__name__},
                    )
                    await asyncio.to_thread(
                        self._mark_failed_sync,
                        document_id,
                        claimed_attempt,
                        f"Document processing failed ({type(exc).__name__}).",
                    )
                else:
                    await asyncio.to_thread(
                        self._verify_completion_sync,
                        document_id,
                        claimed_attempt,
                    )
            else:
                exec_future = loop.run_in_executor(
                    None,
                    self._run_sync_processor_attempt,
                    document_id,
                    claimed_attempt,
                    cancel_event,
                )
                self._active_sync_futures[document_id] = exec_future

                def _cleanup_sync_future(_fut: asyncio.Future[None]) -> None:
                    if self._active_sync_futures.get(document_id) is _fut:
                        self._active_sync_futures.pop(document_id, None)

                exec_future.add_done_callback(_cleanup_sync_future)

                try:
                    await asyncio.wait_for(
                        asyncio.shield(exec_future),
                        timeout=self._job_timeout_seconds,
                    )
                except TimeoutError:
                    cancel_event.set()
                    logger.warning(
                        "Document job timed out",
                        extra={"document_id": str(document_id)},
                    )
                    await asyncio.to_thread(
                        self._mark_failed_sync,
                        document_id,
                        claimed_attempt,
                        "Document processing timed out.",
                    )
                except asyncio.CancelledError:
                    cancel_event.set()
                    try:
                        await asyncio.to_thread(
                            self._release_cancelled_sync,
                            document_id,
                            claimed_attempt,
                        )
                    except Exception:
                        pass
                    raise
                else:
                    await asyncio.to_thread(
                        self._verify_completion_sync,
                        document_id,
                        claimed_attempt,
                    )
        finally:
            if self._active_cancel_events.get(document_id) is cancel_event:
                self._active_cancel_events.pop(document_id, None)
            self._pending_ids.discard(document_id)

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
                    "Unexpected error escaped document worker execution",
                    extra={
                        "document_id": str(item) if item is not None else None,
                        "error_type": type(exc).__name__,
                    },
                )
            finally:
                if self._queue is not None:
                    self._queue.task_done()

    async def startup(self) -> None:
        async with self._lifecycle_lock:
            if self._running:
                return
            self._queue = asyncio.Queue(maxsize=self._max_queued_jobs)
            self._running = True
            self._accepting = True

            recovery = await asyncio.to_thread(self._run_recovery_sync)
            self._worker_tasks = [
                asyncio.create_task(self._worker_loop())
                for _ in range(self._max_concurrent_jobs)
            ]

            for doc_id in recovery.requeue_ids:
                enqueued = await self.enqueue(doc_id)
                if not enqueued:
                    logger.warning(
                        "Recovered stale document left uploaded due to bounded capacity",
                        extra={"document_id": str(doc_id)},
                    )

    async def enqueue(self, document_id: UUID) -> bool:
        loop = asyncio.get_running_loop()
        async with self._enqueue_lock:
            if not self._running or not self._accepting or self._queue is None:
                return False
            if document_id in self._active_sync_futures:
                return False
            if document_id in self._pending_ids:
                return True
            if self._queue.full():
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
                if (
                    not self._running
                    or not self._accepting
                    or self._queue is None
                    or self._queue.full()
                ):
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

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        if timeout_seconds < 0.0:
            raise ValueError("timeout_seconds must be non-negative.")

        async with self._lifecycle_lock:
            if not self._running and not self._worker_tasks:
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
                    for cancel_ev in self._active_cancel_events.values():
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

            if self._queue is not None:
                while not self._queue.empty():
                    try:
                        self._queue.get_nowait()
                        self._queue.task_done()
                    except asyncio.QueueEmpty:
                        break

            self._running = False
            self._pending_ids.clear()
            self._queue = None
