"""Authenticated REST API endpoints for M2-04 private legal documents.

Endpoints (registered under ``/api/v1/documents``):
- ``POST /upload`` — streaming bounded multipart upload (strict allowlist: ``file``, optional
  ``complaint_id`` — no ``document_type``, OD-14), mandatory ``Idempotency-Key`` (UUID),
  AES-256-GCM encryption, staging -> ``Txn R`` -> publish -> ``Txn F`` (P-21/P-24).
- ``GET ""`` — paginated owner-scoped document list + quota telemetry.
- ``GET /{document_id}`` — owner-scoped status/metadata (``404`` on missing or foreign ID).
- ``GET /{document_id}/text`` — owner-scoped decrypted extracted/OCR text envelope.
- ``GET /{document_id}/download`` — owner-scoped best-effort decrypted download (OD-17).
- ``POST /{document_id}/process`` — distributed admission + enqueue to ``DocumentWorkerV2``.
- ``DELETE /{document_id}`` — atomic delete + ``PURGE`` intent + best-effort physical unlink.

Security invariants:
- Every endpoint enforces JWT auth and ``Document.user_id == current_user.id`` ownership.
- Zero plaintext temp files on disk (bounded in-memory pure-Python multipart parser;
  no ``UploadFile`` / ``SpooledTemporaryFile``).
- Never exposes internal storage paths, nonces, encryption keys, or raw crypto errors.
"""

from __future__ import annotations

