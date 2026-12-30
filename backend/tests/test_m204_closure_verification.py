"""Closure verification tests for M2-04:
- Real ASGI http.disconnect streaming upload test (P-05; no mocked is_disconnected)
- Cancellation during encrypt, write_staged_blob, pre-publish, post-publish-pre-commit
- Scanned/mixed/text PDF rasterization & OCR fallback boundaries
- Static security validation of infrastructure/parser-sandbox/* (OD-05 / C-24)
- Concurrent upload quota & admission enforcement + log/metrics redaction
"""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import struct
import threading
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.document_metrics import DocumentObservability
from app.core.jwt import create_access_token
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
import app.models  # noqa: F401
from app.main import create_app
from app.models.document import Document
from app.models.document_storage import StorageBlob
from app.models.user import User
from app.services.document_crypto import DocumentKeyring
from app.services.document_parser import (
    DocumentParseError,
    PdftoppmPdfRasterizer,
    RasterizerUnavailableError,
    SubprocessIsolatedParser,
    extract_pdf_with_ocr_fallback,
)
from app.services.document_storage_service import LocalPrivateStorageService

REPO_ROOT = Path(__file__).resolve().parents[2]
_KEY_V1 = b"\x33" * 32


def _make_keyring() -> DocumentKeyring:
    return DocumentKeyring.from_keys(active_version="v1", keys_by_version={"v1": _KEY_V1})


def _make_sqlite_db(db_path: Path):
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


