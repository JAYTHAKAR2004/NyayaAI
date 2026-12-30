"""Comprehensive unit & integration tests for M2-04 parser sidecar autowiring & security."""

from __future__ import annotations

import json
import threading
import uuid

from fastapi.testclient import TestClient
import httpx
from pydantic import ValidationError
import pytest

from app.core.config import Settings
from app.main import build_document_parser, create_app
from app.services.document_crypto import DocumentKeyring, decrypt_document_text, encrypt_document_bytes
from app.services.document_parser import (
    DockerContainerSandboxParser,
    DocumentParseError,
    DocumentParseTimeoutError,
    ParserSandboxUnavailableError,
    SidecarParserClient,
    SubprocessIsolatedParser,
    TesseractCliOcrService,
)
from app.services.document_processor import NyayaDocumentJobProcessor
from app.services.document_storage_service import LocalPrivateStorageService, generate_blob_key
from app.services.document_worker_v2 import ClaimedDocumentJob

_STRONG_PROD_JWT = "x9K!mP2vL5qR8wZ1bN4cT7yH0jF3dG6s"
_STRONG_PROD_TOKEN = "s4V#kN8pQ2wX6zB9mC3fH7jL1rT5yD0a"
_DEV_TOKEN = "dev-sidecar-token-12345678"


