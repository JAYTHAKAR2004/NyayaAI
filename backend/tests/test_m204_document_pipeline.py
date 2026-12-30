"""Comprehensive tests for M2-04 master implementation:
- Storage service & path/symlink/non-overwrite defenses (C-25/P-16/OD-15/OD-17)
- File validation, PNG/JPEG dimensions, DOCX ZIP-bomb & traversal defenses
- Isolated subprocess PDF/DOCX parser & Tesseract CLI OCR adapter (OD-11)
- NyayaDocumentJobProcessor end-to-end decrypt -> validate -> parse/OCR -> encrypt
- Copy-on-write encryption key rotation (v4.0 §6.8, P-07, OD-21)
- Three-phase per-document account deletion (P-04, P-21, C-26)
- Authenticated document REST API (upload/idempotency/replay/download/text/list/delete/authz)
- DocumentObservability metrics
- Redis Lua admission control (unit + gated live Redis 7.4 integration)
- Real PostgreSQL 16 storage-intent / quota / complaint-fence / rotation / deletion tests
"""

from __future__ import annotations

import asyncio
import io
import os
import struct
import threading
import uuid
import zipfile

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.document_admission import (
    DocumentAdmissionController,
    DocumentAdmissionUnavailableError,
)
from app.core.document_metrics import DocumentObservability
from app.core.jwt import create_access_token
from app.core.redis_client import RedisClientManager
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
import app.models  # noqa: F401
from app.main import create_app
from app.models.complaint import Complaint
from app.models.document import Document
from app.models.document_storage import DocumentStorageIntent, StorageBlob
from app.models.user import User
from app.services.account_deletion import delete_user_account_and_documents
from app.services.document_crypto import (
    DocumentKeyring,
    DocumentTextEnvelope,
    decrypt_document_bytes,
    decrypt_document_text,
    encrypt_document_bytes,
    encrypt_document_text,
)
from app.services.document_key_rotation import (
    KeyRotationConflictError,
    rotate_document_key,
)
from app.services.document_parser import (
    OcrUnavailableError,
    SubprocessIsolatedParser,
    TesseractCliOcrService,
)
from app.services.document_processor import NyayaDocumentJobProcessor
from app.services.document_storage_service import (
    LocalPrivateStorageService,
    StorageBlobNotFoundError,
    StorageComplaintNotFoundError,
    StorageConflictError,
    StorageDocumentDeletedError,
    StorageIdempotencyConflictError,
    StorageIdempotencyMismatchError,
    StoragePathError,
    StorageQuotaExceededError,
    compute_upload_fingerprint,
    finalize_upload_intent,
    generate_blob_key,
    reserve_upload_intent,
)
from app.services.document_validation import (
    DocumentValidationError,
    validate_document_bytes,
)
from app.services.document_worker_v2 import ClaimedDocumentJob, claim_document_job_snapshot


_KEY_V1 = b"\x11" * 32
_KEY_V2 = b"\x22" * 32


def _make_keyring() -> DocumentKeyring:
    return DocumentKeyring.from_keys(
        active_version="v1",
        keys_by_version={"v1": _KEY_V1, "v2": _KEY_V2},
    )


def _make_minimal_png(width: int = 2, height: int = 3) -> bytes:
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + b"\x00\x00\x00\x00"


def _make_minimal_jpeg(width: int = 16, height: int = 12) -> bytes:
    # SOI + SOF0 segment with height, width + EOI
    sof0_payload = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + b"\xff\xc0" + struct.pack(">H", len(sof0_payload) + 2) + sof0_payload + b"\xff\xd9"


def _make_minimal_docx(text: str = "NyayaAI Legal Exhibit") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>',
        )
        zf.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>",
        )
    return buf.getvalue()


def _make_minimal_pdf(text: str = "Hello NyayaAI PDF") -> bytes:
    escaped = text.replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _make_sqlite_db(db_path):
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
        full_name="M204 Tester",
        email=f"m204-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.flush()
    return user


