"""Minimal authenticated stdlib HTTP sidecar for hardened parser isolation (M2-04 OD-05 / C-24).

Avoids mounting ``/var/run/docker.sock`` into the FastAPI backend container in production:
- Requires ``NYAYA_PARSER_SIDECAR_TOKEN`` (>= 16 chars) checked with constant-time bytes comparison.
- Zero DB credentials, zero Redis credentials, zero encryption keys, zero host mounts.
- Strict request body limit (default 16 MiB), JSON response limit (default 4 MiB),
  bounded request concurrency semaphore, socket timeout, and error path sanitization.
- Rejects unsupported methods, chunked transfer encoding, unexpected content types, and bad headers.
- Invokes ``document_parser`` extraction/OCR/orientation logic inside the hardened container.
"""

from __future__ import annotations

import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading

_ALLOWED_EXTS = frozenset({".pdf", ".docx", ".png", ".jpg"})
_ALLOWED_LANGS = frozenset({"eng", "hin", "guj"})
_SAFE_ERROR_TYPES = frozenset(
    {
        "DocumentParseError",
        "DocumentParseTimeoutError",
        "OcrError",
        "OcrUnavailableError",
        "OcrTimeoutError",
        "RasterizerUnavailableError",
    }
)
_LANG_RE = re.compile(r"^[a-z]{3}$")

_PARSER_PATH = Path(os.environ.get("NYAYA_PARSER_MODULE", "/app/document_parser.py"))
_spec = importlib.util.spec_from_file_location("nyaya_isolated_parser", str(_PARSER_PATH))
assert _spec is not None and _spec.loader is not None
_dp = importlib.util.module_from_spec(_spec)
sys.modules["nyaya_isolated_parser"] = _dp
_spec.loader.exec_module(_dp)


def _sanitize_error_text(message: object, fallback: str = "Document parsing failed.") -> str:
    text = str(message or "").strip()
    if not text:
        return fallback
    text = re.sub(r"(/[A-Za-z0-9._-]+){2,}", "[path]", text)
    text = re.sub(r"[A-Za-z]:\\[A-Za-z0-9._\\-]+", "[path]", text)
    text = " ".join(text.split())
    if "Traceback" in text or 'File "' in text:
        return fallback
    return text[:200] or fallback


def _parse_languages(raw: str) -> str | None:
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return None
    tokens = cleaned.split("+")
    if len(set(tokens)) != len(tokens):
        return None
    for tok in tokens:
        if not _LANG_RE.match(tok) or tok not in _ALLOWED_LANGS:
            return None
    return "+".join(tokens)


def _send_json(handler: BaseHTTPRequestHandler, status: int, payload: dict, max_response_bytes: int) -> None:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(raw) > max_response_bytes:
        status = 422
        raw = json.dumps(
            {"ok": False, "error_type": "DocumentParseError", "error": "Output exceeded maximum size."}
        ).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(raw)