def _base_prod_kwargs(**overrides) -> dict:
    base = {
        "ENVIRONMENT": "production",
        "JWT_SECRET_KEY": _STRONG_PROD_JWT,
        "DATABASE_URL": "postgresql+psycopg://u:p@db.internal:5432/nyaya",
        "BACKEND_CORS_ORIGINS": ["https://app.nyayaai.in"],
        "RATE_LIMIT_BACKEND": "redis",
        "REDIS_URL": "rediss://redis.internal:6379/0",
        "PARSER_BACKEND": "sidecar",
        "PARSER_SIDECAR_URL": "http://parser-sandbox:8090",
        "PARSER_SIDECAR_TOKEN": _STRONG_PROD_TOKEN,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# 1. Settings validation (no secrets leaked, strict fail-closed rules)
# ---------------------------------------------------------------------------


def test_sidecar_settings_validation_and_secret_redaction():
    # Valid production sidecar config.
    cfg = Settings(
        **_base_prod_kwargs(
            PARSER_SIDECAR_URL="http://parser-sandbox:8090/",
            PARSER_SIDECAR_TIMEOUT_SECONDS=45.0,
            PARSER_MAX_REQUEST_BYTES=16 * 1024 * 1024,
            PARSER_MAX_RESPONSE_BYTES=4 * 1024 * 1024,
        )
    )
    assert cfg.PARSER_BACKEND == "sidecar"
    assert cfg.PARSER_SIDECAR_URL == "http://parser-sandbox:8090"
    assert _STRONG_PROD_TOKEN not in repr(cfg)

    # Production MUST explicitly set PARSER_BACKEND='sidecar':
    # omitted (defaults to 'auto'), explicit 'auto', 'docker_cli', and 'subprocess' ALL fail.
    omitted_backend = _base_prod_kwargs()
    omitted_backend.pop("PARSER_BACKEND")
    with pytest.raises(ValidationError, match="sidecar"):
        Settings(**omitted_backend)

    with pytest.raises(ValidationError, match="auto"):
        Settings(**_base_prod_kwargs(PARSER_BACKEND="auto"))

    with pytest.raises(ValidationError, match="docker_cli"):
        Settings(**_base_prod_kwargs(PARSER_BACKEND="docker_cli"))

    with pytest.raises(ValidationError, match="subprocess"):
        Settings(**_base_prod_kwargs(PARSER_BACKEND="subprocess"))

    # Missing URL / missing token fail closed.
    with pytest.raises(ValidationError, match="PARSER_SIDECAR_URL"):
        Settings(**_base_prod_kwargs(PARSER_SIDECAR_URL=None))
    with pytest.raises(ValidationError, match="PARSER_SIDECAR_TOKEN"):
        Settings(**_base_prod_kwargs(PARSER_SIDECAR_TOKEN=None))

    # Token set without URL rejected even in non-production auto mode.
    with pytest.raises(ValidationError, match="PARSER_SIDECAR_URL"):
        Settings(
            ENVIRONMENT="development",
            JWT_SECRET_KEY="dev-jwt-secret-only",
            DATABASE_URL="sqlite:///:memory:",
            PARSER_SIDECAR_TOKEN=_DEV_TOKEN,
        )

    # Short / weak production token rejected without leaking the secret string.
    weak = "changeme-weak-sidecar-token-12345678"
    with pytest.raises(ValidationError) as exc_info:
        Settings(**_base_prod_kwargs(PARSER_SIDECAR_TOKEN=weak))
    assert weak not in str(exc_info.value)

    # URL hygiene: credentials, query, fragment, bad scheme, invalid port rejected.
    for bad_url in (
        "ftp://parser-sandbox:8090",
        "http://user:pass@parser-sandbox:8090",
        "http://parser-sandbox:8090?foo=bar",
        "http://parser-sandbox:8090#frag",
        "http://parser-sandbox:99999",
    ):
        with pytest.raises(ValidationError):
            Settings(**_base_prod_kwargs(PARSER_SIDECAR_URL=bad_url))

    # Invalid timeout / size limits rejected.
    for bad_timeout in (0, -5, 301, float("nan"), float("inf")):
        with pytest.raises(ValidationError):
            Settings(**_base_prod_kwargs(PARSER_SIDECAR_TIMEOUT_SECONDS=bad_timeout))

    with pytest.raises(ValidationError, match="PARSER_MAX_REQUEST_BYTES"):
        Settings(**_base_prod_kwargs(PARSER_MAX_REQUEST_BYTES=1024))
    with pytest.raises(ValidationError, match="PARSER_MAX_RESPONSE_BYTES"):
        Settings(**_base_prod_kwargs(PARSER_MAX_RESPONSE_BYTES=1024))


# ---------------------------------------------------------------------------
# 2. Backend selection & FastAPI lifespan ownership / multiple app instances
# ---------------------------------------------------------------------------


def test_build_document_parser_and_no_insecure_prod_fallback():
    sidecar_cfg = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-jwt-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser.internal:8090",
        PARSER_SIDECAR_TOKEN=_DEV_TOKEN,
    )
    p = build_document_parser(sidecar_cfg)
    assert isinstance(p, SidecarParserClient)
    p.close()

    # Development CLI mode works when explicitly configured.
    cli_cfg = Settings(
        ENVIRONMENT="development",
        JWT_SECRET_KEY="dev-jwt-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        PARSER_BACKEND="docker_cli",
    )
    assert isinstance(build_document_parser(cli_cfg), DockerContainerSandboxParser)

    sub_cfg = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-jwt-secret-only",
        DATABASE_URL="sqlite:///:memory:",
        PARSER_BACKEND="subprocess",
    )
    assert isinstance(build_document_parser(sub_cfg), SubprocessIsolatedParser)

    # Even if Pydantic validation is bypassed via model_construct, production MUST fail closed
    # and NEVER fall back to Docker CLI or local subprocess parsing.
    for forbidden_backend in ("auto", "docker_cli", "subprocess"):
        bypassed_prod = Settings.model_construct(
            **_base_prod_kwargs(PARSER_BACKEND=forbidden_backend)
        )
        with pytest.raises(ValueError, match="Production requires explicit"):
            build_document_parser(bypassed_prod)
        with pytest.raises(ValueError, match="Production requires explicit"):
            create_app(bypassed_prod)

    # Production with valid explicit sidecar constructs SidecarParserClient cleanly.
    valid_prod = Settings(**_base_prod_kwargs())
    prod_parser = build_document_parser(valid_prod)
    assert isinstance(prod_parser, SidecarParserClient)
    prod_parser.close()