# ---------------------------------------------------------------------------
# 1. Storage service & path traversal / non-overwrite tests
# ---------------------------------------------------------------------------


def test_storage_lifecycle_non_overwrite_path_rejection_and_capabilities(tmp_path):
    storage = LocalPrivateStorageService(tmp_path / "private")
    caps = storage.capabilities
    assert isinstance(caps.production_safe, bool)

    doc_id = uuid.uuid4()
    blob_key = generate_blob_key(doc_id)
    sid1 = uuid.uuid4()
    sid2 = uuid.uuid4()

    storage.create_staging_dir(sid1)
    storage.write_staged_blob(sid1, b"encrypted-bytes-1")
    with pytest.raises(StorageConflictError):
        storage.write_staged_blob(sid1, b"overwrite-attempt")
    storage.publish_staged_blob(sid1, blob_key)
    assert storage.read_blob(blob_key) == b"encrypted-bytes-1"

    # Non-overwrite guarantee on objects/.
    storage.create_staging_dir(sid2)
    storage.write_staged_blob(sid2, b"encrypted-bytes-2")
    with pytest.raises(StorageConflictError):
        storage.publish_staged_blob(sid2, blob_key)
    assert storage.read_blob(blob_key) == b"encrypted-bytes-1"

    # Purge is idempotent; read after purge raises StorageBlobNotFoundError (Option A ENOENT -> 404).
    assert storage.purge_blob(blob_key) is True
    assert storage.purge_blob(blob_key) is False
    with pytest.raises(StorageBlobNotFoundError):
        storage.read_blob(blob_key)

    storage.cleanup_staging_dir(sid1)
    assert storage.cleanup_staging_dir(sid1) is False
    storage.cleanup_staging_dir(sid2)

    # Path traversal and invalid keys rejected.
    for bad_key in (
        "../secret.enc",
        "/etc/passwd",
        "objects/aa/bb/..\\..\\secret.enc",
        "objects/aa/bb/" + "a" * 32 + "_" + "b" * 32 + ".enc\x00.txt",
        "objects/ZZ/bb/" + "a" * 32 + "_" + "b" * 32 + ".enc",
    ):
        with pytest.raises(StoragePathError):
            storage.read_blob(bad_key)


# ---------------------------------------------------------------------------
# 2. File validation, image pixel limits, DOCX ZIP-bomb & traversal defenses
# ---------------------------------------------------------------------------