def make_handler(
    expected_token: str,
    *,
    max_body_bytes: int = 16 * 1024 * 1024,
    max_response_bytes: int = 4 * 1024 * 1024,
    max_concurrency: int = 4,
    request_timeout_sec: float = 60.0,
):
    expected_token_bytes = expected_token.encode("utf-8")
    concurrency_sem = threading.BoundedSemaphore(max(1, int(max_concurrency)))

    class _SidecarHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def setup(self) -> None:
            super().setup()
            try:
                self.connection.settimeout(request_timeout_sec)
            except OSError:
                pass

        def log_message(self, _format: str, *_args: object) -> None:
            # Never log request bodies, filenames, headers, or tokens.
            return

        def _reject_method(self) -> None:
            _send_json(self, 405, {"ok": False, "error_type": "DocumentParseError", "error": "Method not allowed."}, max_response_bytes)

        def do_GET(self) -> None:
            if self.path == "/health":
                _send_json(self, 200, {"status": "healthy"}, max_response_bytes)
                return
            _send_json(self, 404, {"ok": False, "error": "Not found."}, max_response_bytes)

        def do_PUT(self) -> None:
            self._reject_method()

        def do_DELETE(self) -> None:
            self._reject_method()

        def do_PATCH(self) -> None:
            self._reject_method()

        def do_HEAD(self) -> None:
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", "0")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                return
            self._reject_method()

        def do_POST(self) -> None:
            if self.path != "/parse":
                _send_json(self, 404, {"ok": False, "error": "Not found."}, max_response_bytes)
                return

            auth_values = self.headers.get_all("Authorization") or []
            if len(auth_values) != 1:
                _send_json(self, 401, {"ok": False, "error_type": "Unauthorized", "error": "Unauthorized."}, max_response_bytes)
                return
            auth = auth_values[0]
            prefix = "Bearer "
            supplied = auth[len(prefix) :].strip() if auth.startswith(prefix) else ""
            if not supplied or not hmac.compare_digest(supplied.encode("utf-8"), expected_token_bytes):
                _send_json(self, 401, {"ok": False, "error_type": "Unauthorized", "error": "Unauthorized."}, max_response_bytes)
                return

            if self.headers.get("Transfer-Encoding"):
                _send_json(self, 400, {"ok": False, "error_type": "DocumentParseError", "error": "Transfer-Encoding is not supported."}, max_response_bytes)
                return

            cl_values = self.headers.get_all("Content-Length") or []
            if len(cl_values) != 1:
                _send_json(self, 400, {"ok": False, "error_type": "DocumentParseError", "error": "Missing or duplicate Content-Length."}, max_response_bytes)
                return
            try:
                content_len = int(cl_values[0])
            except ValueError:
                _send_json(self, 400, {"ok": False, "error_type": "DocumentParseError", "error": "Invalid Content-Length."}, max_response_bytes)
                return
            if content_len <= 0 or content_len > max_body_bytes:
                _send_json(self, 413, {"ok": False, "error_type": "DocumentParseError", "error": "Payload size out of bounds."}, max_response_bytes)
                return

            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype and ctype != "application/octet-stream":
                _send_json(self, 415, {"ok": False, "error_type": "DocumentParseError", "error": "Unsupported media type."}, max_response_bytes)
                return

            ext = (self.headers.get("X-Nyaya-Ext") or "").strip().lower()
            if ext not in _ALLOWED_EXTS:
                _send_json(self, 422, {"ok": False, "error_type": "DocumentParseError", "error": "Unsupported extension."}, max_response_bytes)
                return

            languages = _parse_languages(self.headers.get("X-Nyaya-Languages") or "eng+hin+guj")
            if languages is None:
                _send_json(self, 400, {"ok": False, "error_type": "DocumentParseError", "error": "Invalid language specification."}, max_response_bytes)
                return

            try:
                max_pages = max(1, min(200, int(self.headers.get("X-Nyaya-Max-Pages", "50"))))
                max_chars = max(1, min(2_000_000, int(self.headers.get("X-Nyaya-Max-Chars", "500000"))))
                max_pixels = max(1, min(100_000_000, int(self.headers.get("X-Nyaya-Max-Pixels", "25000000"))))
                enable_ocr = self.headers.get("X-Nyaya-Enable-Ocr", "1") == "1"
                ocr_timeout = max(1.0, min(120.0, float(self.headers.get("X-Nyaya-Ocr-Timeout", "30.0"))))
                auto_orient = self.headers.get("X-Nyaya-Auto-Orient", "1") == "1"
            except ValueError:
                _send_json(self, 400, {"ok": False, "error_type": "DocumentParseError", "error": "Invalid parser header parameters."}, max_response_bytes)
                return

            if not concurrency_sem.acquire(blocking=False):
                _send_json(self, 503, {"ok": False, "error_type": "ParserSandboxUnavailableError", "error": "Parser sidecar is saturated."}, max_response_bytes)
                return

            try:
                try:
                    data = self.rfile.read(content_len)
                except OSError:
                    _send_json(self, 408, {"ok": False, "error_type": "DocumentParseTimeoutError", "error": "Request body read timed out."}, max_response_bytes)
                    return
                if len(data) != content_len:
                    _send_json(self, 400, {"ok": False, "error_type": "DocumentParseError", "error": "Truncated request body."}, max_response_bytes)
                    return

                try:
                    ocr_applied = False
                    if ext == ".pdf":
                        if enable_ocr:
                            parsed, ocr_applied = _dp._extract_pdf_in_container_with_ocr(
                                data,
                                max_pages=max_pages,
                                max_chars=max_chars,
                                max_image_pixels=max_pixels,
                                languages=languages,
                                ocr_timeout_seconds=ocr_timeout,
                                auto_orient=auto_orient,
                            )
                        else:
                            parsed = _dp._extract_pdf_text_in_worker(data, max_pages=max_pages, max_chars=max_chars)
                    elif ext == ".docx":
                        parsed = _dp._extract_docx_text_in_worker(data, max_chars=max_chars)
                    else:
                        if not enable_ocr:
                            parsed = _dp.ParsedDocumentContent(text="", page_count=1, extraction_method="none", truncated=False)
                        else:
                            ocr = _dp.TesseractCliOcrService()
                            raw_text = ocr.extract_text(
                                image_bytes=data,
                                file_extension=ext,
                                languages=languages,
                                timeout_seconds=ocr_timeout,
                                auto_orient=auto_orient,
                                max_image_pixels=max_pixels,
                            )
                            truncated = len(raw_text) > max_chars
                            if truncated:
                                raw_text = raw_text[:max_chars]
                            parsed = _dp.ParsedDocumentContent(
                                text=raw_text,
                                page_count=1,
                                extraction_method="ocr_tesseract",
                                truncated=truncated,
                            )
                            ocr_applied = True

                    _send_json(
                        self,
                        200,
                        {
                            "ok": True,
                            "text": parsed.text,
                            "page_count": parsed.page_count,
                            "extraction_method": parsed.extraction_method,
                            "truncated": parsed.truncated,
                            "ocr_applied": ocr_applied,
                        },
                        max_response_bytes,
                    )
                except Exception as exc:
                    raw_type = type(exc).__name__
                    safe_type = raw_type if raw_type in _SAFE_ERROR_TYPES else "DocumentParseError"
                    status = 408 if safe_type in ("DocumentParseTimeoutError", "OcrTimeoutError") else 422
                    _send_json(
                        self,
                        status,
                        {
                            "ok": False,
                            "error_type": safe_type,
                            "error": _sanitize_error_text(exc),
                        },
                        max_response_bytes,
                    )
            finally:
                concurrency_sem.release()

    return _SidecarHandler


