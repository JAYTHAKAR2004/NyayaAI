"""Copy-on-write AES-256-GCM encryption key rotation service (M2-04 v4.0 §6.8).

Enforces P-07, P-12, C-29, and OD-21 compatibility:
- Refuses rotation while ``documents.processing_status == 'processing'``.
- Decrypts both encrypted file blob AND encrypted extracted-text envelope (if present)
  using ``old_key_version``; re-encrypts both with fresh CSPRNG 12-byte nonces under
  ``target_key_version`` using the Phase 1 AAD builders.
- Stages and publishes the new physical blob **before** switching PostgreSQL metadata.
- Atomic ``Txn Rot-F`` follows strict lock order:
  ``users (FOR SHARE)`` -> ``documents (FOR UPDATE)`` -> ``storage_blobs (ORDER BY blob_key FOR UPDATE)``
  -> ``document_storage_intents``.
- Deactivates ``old_key -> CLEANUP_PENDING`` **before** activating ``new_key -> ACTIVE``
  to satisfy ``uq_storage_blobs_active_doc``.
- Schedules a ``PURGE`` intent for ``old_key`` and never deletes ``old_key`` if rotation fails.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import Document
from app.models.document_storage import DocumentStorageIntent, StorageBlob
from app.models.user import User
from app.services.document_crypto import (
    DocumentKeyring,
    decrypt_document_bytes,
    decrypt_document_text,
    encrypt_document_bytes,
    encrypt_document_text,
)
from app.services.document_storage_service import (
    StorageServiceProtocol,
    generate_blob_key,
    mark_blob_purged,
)

logger = logging.getLogger(__name__)


class KeyRotationError(RuntimeError):
    """Base error for document copy-on-write key rotation failures."""


class KeyRotationConflictError(KeyRotationError):
    """Raised when document is processing, deleted, or modified concurrently during rotation."""


@dataclass(frozen=True, slots=True)
class KeyRotationResult:
    """Summary of a completed copy-on-write document key rotation."""

    document_id: uuid.UUID
    old_key_version: str
    new_key_version: str
    old_blob_key: str
    new_blob_key: str
    rotated: bool


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def rotate_document_key(
    session_factory,
    *,
    document_id: uuid.UUID,
    target_key_version: str,
    keyring: DocumentKeyring,
    storage: StorageServiceProtocol,
    lease_seconds: int = 120,
    audit_ttl_seconds: int = 7776000,
    now: datetime | None = None,
) -> KeyRotationResult:
    """Perform copy-on-write AES-256-GCM key rotation for one document (v4.0 §6.8)."""
    # Validate target key exists before touching storage or DB.
    keyring.get_key(target_key_version)
    ts = _as_utc(now) if now is not None else _utc_now()

    # Step 1: Read current document state (abort early if missing, processing, or already rotated).
    with session_factory() as db:
        doc = db.get(Document, document_id)
        if doc is None:
            raise KeyRotationConflictError("Document not found.")
        if doc.processing_status == "processing":
            raise KeyRotationConflictError("Cannot rotate encryption key while document is processing.")
        old_version = doc.encryption_key_version
        old_blob_key = doc.storage_key
        old_file_nonce = doc.file_encryption_nonce
        old_text_cipher = doc.extracted_text_encrypted
        old_text_nonce = doc.text_encryption_nonce
        sha256_checksum = doc.sha256_checksum
        user_id = doc.user_id

    if old_version == target_key_version:
        return KeyRotationResult(
            document_id=document_id,
            old_key_version=old_version,
            new_key_version=target_key_version,
            old_blob_key=old_blob_key,
            new_blob_key=old_blob_key,
            rotated=False,
        )

    # Step 2: Decrypt both payloads under old_version and re-encrypt under target_key_version.
    old_ciphertext = storage.read_blob(old_blob_key)
    plaintext = decrypt_document_bytes(
        ciphertext=old_ciphertext,
        nonce_b64=old_file_nonce,
        document_id=document_id,
        user_id=user_id,
        sha256_checksum=sha256_checksum,
        key_version=old_version,
        keyring=keyring,
    )
    new_blob_enc = encrypt_document_bytes(
        plaintext=plaintext,
        document_id=document_id,
        user_id=user_id,
        keyring=keyring,
        key_version=target_key_version,
        sha256_checksum=sha256_checksum,
    )

    new_text_cipher: str | None = None
    new_text_nonce: str | None = None
    if old_text_cipher is not None and old_text_nonce is not None:
        envelope = decrypt_document_text(
            ciphertext_b64=old_text_cipher,
            nonce_b64=old_text_nonce,
            document_id=document_id,
            user_id=user_id,
            key_version=old_version,
            keyring=keyring,
        )
        reencrypted_text = encrypt_document_text(
            envelope=envelope,
            document_id=document_id,
            user_id=user_id,
            keyring=keyring,
            key_version=target_key_version,
        )
        new_text_cipher = reencrypted_text.ciphertext_b64
        new_text_nonce = reencrypted_text.nonce_b64

    # Step 3: Reserve staging dir + new storage_blobs/ROTATION intent (P-16: mkdir before Txn R).
    new_staging_dir_id = uuid.uuid4()
    new_blob_key = generate_blob_key(document_id)
    storage.create_staging_dir(new_staging_dir_id)
    published = False
    rotation_intent_id: uuid.UUID | None = None

    try:
        with session_factory() as db:
            new_blob_row = StorageBlob(
                blob_key=new_blob_key,
                document_id=document_id,
                user_id=user_id,
                staging_dir_id=new_staging_dir_id,
                state="RESERVED",
                lease_expires_at=ts + timedelta(seconds=lease_seconds),
                created_at=ts,
                updated_at=ts,
            )
            rot_intent = DocumentStorageIntent(
                kind="ROTATION",
                user_id=user_id,
                document_id=document_id,
                blob_key=new_blob_key,
                state="RESERVED",
                created_at=ts,
                updated_at=ts,
            )
            db.add(new_blob_row)
            db.flush()
            db.add(rot_intent)
            db.commit()
            rotation_intent_id = rot_intent.id

        # Step 4: Write, fsync, and publish new encrypted blob BEFORE switching DB pointer.
        storage.write_staged_blob(new_staging_dir_id, new_blob_enc.ciphertext)
        storage.publish_staged_blob(new_staging_dir_id, new_blob_key)
        published = True

        # Verify published ciphertext decrypts cleanly under target_key_version prior to switch.
        verify_bytes = decrypt_document_bytes(
            ciphertext=storage.read_blob(new_blob_key),
            nonce_b64=new_blob_enc.nonce_b64,
            document_id=document_id,
            user_id=user_id,
            sha256_checksum=sha256_checksum,
            key_version=target_key_version,
            keyring=keyring,
        )
        if verify_bytes != plaintext:
            raise KeyRotationError("Rotated blob verification failed.")

        # Step 5: Atomic Txn Rot-F (strict lock order: users FOR SHARE -> documents FOR UPDATE
        #         -> storage_blobs ORDER BY blob_key FOR UPDATE -> intents).
        with session_factory() as db:
            user_stmt = select(User.id, User.is_active).where(User.id == user_id)
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                user_stmt = user_stmt.with_for_update(read=True)
            user_row = db.execute(user_stmt).one_or_none()
            if user_row is None or not bool(user_row[1]):
                raise KeyRotationConflictError("User account is missing or inactive.")

            doc_stmt = select(Document).where(Document.id == document_id)
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                doc_stmt = doc_stmt.with_for_update()
            doc = db.execute(doc_stmt).scalar_one_or_none()
            if doc is None:
                raise KeyRotationConflictError("Document was deleted during rotation.")
            if doc.processing_status == "processing":
                raise KeyRotationConflictError(
                    "Document entered processing during rotation; aborting."
                )
            if doc.encryption_key_version != old_version or doc.storage_key != old_blob_key:
                raise KeyRotationConflictError(
                    "Document encryption state changed concurrently during rotation."
                )
            if doc.extracted_text_encrypted != old_text_cipher or doc.text_encryption_nonce != old_text_nonce:
                raise KeyRotationConflictError(
                    "Document extracted text changed concurrently during rotation."
                )

            ordered_keys = sorted((old_blob_key, new_blob_key))
            blobs_stmt = (
                select(StorageBlob)
                .where(StorageBlob.blob_key.in_(ordered_keys))
                .order_by(StorageBlob.blob_key.asc())
            )
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                blobs_stmt = blobs_stmt.with_for_update()
            blobs_by_key = {b.blob_key: b for b in db.execute(blobs_stmt).scalars().all()}

            new_blob = blobs_by_key.get(new_blob_key)
            if new_blob is None or new_blob.state != "RESERVED":
                raise KeyRotationConflictError("Rotation target blob was fenced concurrently.")

            old_blob = blobs_by_key.get(old_blob_key)
            # CRITICAL (uq_storage_blobs_active_doc): deactivate old BEFORE activating new!
            if old_blob is not None and old_blob.state == "ACTIVE":
                old_blob.state = "CLEANUP_PENDING"
                old_blob.lease_expires_at = None
                old_blob.updated_at = ts
                db.flush()

            new_blob.state = "ACTIVE"
            new_blob.lease_expires_at = None
            new_blob.updated_at = ts

            if old_blob is not None:
                existing_purge = db.execute(
                    select(DocumentStorageIntent.id).where(
                        DocumentStorageIntent.blob_key == old_blob_key,
                        DocumentStorageIntent.kind == "PURGE",
                    )
                ).one_or_none()
                if existing_purge is None:
                    db.add(
                        DocumentStorageIntent(
                            kind="PURGE",
                            user_id=user_id,
                            document_id=document_id,
                            blob_key=old_blob_key,
                            state="CLEANUP_PENDING",
                            audit_expires_at=ts + timedelta(seconds=audit_ttl_seconds),
                            created_at=ts,
                            updated_at=ts,
                        )
                    )

            rot_intent_row = (
                db.get(DocumentStorageIntent, rotation_intent_id)
                if rotation_intent_id is not None
                else None
            )
            if rot_intent_row is not None:
                rot_intent_row.state = "COMMITTED"
                rot_intent_row.audit_expires_at = ts + timedelta(seconds=audit_ttl_seconds)
                rot_intent_row.updated_at = ts

            # Switch all 5 Document encryption columns atomically.
            doc.storage_key = new_blob_key
            doc.encryption_key_version = target_key_version
            doc.file_encryption_nonce = new_blob_enc.nonce_b64
            doc.extracted_text_encrypted = new_text_cipher
            doc.text_encryption_nonce = new_text_nonce
            doc.updated_at = ts

            db.commit()
    except BaseException:
        # Clean up failed candidate blob without ever touching old_blob_key.
        if published:
            try:
                storage.purge_blob(new_blob_key)
            except Exception:
                pass
        try:
            storage.cleanup_staging_dir(new_staging_dir_id)
        except Exception:
            pass
        if rotation_intent_id is not None:
            try:
                with session_factory() as cleanup_db:
                    b = cleanup_db.get(StorageBlob, new_blob_key)
                    if b is not None and b.state == "RESERVED":
                        b.state = "CLEANUP_PENDING"
                        b.lease_expires_at = None
                        b.updated_at = _utc_now()
                    ri = cleanup_db.get(DocumentStorageIntent, rotation_intent_id)
                    if ri is not None and ri.state == "RESERVED":
                        ri.state = "CLEANUP_PENDING"
                        ri.updated_at = _utc_now()
                    cleanup_db.commit()
            except Exception:
                pass
        raise

    # Step 6: Best-effort cleanup of superseded staging dir & old ciphertext (idempotent).
    try:
        storage.cleanup_staging_dir(new_staging_dir_id)
    except Exception:
        pass
    try:
        storage.purge_blob(old_blob_key)
        with session_factory() as db:
            mark_blob_purged(db, blob_key=old_blob_key, audit_ttl_seconds=audit_ttl_seconds)
    except Exception as exc:
        logger.warning(
            "Deferred purge of superseded blob after rotation",
            extra={"document_id": str(document_id), "error_type": type(exc).__name__},
        )

    return KeyRotationResult(
        document_id=document_id,
        old_key_version=old_version,
        new_key_version=target_key_version,
        old_blob_key=old_blob_key,
        new_blob_key=new_blob_key,
        rotated=True,
    )