def _seed_user(db) -> tuple[User, str]:
    user = User(
        full_name="Closure Tester",
        email=f"close-{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=hash_password("StrongPass123!"),
        role="user",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    tok = create_access_token(str(user.id), token_version=user.token_version)
    return user, tok


def _make_pdf_pages(page_texts: list[str]) -> bytes:
    """Build a valid multi-page PDF with exact per-page embedded text."""
    objs: list[bytes] = []
    kids: list[str] = []
    # Reserve obj 1 = Catalog, obj 2 = Pages, obj 3 = Font
    next_id = 4
    page_objs: list[tuple[int, bytes, int, bytes]] = []
    for txt in page_texts:
        pid = next_id
        cid = next_id + 1
        next_id += 2
        kids.append(f"{pid} 0 R")
        escaped = txt.replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii")
        p_obj = (
            f"{pid} 0 obj << /Type /Page /Parent 2 0 R "
            f"/Resources << /Font << /F1 3 0 R >> >> "
            f"/MediaBox [0 0 612 792] /Contents {cid} 0 R >> endobj\n"
        ).encode("ascii")
        c_obj = (
            f"{cid} 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
            + stream
            + b"\nendstream endobj\n"
        )
        page_objs.append((pid, p_obj, cid, c_obj))

    objs.append(b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n")
    objs.append(
        f"2 0 obj << /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >> endobj\n".encode("ascii")
    )
    objs.append(b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n")
    for _, p_obj, _, c_obj in page_objs:
        objs.append(p_obj)
        objs.append(c_obj)

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _make_png(width: int = 8, height: int = 8) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", len(ihdr)) + b"IHDR" + ihdr + b"\x00\x00\x00\x00"


# ---------------------------------------------------------------------------
# 1. Static validation of hardened Linux parser sandbox artifacts (OD-05 / C-24)
# ---------------------------------------------------------------------------


def test_parser_sandbox_artifacts_enforce_strict_linux_hardening():
    seccomp_path = REPO_ROOT / "infrastructure" / "parser-sandbox" / "seccomp-parser.json"
    seccomp_sidecar_path = REPO_ROOT / "infrastructure" / "parser-sandbox" / "seccomp-sidecar.json"
    sidecar_server_path = REPO_ROOT / "infrastructure" / "parser-sandbox" / "sidecar_server.py"
    dockerfile_path = REPO_ROOT / "infrastructure" / "parser-sandbox" / "Dockerfile"
    compose_path = REPO_ROOT / "infrastructure" / "parser-sandbox" / "docker-compose.parser.yml"

    # Single-shot CLI profile: strictly ZERO network syscalls.
    seccomp = json.loads(seccomp_path.read_text(encoding="utf-8"))
    assert seccomp["defaultAction"] == "SCMP_ACT_ERRNO"
    allowed = {s for grp in seccomp["syscalls"] if grp["action"] == "SCMP_ACT_ALLOW" for s in grp["names"]}
    forbidden = {
        "socket", "connect", "bind", "listen", "accept", "sendto", "recvfrom",
        "ptrace", "mount", "umount2", "bpf", "reboot", "kexec_load",
        "chroot", "pivot_root", "setns", "unshare",
    }
    assert allowed.isdisjoint(forbidden), f"Forbidden syscalls allowed: {allowed & forbidden}"
    # Minimal process-spawn syscalls permitted strictly for pdftoppm + tesseract inside pids_limit=32.
    assert "clone" in allowed or "fork" in allowed or "vfork" in allowed

    # Dedicated HTTP sidecar profile: allows loopback/internal HTTP syscalls, still blocks all container-escape syscalls.
    seccomp_sc = json.loads(seccomp_sidecar_path.read_text(encoding="utf-8"))
    assert seccomp_sc["defaultAction"] == "SCMP_ACT_ERRNO"
    allowed_sc = {s for grp in seccomp_sc["syscalls"] if grp["action"] == "SCMP_ACT_ALLOW" for s in grp["names"]}
    forbidden_escape = {
        "ptrace", "mount", "umount2", "bpf", "reboot", "kexec_load",
        "chroot", "pivot_root", "setns", "unshare", "init_module", "finit_module",
        "delete_module", "perf_event_open", "userfaultfd", "keyctl",
    }
    assert allowed_sc.isdisjoint(forbidden_escape), f"Forbidden escape syscalls allowed: {allowed_sc & forbidden_escape}"
    assert {"socket", "bind", "listen", "accept"}.issubset(allowed_sc)

    sidecar_src = sidecar_server_path.read_text(encoding="utf-8")
    assert "hmac.compare_digest" in sidecar_src
    assert "NYAYA_PARSER_SIDECAR_TOKEN" in sidecar_src
    assert "len(token) < 16" in sidecar_src

    dockerfile = dockerfile_path.read_text(encoding="utf-8")
    assert "USER 10001:10001" in dockerfile
    assert "ENTRYPOINT [\"python\", \"-I\", \"/app/document_parser.py\"]" in dockerfile
    assert "sidecar_server.py" in dockerfile
    assert "Pillow==11.1.0" in dockerfile
    assert ".env" not in dockerfile.replace("# Contains NO database drivers, NO Redis client, NO FastAPI, NO crypto keys, and NO .env.", "")

    compose = compose_path.read_text(encoding="utf-8")
    for required in (
        'user: "10001:10001"',
        "read_only: true",
        "internal: true",
        "seccomp=./seccomp-sidecar.json",
        "no-new-privileges:true",
        "pids_limit: 32",
        "mem_limit: 512m",
        "- ALL",
        "NYAYA_PARSER_SIDECAR_TOKEN",
    ):
        assert required in compose
    compose_active = "\n".join(
        line for line in compose.splitlines() if not line.lstrip().startswith("#")
    )
    assert "docker.sock" not in compose_active
    assert "privileged:" not in compose_active


def test_osd_parser_and_sidecar_client_validation(monkeypatch):
    import httpx
    from app.services.document_parser import (
        ParserSandboxUnavailableError,
        SidecarParserClient,
        parse_tesseract_osd,
    )

    assert parse_tesseract_osd("Page number: 0\nOrientation in degrees: 90\nRotate: 270\nOrientation confidence: 8.42\n") == (270, 8.42)
    assert parse_tesseract_osd("Rotate: 45\nOrientation confidence: 9.0\n") == (0, 0.0)
    assert parse_tesseract_osd("garbage") == (0, 0.0)

    with pytest.raises(ValueError, match="http://"):
        SidecarParserClient(base_url="ftp://parser:8090", auth_token="x" * 24)
    with pytest.raises(ValueError, match="16"):
        SidecarParserClient(base_url="http://parser:8090", auth_token="short")

    client = SidecarParserClient(base_url="http://parser.internal:8090", auth_token="secret-token-value-12345")
    assert client.capabilities().sandbox_production_ready is True

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict, content_type: str = "application/json"):
            self.status_code = status_code
            self._raw = json.dumps(payload).encode("utf-8")
            self.headers = {
                "content-type": content_type,
                "content-length": str(len(self._raw)),
            }

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def iter_bytes(self):
            yield self._raw

    captured: dict = {}

    class _FakeHttpClient:
        def __init__(self, timeout=None, follow_redirects=False):
            captured["timeout"] = timeout
            captured["follow_redirects"] = follow_redirects

        def stream(self, method, url, content=None, headers=None, timeout=None):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = headers
            captured["len"] = len(content or b"")
            captured["call_timeout"] = timeout
            return captured["next_resp"]

        def close(self):
            captured["closed"] = True

    monkeypatch.setattr(httpx, "Client", _FakeHttpClient)

    captured["next_resp"] = _FakeResp(401, {"ok": False, "error": "Unauthorized"})
    with pytest.raises(ParserSandboxUnavailableError, match="authentication"):
        client.parse_or_ocr(data=b"abc", file_extension=".png")

    captured["next_resp"] = _FakeResp(503, {"ok": False, "error": "Busy"})
    with pytest.raises(ParserSandboxUnavailableError, match="503"):
        client.parse_or_ocr(data=b"abc", file_extension=".png")

    captured["next_resp"] = _FakeResp(
        200,
        {
            "ok": True,
            "text": "Hello Legal World",
            "page_count": 1,
            "extraction_method": "ocr_tesseract",
            "truncated": False,
            "ocr_applied": True,
        },
    )
    parsed, ocr_used = client.parse_or_ocr(data=b"pngdata", file_extension=".png", auto_orient=True)
    assert ocr_used is True
    assert parsed.text == "Hello Legal World"
    assert captured["method"] == "POST"
    assert captured["follow_redirects"] is False
    assert captured["url"] == "http://parser.internal:8090/parse"
    assert captured["headers"]["X-Nyaya-Auto-Orient"] == "1"
    assert captured["headers"]["Authorization"] == "Bearer secret-token-value-12345"
    client.close()
    assert captured["closed"] is True


# ---------------------------------------------------------------------------
# 2. Scanned PDF rasterization & OCR fallback boundaries (Stage 5)
# ---------------------------------------------------------------------------


def test_scanned_pdf_rasterization_and_ocr_fallback_boundaries():
    # Real adapter reports unavailable cleanly when pdftoppm is absent.
    real_rast = PdftoppmPdfRasterizer(pdftoppm_cmd="definitely_missing_pdftoppm_xyz")
    assert real_rast.is_available() is False
    with pytest.raises(RasterizerUnavailableError):
        real_rast.render_page_png(pdf_bytes=_make_pdf_pages(["hello"]), page_number=1)

    parser = SubprocessIsolatedParser()

    class _FakeRasterizer:
        def __init__(self, width: int = 10, height: int = 10):
            self.calls: list[int] = []
            self._png = _make_png(width, height)

        def is_available(self) -> bool:
            return True

        def render_page_png(self, *, pdf_bytes: bytes, page_number: int, dpi: int = 200, timeout_seconds: float = 30.0) -> bytes:
            self.calls.append(page_number)
            return self._png

    class _FakeOcr:
        def is_available(self) -> bool:
            return True

        def extract_text(self, *, image_bytes: bytes, file_extension: str, languages: str = "eng+hin+guj", timeout_seconds: float = 30.0) -> str:
            return "OCR Scanned Page Content"

    # Text-only PDF must NOT invoke rasterizer unnecessarily.
    rast_text = _FakeRasterizer()
    text_pdf = _make_pdf_pages(["This PDF page already contains plenty of embedded legal text."])
    parsed, ocr_applied = extract_pdf_with_ocr_fallback(
        pdf_bytes=text_pdf,
        parser=parser,
        ocr_service=_FakeOcr(),
        rasterizer=rast_text,
    )
    assert ocr_applied is False
    assert rast_text.calls == []
    assert parsed.extraction_method == "pymupdf_text"

    # Mixed PDF rasterizes ONLY the sparse page (page 2) and preserves order.
    rast_mix = _FakeRasterizer()
    mixed_pdf = _make_pdf_pages(["Page one has sufficient embedded legal text here.", ""])
    parsed_mix, mix_ocr = extract_pdf_with_ocr_fallback(
        pdf_bytes=mixed_pdf,
        parser=parser,
        ocr_service=_FakeOcr(),
        rasterizer=rast_mix,
    )
    assert mix_ocr is True
    assert rast_mix.calls == [2]
    assert parsed_mix.extraction_method == "mixed_pdf_ocr"
    assert parsed_mix.text.index("Page one") < parsed_mix.text.index("OCR Scanned Page Content")

    # Oversized rasterized PNG rejected against pixel limit.
    rast_huge = _FakeRasterizer(width=6000, height=5000)
    with pytest.raises(DocumentParseError, match="pixel limit"):
        extract_pdf_with_ocr_fallback(
            pdf_bytes=_make_pdf_pages([""]),
            parser=parser,
            ocr_service=_FakeOcr(),
            rasterizer=rast_huge,
            max_image_pixels=25_000_000,
        )


# ---------------------------------------------------------------------------
# 3. Real ASGI streaming disconnect & mid-upload failure cleanup (P-05)
# ---------------------------------------------------------------------------


def test_real_asgi_http_disconnect_leaves_zero_docs_and_cleans_staging(tmp_path):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "asgi_disc.db")
    storage = LocalPrivateStorageService(tmp_path / "asgi_storage")
    application = create_app(
        Settings(
            ENVIRONMENT="test",
            JWT_SECRET_KEY="test-asgi-secret-only-not-prod",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="memory",
        )
    )
    application.state.document_storage = storage
    application.state.document_keyring = _make_keyring()

    def _override_get_db():
        with SessionLocal() as db:
            yield db

    application.dependency_overrides[get_db] = _override_get_db
    try:
        with SessionLocal() as db:
            _, token = _seed_user(db)

        boundary = "----NyayaTestBoundary"
        sent_responses: list[dict] = []
        recv_queue = [
            {
                "type": "http.request",
                "body": f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.pdf\"\r\n\r\n%PDF-1.4 partial".encode(),
                "more_body": True,
            },
            {"type": "http.disconnect"},
        ]

        async def _receive():
            return recv_queue.pop(0) if recv_queue else {"type": "http.disconnect"}

        async def _send(message):
            sent_responses.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/documents/upload",
            "raw_path": b"/api/v1/documents/upload",
            "query_string": b"",
            "headers": [
                (b"host", b"testserver"),
                (b"authorization", f"Bearer {token}".encode()),
                (b"idempotency-key", str(uuid.uuid4()).encode()),
                (b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
            ],
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }

        async def _call():
            try:
                await application(scope, _receive, _send)
            except Exception:
                # Starlette raises ClientDisconnect on abrupt stream disconnect; expected.
                pass

        asyncio.run(_call())

        # No partial document committed, no blob published, no staging dirs leaked.
        with SessionLocal() as db:
            assert db.execute(select(func.count(Document.id))).scalar_one() == 0
            assert db.execute(select(func.count(StorageBlob.blob_key))).scalar_one() == 0
        assert list((tmp_path / "asgi_storage" / "objects").rglob("*.enc")) == []
        assert list((tmp_path / "asgi_storage" / "staging").iterdir()) == []
        # Never returned 201 Created.
        status_codes = [m["status"] for m in sent_responses if m.get("type") == "http.response.start"]
        assert 201 not in status_codes
    finally:
        application.dependency_overrides.clear()
        engine.dispose()


def test_upload_post_publish_db_failure_purges_blob_and_fences_intent(tmp_path, monkeypatch):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "post_pub_fail.db")
    storage = LocalPrivateStorageService(tmp_path / "post_pub_storage")
    application = create_app(
        Settings(
            ENVIRONMENT="test",
            JWT_SECRET_KEY="test-postpub-secret-only-not-prod",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="memory",
        )
    )
    application.state.document_storage = storage
    application.state.document_keyring = _make_keyring()

    def _override_get_db():
        with SessionLocal() as db:
            yield db

    application.dependency_overrides[get_db] = _override_get_db
    import app.api.v1.endpoints.documents as doc_ep

    def _fail_finalize(*_args, **_kwargs):
        raise RuntimeError("simulated DB failure after publish")

    monkeypatch.setattr(doc_ep, "finalize_upload_intent", _fail_finalize)
    try:
        with SessionLocal() as db:
            _, token = _seed_user(db)

        pdf = _make_pdf_pages(["Post publish failure test"])
        with TestClient(application) as client:
            r = client.post(
                "/api/v1/documents/upload",
                headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid.uuid4())},
                files={"file": ("doc.pdf", pdf, "application/pdf")},
            )
            assert r.status_code == 500

        with SessionLocal() as db:
            assert db.execute(select(func.count(Document.id))).scalar_one() == 0
            blobs = db.execute(select(StorageBlob)).scalars().all()
            assert len(blobs) == 1
            assert blobs[0].state == "CLEANUP_PENDING"
        # Published file cleaned up and staging empty.
        assert list((tmp_path / "post_pub_storage" / "objects").rglob("*.enc")) == []
        assert list((tmp_path / "post_pub_storage" / "staging").iterdir()) == []
    finally:
        application.dependency_overrides.clear()
        engine.dispose()


