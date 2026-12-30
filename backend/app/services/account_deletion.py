"""Three-phase per-document account deletion protocol (M2-04 P-04 / P-21 / C-26).

Implements the reviewed lock-safe account deletion workflow without introducing an
unapproved schema migration (explicit deletion-resumption marker OD-23 remains pending
owner approval; until approved, Phase 1 sets ``is_active=False`` and increments
``token_version`` to immediately fence new uploads and revoke active JWTs):

- **Phase 1 (Fence):** Acquire ``users FOR UPDATE``, set ``is_active=False``, increment
  ``token_version``, commit. Concurrent uploads/rotations holding ``users FOR SHARE``
  block cleanly and fail closed once Phase 1 commits.
- **Phase 2 (Per-document cleanup):** Process one document per transaction (avoids multi-row
  deadlocks with ``recover_stale_jobs_per_document`` and complaint deletions), transitioning
  active ``storage_blobs`` to ``CLEANUP_PENDING``, inserting ``PURGE`` intents, scrubbing
  user references, and deleting ``documents`` rows. Best-effort physical unlink marks blobs
  ``PURGED`` and ``PURGE`` intents ``DONE``.
- **Phase 3 (Scrub & delete user):** Confirm zero remaining documents for ``user_id``,
  scrub any remaining ``user_id`` references on ``storage_blobs`` /
  ``document_storage_intents`` (preserving ``ON DELETE SET NULL`` audit/purge duties), and
  delete the ``users`` row.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_storage import DocumentStorageIntent, StorageBlob
from app.models.user import User
from app.services.document_storage_service import (
    StorageServiceProtocol,
    delete_document_with_purge_intent,
    mark_blob_purged,
)

logger = logging.getLogger(__name__)


class AccountDeletionError(RuntimeError):
    """Base error for account deletion workflow failures."""


class AccountDeletionNotFoundError(AccountDeletionError):
    """Raised when the target user account does not exist."""


@dataclass(frozen=True, slots=True)
class AccountDeletionResult:
    """Summary of a completed or resumed account deletion run."""

    user_id: uuid.UUID
    documents_deleted: int
    blobs_purged: int
    user_deleted: bool


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def delete_user_account_and_documents(
    session_factory,
    *,
    user_id: uuid.UUID,
    storage: StorageServiceProtocol | None = None,
    audit_ttl_seconds: int = 7776000,
) -> AccountDeletionResult:
    """Execute the 3-phase idempotent account-deletion protocol (P-04 / P-21 / C-26)."""
    ts = _utc_now()

    # Phase 1: Acquire users FOR UPDATE, revoke auth & fence uploads/rotations immediately.
    with session_factory() as db:
        stmt = select(User).where(User.id == user_id)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        user = db.execute(stmt).scalar_one_or_none()
        if user is None:
            db.rollback()
            raise AccountDeletionNotFoundError("User account not found.")
        if user.is_active:
            user.is_active = False
        user.token_version = int(user.token_version) + 1
        user.updated_at = ts
        db.commit()

    # Phase 2: Delete documents strictly one per transaction (no multi-row deadlock risk).
    documents_deleted = 0
    purge_keys: list[str] = []
    while True:
        with session_factory() as db:
            next_doc_id = db.execute(
                select(Document.id)
                .where(Document.user_id == user_id)
                .order_by(Document.created_at.asc(), Document.id.asc())
                .limit(1)
            ).scalar_one_or_none()
            if next_doc_id is None:
                break
            blob_key = delete_document_with_purge_intent(
                db,
                document_id=next_doc_id,
                user_id=user_id,
                audit_ttl_seconds=audit_ttl_seconds,
            )
            if blob_key is not None:
                documents_deleted += 1
                purge_keys.append(blob_key)

    # Also collect any remaining CLEANUP_PENDING blobs for this user (e.g. from aborted uploads).
    with session_factory() as db:
        extra_keys = db.execute(
            select(StorageBlob.blob_key).where(
                StorageBlob.user_id == user_id,
                StorageBlob.state == "CLEANUP_PENDING",
            )
        ).scalars().all()
        for key in extra_keys:
            if key not in purge_keys:
                purge_keys.append(key)

    blobs_purged = 0
    if storage is not None:
        for blob_key in purge_keys:
            try:
                storage.purge_blob(blob_key)
                with session_factory() as db:
                    if mark_blob_purged(db, blob_key=blob_key, audit_ttl_seconds=audit_ttl_seconds):
                        blobs_purged += 1
            except Exception as exc:
                logger.warning(
                    "Deferred blob purge during account deletion",
                    extra={"error_type": type(exc).__name__},
                )

    # Phase 3: Scrub PII/user references (preserving purge/audit obligations) and delete User.
    with session_factory() as db:
        remaining_docs = db.execute(
            select(func.count(Document.id)).where(Document.user_id == user_id)
        ).scalar_one()
        if int(remaining_docs) > 0:
            db.rollback()
            raise AccountDeletionError(
                "Documents remain for user; retry account deletion to resume."
            )

        # Scrub user_id on intents & blobs first (ON DELETE SET NULL preserved for raw deletes).
        db.execute(
            update(DocumentStorageIntent)
            .where(DocumentStorageIntent.user_id == user_id)
            .values(user_id=None, updated_at=_utc_now())
        )
        db.execute(
            update(StorageBlob)
            .where(StorageBlob.user_id == user_id)
            .values(user_id=None, updated_at=_utc_now())
        )

        user_stmt = select(User).where(User.id == user_id)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            user_stmt = user_stmt.with_for_update()
        user_row = db.execute(user_stmt).scalar_one_or_none()
        user_deleted = False
        if user_row is not None:
            db.delete(user_row)
            user_deleted = True
        db.commit()

    return AccountDeletionResult(
        user_id=user_id,
        documents_deleted=documents_deleted,
        blobs_purged=blobs_purged,
        user_deleted=user_deleted,
    )