import logging
import re
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, settings
from app.core.document_admission import (
    DocumentAdmissionController,
    DocumentAdmissionUnavailableError,
)
from app.core.document_metrics import DocumentObservability
from app.db.session import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas.documents import (
    DocumentDetailOut,
    DocumentListOut,
    DocumentOut,
    DocumentProcessRequest,
    DocumentTextOut,
)
from app.services.document_crypto import (
    DocumentCryptoError,
    DocumentKeyring,
    compute_sha256_hex,
    decrypt_document_bytes,
    decrypt_document_text,
    encrypt_document_bytes,
)
from app.services.document_storage_service import (
    LocalPrivateStorageService,
    StorageBlobNotFoundError,
    StorageComplaintNotFoundError,
    StorageDocumentDeletedError,
    StorageIdempotencyConflictError,
    StorageIdempotencyMismatchError,
    StorageQuotaExceededError,
    StorageServiceProtocol,
    StorageUserInactiveError,
    compute_upload_fingerprint,
    delete_document_with_purge_intent,
    fence_upload_reservation_for_cleanup,
    finalize_upload_intent,
    mark_blob_purged,
    reserve_upload_intent,
)
from app.services.document_validation import (
    DocumentValidationError,
    sanitize_original_filename,
    validate_document_bytes,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/documents", tags=["Documents"])

_MULTIPART_FRAMING_ALLOWANCE_BYTES = 128 * 1024
_BOUNDARY_RE = re.compile(r'boundary=(?:"([^"]+)"|([^;\s]+))', re.IGNORECASE)
_NAME_RE = re.compile(r'name="([^"]+)"')
_FILENAME_RE = re.compile(r'filename="([^"]*)"')
_ALLOWED_MULTIPART_FIELDS = frozenset({"file", "complaint_id"})


def get_document_settings(request: Request) -> Settings:
    return getattr(request.app.state, "app_settings", settings)


def get_document_storage(request: Request) -> StorageServiceProtocol:
    storage = getattr(request.app.state, "document_storage", None)
    if storage is None:
        app_settings = get_document_settings(request)
        storage = LocalPrivateStorageService(app_settings.DOCUMENT_STORAGE_DIR)
        request.app.state.document_storage = storage
    return storage


def get_document_keyring(request: Request) -> DocumentKeyring:
    keyring = getattr(request.app.state, "document_keyring", None)
    if keyring is None:
        app_settings = get_document_settings(request)
        try:
            keyring = DocumentKeyring.from_settings(app_settings)
        except DocumentCryptoError as exc:
            logger.warning(
                "Document encryption keyring unavailable",
                extra={"error_type": type(exc).__name__},
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document encryption service is unavailable.",
            ) from exc
        request.app.state.document_keyring = keyring
    return keyring


def get_document_admission(request: Request) -> DocumentAdmissionController | None:
    return getattr(request.app.state, "document_admission", None)


def get_document_metrics(request: Request) -> DocumentObservability | None:
    return getattr(request.app.state, "document_metrics", None)


async def _parse_bounded_multipart_upload(
    request: Request,
    *,
    max_file_size_bytes: int,
) -> tuple[bytes, str, UUID | None]:
    """Bounded in-memory parser allowing strictly ``file`` and optional ``complaint_id`` (OD-14)."""
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" not in content_type.lower():
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Content-Type must be multipart/form-data.",
        )
    match = _BOUNDARY_RE.search(content_type)
    if not match:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing multipart boundary.",
        )
    boundary = (match.group(1) or match.group(2) or "").encode("ascii", errors="ignore")
    if not boundary or len(boundary) > 200:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid multipart boundary.",
        )

    max_body_bytes = max_file_size_bytes + _MULTIPART_FRAMING_ALLOWANCE_BYTES
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_body_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Uploaded payload exceeds maximum allowed size.",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            )

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > max_body_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Uploaded payload exceeds maximum allowed size.",
            )
        chunks.append(chunk)
    body = b"".join(chunks)

    delimiter = b"--" + boundary
    parts = body.split(delimiter)
    if len(parts) < 3:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed multipart payload.",
        )

    file_bytes: bytes | None = None
    filename: str | None = None
    complaint_id: UUID | None = None

    for raw_part in parts[1:]:
        if raw_part.startswith(b"--"):
            break
        if raw_part.startswith(b"\r\n"):
            raw_part = raw_part[2:]
        elif raw_part.startswith(b"\n"):
            raw_part = raw_part[1:]
        if raw_part.endswith(b"\r\n"):
            raw_part = raw_part[:-2]
        elif raw_part.endswith(b"\n"):
            raw_part = raw_part[:-1]

        sep = b"\r\n\r\n"
        sep_idx = raw_part.find(sep)
        sep_len = 4
        if sep_idx == -1:
            sep = b"\n\n"
            sep_idx = raw_part.find(sep)
            sep_len = 2
        if sep_idx == -1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Malformed multipart part headers.",
            )

        headers_text = raw_part[:sep_idx].decode("utf-8", errors="replace")
        part_body = raw_part[sep_idx + sep_len :]

        name_match = _NAME_RE.search(headers_text)
        if not name_match:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Multipart part missing field name.",
            )
        field_name = name_match.group(1)
        if field_name not in _ALLOWED_MULTIPART_FIELDS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Unsupported multipart field: {field_name!r}.",
            )

        if field_name == "file":
            if file_bytes is not None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Only a single 'file' part is permitted.",
                )
            fn_match = _FILENAME_RE.search(headers_text)
            if not fn_match or not fn_match.group(1):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Uploaded file part must include a filename.",
                )
            filename = fn_match.group(1)
            file_bytes = part_body
        elif field_name == "complaint_id":
            raw_cid = part_body.decode("utf-8", errors="strict").strip()
            if raw_cid:
                if complaint_id is not None:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Duplicate 'complaint_id' field.",
                    )
                try:
                    complaint_id = UUID(raw_cid)
                except ValueError:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="Invalid complaint_id UUID.",
                    )

    if file_bytes is None or filename is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Missing required 'file' upload field.",
        )

    return file_bytes, filename, complaint_id


def _get_owned_document_or_404(
    db: Session,
    *,
    document_id: UUID,
    user_id: UUID,
) -> Document:
    doc = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    return doc


def _sanitize_download_header_filename(filename: str) -> str:
    safe = sanitize_original_filename(filename)
    return safe.replace('"', "_").replace("\r", "").replace("\n", "")