def main() -> int:
    token = (os.environ.get("NYAYA_PARSER_SIDECAR_TOKEN") or "").strip()
    if len(token) < 16:
        sys.stderr.write("NYAYA_PARSER_SIDECAR_TOKEN (>= 16 chars) is required.\n")
        return 2
    host = os.environ.get("NYAYA_PARSER_SIDECAR_HOST", "0.0.0.0")
    port = int(os.environ.get("NYAYA_PARSER_SIDECAR_PORT", "8090"))
    max_body = max(1024, min(67_108_864, int(os.environ.get("NYAYA_PARSER_MAX_REQUEST_BYTES", str(16 * 1024 * 1024)))))
    max_resp = max(1024, min(16_777_216, int(os.environ.get("NYAYA_PARSER_MAX_RESPONSE_BYTES", str(4 * 1024 * 1024)))))
    max_conc = max(1, min(16, int(os.environ.get("NYAYA_PARSER_MAX_CONCURRENCY", "4"))))
    req_timeout = max(5.0, min(180.0, float(os.environ.get("NYAYA_PARSER_REQUEST_TIMEOUT_SEC", "60.0"))))

    server = ThreadingHTTPServer(
        (host, port),
        make_handler(
            token,
            max_body_bytes=max_body,
            max_response_bytes=max_resp,
            max_concurrency=max_conc,
            request_timeout_sec=req_timeout,
        ),
    )

    def _handle_term(_signum, _frame) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _handle_term)
    signal.signal(signal.SIGINT, _handle_term)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