def test_fastapi_lifespan_owns_and_closes_distinct_sidecar_clients():
    cfg_a = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-jwt-secret-a",
        DATABASE_URL="sqlite:///:memory:",
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser-a.internal:8090",
        PARSER_SIDECAR_TOKEN=_DEV_TOKEN,
    )
    cfg_b = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-jwt-secret-b",
        DATABASE_URL="sqlite:///:memory:",
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser-b.internal:8090",
        PARSER_SIDECAR_TOKEN=_DEV_TOKEN,
    )
    app_a = create_app(cfg_a)
    app_b = create_app(cfg_b)
    assert isinstance(app_a.state.parser_client, SidecarParserClient)
    assert isinstance(app_b.state.parser_client, SidecarParserClient)
    assert app_a.state.parser_client is not app_b.state.parser_client

    with TestClient(app_a) as client_a:
        assert client_a.get("/api/v1/health").status_code == 200
    # Client A closed cleanly on shutdown; Client B remains independent and open.
    assert app_a.state.parser_client._closed is True
    assert app_b.state.parser_client._closed is False
    app_b.state.parser_client.close()


def test_lifespan_closes_redis_even_if_worker_and_parser_shutdown_fail(monkeypatch):
    events: list[str] = []

    class _FailingWorker:
        async def startup(self) -> None:
            events.append("worker_start")

        async def shutdown(self) -> None:
            events.append("worker_shutdown")
            raise RuntimeError("worker shutdown boom")

        def try_enqueue(self, _document_id) -> bool:
            return False

    class _FailingRedisStore:
        async def check_and_record_request(self, **_kw):
            raise AssertionError("unused")

        async def ping(self) -> bool:
            return True

        async def close(self) -> None:
            events.append("redis_close")

    class _FailingRedisMgr:
        def _get_raw_url_if_available(self) -> str:
            return "redis://127.0.0.1:6379/0"

        async def startup(self, verify_ping: bool = True) -> None:
            events.append("redis_start")

    def _boom_close(self) -> None:
        events.append("parser_close")
        raise RuntimeError("parser close boom")

    monkeypatch.setattr(SidecarParserClient, "close", _boom_close)

    import app.main as main_mod

    monkeypatch.setattr(main_mod, "RedisClientManager", lambda _cfg: _FailingRedisMgr())
    monkeypatch.setattr(main_mod, "RedisRateLimitStore", lambda **_kw: _FailingRedisStore())

    cfg = Settings(
        ENVIRONMENT="test",
        JWT_SECRET_KEY="test-jwt-secret-shutdown",
        DATABASE_URL="sqlite:///:memory:",
        RATE_LIMIT_BACKEND="redis",
        REDIS_URL="redis://127.0.0.1:6379/0",
        PARSER_BACKEND="sidecar",
        PARSER_SIDECAR_URL="http://parser.internal:8090",
        PARSER_SIDECAR_TOKEN=_DEV_TOKEN,
    )
    app = create_app(cfg, document_worker=_FailingWorker())
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200

    assert events == ["redis_start", "worker_start", "worker_shutdown", "parser_close", "redis_close"]


def test_test_parser_injection_overrides_auto_and_bypasses_sidecar():
    class _StubParser:
        def capabilities(self):
            raise AssertionError("unused")

        def parse(self, **_kw):
            raise AssertionError("unused")

    stub = _StubParser()
    prod_cfg = Settings(**_base_prod_kwargs())
    app = create_app(prod_cfg, document_parser=stub)
    assert app.state.parser_client is stub
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200


def test_production_sidecar_unavailable_fails_closed_without_fallback(tmp_path, monkeypatch):
    storage = LocalPrivateStorageService(tmp_path / "store")
    keyring = DocumentKeyring.from_keys(active_version="v1", keys_by_version={"v1": b"\x61" * 32})
    doc_id, user_id, sid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    pdf_bytes = b"%PDF-1.4 unavailable test"
    enc = encrypt_document_bytes(
        plaintext=pdf_bytes,
        keyring=keyring,
        document_id=doc_id,
        user_id=user_id,
        key_version="v1",
    )
    key = generate_blob_key(doc_id)
    storage.create_staging_dir(sid)
    storage.write_staged_blob(sid, enc.ciphertext)
    storage.publish_staged_blob(sid, key)
    storage.cleanup_staging_dir(sid)

    class _DownClient:
        def __init__(self, **_kw):
            pass

        def stream(self, *_a, **_kw):
            raise httpx.ConnectError("connection refused")

        def close(self):
            pass

    monkeypatch.setattr(httpx, "Client", _DownClient)
    monkeypatch.setattr(
        DockerContainerSandboxParser,
        "parse_or_ocr",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("Docker CLI fallback forbidden")),
    )
    monkeypatch.setattr(
        SubprocessIsolatedParser,
        "parse",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("Subprocess fallback forbidden")),
    )

    sidecar = SidecarParserClient(base_url="http://parser.internal:8090", auth_token=_STRONG_PROD_TOKEN, min_token_length=32)
    processor = NyayaDocumentJobProcessor(
        storage=storage,
        keyring=keyring,
        parser=sidecar,
        ocr_service=TesseractCliOcrService(),
    )
    job = ClaimedDocumentJob(
        document_id=doc_id,
        user_id=user_id,
        complaint_id=None,
        expected_attempt=1,
        claimed_status="processing",
        encryption_key_version="v1",
        storage_key=key,
        file_encryption_nonce=enc.nonce_b64,
        sha256_checksum=enc.sha256_checksum,
        size_bytes=len(pdf_bytes),
        content_type="application/pdf",
        file_extension=".pdf",
    )
    with pytest.raises(ParserSandboxUnavailableError, match="unavailable"):
        processor.process_claimed_job(job, threading.Event())
    sidecar.close()