@router.post("/upload", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    app_settings: Settings = Depends(get_document_settings),
    storage: StorageServiceProtocol = Depends(get_document_storage),
    keyring: DocumentKeyring = Depends(get_document_keyring),
    admission: DocumentAdmissionController | None = Depends(get_document_admission),
    metrics: DocumentObservability | None = Depends(get_document_metrics),
) -> DocumentOut:
    """Securely upload, encrypt, publish, and persist a user-owned legal document."""
    if not idempotency_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key header (UUID) is required.",
        )
    try:
        idem_uuid = UUID(idempotency_key.strip())
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key must be a valid UUID.",
        )

    raw_bytes, raw_filename, complaint_id = await _parse_bounded_multipart_upload(
        request,
        max_file_size_bytes=app_settings.DOCUMENT_MAX_FILE_SIZE_BYTES,
    )

    try:
        validated = validate_document_bytes(
            data=raw_bytes,
            filename=raw_filename,
            max_file_size_bytes=app_settings.DOCUMENT_MAX_FILE_SIZE_BYTES,
            max_image_pixels=app_settings.DOCUMENT_MAX_IMAGE_PIXELS,
        )
    except DocumentValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    sha256_hex = compute_sha256_hex(raw_bytes)
    fingerprint = compute_upload_fingerprint(
        sha256_checksum=sha256_hex,
        size_bytes=validated.size_bytes,
        file_extension=validated.file_extension,
    )

    staging_dir_id = uuid4()
    storage.create_staging_dir(staging_dir_id)

    reservation = None
    published = False
    try:
        reservation = reserve_upload_intent(
            db,
            user_id=current_user.id,
            idempotency_key=idem_uuid,
            request_fingerprint=fingerprint,
            staging_dir_id=staging_dir_id,
        )
        if reservation.replayed and reservation.existing_document_id is not None:
            storage.cleanup_staging_dir(staging_dir_id)
            existing_doc = _get_owned_document_or_404(
                db,
                document_id=reservation.existing_document_id,
                user_id=current_user.id,
            )
            response.status_code = status.HTTP_200_OK
            return DocumentOut.model_validate(existing_doc)

        encrypted = encrypt_document_bytes(
            plaintext=raw_bytes,
            document_id=reservation.document_id,
            user_id=current_user.id,
            keyring=keyring,
            sha256_checksum=sha256_hex,
        )
        storage.write_staged_blob(staging_dir_id, encrypted.ciphertext)
        storage.publish_staged_blob(staging_dir_id, reservation.blob_key)
        published = True

        doc = finalize_upload_intent(
            db,
            reservation=reservation,
            user_id=current_user.id,
            original_filename=validated.safe_filename,
            content_type=validated.content_type,
            file_extension=validated.file_extension,
            size_bytes=validated.size_bytes,
            sha256_checksum=encrypted.sha256_checksum,
            encryption_key_version=encrypted.key_version,
            file_encryption_nonce=encrypted.nonce_b64,
            complaint_id=complaint_id,
            max_user_quota_bytes=app_settings.DOCUMENT_MAX_USER_QUOTA_BYTES,
            max_user_count=app_settings.DOCUMENT_MAX_USER_COUNT,
            idempotency_ttl_seconds=app_settings.DOCUMENT_IDEMPOTENCY_TTL_SECONDS,
            audit_ttl_seconds=app_settings.DOCUMENT_INTENT_AUDIT_TTL_SECONDS,
        )
    except StorageIdempotencyMismatchError as exc:
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except StorageDocumentDeletedError as exc:
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=str(exc),
        ) from exc
    except StorageIdempotencyConflictError as exc:
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except StorageUserInactiveError as exc:
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except StorageComplaintNotFoundError as exc:
        if published and reservation is not None:
            storage.purge_blob(reservation.blob_key)
        if reservation is not None:
            fence_upload_reservation_for_cleanup(db, reservation=reservation)
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except StorageQuotaExceededError as exc:
        if published and reservation is not None:
            storage.purge_blob(reservation.blob_key)
        if reservation is not None:
            fence_upload_reservation_for_cleanup(db, reservation=reservation)
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except DocumentCryptoError as exc:
        if reservation is not None:
            fence_upload_reservation_for_cleanup(db, reservation=reservation)
        storage.cleanup_staging_dir(staging_dir_id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document encryption failed.",
        ) from exc
    except HTTPException:
        if not published:
            storage.cleanup_staging_dir(staging_dir_id)
        raise
    except Exception as exc:
        if metrics is not None:
            metrics.record_storage_publish_failure()
        if published and reservation is not None:
            try:
                storage.purge_blob(reservation.blob_key)
            except Exception:
                pass
        if reservation is not None:
            try:
                fence_upload_reservation_for_cleanup(db, reservation=reservation)
            except Exception:
                pass
        try:
            storage.cleanup_staging_dir(staging_dir_id)
        except Exception:
            pass
        logger.warning(
            "Document upload failed",
            extra={"error_type": type(exc).__name__},
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store uploaded document.",
        ) from exc

    # Best-effort staging cleanup post-commit.
    try:
        storage.cleanup_staging_dir(staging_dir_id)
    except Exception:
        pass

    # Enqueue processing if a worker is active (admission-gated when Redis controller exists).
    worker = getattr(request.app.state, "document_worker", None)
    if worker is not None and worker.is_running():
        admitted = True
        if admission is not None:
            try:
                decision = await admission.acquire(
                    user_id=current_user.id,
                    token=f"doc:{doc.id}:upload",
                )
                admitted = decision.allowed
                if not admitted and metrics is not None:
                    metrics.record_admission_rejection()
            except DocumentAdmissionUnavailableError:
                admitted = False
                if metrics is not None:
                    metrics.record_admission_rejection()
        if admitted:
            try:
                await worker.enqueue(doc.id)
            except Exception:
                logger.warning("Failed to enqueue uploaded document for processing")

    return DocumentOut.model_validate(doc)


