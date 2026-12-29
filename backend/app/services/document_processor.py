"""Production ClaimedDocumentJobProcessor implementation (M2-04).

Connects ``DocumentWorkerV2`` to:
1. ``StorageServiceProtocol`` (read encrypted blob under Option A best-effort semantics).
2. ``document_crypto`` (AES-256-GCM authenticated decryption + SHA-256 verification).
3. ``document_validation`` (magic bytes, size, ZIP-bomb, image pixel limits).
4. ``DocumentParserSandboxProtocol`` (isolated subprocess PDF/DOCX extraction).
5. ``OcrServiceProtocol`` (Tesseract CLI adapter for PNG/JPEG; never fabricates output).
6. ``document_crypto`` (encrypt versioned ``DocumentTextEnvelope`` strictly under
   ``job.encryption_key_version`` so OD-21/P-07 CAS remains exact).

Security invariants:
- Never logs decrypted bytes, extracted text, nonces, or encryption keys.
- Never persists plaintext documents or plaintext extracted text to disk.
- Always checks ``cancel_event`` between stages to avoid wasted work.
"""

from __future__ import annotations

import logging
import threading
import time

from app.core.document_metrics import DocumentObservability
from app.services.document_crypto import (
    DocumentKeyring,
    DocumentTextEnvelope,
    decrypt_document_bytes,
    encrypt_document_text,
)
from app.services.document_parser import (
    DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
    DEFAULT_MAX_PDF_PAGES,
    DEFAULT_OCR_LANGUAGES,
    DEFAULT_OCR_TIMEOUT_SECONDS,
    DEFAULT_PARSER_TIMEOUT_SECONDS,
    DocumentParseTimeoutError,
    DocumentParserSandboxProtocol,
    OcrServiceProtocol,
    OcrTimeoutError,
)
from app.services.document_storage_service import StorageServiceProtocol
from app.services.document_validation import (
    DEFAULT_MAX_FILE_SIZE_BYTES,
    DEFAULT_MAX_IMAGE_PIXELS,
    validate_document_bytes,
)
from app.services.document_worker_v2 import ClaimedDocumentJob, DocumentJobResult

logger = logging.getLogger(__name__)


class DocumentProcessingCancelledError(RuntimeError):
    """Raised internally when cooperative cancellation is signaled mid-pipeline."""