# ---------------------------------------------------------------------------
# 3. SidecarParserClient security hardening & malformed response rejection
# ---------------------------------------------------------------------------


def test_sidecar_client_security_limits_and_error_mapping(monkeypatch):
    client = SidecarParserClient(
        base_url="http://parser.internal:8090",
        auth_token=_DEV_TOKEN,
        default_timeout_seconds=10.0,
        max_request_bytes=64,
        max_response_bytes=1024,
    )

    # Request > max_request_bytes rejected locally without network call.
    with pytest.raises(DocumentParseError, match="request size"):
        client.parse_or_ocr(data=b"x" * 65, file_extension=".png")

    class _StreamResp:
        def __init__(self, status_code: int, chunks: list[bytes], headers: dict[str, str]):
            self.status_code = status_code
            self._chunks = chunks
            self.headers = headers

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def iter_bytes(self):
            for c in self._chunks:
                yield c

    next_behavior: dict = {}

    class _FakeClient:
        def __init__(self, timeout=None, follow_redirects=False):
            assert follow_redirects is False

        def stream(self, _method, _url, content=None, headers=None, timeout=None):
            if "raise" in next_behavior:
                raise next_behavior["raise"]
            return next_behavior["resp"]

        def close(self):
            pass

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    # Streaming oversized response rejected even without Content-Length header.
    next_behavior["resp"] = _StreamResp(200, [b"a" * 600, b"b" * 600], {"content-type": "application/json"})
    with pytest.raises(DocumentParseError, match="maximum allowed size"):
        client.parse_or_ocr(data=b"ok", file_extension=".png")

    # Wrong content-type rejected.
    next_behavior["resp"] = _StreamResp(200, [b"<html>oops</html>"], {"content-type": "text/html"})
    with pytest.raises(DocumentParseError, match="content type"):
        client.parse_or_ocr(data=b"ok", file_extension=".png")

    # Malformed success schemas must NEVER succeed.
    for bad_payload in (
        {"ok": "true", "text": "x", "extraction_method": "ocr_tesseract", "page_count": 1},
        {"ok": True, "text": 123, "extraction_method": "ocr_tesseract", "page_count": 1},
        {"ok": True, "text": "ok", "extraction_method": "", "page_count": 1},
        {"ok": True, "text": "ok", "extraction_method": "ocr_tesseract", "page_count": -1},
        {"ok": True, "text": "ok", "extraction_method": "ocr_tesseract", "page_count": 1, "ocr_applied": "yes"},
    ):
        next_behavior["resp"] = _StreamResp(
            200,
            [json.dumps(bad_payload).encode("utf-8")],
            {"content-type": "application/json"},
        )
        with pytest.raises(DocumentParseError):
            client.parse_or_ocr(data=b"ok", file_extension=".png")

    # Error message path/traceback sanitization.
    next_behavior["resp"] = _StreamResp(
        422,
        [json.dumps({"ok": False, "error_type": "DocumentParseError", "error": "Failed reading /tmp/nyaya_123/secret.pdf"}).encode("utf-8")],
        {"content-type": "application/json"},
    )
    with pytest.raises(DocumentParseError) as err_exc:
        client.parse_or_ocr(data=b"ok", file_extension=".png")
    assert "/tmp/" not in str(err_exc.value)
    assert "[path]" in str(err_exc.value)

    # HTTP timeout & unavailable mapping.
    next_behavior["resp"] = _StreamResp(504, [b"{}"], {"content-type": "application/json"})
    with pytest.raises(DocumentParseTimeoutError):
        client.parse_or_ocr(data=b"ok", file_extension=".png")

    next_behavior["raise"] = httpx.ReadTimeout("timeout")
    with pytest.raises(DocumentParseTimeoutError):
        client.parse_or_ocr(data=b"ok", file_extension=".png")

    next_behavior.pop("raise")
    next_behavior["resp"] = _StreamResp(403, [b"{}"], {"content-type": "application/json"})
    with pytest.raises(ParserSandboxUnavailableError, match="authentication"):
        client.parse_or_ocr(data=b"ok", file_extension=".png")

    # Closed client refuses subsequent requests cleanly.
    client.close()
    client.close()  # Idempotent.
    with pytest.raises(ParserSandboxUnavailableError, match="closed"):
        client.parse_or_ocr(data=b"ok", file_extension=".png")