def test_file_validation_signatures_dimensions_and_bomb_protection():
    # Valid formats (including .jpeg -> .jpg canonicalization).
    assert validate_document_bytes(data=_make_minimal_pdf(), filename="fir.pdf").file_extension == ".pdf"
    assert validate_document_bytes(data=_make_minimal_png(10, 10), filename="scan.png").image_width == 10
    jpg = validate_document_bytes(data=_make_minimal_jpeg(16, 12), filename="../dir/photo.JPEG")
    assert jpg.file_extension == ".jpg"
    assert jpg.safe_filename == "photo.JPEG"
    assert jpg.image_width == 16 and jpg.image_height == 12
    assert validate_document_bytes(data=_make_minimal_docx(), filename="draft.docx").file_extension == ".docx"

    # Reject legacy .doc, .webp, .txt, and spoofed PDF.
    with pytest.raises(DocumentValidationError):
        validate_document_bytes(data=b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1abc", filename="old.doc")
    with pytest.raises(DocumentValidationError):
        validate_document_bytes(data=b"RIFF1234WEBP", filename="pic.webp")
    with pytest.raises(DocumentValidationError):
        validate_document_bytes(data=b"plain text", filename="notes.txt")
    with pytest.raises(DocumentValidationError):
        validate_document_bytes(data=b"NOT A PDF", filename="spoof.pdf")

    # Reject oversized image (> 25 MP).
    with pytest.raises(DocumentValidationError, match="pixel"):
        validate_document_bytes(
            data=_make_minimal_png(6000, 5000),
            filename="huge.png",
            max_image_pixels=25_000_000,
        )

    # Reject DOCX with path traversal member.
    bad_docx = io.BytesIO()
    with zipfile.ZipFile(bad_docx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("../evil.xml", "<x/>")
        zf.writestr("word/document.xml", "<w:document/>")
    with pytest.raises(DocumentValidationError, match="unsafe entry path"):
        validate_document_bytes(data=bad_docx.getvalue(), filename="evil.docx")


# ---------------------------------------------------------------------------
# 3. Isolated subprocess parser, OCR adapter, and real job processor
# ---------------------------------------------------------------------------


def test_isolated_subprocess_parser_and_ocr_unavailable_contract():
    parser = SubprocessIsolatedParser()
    pdf_res = parser.parse(data=_make_minimal_pdf("Section 303 BNS Complaint"), file_extension=".pdf")
    assert "Section 303" in pdf_res.text
    assert pdf_res.page_count == 1
    assert pdf_res.extraction_method == "pymupdf_text"

    docx_res = parser.parse(data=_make_minimal_docx("Article 21 Right to Life"), file_extension=".docx")
    assert "Article 21" in docx_res.text
    assert docx_res.extraction_method == "docx_xml"

    # XXE/DOCTYPE inside DOCX must be rejected cleanly.
    xxe_buf = io.BytesIO()
    with zipfile.ZipFile(xxe_buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr(
            "word/document.xml",
            '<!DOCTYPE foo [<!ENTITY xxe "boom">]><w:document>&xxe;</w:document>',
        )
    with pytest.raises(Exception, match="DTD/ENTITY"):
        parser.parse(data=xxe_buf.getvalue(), file_extension=".docx")

    ocr = TesseractCliOcrService(tesseract_cmd="definitely_missing_tesseract_binary_xyz")
    assert ocr.is_available() is False
    with pytest.raises(OcrUnavailableError):
        ocr.extract_text(image_bytes=_make_minimal_png(), file_extension=".png")


def test_document_processor_end_to_end_pdf_and_metrics(tmp_path):
    storage = LocalPrivateStorageService(tmp_path / "proc_storage")
    keyring = _make_keyring()
    metrics = DocumentObservability()
    processor = NyayaDocumentJobProcessor(
        storage=storage,
        keyring=keyring,
        parser=SubprocessIsolatedParser(),
        ocr_service=TesseractCliOcrService(tesseract_cmd="missing_bin"),
        metrics=metrics,
    )

    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    plaintext = _make_minimal_pdf("NyayaAI End to End Evidence")
    enc = encrypt_document_bytes(
        plaintext=plaintext,
        document_id=doc_id,
        user_id=user_id,
        keyring=keyring,
        key_version="v1",
    )
    sid = uuid.uuid4()
    blob_key = generate_blob_key(doc_id)
    storage.create_staging_dir(sid)
    storage.write_staged_blob(sid, enc.ciphertext)
    storage.publish_staged_blob(sid, blob_key)

    job = ClaimedDocumentJob(
        document_id=doc_id,
        user_id=user_id,
        complaint_id=None,
        expected_attempt=1,
        claimed_status="processing",
        encryption_key_version="v1",
        storage_key=blob_key,
        file_encryption_nonce=enc.nonce_b64,
        sha256_checksum=enc.sha256_checksum,
        size_bytes=len(plaintext),
        content_type="application/pdf",
        file_extension=".pdf",
    )
    result = processor.process_claimed_job(job, threading.Event())
    assert result.extraction_method == "pymupdf_text"
    assert result.encryption_key_version == "v1"
    assert result.extracted_text_encrypted is not None
    assert result.text_encryption_nonce is not None
    assert result.page_count == 1

    env = decrypt_document_text(
        ciphertext_b64=result.extracted_text_encrypted,
        nonce_b64=result.text_encryption_nonce,
        document_id=doc_id,
        user_id=user_id,
        key_version="v1",
        keyring=keyring,
    )
    assert "NyayaAI End to End Evidence" in env.text
    snap = metrics.snapshot()
    assert snap["jobs_succeeded"] == 1
    assert snap["jobs_failed"] == 0


# ---------------------------------------------------------------------------
# 4. Copy-on-write key rotation (v4.0 §6.8) & 3-phase account deletion (P-04)
# ---------------------------------------------------------------------------


def test_key_rotation_and_three_phase_account_deletion(tmp_path):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "rot_del.db")
    storage = LocalPrivateStorageService(tmp_path / "rot_del_storage")
    keyring = _make_keyring()
    try:
        with SessionLocal() as db:
            user = _seed_user(db)
            db.commit()
            user_id = user.id

            raw_pdf = _make_minimal_pdf("Sensitive Exhibit")
            fp = compute_upload_fingerprint(
                sha256_checksum="0" * 64,
                size_bytes=len(raw_pdf),
                file_extension=".pdf",
            )
            sid = uuid.uuid4()
            storage.create_staging_dir(sid)
            res = reserve_upload_intent(
                db,
                user_id=user_id,
                idempotency_key=uuid.uuid4(),
                request_fingerprint=fp,
                staging_dir_id=sid,
            )
            enc = encrypt_document_bytes(
                plaintext=raw_pdf,
                document_id=res.document_id,
                user_id=user_id,
                keyring=keyring,
                key_version="v1",
            )
            storage.write_staged_blob(sid, enc.ciphertext)
            storage.publish_staged_blob(sid, res.blob_key)

            doc = finalize_upload_intent(
                db,
                reservation=res,
                user_id=user_id,
                original_filename="exhibit.pdf",
                content_type="application/pdf",
                file_extension=".pdf",
                size_bytes=len(raw_pdf),
                sha256_checksum=enc.sha256_checksum,
                encryption_key_version="v1",
                file_encryption_nonce=enc.nonce_b64,
            )
            # Attach encrypted extracted text under v1.
            enc_text = encrypt_document_text(
                envelope=DocumentTextEnvelope(text="Extracted v1 legal text"),
                document_id=doc.id,
                user_id=user_id,
                keyring=keyring,
                key_version="v1",
            )
            doc.extracted_text_encrypted = enc_text.ciphertext_b64
            doc.text_encryption_nonce = enc_text.nonce_b64
            db.commit()
            doc_id = doc.id
            old_blob_key = doc.storage_key

        # Processing document must refuse rotation.
        with SessionLocal() as db:
            snap = claim_document_job_snapshot(db, doc_id, max_attempts=3)
            assert snap is not None
        with pytest.raises(KeyRotationConflictError, match="processing"):
            rotate_document_key(
                SessionLocal,
                document_id=doc_id,
                target_key_version="v2",
                keyring=keyring,
                storage=storage,
            )
        # Return to uploaded for rotation.
        with SessionLocal() as db:
            d = db.get(Document, doc_id)
            assert d is not None
            d.processing_status = "uploaded"
            db.commit()

        # Successful copy-on-write rotation v1 -> v2 re-encrypts BOTH file and extracted text.
        rot = rotate_document_key(
            SessionLocal,
            document_id=doc_id,
            target_key_version="v2",
            keyring=keyring,
            storage=storage,
        )
        assert rot.rotated is True
        assert rot.old_key_version == "v1"
        assert rot.new_key_version == "v2"
        assert rot.new_blob_key != old_blob_key

        with SessionLocal() as db:
            updated = db.get(Document, doc_id)
            assert updated is not None
            assert updated.encryption_key_version == "v2"
            assert updated.storage_key == rot.new_blob_key
            pt = decrypt_document_bytes(
                ciphertext=storage.read_blob(updated.storage_key),
                nonce_b64=updated.file_encryption_nonce,
                document_id=doc_id,
                user_id=user_id,
                sha256_checksum=updated.sha256_checksum,
                key_version="v2",
                keyring=keyring,
            )
            assert pt == raw_pdf
            txt = decrypt_document_text(
                ciphertext_b64=updated.extracted_text_encrypted or "",
                nonce_b64=updated.text_encryption_nonce or "",
                document_id=doc_id,
                user_id=user_id,
                key_version="v2",
                keyring=keyring,
            )
            assert txt.text == "Extracted v1 legal text"
            assert db.get(StorageBlob, old_blob_key).state == "PURGED"  # type: ignore[union-attr]
            assert db.get(StorageBlob, rot.new_blob_key).state == "ACTIVE"  # type: ignore[union-attr]

        # Three-phase account deletion removes user, document, and purges active blob while
        # preserving scrubbed audit rows (user_id=NULL).
        del_res = delete_user_account_and_documents(
            SessionLocal,
            user_id=user_id,
            storage=storage,
        )
        assert del_res.documents_deleted == 1
        assert del_res.blobs_purged == 1
        assert del_res.user_deleted is True

        with SessionLocal() as db:
            assert db.get(User, user_id) is None
            assert db.get(Document, doc_id) is None
            blob_after = db.get(StorageBlob, rot.new_blob_key)
            assert blob_after is not None
            assert blob_after.state == "PURGED"
            assert blob_after.user_id is None
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 5. Authenticated REST API end-to-end tests (upload, idempotency, ownership, download, delete)
# ---------------------------------------------------------------------------


def test_document_api_upload_replay_ownership_download_and_delete(tmp_path):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "doc_api.db")
    storage = LocalPrivateStorageService(tmp_path / "doc_api_storage")
    keyring = _make_keyring()

    app_settings = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-doc-api-secret-only-not-prod",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="memory",
        DOCUMENT_MAX_USER_COUNT=2,
    )
    application = create_app(app_settings)
    application.state.document_storage = storage
    application.state.document_keyring = keyring

    def _override_get_db():
        with SessionLocal() as db:
            yield db

    application.dependency_overrides[get_db] = _override_get_db
    try:
        with SessionLocal() as db:
            u1 = _seed_user(db)
            u2 = _seed_user(db)
            c2 = Complaint(
                user_id=u2.id,
                title="Other user complaint",
                description="private",
                category="theft",
            )
            db.add(c2)
            db.commit()
            tok1 = create_access_token(str(u1.id), token_version=u1.token_version)
            tok2 = create_access_token(str(u2.id), token_version=u2.token_version)
            c2_id = c2.id

        h1 = {"Authorization": f"Bearer {tok1}"}
        h2 = {"Authorization": f"Bearer {tok2}"}
        pdf_bytes = _make_minimal_pdf("API Uploaded Evidence")
        idem = str(uuid.uuid4())

        with TestClient(application) as client:
            # Unauthenticated rejected.
            assert client.get("/api/v1/documents").status_code == 401

            # Missing Idempotency-Key rejected.
            r_no_idem = client.post(
                "/api/v1/documents/upload",
                headers=h1,
                files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
            )
            assert r_no_idem.status_code == 422

            # Unsupported multipart field document_type rejected (OD-14).
            r_bad_field = client.post(
                "/api/v1/documents/upload",
                headers={**h1, "Idempotency-Key": str(uuid.uuid4())},
                files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
                data={"document_type": "affidavit"},
            )
            assert r_bad_field.status_code == 422

            # Foreign complaint_id rejected atomically (P-24 -> 404, no document row created).
            r_foreign_c = client.post(
                "/api/v1/documents/upload",
                headers={**h1, "Idempotency-Key": str(uuid.uuid4())},
                files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
                data={"complaint_id": str(c2_id)},
            )
            assert r_foreign_c.status_code == 404

            # Valid upload succeeds (201).
            r_up = client.post(
                "/api/v1/documents/upload",
                headers={**h1, "Idempotency-Key": idem},
                files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
            )
            assert r_up.status_code == 201
            doc_id = r_up.json()["id"]
            assert "storage_key" not in r_up.json()

            # Same Idempotency-Key + same payload replays 200 with same document ID.
            r_replay = client.post(
                "/api/v1/documents/upload",
                headers={**h1, "Idempotency-Key": idem},
                files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
            )
            assert r_replay.status_code == 200
            assert r_replay.json()["id"] == doc_id

            # Same Idempotency-Key + different payload returns 422 mismatch.
            r_mismatch = client.post(
                "/api/v1/documents/upload",
                headers={**h1, "Idempotency-Key": idem},
                files={"file": ("evidence.pdf", _make_minimal_pdf("Different"), "application/pdf")},
            )
            assert r_mismatch.status_code == 422

            # Cross-account access returns 404 on metadata, text, download, and delete.
            assert client.get(f"/api/v1/documents/{doc_id}", headers=h2).status_code == 404
            assert client.get(f"/api/v1/documents/{doc_id}/text", headers=h2).status_code == 404
            assert client.get(f"/api/v1/documents/{doc_id}/download", headers=h2).status_code == 404
            assert client.delete(f"/api/v1/documents/{doc_id}", headers=h2).status_code == 404

            # Owner download returns exact decrypted bytes + nosniff.
            r_dl = client.get(f"/api/v1/documents/{doc_id}/download", headers=h1)
            assert r_dl.status_code == 200
            assert r_dl.content == pdf_bytes
            assert r_dl.headers.get("x-content-type-options") == "nosniff"

            # List includes quota telemetry.
            r_list = client.get("/api/v1/documents", headers=h1)
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 1
            assert r_list.json()["quota_used_bytes"] == len(pdf_bytes)

            # Delete succeeds and removes blob.
            r_del = client.delete(f"/api/v1/documents/{doc_id}", headers=h1)
            assert r_del.status_code == 200
            assert r_del.json()["deleted"] is True
            assert r_del.json()["blob_purged"] is True

            # Replaying deleted document's idempotency key returns 410 Gone.
            r_gone = client.post(
                "/api/v1/documents/upload",
                headers={**h1, "Idempotency-Key": idem},
                files={"file": ("evidence.pdf", pdf_bytes, "application/pdf")},
            )
            assert r_gone.status_code == 410
    finally:
        application.dependency_overrides.clear()
        engine.dispose()


