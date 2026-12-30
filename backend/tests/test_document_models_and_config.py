"""Phase 1 unit & isolated SQLite tests for M2-04 Document Management Foundation."""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
import inspect as py_inspect
import os
from pathlib import Path
import threading
import time
import uuid

from alembic import command
from alembic.config import Config
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr, ValidationError
import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import (
    Settings,
    decode_aes_gcm_key,
    resolve_document_encryption_keyring,
)
from app.core.security import hash_password
from app.db.base import Base
from app.models.complaint import Complaint
from app.models.document import (
    AES_GCM_NONCE_BYTES,
    Document,
    build_document_file_aad,
    build_document_text_aad,
    normalize_document_extension,
)
from app.models.user import User
from app.schemas.documents import (
    DocumentDetailOut,
    DocumentListOut,
    DocumentOut,
    DocumentProcessRequest,
    DocumentTextOut,
)
from app.services.document_worker import (
    AsyncDocumentJobProcessor,
    BoundedDocumentWorker,
    DocumentWorkerProtocol,
    claim_document_job,
    complete_document_job,
    mark_document_failed,
    mark_document_queued,
    recover_stale_jobs,
    restore_queued_document,
)

BACKEND_ROOT = Path(__file__).resolve().parent.parent
_VALID_PROD_SECRET = "NyayaAI_Prod_Secret_9f4b8a7c2e1d6034_Key!"


def _make_b64_key(seed_byte: int = 17) -> str:
    return base64.urlsafe_b64encode(bytes([seed_byte]) * 32).decode("ascii")


def _make_nonce_b64() -> str:
    return base64.urlsafe_b64encode(os.urandom(AES_GCM_NONCE_BYTES)).decode("ascii")


def _make_sqlite_db(*, enforce_foreign_keys: bool = True):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    if enforce_foreign_keys:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