class NyayaDocumentJobProcessor:
    """Real ``ClaimedDocumentJobProcessor`` orchestrating decrypt -> validate -> parse/OCR -> encrypt."""

    def __init__(
        self,
        *,
        storage: StorageServiceProtocol,
        keyring: DocumentKeyring,
        parser: DocumentParserSandboxProtocol,
        ocr_service: OcrServiceProtocol,
        enable_ocr: bool = True,
        ocr_languages: str = DEFAULT_OCR_LANGUAGES,
        ocr_timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
        parser_timeout_seconds: float = DEFAULT_PARSER_TIMEOUT_SECONDS,
        max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
        max_pdf_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_image_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
        max_extracted_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
        metrics: DocumentObservability | None = None,
    ) -> None:
        self._storage = storage
        self._keyring = keyring
        self._parser = parser
        self._ocr = ocr_service
        self._enable_ocr = bool(enable_ocr)
        self._ocr_languages = ocr_languages
        self._ocr_timeout_seconds = float(ocr_timeout_seconds)
        self._parser_timeout_seconds = float(parser_timeout_seconds)
        self._max_file_size_bytes = int(max_file_size_bytes)
        self._max_pdf_pages = int(max_pdf_pages)
        self._max_image_pixels = int(max_image_pixels)
        self._max_extracted_chars = int(max_extracted_chars)
        self._metrics = metrics

    def _check_cancelled(self, cancel_event: threading.Event) -> None:
        if cancel_event.is_set():
            raise DocumentProcessingCancelledError("Document processing cancelled.")

    def process_claimed_job(
        self,
        job: ClaimedDocumentJob,
        cancel_event: threading.Event,
    ) -> DocumentJobResult:
        start_ts = time.monotonic()
        try:
            self._check_cancelled(cancel_event)

            ciphertext = self._storage.read_blob(job.storage_key)
            self._check_cancelled(cancel_event)

            plaintext = decrypt_document_bytes(
                ciphertext=ciphertext,
                nonce_b64=job.file_encryption_nonce,
                document_id=job.document_id,
                user_id=job.user_id,
                sha256_checksum=job.sha256_checksum,
                key_version=job.encryption_key_version,
                keyring=self._keyring,
            )
            self._check_cancelled(cancel_event)

            validated = validate_document_bytes(
                data=plaintext,
                filename=f"document{job.file_extension}",
                max_file_size_bytes=self._max_file_size_bytes,
                max_image_pixels=self._max_image_pixels,
                expected_extension=job.file_extension,
            )
            self._check_cancelled(cancel_event)

            page_count: int | None = None
            ocr_applied = False
            truncated = False
            extraction_method = "none"
            extracted_text = ""

            if hasattr(self._parser, "parse_or_ocr") and callable(
                getattr(self._parser, "parse_or_ocr")
            ):
                # Hardened container sandbox executes ALL formats (PDF/DOCX/PNG/JPEG) inside isolation.
                stage_start = time.monotonic()
                try:
                    parsed, ocr_applied = self._parser.parse_or_ocr(  # type: ignore[attr-defined]
                        data=plaintext,
                        file_extension=validated.file_extension,
                        max_pages=self._max_pdf_pages,
                        max_chars=self._max_extracted_chars,
                        max_image_pixels=self._max_image_pixels,
                        enable_ocr=self._enable_ocr,
                        languages=self._ocr_languages,
                        timeout_seconds=max(self._parser_timeout_seconds, self._ocr_timeout_seconds),
                        ocr_timeout_seconds=self._ocr_timeout_seconds,
                    )
                except DocumentParseTimeoutError:
                    if self._metrics is not None:
                        self._metrics.record_parser_timeout()
                    raise
                except OcrTimeoutError:
                    if self._metrics is not None:
                        self._metrics.record_ocr_timeout()
                    raise
                if ocr_applied and self._metrics is not None:
                    self._metrics.record_ocr_latency_ms((time.monotonic() - stage_start) * 1000.0)
                extracted_text = parsed.text
                page_count = parsed.page_count
                extraction_method = parsed.extraction_method
                truncated = parsed.truncated
            elif validated.file_extension in (".pdf", ".docx"):
                try:
                    parsed = self._parser.parse(
                        data=plaintext,
                        file_extension=validated.file_extension,
                        max_pages=self._max_pdf_pages,
                        max_chars=self._max_extracted_chars,
                        timeout_seconds=self._parser_timeout_seconds,
                    )
                except DocumentParseTimeoutError:
                    if self._metrics is not None:
                        self._metrics.record_parser_timeout()
                    raise
                extracted_text = parsed.text
                page_count = parsed.page_count
                extraction_method = parsed.extraction_method
                truncated = parsed.truncated
            elif validated.file_extension in (".png", ".jpg"):
                if not self._enable_ocr:
                    extraction_method = "none"
                    extracted_text = ""
                else:
                    ocr_start = time.monotonic()
                    try:
                        extracted_text = self._ocr.extract_text(
                            image_bytes=plaintext,
                            file_extension=validated.file_extension,
                            languages=self._ocr_languages,
                            timeout_seconds=self._ocr_timeout_seconds,
                        )
                    except OcrTimeoutError:
                        if self._metrics is not None:
                            self._metrics.record_ocr_timeout()
                        raise
                    finally:
                        if self._metrics is not None:
                            self._metrics.record_ocr_latency_ms(
                                (time.monotonic() - ocr_start) * 1000.0
                            )
                    if len(extracted_text) > self._max_extracted_chars:
                        extracted_text = extracted_text[: self._max_extracted_chars]
                        truncated = True
                    ocr_applied = True
                    page_count = 1
                    extraction_method = "ocr_tesseract"

            self._check_cancelled(cancel_event)

            envelope = DocumentTextEnvelope(
                text=extracted_text,
                truncated=truncated,
                low_ocr_confidence=False,
            )
            encrypted_text = encrypt_document_text(
                envelope=envelope,
                document_id=job.document_id,
                user_id=job.user_id,
                keyring=self._keyring,
                # Strictly encrypt under the claimed job key version for OD-21/P-07 CAS parity.
                key_version=job.encryption_key_version,
            )

            if self._metrics is not None:
                self._metrics.record_job_succeeded((time.monotonic() - start_ts) * 1000.0)

            return DocumentJobResult(
                extraction_method=extraction_method,
                page_count=page_count,
                ocr_applied=ocr_applied,
                extracted_text_encrypted=encrypted_text.ciphertext_b64,
                text_encryption_nonce=encrypted_text.nonce_b64,
                encryption_key_version=encrypted_text.key_version,
            )
        except DocumentProcessingCancelledError:
            raise
        except Exception:
            if self._metrics is not None:
                self._metrics.record_job_failed((time.monotonic() - start_ts) * 1000.0)
            raise