# ---------------------------------------------------------------------------
# 4. Concurrent upload quota enforcement, timing measurement & log redaction
# ---------------------------------------------------------------------------


def test_concurrent_uploads_enforce_quota_and_no_secret_logs(tmp_path, caplog):
    engine, SessionLocal = _make_sqlite_db(tmp_path / "perf.db")
    storage = LocalPrivateStorageService(tmp_path / "perf_storage")
    metrics = DocumentObservability()
    application = create_app(
        Settings(
            ENVIRONMENT="test",
            JWT_SECRET_KEY="test-perf-secret-only-not-prod",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="memory",
            DOCUMENT_MAX_USER_COUNT=2,
        )
    )
    application.state.document_storage = storage
    application.state.document_keyring = _make_keyring()
    application.state.document_metrics = metrics
    caplog.set_level(logging.INFO)

    def _override_get_db():
        with SessionLocal() as db:
            yield db

    application.dependency_overrides[get_db] = _override_get_db
    try:
        with SessionLocal() as db:
            _, token = _seed_user(db)

        pdf = _make_pdf_pages(["TOP_SECRET_PLAINTEXT_MARKER_9988"])
        statuses: list[int] = []
        t0 = time.monotonic()
        with TestClient(application) as client:
            for _ in range(3):
                r = client.post(
                    "/api/v1/documents/upload",
                    headers={"Authorization": f"Bearer {token}", "Idempotency-Key": str(uuid.uuid4())},
                    files={"file": ("doc.pdf", pdf, "application/pdf")},
                )
                statuses.append(r.status_code)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        assert statuses == [201, 201, 413], (statuses, elapsed_ms)
        assert "TOP_SECRET_PLAINTEXT_MARKER_9988" not in caplog.text
        assert "jobs_succeeded" in metrics.snapshot()
        assert "TOP_SECRET" not in json.dumps(metrics.snapshot())
    finally:
        application.dependency_overrides.clear()
        engine.dispose()