def _seed_user_and_complaint(db) -> tuple[User, Complaint]:
    user = User(
        full_name="Phase One Tester",
        email=f"doc-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.flush()

    complaint = Complaint(
        user_id=user.id,
        title="Tenancy deposit dispute evidence",
        description="Landlord refused to return the security deposit despite handover receipt.",
        category="Property & Tenancy",
    )
    db.add(complaint)
    db.commit()
    db.refresh(user)
    db.refresh(complaint)
    return user, complaint


def _make_document(
    user_id: uuid.UUID,
    *,
    complaint_id: uuid.UUID | None = None,
    storage_key: str | None = None,
    size_bytes: int = 1024,
    processing_status: str = "uploaded",
    file_extension: str = ".pdf",
    encryption_algorithm: str = "AES-256-GCM",
    storage_backend: str = "local",
    extraction_method: str | None = None,
    processing_attempts: int = 0,
) -> Document:
    doc_id = uuid.uuid4()
    return Document(
        id=doc_id,
        user_id=user_id,
        complaint_id=complaint_id,
        original_filename="rent_agreement.pdf",
        content_type="application/pdf",
        file_extension=file_extension,
        size_bytes=size_bytes,
        sha256_checksum="a" * 64,
        storage_backend=storage_backend,
        storage_key=storage_key or f"{user_id}/{doc_id}.enc",
        is_encrypted=True,
        encryption_algorithm=encryption_algorithm,
        encryption_key_version="v1",
        file_encryption_nonce=_make_nonce_b64(),
        text_encryption_nonce=_make_nonce_b64(),
        processing_status=processing_status,
        extraction_method=extraction_method,
        page_count=3,
        ocr_applied=False,
        extracted_text_encrypted="ZHVtbXktY2lwaGVydGV4dA==",
        processing_attempts=processing_attempts,
    )


def test_document_model_relationships_cascades_and_constraints():
    """Verify Document ORM creation, relationships, SET NULL on complaint delete, CASCADE on user delete, and checks."""
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user, complaint = _seed_user_and_complaint(db)
            doc = _make_document(user.id, complaint_id=complaint.id)
            db.add(doc)
            db.commit()
            db.refresh(doc)
            db.refresh(user)
            db.refresh(complaint)

            assert doc in user.documents
            assert doc in complaint.documents
            assert doc.user.id == user.id
            assert doc.complaint.id == complaint.id
            assert "<Document(" in repr(doc)
            assert "rent_agreement.pdf" not in repr(doc)
            assert doc.storage_key not in repr(doc)

            # Complaint deletion preserves document row and sets complaint_id to NULL
            doc_id = doc.id
            db.delete(complaint)
            db.commit()
            db.expire_all()
            preserved = db.get(Document, doc_id)
            assert preserved is not None
            assert preserved.complaint_id is None

            # Unique storage_key enforcement
            dup = _make_document(user.id, storage_key=preserved.storage_key)
            db.add(dup)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            # Check constraints (size, attempts, status, rejected legacy .doc, encryption_algorithm, backend, method)
            invalid_cases = [
                {"size_bytes": 0},
                {"processing_attempts": -1},
                {"processing_status": "unknown_state"},
                {"file_extension": ".doc"},
                {"encryption_algorithm": "none"},
                {"storage_backend": "s3"},
                {"extraction_method": "bad_method"},
            ]
            for kwargs in invalid_cases:
                bad_doc = _make_document(user.id, **kwargs)  # type: ignore[arg-type]
                db.add(bad_doc)
                with pytest.raises(IntegrityError):
                    db.commit()
                db.rollback()

            # User deletion cascades to owned documents
            db.delete(user)
            db.commit()
            assert db.get(Document, doc_id) is None
    finally:
        engine.dispose()


def test_alembic_documents_migration_upgrade_and_downgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify full Alembic upgrade -> downgrade -> upgrade on an isolated temporary SQLite database."""
    db_file = tmp_path / "alembic_m2_04_phase1.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    monkeypatch.setattr("app.core.config.settings.DATABASE_URL", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        assert "documents" in inspector.get_table_names()
        cols = {c["name"] for c in inspector.get_columns("documents")}
        assert {
            "id",
            "user_id",
            "complaint_id",
            "original_filename",
            "content_type",
            "file_extension",
            "size_bytes",
            "sha256_checksum",
            "storage_backend",
            "storage_key",
            "is_encrypted",
            "encryption_algorithm",
            "encryption_key_version",
            "file_encryption_nonce",
            "text_encryption_nonce",
            "processing_status",
            "extraction_method",
            "page_count",
            "ocr_applied",
            "extracted_text_encrypted",
            "processing_error",
            "processing_attempts",
            "processing_started_at",
            "processed_at",
            "created_at",
            "updated_at",
        }.issubset(cols)
        idx_names = {idx["name"] for idx in inspector.get_indexes("documents")}
        assert {
            "ix_documents_complaint_id",
            "ix_documents_key_version",
            "ix_documents_status_started",
            "ix_documents_user_created",
            "ix_documents_user_id",
            "ix_documents_user_sha256",
        }.issubset(idx_names)

        command.downgrade(alembic_cfg, "c2e4f6a8b1d0")
        inspector_after_down = inspect(engine)
        assert "documents" not in inspector_after_down.get_table_names()
        assert "users" in inspector_after_down.get_table_names()

        command.upgrade(alembic_cfg, "head")
        assert "documents" in inspect(engine).get_table_names()

        # Verify follow-up revision f2b5d7e8a9c1 enforces storage_backend & extraction_method checks
        ck_names = {c["name"] for c in inspect(engine).get_check_constraints("documents")}
        assert {
            "ck_documents_storage_backend_valid",
            "ck_documents_extraction_method_valid",
        }.issubset(ck_names)

        MigSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
        with MigSession() as db:
            user = User(
                full_name="Mig User",
                email="mig@example.com",
                hashed_password=hash_password("StrongPass123!"),
                role="user",
                is_active=True,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
            )
            db.add(user)
            db.commit()
            for kwargs in ({"storage_backend": "s3"}, {"extraction_method": "invalid_ocr"}):
                db.add(_make_document(user.id, **kwargs))  # type: ignore[arg-type]
                with pytest.raises(IntegrityError):
                    db.commit()
                db.rollback()
    finally:
        engine.dispose()


def test_document_pydantic_schemas_and_secret_redaction():
    """Verify Document DTO validation and guarantee internal paths, user_id, keys, and nonces never leak."""
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user, complaint = _seed_user_and_complaint(db)
            doc = _make_document(user.id, complaint_id=complaint.id, processing_status="processed")
            db.add(doc)
            db.commit()
            db.refresh(doc)

            out_data = DocumentOut.model_validate(doc).model_dump()
            detail_data = DocumentDetailOut.model_validate(doc).model_dump()
            for payload in (out_data, detail_data):
                for forbidden in (
                    "user_id",
                    "storage_key",
                    "storage_backend",
                    "encryption_algorithm",
                    "encryption_key_version",
                    "file_encryption_nonce",
                    "text_encryption_nonce",
                    "extracted_text_encrypted",
                ):
                    assert forbidden not in payload
                assert doc.storage_key not in str(payload)
                assert doc.file_encryption_nonce not in str(payload)

            text_out = DocumentTextOut(
                id=doc.id,
                processing_status="processed",
                extraction_method="pymupdf_text",
                ocr_applied=False,
                page_count=3,
                extracted_text="Sample decrypted text",
            )
            assert text_out.extracted_text == "Sample decrypted text"
            assert DocumentProcessRequest(force_ocr=True).force_ocr is True
            with pytest.raises(ValidationError):
                DocumentProcessRequest(force_ocr=True, unexpected_field="x")  # type: ignore[call-arg]

            list_out = DocumentListOut(
                items=[DocumentOut.model_validate(doc)],
                total=1,
                limit=20,
                offset=0,
                quota_used_bytes=1024,
                quota_limit_bytes=100 * 1024 * 1024,
            )
            assert len(list_out.items) == 1
    finally:
        engine.dispose()


def test_document_config_validation_and_secret_redaction():
    """Verify centralized document config validation, keyring resolution, and secret redaction."""
    test_key = _make_b64_key(42)
    legacy_key = _make_b64_key(7)
    legacy_json = f'{{"v0": "{legacy_key}"}}'

    cfg = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        DOCUMENT_ENCRYPTION_KEY_VERSION="v1",
        DOCUMENT_ENCRYPTION_KEY=test_key,
        DOCUMENT_LEGACY_ENCRYPTION_KEYS=legacy_json,
    )
    assert cfg.DOCUMENT_MAX_USER_COUNT == 50
    assert cfg.DOCUMENT_MAX_FILE_SIZE_BYTES == 15 * 1024 * 1024
    assert cfg.DOCUMENT_MAX_USER_QUOTA_BYTES == 100 * 1024 * 1024
    assert cfg.DOCUMENT_OCR_LANGUAGES == "eng+hin+guj"
    assert isinstance(cfg.DOCUMENT_ENCRYPTION_KEY, SecretStr)
    assert test_key not in repr(cfg)
    assert test_key not in str(cfg)
    assert legacy_key not in repr(cfg)

    active_ver, active_bytes, ring = resolve_document_encryption_keyring(cfg)
    assert active_ver == "v1"
    assert len(active_bytes) == 32
    assert set(ring.keys()) == {"v0", "v1"}
    assert len(decode_aes_gcm_key("ab" * 32)) == 32

    # Unconfigured encryption key MUST fail closed (never fall back to plaintext)
    unconfigured = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
    )
    with pytest.raises(ValueError, match="DOCUMENT_ENCRYPTION_KEY is required"):
        resolve_document_encryption_keyring(unconfigured)

    plaintext_dev = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        DOCUMENT_ENCRYPTION_ENABLED=False,
    )
    with pytest.raises(ValueError, match="prohibited"):
        resolve_document_encryption_keyring(plaintext_dev)

    # Production rejects DOCUMENT_ENCRYPTION_ENABLED=False
    with pytest.raises(ValidationError, match="DOCUMENT_ENCRYPTION_ENABLED"):
        Settings(
            ENVIRONMENT="production",
            JWT_SECRET_KEY=_VALID_PROD_SECRET,
            DATABASE_URL="sqlite:///:memory:",
            BACKEND_CORS_ORIGINS=["https://nyayaai.example"],
            DOCUMENT_ENCRYPTION_ENABLED=False,
            PARSER_BACKEND="sidecar",
            PARSER_SIDECAR_URL="http://parser-sandbox.internal:8090",
            PARSER_SIDECAR_TOKEN="ProdSidecar_TestTok_9f4b8a7c2e1d6034!",
        )

    # Malformed keys never leak secret inputs in ValidationError
    bad_key_probe = "NotValidBase64ProbeSecret_123456789"
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            DOCUMENT_ENCRYPTION_KEY=bad_key_probe,
        )
    for rendered in (str(exc_info.value), repr(exc_info.value), repr(exc_info.value.errors())):
        assert bad_key_probe not in rendered

    # Legacy keyring ValidationError also never leaks secret inputs
    bad_legacy_probe = "LegacySecretProbe_InvalidValue_987654321"
    with pytest.raises(ValidationError) as legacy_exc:
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            DOCUMENT_ENCRYPTION_KEY=test_key,
            DOCUMENT_LEGACY_ENCRYPTION_KEYS=f'{{"v0": "{bad_legacy_probe}"}}',
        )
    for rendered in (
        str(legacy_exc.value),
        repr(legacy_exc.value),
        repr(legacy_exc.value.errors()),
    ):
        assert bad_legacy_probe not in rendered

    # Reject public RAG directory paths (including traversal), unsupported OCR languages, invalid quotas/bounds
    for bad_dir in (
        "storage/chroma",
        "backend/storage/docs",
        "reports/corpus",
        "data/legal_docs",
        "../storage",
        "./private_storage/../../storage/docs",
        "private_storage/../data/legal_docs",
        "private_storage/../reports",
    ):
        with pytest.raises(ValidationError, match="isolated"):
            Settings(
                ENVIRONMENT="development",
                JWT_SECRET_KEY="dev-secret-only",
                DATABASE_URL="sqlite:///:memory:",
                DOCUMENT_STORAGE_DIR=bad_dir,
            )

    with pytest.raises(ValidationError, match="OCR language"):
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            DOCUMENT_OCR_LANGUAGES="eng+fra",
        )

    with pytest.raises(ValidationError, match="DOCUMENT_MAX_USER_QUOTA_BYTES"):
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            DOCUMENT_MAX_FILE_SIZE_BYTES=10_000_000,
            DOCUMENT_MAX_USER_QUOTA_BYTES=5_000_000,
        )

    with pytest.raises(ValidationError, match="active DOCUMENT_ENCRYPTION_KEY_VERSION"):
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            DOCUMENT_ENCRYPTION_KEY_VERSION="v1",
            DOCUMENT_ENCRYPTION_KEY=test_key,
            DOCUMENT_LEGACY_ENCRYPTION_KEYS=f'{{"v1": "{legacy_key}"}}',
        )


def test_aes_gcm_aad_contract_and_nonce_uniqueness():
    """Verify AES-256-GCM AAD binds ciphertexts to document/owner and detects tampering."""
    key = decode_aes_gcm_key(_make_b64_key(99))
    aes = AESGCM(key)
    doc_id = uuid.uuid4()
    owner_id = uuid.uuid4()
    other_user = uuid.uuid4()
    checksum = "f" * 64

    blob_nonce = os.urandom(AES_GCM_NONCE_BYTES)
    text_nonce = os.urandom(AES_GCM_NONCE_BYTES)
    assert blob_nonce != text_nonce

    blob_aad = build_document_file_aad(
        document_id=doc_id, user_id=owner_id, sha256_checksum=checksum, key_version="v1"
    )
    text_aad = build_document_text_aad(document_id=doc_id, user_id=owner_id, key_version="v1")

    blob_ct = aes.encrypt(blob_nonce, b"%PDF-1.7-secret", blob_aad)
    text_ct = aes.encrypt(text_nonce, b"Confidential Aadhaar statement", text_aad)

    assert aes.decrypt(blob_nonce, blob_ct, blob_aad) == b"%PDF-1.7-secret"
    assert aes.decrypt(text_nonce, text_ct, text_aad) == b"Confidential Aadhaar statement"

    with pytest.raises(InvalidTag):
        aes.decrypt(
            text_nonce,
            text_ct,
            build_document_text_aad(document_id=doc_id, user_id=other_user, key_version="v1"),
        )

    # AAD argument validation
    for bad_sha in ("", "z" * 64, "a" * 63):
        with pytest.raises(ValueError, match="sha256_checksum"):
            build_document_file_aad(
                document_id=doc_id, user_id=owner_id, sha256_checksum=bad_sha, key_version="v1"
            )
    for bad_ver in ("", "v 1", "v1/../../evil", "x" * 33):
        with pytest.raises(ValueError, match="key_version"):
            build_document_text_aad(document_id=doc_id, user_id=owner_id, key_version=bad_ver)
        with pytest.raises(ValueError, match="key_version"):
            build_document_file_aad(
                document_id=doc_id, user_id=owner_id, sha256_checksum=checksum, key_version=bad_ver
            )


def test_jpeg_extension_canonicalization_across_layers():
    """Verify .jpeg normalizes to .jpg consistently in helper, ORM model, and Pydantic schema."""
    assert normalize_document_extension(".jpeg") == ".jpg"
    assert normalize_document_extension(" .JPEG ") == ".jpg"
    assert normalize_document_extension(".PDF") == ".pdf"
    with pytest.raises(ValueError):
        normalize_document_extension(".doc")

    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user, _ = _seed_user_and_complaint(db)
            doc = _make_document(user.id, file_extension=" .JPEG ")
            db.add(doc)
            db.commit()
            db.refresh(doc)
            assert doc.file_extension == ".jpg"

            dto_from_jpeg = DocumentOut(
                id=doc.id,
                complaint_id=None,
                original_filename="scan.jpeg",
                content_type="image/jpeg",
                file_extension=".jpeg",
                size_bytes=512,
                processing_status="uploaded",
                created_at=doc.created_at,
                updated_at=doc.updated_at,
            )
            assert dto_from_jpeg.file_extension == ".jpg"
    finally:
        engine.dispose()


def test_document_worker_atomic_claim_bounds_recovery_and_shutdown():
    """Verify BoundedDocumentWorker queue bounds, atomic DB claiming, stale recovery, retries, and graceful stop."""
    engine, SessionLocal = _make_sqlite_db()
    try:
        with SessionLocal() as db:
            user, _ = _seed_user_and_complaint(db)
            now = datetime.now(timezone.utc)

            # 1. Seed stale 'processing' (requeueable), stale 'processing' (maxed out -> fail), and fresh 'processing' (keep)
            stale_requeue = _make_document(
                user.id, processing_status="processing", processing_attempts=1
            )
            stale_requeue.processing_started_at = now - timedelta(seconds=600)

            stale_exhausted = _make_document(
                user.id, processing_status="processing", processing_attempts=3
            )
            stale_exhausted.processing_started_at = now - timedelta(seconds=600)

            fresh_active = _make_document(
                user.id, processing_status="processing", processing_attempts=1
            )
            fresh_active.processing_started_at = now - timedelta(seconds=30)

            normal_uploaded = _make_document(user.id, processing_status="uploaded")
            extra_1 = _make_document(user.id, processing_status="uploaded")
            db.add_all([stale_requeue, stale_exhausted, fresh_active, normal_uploaded, extra_1])
            db.commit()

            # Atomic job claiming prevents double-claim
            claimed_1 = claim_document_job(db, normal_uploaded.id, max_attempts=3, now=now)
            assert claimed_1 is not None
            assert claimed_1.processing_status == "processing"
            assert claimed_1.processing_attempts == 1
            claimed_2 = claim_document_job(db, normal_uploaded.id, max_attempts=3, now=now)
            assert claimed_2 is None
            assert mark_document_failed(db, normal_uploaded.id, error_message="Simulated error", now=now) is True

            # Recover stale jobs directly
            rec = recover_stale_jobs(db, stale_after_seconds=300, max_attempts=3, now=now)
            assert rec.requeue_ids == (stale_requeue.id,)
            assert rec.failed_ids == (stale_exhausted.id,)
            db.expire_all()
            assert db.get(Document, stale_requeue.id).processing_status == "uploaded"
            assert db.get(Document, stale_exhausted.id).processing_status == "failed"
            assert db.get(Document, fresh_active.id).processing_status == "processing"
            assert mark_document_queued(db, stale_exhausted.id, max_attempts=3, now=now) is False

            stale_requeue_id = stale_requeue.id
            normal_uploaded_id = normal_uploaded.id
            extra_1_id = extra_1.id

            # Seed an additional stale job using real wall-clock past timestamp for worker.startup() recovery
            startup_stale = _make_document(
                user.id, processing_status="processing", processing_attempts=1
            )
            startup_stale.processing_started_at = datetime.now(timezone.utc) - timedelta(seconds=600)
            db.add(startup_stale)
            db.commit()
            startup_stale_id = startup_stale.id

        # 2. Test bounded concurrency, bounded queue capacity, startup recovery, non-blocking execution, and clean shutdown
        gate = threading.Event()
        entered_event = threading.Event()
        processed_ids: list[uuid.UUID] = []

        class _SyncSlowProcessor:
            def process_document(self, proc_db, doc_id: uuid.UUID) -> None:
                entered_event.set()
                assert gate.wait(timeout=2.0)
                doc = proc_db.get(Document, doc_id)
                assert doc is not None
                doc.processing_status = "processed"
                doc.processed_at = datetime.now(timezone.utc)
                proc_db.commit()
                processed_ids.append(doc_id)

        async def _run_worker() -> None:
            worker = BoundedDocumentWorker(
                session_factory=SessionLocal,
                processor=_SyncSlowProcessor(),
                max_concurrent_jobs=1,
                max_queued_jobs=1,
                stale_after_seconds=300,
                max_attempts=3,
                job_timeout_seconds=2.0,
            )
            assert isinstance(worker, DocumentWorkerProtocol)
            await worker.startup()
            assert worker.is_running() is True

            # Recovered startup_stale enters worker and blocks deterministically on gate.
            assert await asyncio.to_thread(entered_event.wait, 2.0)
            assert await worker.enqueue(normal_uploaded_id) is True
            # Queue capacity is 1 while startup_stale holds the worker -> extra_1 must be rejected cleanly!
            assert await worker.enqueue(extra_1_id) is False
            with SessionLocal() as check_db:
                assert check_db.get(Document, extra_1_id).processing_status == "uploaded"

            # Unblock processor -> both startup_stale and normal_uploaded complete cleanly
            gate.set()
            deadline = time.monotonic() + 3.0
            while worker.pending_count() > 0 and time.monotonic() < deadline:
                await asyncio.sleep(0.02)

            assert worker.pending_count() == 0
            await worker.shutdown(timeout_seconds=2.0)
            assert worker.is_running() is False

        asyncio.run(_run_worker())

        with SessionLocal() as verify_db:
            assert verify_db.get(Document, startup_stale_id).processing_status == "processed"
            assert verify_db.get(Document, stale_requeue_id).processing_status == "uploaded"
            assert verify_db.get(Document, normal_uploaded_id).processing_status == "processed"
            assert verify_db.get(Document, extra_1_id).processing_status == "uploaded"
    finally:
        engine.dispose()


def _make_file_sqlite_db(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False, "timeout": 10.0},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    return engine, SessionLocal


def test_worker_sync_sqlalchemy_rollback_async_exceptions_and_loop_survival(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    """Verify SQLAlchemy failures roll back cleanly, async processors work safely, and loop survives."""
    engine, SessionLocal = _make_file_sqlite_db(tmp_path / "worker_survival.db")
    try:
        with SessionLocal() as db:
            user, _ = _seed_user_and_complaint(db)
            bad_doc = _make_document(user.id, processing_status="uploaded")
            noop_doc = _make_document(user.id, processing_status="uploaded")
            escape_doc = _make_document(user.id, processing_status="uploaded")
            good_doc = _make_document(user.id, processing_status="uploaded")
            async_err_doc = _make_document(user.id, processing_status="uploaded")
            async_ok_doc = _make_document(user.id, processing_status="uploaded")
            db.add_all([bad_doc, noop_doc, escape_doc, good_doc, async_err_doc, async_ok_doc])
            db.commit()
            ids = (
                bad_doc.id,
                noop_doc.id,
                escape_doc.id,
                good_doc.id,
                async_err_doc.id,
                async_ok_doc.id,
            )

        bad_id, noop_id, escape_id, good_id, async_err_id, async_ok_id = ids
        # Retain strong references so CPython cannot reuse id() across closed Sessions.
        sync_sessions: list[Session] = []
        sync_thread_ids: list[int] = []
        sync_done = threading.Event()

        class _SyncEdgeProcessor:
            def process_document(self, proc_db: Session, doc_id: uuid.UUID) -> None:
                sync_sessions.append(proc_db)
                sync_thread_ids.append(threading.get_ident())
                if doc_id == bad_id:
                    # Trigger SQLAlchemy IntegrityError without rolling back proc_db
                    doc = proc_db.get(Document, doc_id)
                    assert doc is not None
                    doc.processing_status = "invalid_status_violates_check"
                    proc_db.flush()
                    proc_db.commit()
                elif doc_id == noop_id:
                    # Return normally without changing 'processing' state (M-02)
                    return
                elif doc_id == good_id:
                    assert complete_document_job(
                        proc_db, doc_id, expected_attempt=1, extraction_method="pymupdf_text"
                    )
                    sync_done.set()

        async def _run_sync_suite() -> None:
            worker = BoundedDocumentWorker(
                session_factory=SessionLocal,
                processor=_SyncEdgeProcessor(),
                max_concurrent_jobs=1,
                max_queued_jobs=8,
                job_timeout_seconds=2.0,
            )
            await worker.startup()
            main_thread_id = threading.get_ident()

            # Simulate unexpected exception escaping _execute_job directly inside _worker_loop
            original_verify = worker._verify_completion_sync

            def _explode_once(doc_id: uuid.UUID, attempt: int) -> None:
                if doc_id == escape_id:
                    raise RuntimeError("Simulated internal verification bug")
                original_verify(doc_id, attempt)

            monkeypatch.setattr(worker, "_verify_completion_sync", _explode_once)

            assert await worker.enqueue(bad_id) is True
            assert await worker.enqueue(noop_id) is True
            assert await worker.enqueue(escape_id) is True
            assert await worker.enqueue(good_id) is True

            assert await asyncio.to_thread(sync_done.wait, 2.0)
            while worker.pending_count() > 0:
                await asyncio.sleep(0.01)
            await worker.shutdown(timeout_seconds=2.0)

            assert main_thread_id not in sync_thread_ids
            assert len(sync_sessions) == 4
            assert len({id(s) for s in sync_sessions}) == 4

        asyncio.run(_run_sync_suite())

        with SessionLocal() as verify_db:
            bad_row = verify_db.get(Document, bad_id)
            assert bad_row.processing_status == "failed"
            assert "IntegrityError" in (bad_row.processing_error or "")

            noop_row = verify_db.get(Document, noop_id)
            assert noop_row.processing_status == "failed"
            assert "without transitioning" in (noop_row.processing_error or "")

            assert verify_db.get(Document, good_id).processing_status == "processed"

        # Async processor contract: receives session_factory, handles exceptions cleanly
        async_done = asyncio.Event()
        received_factories: list[object] = []

        class _AsyncProcessor:
            async def process_document_async(
                self,
                doc_id: uuid.UUID,
                *,
                session_factory,
                cancel_event=None,
            ) -> None:
                received_factories.append(session_factory)
                assert not isinstance(session_factory, Session)
                if doc_id == async_err_id:
                    raise ValueError("Simulated async extraction failure")
                await asyncio.to_thread(
                    lambda: _complete_via_factory(session_factory, doc_id)
                )
                async_done.set()

        def _complete_via_factory(factory, doc_id: uuid.UUID) -> None:
            with factory() as s:
                assert complete_document_job(
                    s, doc_id, expected_attempt=1, extraction_method="ocr_tesseract", ocr_applied=True
                )

        assert isinstance(_AsyncProcessor(), AsyncDocumentJobProcessor)

        async def _run_async_suite() -> None:
            worker = BoundedDocumentWorker(
                session_factory=SessionLocal,
                processor=_AsyncProcessor(),
                max_concurrent_jobs=1,
                max_queued_jobs=4,
                job_timeout_seconds=2.0,
            )
            await worker.startup()
            assert await worker.enqueue(async_err_id) is True
            assert await worker.enqueue(async_ok_id) is True
            await asyncio.wait_for(async_done.wait(), timeout=2.0)
            while worker.pending_count() > 0:
                await asyncio.sleep(0.01)
            await worker.shutdown(timeout_seconds=2.0)

        asyncio.run(_run_async_suite())

        with SessionLocal() as verify_db:
            assert all(f is SessionLocal for f in received_factories)
            assert verify_db.get(Document, async_err_id).processing_status == "failed"
            assert "ValueError" in (verify_db.get(Document, async_err_id).processing_error or "")
            assert verify_db.get(Document, async_ok_id).processing_status == "processed"
    finally:
        engine.dispose()


def test_worker_timeout_fencing_prevents_stale_thread_overwrite_and_duplicate_enqueue(
    tmp_path: Path,
):
    """Verify timed-out thread cannot overwrite retry attempt and blocks duplicate enqueue until exit."""
    engine, SessionLocal = _make_file_sqlite_db(tmp_path / "timeout_fencing.db")
    try:
        with SessionLocal() as db:
            user, _ = _seed_user_and_complaint(db)
            doc = _make_document(user.id, processing_status="uploaded")
            db.add(doc)
            db.commit()
            doc_id = doc.id

        attempt_started = threading.Event()
        release_old_thread = threading.Event()
        attempt_1_complete_result: list[bool] = []
        attempt_1_fail_result: list[bool] = []

        class _SlowAttemptProcessor:
            def process_document(self, proc_db: Session, target_id: uuid.UUID) -> None:
                attempt = proc_db.get(Document, target_id).processing_attempts
                if attempt == 1:
                    attempt_started.set()
                    assert release_old_thread.wait(timeout=3.0)
                    # Even if old attempt tries fenced complete/fail AFTER timeout or retry, it MUST fail
                    attempt_1_complete_result.append(
                        complete_document_job(
                            proc_db,
                            target_id,
                            expected_attempt=1,
                            extraction_method="pymupdf_text",
                        )
                    )
                    attempt_1_fail_result.append(
                        mark_document_failed(
                            proc_db,
                            target_id,
                            error_message="Late error from stale attempt 1",
                            expected_attempt=1,
                            expected_statuses=("processing",),
                        )
                    )
                else:
                    assert complete_document_job(
                        proc_db,
                        target_id,
                        expected_attempt=attempt,
                        extraction_method="ocr_tesseract",
                    )

        async def _run_timeout_scenario() -> None:
            worker = BoundedDocumentWorker(
                session_factory=SessionLocal,
                processor=_SlowAttemptProcessor(),
                max_concurrent_jobs=1,
                max_queued_jobs=2,
                job_timeout_seconds=0.08,
            )
            await worker.startup()
            assert await worker.enqueue(doc_id) is True
            assert await asyncio.to_thread(attempt_started.wait, 2.0)

            # Wait until timeout handler updates DB to failed while old thread still runs
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                with SessionLocal() as check_db:
                    row = check_db.get(Document, doc_id)
                    if row.processing_status == "failed":
                        break
                await asyncio.sleep(0.01)

            with SessionLocal() as check_db:
                row = check_db.get(Document, doc_id)
                assert row.processing_status == "failed"
                assert row.processing_error == "Document processing timed out."
                assert row.processing_attempts == 1

            # Duplicate enqueue MUST be blocked while timed-out thread is still alive
            assert await worker.enqueue(doc_id) is False

            # Simulate attempt 2 retry while old thread is about to commit
            with SessionLocal() as retry_db:
                assert mark_document_queued(retry_db, doc_id, max_attempts=3) is True
                claimed_2 = claim_document_job(retry_db, doc_id, max_attempts=3)
                assert claimed_2 is not None and claimed_2.processing_attempts == 2

            # Now let old thread attempt to overwrite DB; fencing MUST reject it!
            release_old_thread.set()
            deadline_exit = time.monotonic() + 2.0
            while doc_id in worker._active_sync_futures and time.monotonic() < deadline_exit:
                await asyncio.sleep(0.01)

            assert attempt_1_complete_result == [False]
            assert attempt_1_fail_result == [False]

            with SessionLocal() as verify_db:
                row2 = verify_db.get(Document, doc_id)
                assert row2.processing_attempts == 2
                assert row2.processing_status == "processing"
                assert complete_document_job(
                    verify_db, doc_id, expected_attempt=2, extraction_method="ocr_tesseract"
                ) is True

            await worker.shutdown(timeout_seconds=1.0)

        asyncio.run(_run_timeout_scenario())

        with SessionLocal() as final_db:
            final_row = final_db.get(Document, doc_id)
            assert final_row.processing_status == "processed"
            assert final_row.extraction_method == "ocr_tesseract"
    finally:
        engine.dispose()


def test_worker_graceful_shutdown_and_enqueue_cancellation_recovery(tmp_path: Path):
    """Verify shutdown drains active work cleanly, restores queued jobs, distinguishes cancellation, and avoids orphaned queued rows."""
    engine, SessionLocal = _make_file_sqlite_db(tmp_path / "shutdown_cancel.db")
    try:
        with SessionLocal() as db:
            user, _ = _seed_user_and_complaint(db)
            active_doc = _make_document(user.id, processing_status="uploaded")
            queued_doc = _make_document(user.id, processing_status="uploaded")
            cancel_active_doc = _make_document(user.id, processing_status="uploaded")
            enqueue_cancel_doc = _make_document(user.id, processing_status="uploaded")
            db.add_all([active_doc, queued_doc, cancel_active_doc, enqueue_cancel_doc])
            db.commit()
            ids = (active_doc.id, queued_doc.id, cancel_active_doc.id, enqueue_cancel_doc.id)

        active_id, queued_id, cancel_active_id, enqueue_cancel_id = ids
        active_entered = threading.Event()
        active_release = threading.Event()

        class _GateProcessor:
            def process_document(self, proc_db: Session, doc_id: uuid.UUID) -> None:
                active_entered.set()
                assert active_release.wait(timeout=3.0)
                attempt = proc_db.get(Document, doc_id).processing_attempts
                complete_document_job(
                    proc_db, doc_id, expected_attempt=attempt, extraction_method="pymupdf_text"
                )

        # Case 1: Active finishes within shutdown grace period; unstarted queued job restored to 'uploaded'
        async def _run_graceful_drain() -> None:
            worker = BoundedDocumentWorker(
                session_factory=SessionLocal,
                processor=_GateProcessor(),
                max_concurrent_jobs=1,
                max_queued_jobs=2,
                job_timeout_seconds=3.0,
            )
            await worker.startup()
            assert await worker.enqueue(active_id) is True
            assert await asyncio.to_thread(active_entered.wait, 2.0)
            assert await worker.enqueue(queued_id) is True

            shutdown_task = asyncio.create_task(worker.shutdown(timeout_seconds=2.0))
            await asyncio.sleep(0.05)
            # Enqueue rejected immediately once shutdown begins
            assert await worker.enqueue(enqueue_cancel_id) is False
            active_release.set()
            await shutdown_task
            assert worker.is_running() is False
            assert worker.pending_count() == 0

        asyncio.run(_run_graceful_drain())

        with SessionLocal() as db:
            assert db.get(Document, active_id).processing_status == "processed"
            q_row = db.get(Document, queued_id)
            assert q_row.processing_status == "uploaded"
            assert q_row.processing_error is None

        # Case 2: Active job exceeds shutdown grace period -> cancelled cleanly (distinct from timeout)
        active_entered.clear()
        active_release.clear()

        async def _run_cancelled_shutdown_and_enqueue_cancel() -> None:
            worker = BoundedDocumentWorker(
                session_factory=SessionLocal,
                processor=_GateProcessor(),
                max_concurrent_jobs=1,
                max_queued_jobs=2,
                job_timeout_seconds=5.0,
            )
            await worker.startup()

            # Sub-check: cancellation while _mark_queued_sync is in flight reverts 'queued' -> 'uploaded'
            mark_entered = threading.Event()
            mark_release = threading.Event()
            orig_mark = worker._mark_queued_sync

            def _blocking_mark(doc_id: uuid.UUID) -> bool:
                res = orig_mark(doc_id)
                mark_entered.set()
                assert mark_release.wait(timeout=2.0)
                return res

            worker._mark_queued_sync = _blocking_mark  # type: ignore[method-assign]
            enq_task = asyncio.create_task(worker.enqueue(enqueue_cancel_id))
            assert await asyncio.to_thread(mark_entered.wait, 2.0)
            enq_task.cancel()
            mark_release.set()
            with pytest.raises(asyncio.CancelledError):
                await enq_task
            worker._mark_queued_sync = orig_mark  # type: ignore[method-assign]

            with SessionLocal() as chk:
                assert chk.get(Document, enqueue_cancel_id).processing_status == "uploaded"

            # Now block cancel_active_id past shutdown grace period
            assert await worker.enqueue(cancel_active_id) is True
            assert await asyncio.to_thread(active_entered.wait, 2.0)
            await worker.shutdown(timeout_seconds=0.05)
            active_release.set()
            await asyncio.sleep(0.05)

        asyncio.run(_run_cancelled_shutdown_and_enqueue_cancel())

        with SessionLocal() as db:
            c_row = db.get(Document, cancel_active_id)
            assert c_row.processing_status == "uploaded"
            assert "cancelled during worker shutdown" in (c_row.processing_error or "").lower()
            assert "timed out" not in (c_row.processing_error or "").lower()
    finally:
        engine.dispose()


def test_concurrent_claims_and_age_gated_stale_queued_recovery(tmp_path: Path):
    """Verify concurrent OS thread claiming and stale-age recovery (preserving fresh queued rows)."""
    engine, SessionLocal = _make_file_sqlite_db(tmp_path / "concurrent_recovery.db")
    try:
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            user, _ = _seed_user_and_complaint(db)
            race_doc = _make_document(user.id, processing_status="uploaded")
            fresh_queued = _make_document(user.id, processing_status="queued", processing_attempts=0)
            stale_queued = _make_document(user.id, processing_status="queued", processing_attempts=1)
            stale_proc = _make_document(user.id, processing_status="processing", processing_attempts=1)
            db.add_all([race_doc, fresh_queued, stale_queued, stale_proc])
            db.flush()
            fresh_queued.updated_at = now - timedelta(seconds=20)
            stale_queued.updated_at = now - timedelta(seconds=600)
            stale_proc.processing_started_at = now - timedelta(seconds=600)
            db.commit()
            race_id = race_doc.id
            fresh_q_id = fresh_queued.id
            stale_q_id = stale_queued.id
            stale_p_id = stale_proc.id

        # 1. Two OS threads race to claim the same uploaded document via barrier synchronization
        barrier = threading.Barrier(2)
        claim_results: list[int | None] = []
        claim_lock = threading.Lock()

        def _claim_worker() -> None:
            barrier.wait(timeout=2.0)
            with SessionLocal() as thread_db:
                claimed = claim_document_job(thread_db, race_id, max_attempts=3, now=now)
                with claim_lock:
                    claim_results.append(claimed.processing_attempts if claimed is not None else None)

        threads = [threading.Thread(target=_claim_worker), threading.Thread(target=_claim_worker)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3.0)

        assert sorted(r for r in claim_results if r is not None) == [1]
        assert claim_results.count(None) == 1

        # 2. Age-gated stale queued + processing recovery + overlapping recovery disjointness
        rec_barrier = threading.Barrier(2)
        recovered_batches: list[tuple[uuid.UUID, ...]] = []

        def _recover_worker() -> None:
            rec_barrier.wait(timeout=2.0)
            with SessionLocal() as thread_db:
                res = recover_stale_jobs(
                    thread_db, stale_after_seconds=300, max_attempts=3, now=now
                )
                with claim_lock:
                    recovered_batches.append(res.requeue_ids)

        rec_threads = [threading.Thread(target=_recover_worker), threading.Thread(target=_recover_worker)]
        for t in rec_threads:
            t.start()
        for t in rec_threads:
            t.join(timeout=3.0)

        combined_requeued = [doc_id for batch in recovered_batches for doc_id in batch]
        assert len(combined_requeued) == 2
        assert set(combined_requeued) == {stale_q_id, stale_p_id}

        with SessionLocal() as verify_db:
            assert verify_db.get(Document, fresh_q_id).processing_status == "queued"
            assert verify_db.get(Document, stale_q_id).processing_status == "uploaded"
            assert verify_db.get(Document, stale_p_id).processing_status == "uploaded"
            assert restore_queued_document(verify_db, fresh_q_id, now=now) is True
            assert verify_db.get(Document, fresh_q_id).processing_status == "uploaded"
    finally:
        engine.dispose()