# ---------------------------------------------------------------------------
# 6. Redis distributed admission control (unit fail-closed + live Redis 7.4)
# ---------------------------------------------------------------------------


def test_admission_controller_fails_closed_when_redis_unavailable():
    bad_settings = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-adm-secret-only-not-prod",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="redis://127.0.0.1:1/0",
        REDIS_TIMEOUT_SECONDS=0.2,
    )
    mgr = RedisClientManager(bad_settings)
    ctrl = DocumentAdmissionController(
        client_manager=mgr,
        global_limit=4,
        per_user_limit=2,
        timeout_seconds=0.2,
    )

    async def _run():
        with pytest.raises(DocumentAdmissionUnavailableError):
            await ctrl.acquire(user_id=uuid.uuid4(), token="tok-1")
        await mgr.close()

    asyncio.run(_run())


_LIVE_REDIS_URL = os.environ.get("TEST_REDIS_URL", "")
_redis_only = pytest.mark.skipif(
    not _LIVE_REDIS_URL.startswith("redis"),
    reason="TEST_REDIS_URL not set; live Redis admission test skipped.",
)


@_redis_only
def test_live_redis_admission_atomic_limits_renew_expiry_and_release():
    prefix = f"nyayaai:{{docadm-test-{uuid.uuid4().hex[:8]}}}:v1"
    cfg = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-live-redis-adm-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL=_LIVE_REDIS_URL,
        REDIS_TIMEOUT_SECONDS=1.0,
    )
    mgr = RedisClientManager(cfg)
    ctrl = DocumentAdmissionController(
        client_manager=mgr,
        global_limit=3,
        per_user_limit=2,
        lease_ms=5_000,
        key_prefix=prefix,
        timeout_seconds=1.0,
    )
    u1 = uuid.uuid4()
    u2 = uuid.uuid4()

    async def _run():
        await mgr.startup(verify_ping=True)
        try:
            # Acquire 2 slots for u1 (reaches per-user limit 2).
            assert (await ctrl.acquire(user_id=u1, token="t1")).allowed is True
            assert (await ctrl.acquire(user_id=u1, token="t2")).allowed is True
            # Duplicate rejected.
            dup = await ctrl.acquire(user_id=u1, token="t1")
            assert dup.allowed is False and dup.reason == "duplicate"
            # 3rd for u1 hits user_limit.
            ul = await ctrl.acquire(user_id=u1, token="t3")
            assert ul.allowed is False and ul.reason == "user_limit"
            # u2 acquires 3rd global slot (global_limit=3).
            assert (await ctrl.acquire(user_id=u2, token="t4")).allowed is True
            gl = await ctrl.acquire(user_id=uuid.uuid4(), token="t5")
            assert gl.allowed is False and gl.reason == "global_limit"
            # Renew & release idempotently.
            assert await ctrl.renew(user_id=u1, token="t1") is True
            assert await ctrl.release(user_id=u1, token="t1") is True
            assert await ctrl.release(user_id=u1, token="t1") is False
            assert await ctrl.renew(user_id=u1, token="t1") is False
            # Slot freed for u1.
            assert (await ctrl.acquire(user_id=u1, token="t3")).allowed is True
        finally:
            await ctrl.release(user_id=u1, token="t2")
            await ctrl.release(user_id=u1, token="t3")
            await ctrl.release(user_id=u2, token="t4")
            await mgr.close()

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 7. Real PostgreSQL 16 concurrency tests (skipped when TEST_DATABASE_URL unset)
# ---------------------------------------------------------------------------