@router.get("", response_model=DocumentListOut)
def list_documents(
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    app_settings: Settings = Depends(get_document_settings),
) -> DocumentListOut:
    """List authenticated user's documents with quota telemetry."""
    total, used_bytes = db.execute(
        select(
            func.count(Document.id),
            func.coalesce(func.sum(Document.size_bytes), 0),
        ).where(Document.user_id == current_user.id)
    ).one()

    rows = db.execute(
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .limit(limit)
        .offset(offset)
    ).scalars().all()

    return DocumentListOut(
        items=[DocumentOut.model_validate(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
        quota_used_bytes=int(used_bytes),
        quota_limit_bytes=app_settings.DOCUMENT_MAX_USER_QUOTA_BYTES,
    )


@router.get("/{document_id}", response_model=DocumentDetailOut)
def get_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDetailOut:
    """Return owner-scoped document metadata and processing status."""
    doc = _get_owned_document_or_404(db, document_id=document_id, user_id=current_user.id)
    return DocumentDetailOut.model_validate(doc)


@router.get("/{document_id}/text", response_model=DocumentTextOut)
def get_document_text(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    keyring: DocumentKeyring = Depends(get_document_keyring),
) -> DocumentTextOut:
    """Return decrypted extracted/OCR text envelope for the authenticated owner."""
    doc = _get_owned_document_or_404(db, document_id=document_id, user_id=current_user.id)
    limitations: list[str] = []
    extracted_text: str | None = None

    if doc.extracted_text_encrypted is not None and doc.text_encryption_nonce is not None:
        try:
            env = decrypt_document_text(
                ciphertext_b64=doc.extracted_text_encrypted,
                nonce_b64=doc.text_encryption_nonce,
                document_id=doc.id,
                user_id=current_user.id,
                key_version=doc.encryption_key_version,
                keyring=keyring,
            )
            extracted_text = env.text
            if env.truncated:
                limitations.append("Extracted text was truncated at configured size limit.")
            if env.low_ocr_confidence:
                limitations.append("OCR reported low confidence; advocate review recommended.")
        except DocumentCryptoError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to decrypt extracted document text.",
            ) from exc

    return DocumentTextOut(
        id=doc.id,
        processing_status=doc.processing_status,  # type: ignore[arg-type]
        extraction_method=doc.extraction_method,  # type: ignore[arg-type]
        ocr_applied=bool(doc.ocr_applied),
        page_count=doc.page_count,
        extracted_text=extracted_text,
        limitations=limitations,
    )


@router.get("/{document_id}/download")
def download_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    storage: StorageServiceProtocol = Depends(get_document_storage),
    keyring: DocumentKeyring = Depends(get_document_keyring),
) -> Response:
    """Decrypt and stream the owner's document (Option A best-effort: ENOENT -> 404)."""
    doc = _get_owned_document_or_404(db, document_id=document_id, user_id=current_user.id)
    try:
        ciphertext = storage.read_blob(doc.storage_key)
    except StorageBlobNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document content is no longer available.",
        ) from exc

    try:
        plaintext = decrypt_document_bytes(
            ciphertext=ciphertext,
            nonce_b64=doc.file_encryption_nonce,
            document_id=doc.id,
            user_id=current_user.id,
            sha256_checksum=doc.sha256_checksum,
            key_version=doc.encryption_key_version,
            keyring=keyring,
        )
    except DocumentCryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to decrypt document content.",
        ) from exc

    safe_name = _sanitize_download_header_filename(doc.original_filename)
    return Response(
        content=plaintext,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/{document_id}/process", status_code=status.HTTP_202_ACCEPTED)
async def enqueue_document_processing(
    document_id: UUID,
    _payload: DocumentProcessRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    admission: DocumentAdmissionController | None = Depends(get_document_admission),
    metrics: DocumentObservability | None = Depends(get_document_metrics),
) -> dict[str, object]:
    """Admit and enqueue an owned document onto ``DocumentWorkerV2``."""
    doc = _get_owned_document_or_404(db, document_id=document_id, user_id=current_user.id)
    worker = getattr(request.app.state, "document_worker", None)
    if worker is None or not worker.is_running():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document processing worker is unavailable.",
        )

    admission_token: str | None = None
    if admission is not None:
        admission_token = f"doc:{doc.id}:proc:{uuid4().hex[:8]}"
        try:
            decision = await admission.acquire(
                user_id=current_user.id,
                token=admission_token,
            )
        except DocumentAdmissionUnavailableError as exc:
            if metrics is not None:
                metrics.record_admission_rejection()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document admission control is temporarily unavailable.",
            ) from exc
        if not decision.allowed:
            if metrics is not None:
                metrics.record_admission_rejection()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Document processing admission limit reached ({decision.reason}).",
                headers={"Retry-After": str(decision.retry_after_seconds)},
            )

    enqueued = await worker.enqueue(doc.id)
    if not enqueued:
        if admission is not None and admission_token is not None:
            try:
                await admission.release(user_id=current_user.id, token=admission_token)
            except DocumentAdmissionUnavailableError:
                pass
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document could not be queued for processing (already active, processed, or queue full).",
        )
    return {"id": str(doc.id), "processing_status": "queued"}


@router.delete("/{document_id}", status_code=status.HTTP_200_OK)
def delete_document(
    document_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    app_settings: Settings = Depends(get_document_settings),
    storage: StorageServiceProtocol = Depends(get_document_storage),
) -> dict[str, object]:
    """Atomically delete an owned document and schedule/attempt physical blob purge."""
    blob_key = delete_document_with_purge_intent(
        db,
        document_id=document_id,
        user_id=current_user.id,
        audit_ttl_seconds=app_settings.DOCUMENT_INTENT_AUDIT_TTL_SECONDS,
    )
    if blob_key is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    purged = False
    try:
        storage.purge_blob(blob_key)
        purged = mark_blob_purged(
            db,
            blob_key=blob_key,
            audit_ttl_seconds=app_settings.DOCUMENT_INTENT_AUDIT_TTL_SECONDS,
        )
    except Exception as exc:
        logger.warning(
            "Deferred physical blob purge after document deletion",
            extra={"document_id": str(document_id), "error_type": type(exc).__name__},
        )
    return {"id": str(document_id), "deleted": True, "blob_purged": purged}