# ---------------------------------------------------------------------------
# 4. Worker -> processor -> SidecarParserClient injection (zero keys sent)
# ---------------------------------------------------------------------------


def test_processor_injects_sidecar_and_sends_zero_secrets(tmp_path, monkeypatch):
    storage = LocalPrivateStorageService(tmp_path / "store")
    keyring = DocumentKeyring.from_keys(active_version="v1", keys_by_version={"v1": b"\x42" * 32})
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()
    sid = uuid.uuid4()
    pdf_bytes = b"%PDF-1.4 minimal test payload"
    enc = encrypt_document_bytes(
        plaintext=pdf_bytes,
        keyring=keyring,
        document_id=doc_id,
        user_id=user_id,
        key_version="v1",
    )
    key = generate_blob_key(doc_id)
    storage.create_staging_dir(sid)
    storage.write_staged_blob(sid, enc.ciphertext)
    storage.publish_staged_blob(sid, key)
    storage.cleanup_staging_dir(sid)

    captured_headers: dict = {}

    class _FakeResp:
        status_code = 200
        headers = {"content-type": "application/json"}

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def iter_bytes(self):
            yield json.dumps(
                {
                    "ok": True,
                    "text": "Verified legal text",
                    "page_count": 1,
                    "extraction_method": "pymupdf_text",
                    "truncated": False,
                    "ocr_applied": False,
                }
            ).encode("utf-8")

    class _FakeClient:
        def __init__(self, timeout=None, follow_redirects=False):
            pass

        def stream(self, _method, _url, content=None, headers=None, timeout=None):
            captured_headers.update(headers or {})
            return _FakeResp()

        def close(self):
            pass

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    sidecar = SidecarParserClient(base_url="http://parser.internal:8090", auth_token=_DEV_TOKEN)
    processor = NyayaDocumentJobProcessor(
        storage=storage,
        keyring=keyring,
        parser=sidecar,
        ocr_service=TesseractCliOcrService(),
    )
    job = ClaimedDocumentJob(
        document_id=doc_id,
        user_id=user_id,
        complaint_id=None,
        expected_attempt=1,
        claimed_status="processing",
        encryption_key_version="v1",
        storage_key=key,
        file_encryption_nonce=enc.nonce_b64,
        sha256_checksum=enc.sha256_checksum,
        size_bytes=len(pdf_bytes),
        content_type="application/pdf",
        file_extension=".pdf",
    )
    res = processor.process_claimed_job(job, threading.Event())
    assert res.extraction_method == "pymupdf_text"
    # Verify no encryption key or DB URL leaked in sidecar headers.
    joined_headers = json.dumps(captured_headers).lower()
    assert "encryption_key" not in joined_headers
    assert "database" not in joined_headers
    assert "redis" not in joined_headers
    env = decrypt_document_text(
        ciphertext_b64=res.extracted_text_encrypted,
        nonce_b64=res.text_encryption_nonce,
        document_id=doc_id,
        user_id=user_id,
        key_version=res.encryption_key_version,
        keyring=keyring,
    )
    assert env.text == "Verified legal text"
    sidecar.close()
