"""Private encrypted blob storage service and PostgreSQL lifecycle transitions (M2-04).

Implements the storage boundary for C-25 / P-16 / OD-15 / OD-16 / OD-17 / P-21 / P-24:
- Canonical shard keys matching ``STORAGE_BLOB_KEY_PATTERN``.
- Strict containment under the configured private storage root (blocks traversal, NULs,
  backslashes, absolute paths, and symlink components).
- Staging-before-Txn-R directory creation (P-16) and durable file/dir fsync ordering.
- Linux ``renameat2(RENAME_NOREPLACE)`` probe and wrapper via ``ctypes(..., use_errno=True)``;
  non-Linux platforms explicitly report ``production_safe=False`` because Linux VFS
  ``S_DEAD`` / ``renameat2`` / ``O_NOFOLLOW`` guarantees cannot be verified on Windows.
- Option A best-effort reader semantics (OD-17): ``ENOENT`` maps cleanly to
  ``StorageBlobNotFoundError`` (HTTP 404). No ``storage_blob_readers`` table.
- Strict PostgreSQL lock ordering for ``Txn R`` and ``Txn F``:
  ``users (FOR SHARE)`` -> ``complaints (FOR SHARE, owner-scoped)`` -> per-user advisory lock
  -> ``storage_blobs`` -> ``document_storage_intents`` -> ``documents``.

Security note:
- Never stores plaintext documents on disk; callers pass AES-256-GCM ciphertext bytes only.
- Never stores user-controlled filenames in filesystem paths.
- Linux target-filesystem ``S_DEAD`` / ``dm-flakey`` empirical verification remains a
  separate production gate (see M2-04 v4.0 §5.3 / §18).
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import errno
import hashlib
import logging
import os
from pathlib import Path
import platform
import stat
import sys
from typing import Protocol, runtime_checkable
import uuid

from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.complaint import Complaint
from app.models.document import Document
from app.models.document_storage import (
    STORAGE_BLOB_KEY_RE,
    DocumentStorageIntent,
    StorageBlob,
)
from app.models.user import User

logger = logging.getLogger(__name__)

_RENAME_NOREPLACE = 1
_AT_FDCWD = -100
_OBJECTS_DIR_NAME = "objects"
_STAGING_DIR_NAME = "staging"
_STAGED_BLOB_FILENAME = "blob.enc"
_DEFAULT_UPLOAD_LEASE_SECONDS = 120
_DEFAULT_USER_QUOTA_LOCK_NAMESPACE = 0x4E594151  # "NYAQ"


class StorageError(RuntimeError):
    """Base error for private encrypted document storage operations."""


class StoragePathError(StorageError):
    """Raised when a blob key or staging identifier fails strict path validation."""


class StorageBlobNotFoundError(StorageError):
    """Raised when an encrypted blob does not exist on disk (Option A ENOENT -> 404)."""


class StorageConflictError(StorageError):
    """Raised when attempting to overwrite an existing published object or staging file."""


class StorageLifecycleError(StorageError):
    """Base error for PostgreSQL storage-intent and blob-state transitions."""


class StorageIdempotencyConflictError(StorageLifecycleError):
    """Raised on concurrent in-flight same-key upload or consumed idempotency key (HTTP 409)."""


class StorageIdempotencyMismatchError(StorageLifecycleError):
    """Raised when an idempotency key is reused with a different request fingerprint (HTTP 422)."""


class StorageDocumentDeletedError(StorageLifecycleError):
    """Raised when replaying a COMMITTED idempotency key whose document was deleted (HTTP 410)."""


class StorageQuotaExceededError(StorageLifecycleError):
    """Raised when a user exceeds configured storage byte or document count quota (HTTP 413/409)."""


class StorageComplaintNotFoundError(StorageLifecycleError):
    """Raised when complaint_id does not exist or is not owned by the authenticated user (P-24)."""


class StorageUserInactiveError(StorageLifecycleError):
    """Raised when the user row is missing or inactive under the FOR SHARE fence (P-21)."""


@dataclass(frozen=True, slots=True)
class StorageCapabilities:
    """Truthful runtime probe of target filesystem publication guarantees."""

    platform_system: str
    supports_o_nofollow: bool
    supports_renameat2_noreplace: bool
    production_safe: bool
    notes: str


@dataclass(frozen=True, slots=True)
class UploadReservation:
    """Result of reserving an upload intent and blob record (Txn R)."""

    intent_id: uuid.UUID
    document_id: uuid.UUID
    blob_key: str
    staging_dir_id: uuid.UUID
    lease_expires_at: datetime
    replayed: bool = False
    existing_document_id: uuid.UUID | None = None


@dataclass(frozen=True, slots=True)
class StoragePurgeCandidate:
    """Blob key eligible for physical unlink under CLEANUP_PENDING."""

    blob_key: str
    document_id: uuid.UUID


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_blob_key(document_id: uuid.UUID) -> str:
    """Generate a canonical immutable ``objects/xx/yy/<doc_hex>_<rand_hex>.enc`` key."""
    if not isinstance(document_id, uuid.UUID):
        raise StoragePathError("document_id must be a UUID instance.")
    doc_hex = document_id.hex
    rand_hex = uuid.uuid4().hex
    key = f"{_OBJECTS_DIR_NAME}/{doc_hex[:2]}/{doc_hex[2:4]}/{doc_hex}_{rand_hex}.enc"
    return validate_blob_key(key)


def validate_blob_key(blob_key: str) -> str:
    """Validate that ``blob_key`` strictly matches the canonical immutable object pattern."""
    if not isinstance(blob_key, str):
        raise StoragePathError("blob_key must be a string.")
    if "\x00" in blob_key or "\\" in blob_key or blob_key.startswith("/"):
        raise StoragePathError("blob_key contains prohibited path characters.")
    if not STORAGE_BLOB_KEY_RE.fullmatch(blob_key):
        raise StoragePathError("blob_key does not match canonical storage key format.")
    return blob_key


def validate_staging_dir_id(staging_dir_id: uuid.UUID) -> str:
    """Return canonical lowercase UUID string for a staging directory."""
    if not isinstance(staging_dir_id, uuid.UUID):
        raise StoragePathError("staging_dir_id must be a UUID instance.")
    return str(staging_dir_id)


def compute_upload_fingerprint(
    *,
    sha256_checksum: str,
    size_bytes: int,
    file_extension: str,
) -> str:
    """Compute canonical lowercase 64-hex SHA-256 request fingerprint (C-23)."""
    if not isinstance(sha256_checksum, str) or len(sha256_checksum) != 64:
        raise ValueError("sha256_checksum must be a 64-character hex string.")
    if type(size_bytes) is not int or size_bytes <= 0:
        raise ValueError("size_bytes must be a positive integer.")
    cleaned_ext = file_extension.strip().lower()
    if cleaned_ext == ".jpeg":
        cleaned_ext = ".jpg"
    payload = f"{sha256_checksum.lower()}:{size_bytes}:{cleaned_ext}".encode("ascii")
    return hashlib.sha256(payload).hexdigest()


def _user_quota_lock_id(user_id: uuid.UUID) -> int:
    """Derive a signed 64-bit per-user advisory transaction lock ID."""
    digest = hashlib.blake2b(
        f"nyayaai-quota:{user_id}".encode("ascii"),
        digest_size=8,
    ).digest()
    return int.from_bytes(digest, "big", signed=True)


def _detect_renameat2() -> tuple[ctypes.CDLL | None, object | None]:
    if sys.platform != "linux":
        return None, None
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        fn = getattr(libc, "renameat2", None)
        if fn is None:
            return None, None
        fn.argtypes = [
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint,
        ]
        fn.restype = ctypes.c_int
        return libc, fn
    except OSError:
        return None, None


def probe_storage_capabilities() -> StorageCapabilities:
    """Report actual runtime OS/filesystem publication guarantees without overclaiming."""
    system_name = platform.system()
    has_nofollow = hasattr(os, "O_NOFOLLOW")
    _, renameat2_fn = _detect_renameat2()
    has_renameat2 = renameat2_fn is not None
    production_safe = bool(system_name == "Linux" and has_nofollow and has_renameat2)
    if production_safe:
        notes = (
            "Linux O_NOFOLLOW and libc.renameat2(RENAME_NOREPLACE) detected. "
            "Target ext4/xfs S_DEAD and dm-flakey fsync tests remain required before production."
        )
    else:
        notes = (
            f"Platform {system_name} lacks verified Linux renameat2(RENAME_NOREPLACE)/S_DEAD semantics; "
            "suitable for local development/testing only, NOT production."
        )
    return StorageCapabilities(
        platform_system=system_name,
        supports_o_nofollow=has_nofollow,
        supports_renameat2_noreplace=has_renameat2,
        production_safe=production_safe,
        notes=notes,
    )


def _fsync_dir(path: Path) -> None:
    """Best-effort directory fsync (POSIX directory FD; no-op on Windows)."""
    if sys.platform == "win32":
        return
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@runtime_checkable
class StorageServiceProtocol(Protocol):
    """Contract for private encrypted blob storage operations."""

    @property
    def capabilities(self) -> StorageCapabilities:
        ...

    def create_staging_dir(self, staging_dir_id: uuid.UUID) -> Path:
        ...

    def write_staged_blob(self, staging_dir_id: uuid.UUID, ciphertext: bytes) -> None:
        ...

    def publish_staged_blob(self, staging_dir_id: uuid.UUID, blob_key: str) -> None:
        ...

    def read_blob(self, blob_key: str) -> bytes:
        ...

    def purge_blob(self, blob_key: str) -> bool:
        ...

    def cleanup_staging_dir(self, staging_dir_id: uuid.UUID) -> bool:
        ...


class LocalPrivateStorageService:
    """Private local filesystem storage service enforcing strict root containment and non-overwrite."""

    def __init__(
        self,
        root_dir: str | Path,
        *,
        require_production_safe: bool = False,
    ) -> None:
        raw_root = Path(root_dir)
        if not str(raw_root).strip():
            raise StoragePathError("Storage root directory must not be blank.")
        self._capabilities = probe_storage_capabilities()
        if require_production_safe and not self._capabilities.production_safe:
            raise StorageError(
                f"Storage root rejected: {self._capabilities.notes}"
            )
        self._root = raw_root.resolve(strict=False)
        self._objects_root = self._root / _OBJECTS_DIR_NAME
        self._staging_root = self._root / _STAGING_DIR_NAME
        self._objects_root.mkdir(parents=True, exist_ok=True)
        self._staging_root.mkdir(parents=True, exist_ok=True)
        for directory in (self._root, self._objects_root, self._staging_root):
            if os.path.islink(directory):
                raise StoragePathError("Storage root directories must not be symlinks.")
        _, self._renameat2_fn = _detect_renameat2()

    @property
    def root_dir(self) -> Path:
        return self._root

    @property
    def capabilities(self) -> StorageCapabilities:
        return self._capabilities

    def _reject_symlink_chain(self, path: Path) -> None:
        """Ensure neither ``path`` nor any parent inside ``self._root`` is a symlink."""
        try:
            rel = path.relative_to(self._root)
        except ValueError as exc:
            raise StoragePathError("Resolved path escapes configured storage root.") from exc

        current = self._root
        if os.path.islink(current):
            raise StoragePathError("Storage root must not be a symlink.")
        for part in rel.parts:
            current = current / part
            try:
                st = os.lstat(current)
            except FileNotFoundError:
                return
            if stat.S_ISLNK(st.st_mode):
                raise StoragePathError("Symlink detected inside private storage root.")

    def _resolve_blob_path(self, blob_key: str) -> Path:
        canonical = validate_blob_key(blob_key)
        candidate = self._root / canonical
        self._reject_symlink_chain(candidate)
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self._objects_root)
        except ValueError as exc:
            raise StoragePathError("Object path escapes objects/ storage root.") from exc
        return resolved

    def _resolve_staging_dir(self, staging_dir_id: uuid.UUID) -> Path:
        sid = validate_staging_dir_id(staging_dir_id)
        candidate = self._staging_root / sid
        self._reject_symlink_chain(candidate)
        resolved = candidate.resolve(strict=False)
        try:
            resolved.relative_to(self._staging_root)
        except ValueError as exc:
            raise StoragePathError("Staging path escapes staging/ storage root.") from exc
        return resolved

    def create_staging_dir(self, staging_dir_id: uuid.UUID) -> Path:
        """Create an exclusive per-intent staging directory before ``Txn R`` (P-16)."""
        staging_dir = self._resolve_staging_dir(staging_dir_id)
        try:
            os.mkdir(staging_dir, 0o700)
        except FileExistsError as exc:
            raise StorageConflictError("Staging directory already exists.") from exc
        _fsync_dir(self._staging_root)
        return staging_dir

    def write_staged_blob(self, staging_dir_id: uuid.UUID, ciphertext: bytes) -> None:
        """Create ``staging/<sid>/blob.enc`` exclusively (O_CREAT|O_EXCL), write, and fsync."""
        if not isinstance(ciphertext, (bytes, bytearray, memoryview)):
            raise TypeError("ciphertext must be bytes-like.")
        staging_dir = self._resolve_staging_dir(staging_dir_id)
        if not staging_dir.is_dir():
            raise StorageBlobNotFoundError("Staging directory does not exist.")
        blob_path = staging_dir / _STAGED_BLOB_FILENAME
        self._reject_symlink_chain(blob_path)

        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        try:
            fd = os.open(str(blob_path), flags, 0o600)
        except FileExistsError as exc:
            raise StorageConflictError("Staged blob already exists.") from exc

        try:
            view = memoryview(ciphertext)
            total_written = 0
            while total_written < len(view):
                written = os.write(fd, view[total_written:])
                if written <= 0:
                    raise StorageError("Short write while staging encrypted blob.")
                total_written += written
            os.fsync(fd)
        except BaseException:
            os.close(fd)
            try:
                os.unlink(blob_path)
            except FileNotFoundError:
                pass
            raise
        else:
            os.close(fd)

        _fsync_dir(staging_dir)

    def publish_staged_blob(self, staging_dir_id: uuid.UUID, blob_key: str) -> None:
        """Atomically publish ``staging/<sid>/blob.enc`` to ``objects/xx/yy/...`` without overwrite."""
        staging_dir = self._resolve_staging_dir(staging_dir_id)
        src = staging_dir / _STAGED_BLOB_FILENAME
        dst = self._resolve_blob_path(blob_key)
        self._reject_symlink_chain(src)

        if not src.exists():
            raise StorageBlobNotFoundError("Staged blob missing during publication.")

        dst.parent.mkdir(parents=True, exist_ok=True)
        self._reject_symlink_chain(dst.parent)

        if self._renameat2_fn is not None:
            rc = self._renameat2_fn(
                _AT_FDCWD,
                os.fsencode(str(src)),
                _AT_FDCWD,
                os.fsencode(str(dst)),
                _RENAME_NOREPLACE,
            )
            if rc != 0:
                err_no = ctypes.get_errno()
                if err_no == errno.EEXIST:
                    raise StorageConflictError("Destination blob already exists.")
                if err_no == errno.ENOENT:
                    raise StorageBlobNotFoundError("Staged blob removed before publication.")
                raise StorageError(f"renameat2(RENAME_NOREPLACE) failed (errno={err_no}).")
        else:
            # Non-Linux dev/test fallback: os.link() is atomic and refuses to overwrite dst,
            # then unlink src. NOT certified for Linux production S_DEAD fencing.
            try:
                os.link(src, dst)
            except FileExistsError as exc:
                raise StorageConflictError("Destination blob already exists.") from exc
            except FileNotFoundError as exc:
                raise StorageBlobNotFoundError("Staged blob removed before publication.") from exc
            try:
                os.unlink(src)
            except FileNotFoundError:
                pass

        _fsync_dir(dst.parent)
        _fsync_dir(staging_dir)

    def read_blob(self, blob_key: str) -> bytes:
        """Read encrypted blob bytes under Option A best-effort semantics (ENOENT -> NotFound)."""
        path = self._resolve_blob_path(blob_key)
        flags = os.O_RDONLY
        if hasattr(os, "O_BINARY"):
            flags |= os.O_BINARY
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW

        try:
            fd = os.open(str(path), flags)
        except FileNotFoundError as exc:
            raise StorageBlobNotFoundError("Encrypted blob not found.") from exc
        except OSError as exc:
            if exc.errno == errno.ELOOP:
                raise StoragePathError("Refusing to follow symlink for encrypted blob.") from exc
            raise StorageError(f"Failed to open encrypted blob (errno={exc.errno}).") from exc

        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise StoragePathError("Encrypted blob path is not a regular file.")
            chunks: list[bytes] = []
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
            return b"".join(chunks)
        finally:
            os.close(fd)

    def purge_blob(self, blob_key: str) -> bool:
        """Idempotently unlink an encrypted blob under ``objects/``. Returns True if deleted."""
        path = self._resolve_blob_path(blob_key)
        try:
            os.unlink(path)
        except FileNotFoundError:
            return False
        _fsync_dir(path.parent)
        return True

    def cleanup_staging_dir(self, staging_dir_id: uuid.UUID) -> bool:
        """Idempotently unlink ``blob.enc`` (if present) and remove ``staging/<sid>/``."""
        staging_dir = self._resolve_staging_dir(staging_dir_id)
        removed = False
        blob_path = staging_dir / _STAGED_BLOB_FILENAME
        self._reject_symlink_chain(blob_path)
        try:
            os.unlink(blob_path)
            removed = True
        except FileNotFoundError:
            pass
        try:
            os.rmdir(staging_dir)
            removed = True
        except FileNotFoundError:
            pass
        except OSError as exc:
            if exc.errno == errno.ENOTEMPTY:
                raise StorageError("Staging directory contains unexpected entries.") from exc
            raise
        if removed:
            _fsync_dir(self._staging_root)
        return removed


# ---------------------------------------------------------------------------
# PostgreSQL storage-intent and blob-lifecycle transitions (v4.0 §§6.2–6.7)
# ---------------------------------------------------------------------------


def _lock_active_user(db: Session, user_id: uuid.UUID) -> None:
    """Acquire ``users FOR SHARE`` (blocks account deletion ``FOR UPDATE``, P-21)."""
    stmt = select(User.id, User.is_active).where(User.id == user_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(read=True)  # FOR SHARE
    row = db.execute(stmt).one_or_none()
    if row is None or not bool(row[1]):
        raise StorageUserInactiveError("User account is missing or inactive.")


def _acquire_user_quota_xact_lock(db: Session, user_id: uuid.UUID) -> None:
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lid)"),
            {"lid": _user_quota_lock_id(user_id)},
        )


def _check_complaint_ownership_locked(
    db: Session,
    *,
    complaint_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Atomic complaint ownership fence during ``Txn F`` (P-24)."""
    stmt = select(Complaint.id).where(
        Complaint.id == complaint_id,
        Complaint.user_id == user_id,
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(read=True)  # FOR SHARE
    if db.execute(stmt).one_or_none() is None:
        raise StorageComplaintNotFoundError("Complaint not found.")


def reserve_upload_intent(
    db: Session,
    *,
    user_id: uuid.UUID,
    idempotency_key: uuid.UUID,
    request_fingerprint: str,
    staging_dir_id: uuid.UUID,
    lease_seconds: int = _DEFAULT_UPLOAD_LEASE_SECONDS,
    now: datetime | None = None,
) -> UploadReservation:
    """Execute ``Txn R``: reserve ``storage_blobs`` + ``document_storage_intents`` (C-23, P-21)."""
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive.")
    ts = _as_utc(now) if now is not None else _utc_now()
    lease_expires = ts + timedelta(seconds=lease_seconds)

    try:
        _lock_active_user(db, user_id)

        existing = db.execute(
            select(DocumentStorageIntent).where(
                DocumentStorageIntent.kind == "UPLOAD",
                DocumentStorageIntent.user_id == user_id,
                DocumentStorageIntent.idempotency_key == idempotency_key,
            )
        ).scalar_one_or_none()

        if existing is not None:
            if existing.request_fingerprint != request_fingerprint:
                db.rollback()
                raise StorageIdempotencyMismatchError(
                    "Idempotency-Key was already used with a different request payload."
                )
            if existing.state == "RESERVED":
                db.rollback()
                raise StorageIdempotencyConflictError(
                    "An upload with this Idempotency-Key is already in progress."
                )
            if existing.state == "COMMITTED":
                doc_exists = db.execute(
                    select(Document.id).where(
                        Document.id == existing.document_id,
                        Document.user_id == user_id,
                    )
                ).one_or_none()
                db.rollback()
                if doc_exists is None:
                    raise StorageDocumentDeletedError(
                        "The document created by this Idempotency-Key has been deleted."
                    )
                return UploadReservation(
                    intent_id=existing.id,
                    document_id=existing.document_id,
                    blob_key=existing.blob_key,
                    staging_dir_id=staging_dir_id,
                    lease_expires_at=ts,
                    replayed=True,
                    existing_document_id=existing.document_id,
                )
            db.rollback()
            raise StorageIdempotencyConflictError(
                "This Idempotency-Key has already been consumed; supply a new key."
            )

        document_id = uuid.uuid4()
        blob_key = generate_blob_key(document_id)

        blob = StorageBlob(
            blob_key=blob_key,
            document_id=document_id,
            user_id=user_id,
            staging_dir_id=staging_dir_id,
            state="RESERVED",
            lease_expires_at=lease_expires,
            created_at=ts,
            updated_at=ts,
        )
        intent = DocumentStorageIntent(
            kind="UPLOAD",
            user_id=user_id,
            document_id=document_id,
            blob_key=blob_key,
            idempotency_key=idempotency_key,
            request_fingerprint=request_fingerprint,
            state="RESERVED",
            created_at=ts,
            updated_at=ts,
        )
        db.add(blob)
        db.flush()
        db.add(intent)
        db.commit()
        return UploadReservation(
            intent_id=intent.id,
            document_id=document_id,
            blob_key=blob_key,
            staging_dir_id=staging_dir_id,
            lease_expires_at=lease_expires,
        )
    except (
        StorageIdempotencyMismatchError,
        StorageIdempotencyConflictError,
        StorageDocumentDeletedError,
        StorageUserInactiveError,
    ):
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise StorageIdempotencyConflictError(
            "Concurrent upload with this Idempotency-Key detected."
        ) from exc
    except Exception:
        db.rollback()
        raise


def finalize_upload_intent(
    db: Session,
    *,
    reservation: UploadReservation,
    user_id: uuid.UUID,
    original_filename: str,
    content_type: str,
    file_extension: str,
    size_bytes: int,
    sha256_checksum: str,
    encryption_key_version: str,
    file_encryption_nonce: str,
    complaint_id: uuid.UUID | None = None,
    max_user_quota_bytes: int = 100 * 1024 * 1024,
    max_user_count: int = 50,
    idempotency_ttl_seconds: int = 604800,
    audit_ttl_seconds: int = 7776000,
    now: datetime | None = None,
) -> Document:
    """Execute ``Txn F``: atomically activate blob, commit intent, enforce quota, insert Document."""
    ts = _as_utc(now) if now is not None else _utc_now()
    try:
        # Strict lock order: users (FOR SHARE) -> complaints (FOR SHARE, P-24) -> quota lock
        # -> storage_blobs -> document_storage_intents -> INSERT documents.
        _lock_active_user(db, user_id)
        if complaint_id is not None:
            _check_complaint_ownership_locked(db, complaint_id=complaint_id, user_id=user_id)
        _acquire_user_quota_xact_lock(db, user_id)

        used_bytes, doc_count = db.execute(
            select(
                func.coalesce(func.sum(Document.size_bytes), 0),
                func.count(Document.id),
            ).where(Document.user_id == user_id)
        ).one()
        if int(doc_count) >= max_user_count:
            raise StorageQuotaExceededError("Maximum document count quota exceeded.")
        if int(used_bytes) + size_bytes > max_user_quota_bytes:
            raise StorageQuotaExceededError("Maximum storage byte quota exceeded.")

        blob_upd = db.execute(
            update(StorageBlob)
            .where(
                StorageBlob.blob_key == reservation.blob_key,
                StorageBlob.document_id == reservation.document_id,
                StorageBlob.user_id == user_id,
                StorageBlob.state == "RESERVED",
            )
            .values(
                state="ACTIVE",
                lease_expires_at=None,
                updated_at=ts,
            )
        )
        if blob_upd.rowcount != 1:
            raise StorageIdempotencyConflictError(
                "Upload reservation was fenced or expired before finalization."
            )

        intent_upd = db.execute(
            update(DocumentStorageIntent)
            .where(
                DocumentStorageIntent.id == reservation.intent_id,
                DocumentStorageIntent.kind == "UPLOAD",
                DocumentStorageIntent.state == "RESERVED",
            )
            .values(
                state="COMMITTED",
                idempotency_expires_at=ts + timedelta(seconds=idempotency_ttl_seconds),
                audit_expires_at=ts + timedelta(seconds=audit_ttl_seconds),
                updated_at=ts,
            )
        )
        if intent_upd.rowcount != 1:
            raise StorageIdempotencyConflictError(
                "Upload intent was fenced or already finalized."
            )

        doc = Document(
            id=reservation.document_id,
            user_id=user_id,
            complaint_id=complaint_id,
            original_filename=original_filename,
            content_type=content_type,
            file_extension=file_extension,
            size_bytes=size_bytes,
            sha256_checksum=sha256_checksum.lower(),
            storage_backend="local",
            storage_key=reservation.blob_key,
            is_encrypted=True,
            encryption_algorithm="AES-256-GCM",
            encryption_key_version=encryption_key_version,
            file_encryption_nonce=file_encryption_nonce,
            processing_status="uploaded",
            processing_attempts=0,
            created_at=ts,
            updated_at=ts,
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)
        return doc
    except Exception:
        db.rollback()
        raise


def fence_upload_reservation_for_cleanup(
    db: Session,
    *,
    reservation: UploadReservation,
    now: datetime | None = None,
) -> bool:
    """CAS ``RESERVED -> CLEANUP_PENDING`` on aborted/failed upload prior to cleanup."""
    ts = _as_utc(now) if now is not None else _utc_now()
    blob_upd = db.execute(
        update(StorageBlob)
        .where(
            StorageBlob.blob_key == reservation.blob_key,
            StorageBlob.state == "RESERVED",
        )
        .values(
            state="CLEANUP_PENDING",
            lease_expires_at=None,
            updated_at=ts,
        )
    )
    if blob_upd.rowcount != 1:
        db.rollback()
        return False
    db.execute(
        update(DocumentStorageIntent)
        .where(
            DocumentStorageIntent.id == reservation.intent_id,
            DocumentStorageIntent.state == "RESERVED",
        )
        .values(
            state="CLEANUP_PENDING",
            updated_at=ts,
        )
    )
    db.commit()
    return True


def mark_blob_purged(
    db: Session,
    *,
    blob_key: str,
    audit_ttl_seconds: int = 7776000,
    now: datetime | None = None,
) -> bool:
    """CAS ``CLEANUP_PENDING -> PURGED`` after physical unlink completes."""
    ts = _as_utc(now) if now is not None else _utc_now()
    blob_upd = db.execute(
        update(StorageBlob)
        .where(
            StorageBlob.blob_key == blob_key,
            StorageBlob.state == "CLEANUP_PENDING",
        )
        .values(
            state="PURGED",
            purged_at=ts,
            updated_at=ts,
        )
    )
    if blob_upd.rowcount != 1:
        db.rollback()
        return False
    db.execute(
        update(DocumentStorageIntent)
        .where(
            DocumentStorageIntent.blob_key == blob_key,
            DocumentStorageIntent.state == "CLEANUP_PENDING",
        )
        .values(
            state="DONE",
            audit_expires_at=ts + timedelta(seconds=audit_ttl_seconds),
            updated_at=ts,
        )
    )
    db.commit()
    return True


def quarantine_storage_blob(
    db: Session,
    *,
    blob_key: str,
    reason: str,
    now: datetime | None = None,
) -> bool:
    """Move a blob and any active/cleanup intents to ``QUARANTINED`` (never auto-expired)."""
    clean_reason = " ".join((reason or "Operator inspection required.").split())[:300]
    ts = _as_utc(now) if now is not None else _utc_now()
    blob_upd = db.execute(
        update(StorageBlob)
        .where(
            StorageBlob.blob_key == blob_key,
            StorageBlob.state.in_(("RESERVED", "ACTIVE", "CLEANUP_PENDING")),
        )
        .values(
            state="QUARANTINED",
            lease_expires_at=None,
            quarantine_reason=clean_reason,
            updated_at=ts,
        )
    )
    if blob_upd.rowcount != 1:
        db.rollback()
        return False
    db.execute(
        update(DocumentStorageIntent)
        .where(
            DocumentStorageIntent.blob_key == blob_key,
            DocumentStorageIntent.state.in_(("RESERVED", "CLEANUP_PENDING")),
        )
        .values(
            state="QUARANTINED",
            quarantine_reason=clean_reason,
            updated_at=ts,
        )
    )
    db.commit()
    return True


def delete_document_with_purge_intent(
    db: Session,
    *,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    audit_ttl_seconds: int = 7776000,
    now: datetime | None = None,
) -> str | None:
    """Atomically delete an owned document and schedule ``PURGE`` on its active blob (OD-17/OD-19)."""
    ts = _as_utc(now) if now is not None else _utc_now()
    try:
        doc_stmt = select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            doc_stmt = doc_stmt.with_for_update()
        doc = db.execute(doc_stmt).scalar_one_or_none()
        if doc is None:
            db.rollback()
            return None

        blob_key = doc.storage_key

        # Transition active blob to CLEANUP_PENDING before deleting document row.
        blob_stmt = select(StorageBlob).where(StorageBlob.blob_key == blob_key)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            blob_stmt = blob_stmt.with_for_update()
        blob = db.execute(blob_stmt).scalar_one_or_none()
        if blob is not None and blob.state == "ACTIVE":
            blob.state = "CLEANUP_PENDING"
            blob.lease_expires_at = None
            blob.updated_at = ts

            existing_purge = db.execute(
                select(DocumentStorageIntent.id).where(
                    DocumentStorageIntent.blob_key == blob_key,
                    DocumentStorageIntent.kind == "PURGE",
                )
            ).one_or_none()
            if existing_purge is None:
                db.add(
                    DocumentStorageIntent(
                        kind="PURGE",
                        user_id=user_id,
                        document_id=document_id,
                        blob_key=blob_key,
                        state="CLEANUP_PENDING",
                        audit_expires_at=ts + timedelta(seconds=audit_ttl_seconds),
                        created_at=ts,
                        updated_at=ts,
                    )
                )

        db.delete(doc)
        db.commit()
        return blob_key
    except Exception:
        db.rollback()
        raise