_PG_TEST_URL = os.environ.get("TEST_DATABASE_URL", "")
_pg_only = pytest.mark.skipif(
    not _PG_TEST_URL.startswith("postgresql"),
    reason="TEST_DATABASE_URL not set; PostgreSQL M2-04 pipeline tests skipped.",
)


@_pg_only
def test_postgres_upload_idempotency_quota_complaint_fence_rotation_and_deletion(tmp_path):
    engine = create_engine(_PG_TEST_URL)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    storage = LocalPrivateStorageService(tmp_path / "pg_m204_storage")
    keyring = _make_keyring()
    try:
        with SessionLocal() as db:
            u1 = _seed_user(db)
            u2 = _seed_user(db)
            c2 = Complaint(
                user_id=u2.id,
                title="Foreign complaint",
                description="owned by u2",
                category="theft",
            )
            db.add(c2)
            db.commit()
            u1_id, c2_id = u1.id, c2.id

        # 1. Concurrent same-key reservation: strictly 1 winner, 1 StorageIdempotencyConflictError.
        idem = uuid.uuid4()
        fp = compute_upload_fingerprint(
            sha256_checksum="a" * 64,
            size_bytes=1024,
            file_extension=".pdf",
        )
        barrier = threading.Barrier(2)
        outcomes: list[object] = []

        def _reserve():
            sid = uuid.uuid4()
            with SessionLocal() as db:
                barrier.wait(timeout=5.0)
                try:
                    res = reserve_upload_intent(
                        db,
                        user_id=u1_id,
                        idempotency_key=idem,
                        request_fingerprint=fp,
                        staging_dir_id=sid,
                    )
                    outcomes.append(res)
                except StorageIdempotencyConflictError as exc:
                    outcomes.append(exc)

        t1 = threading.Thread(target=_reserve)
        t2 = threading.Thread(target=_reserve)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        wins = [o for o in outcomes if not isinstance(o, Exception)]
        conflicts = [o for o in outcomes if isinstance(o, StorageIdempotencyConflictError)]
        assert len(wins) == 1
        assert len(conflicts) == 1
        winner = wins[0]

        # 2. Foreign complaint rejected by P-24 FOR SHARE check during Txn F.
        raw_pdf = _make_minimal_pdf("PG M204 Exhibit")
        storage.create_staging_dir(winner.staging_dir_id)  # type: ignore[attr-defined]
        enc = encrypt_document_bytes(
            plaintext=raw_pdf,
            document_id=winner.document_id,  # type: ignore[attr-defined]
            user_id=u1_id,
            keyring=keyring,
            key_version="v1",
        )
        storage.write_staged_blob(winner.staging_dir_id, enc.ciphertext)  # type: ignore[attr-defined]
        storage.publish_staged_blob(winner.staging_dir_id, winner.blob_key)  # type: ignore[attr-defined]

        with SessionLocal() as db:
            with pytest.raises(StorageComplaintNotFoundError):
                finalize_upload_intent(
                    db,
                    reservation=winner,  # type: ignore[arg-type]
                    user_id=u1_id,
                    original_filename="ex.pdf",
                    content_type="application/pdf",
                    file_extension=".pdf",
                    size_bytes=len(raw_pdf),
                    sha256_checksum=enc.sha256_checksum,
                    encryption_key_version="v1",
                    file_encryption_nonce=enc.nonce_b64,
                    complaint_id=c2_id,
                )

        # Finalize cleanly with no complaint_id.
        with SessionLocal() as db:
            doc = finalize_upload_intent(
                db,
                reservation=winner,  # type: ignore[arg-type]
                user_id=u1_id,
                original_filename="ex.pdf",
                content_type="application/pdf",
                file_extension=".pdf",
                size_bytes=len(raw_pdf),
                sha256_checksum=enc.sha256_checksum,
                encryption_key_version="v1",
                file_encryption_nonce=enc.nonce_b64,
                max_user_count=1,
            )
            doc_id = doc.id

        # 3. Quota cap (max_user_count=1) enforced on PG under per-user advisory xact lock.
        sid2 = uuid.uuid4()
        with SessionLocal() as db:
            r2 = reserve_upload_intent(
                db,
                user_id=u1_id,
                idempotency_key=uuid.uuid4(),
                request_fingerprint=compute_upload_fingerprint(
                    sha256_checksum="b" * 64,
                    size_bytes=len(raw_pdf),
                    file_extension=".pdf",
                ),
                staging_dir_id=sid2,
            )
            with pytest.raises(StorageQuotaExceededError):
                finalize_upload_intent(
                    db,
                    reservation=r2,
                    user_id=u1_id,
                    original_filename="ex2.pdf",
                    content_type="application/pdf",
                    file_extension=".pdf",
                    size_bytes=len(raw_pdf),
                    sha256_checksum=enc.sha256_checksum,
                    encryption_key_version="v1",
                    file_encryption_nonce=enc.nonce_b64,
                    max_user_count=1,
                )

        # 4. Copy-on-write rotation respects uq_storage_blobs_active_doc on PG.
        rot = rotate_document_key(
            SessionLocal,
            document_id=doc_id,
            target_key_version="v2",
            keyring=keyring,
            storage=storage,
        )
        assert rot.rotated is True and rot.new_key_version == "v2"

        # 5. Three-phase account deletion removes user + doc + purges blob safely on PG.
        del_res = delete_user_account_and_documents(
            SessionLocal,
            user_id=u1_id,
            storage=storage,
        )
        assert del_res.documents_deleted == 1
        assert del_res.user_deleted is True
    finally:
        engine.dispose()
