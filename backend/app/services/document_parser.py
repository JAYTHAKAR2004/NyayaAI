"""Isolated subprocess document parser and Tesseract CLI OCR adapter (M2-04).

Security & honesty boundaries:
- Untrusted PDF/DOCX parsing runs in an isolated child Python subprocess using minimal
  environment, bounded stdin/stdout JSON framing, clean temp dir, hard timeout, and
  POSIX ``resource.setrlimit`` CPU/address-space/file-size limits when running on Linux.
- On Windows, OS-level seccomp / bubblewrap / namespace isolation is NOT available; the
  subprocess still provides crash isolation, timeout killing, and minimal env, and
  ``capabilities().sandbox_production_ready`` truthfully reports ``False``.
- Uses already-installed ``pypdf==7.2.0`` for PDF extraction and stdlib ``zipfile`` +
  ``xml.etree.ElementTree`` (with DTD/ENTITY rejection) for DOCX extraction.
- ``TesseractCliOcrService`` invokes the real ``tesseract`` binary with zero shell
  interpolation and raises ``OcrUnavailableError`` when the binary is absent — **never**
  fabricates OCR output.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from typing import Protocol, runtime_checkable

DEFAULT_MAX_PDF_PAGES = 50
DEFAULT_MAX_EXTRACTED_TEXT_CHARS = 500_000
DEFAULT_PARSER_TIMEOUT_SECONDS = 20.0
DEFAULT_OCR_TIMEOUT_SECONDS = 30.0
DEFAULT_OCR_LANGUAGES = "eng+hin+guj"

_WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocumentParseError(RuntimeError):
    """Raised when document parsing fails, times out, or violates safety limits."""


class DocumentParseTimeoutError(DocumentParseError):
    """Raised when isolated parser execution exceeds its timeout."""


class ParserSandboxUnavailableError(DocumentParseError):
    """Raised when the hardened container parser sandbox runtime or image is unavailable."""


class OcrError(RuntimeError):
    """Base error for OCR adapter failures."""


class OcrUnavailableError(OcrError):
    """Raised when the configured OCR engine binary is not installed or unavailable."""


class OcrTimeoutError(OcrError):
    """Raised when OCR execution exceeds DOCUMENT_OCR_TIMEOUT_SECONDS."""


class RasterizerUnavailableError(DocumentParseError):
    """Raised when the configured PDF rasterizer binary (e.g. pdftoppm) is unavailable."""


@dataclass(frozen=True, slots=True)
class ParsedDocumentContent:
    """Result returned by an isolated document parser."""

    text: str
    page_count: int | None
    extraction_method: str
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class ParserSandboxCapabilities:
    """Truthful capability report for the parser execution boundary."""

    platform_system: str
    has_posix_rlimits: bool
    has_container_seccomp: bool
    sandbox_production_ready: bool
    notes: str


def probe_parser_capabilities() -> ParserSandboxCapabilities:
    system_name = platform.system()
    has_rlimits = system_name == "Linux"
    return ParserSandboxCapabilities(
        platform_system=system_name,
        has_posix_rlimits=has_rlimits,
        has_container_seccomp=False,  # Container seccomp/sidecar verified at deployment (OD-05).
        sandbox_production_ready=False,
        notes=(
            "Subprocess isolation enforces timeout, minimal env, and POSIX rlimits on Linux. "
            "Full production container/seccomp sandbox (OD-05 / C-24) requires Linux deployment verification."
        ),
    )


def _extract_docx_text_in_worker(data: bytes, max_chars: int) -> ParsedDocumentContent:
    """Extract DOCX paragraph text safely rejecting DTD/ENTITY XML constructs."""
    with zipfile.ZipFile(io.BytesIO(data), mode="r") as zf:
        raw_xml = zf.read("word/document.xml")
    upper_sample = raw_xml[:4096].upper()
    if b"<!DOCTYPE" in upper_sample or b"<!ENTITY" in upper_sample:
        raise DocumentParseError("DOCX XML contains prohibited DTD/ENTITY declaration.")
    root = ET.fromstring(raw_xml)
    paragraphs: list[str] = []
    total_chars = 0
    truncated = False
    for para in root.iter(f"{_WORD_NS}p"):
        runs = [node.text for node in para.iter(f"{_WORD_NS}t") if node.text]
        if not runs:
            continue
        line = "".join(runs)
        if total_chars + len(line) + 1 > max_chars:
            remaining = max(0, max_chars - total_chars)
            if remaining > 0:
                paragraphs.append(line[:remaining])
            truncated = True
            break
        paragraphs.append(line)
        total_chars += len(line) + 1
    return ParsedDocumentContent(
        text="\n".join(paragraphs),
        page_count=None,
        extraction_method="docx_xml",
        truncated=truncated,
    )


def _extract_pdf_text_in_worker(
    data: bytes,
    *,
    max_pages: int,
    max_chars: int,
) -> ParsedDocumentContent:
    """Extract PDF text using installed ``pypdf`` within page and text-size limits."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        raise DocumentParseError("Password-protected PDFs are not supported.")
    num_pages = len(reader.pages)
    if num_pages > max_pages:
        raise DocumentParseError(
            f"PDF page count ({num_pages}) exceeds maximum allowed ({max_pages})."
        )
    pages_text: list[str] = []
    total_chars = 0
    truncated = False
    for page in reader.pages:
        text = page.extract_text() or ""
        if total_chars + len(text) + 1 > max_chars:
            remaining = max(0, max_chars - total_chars)
            if remaining > 0:
                pages_text.append(text[:remaining])
            truncated = True
            break
        pages_text.append(text)
        total_chars += len(text) + 1
    return ParsedDocumentContent(
        text="\n".join(pages_text).strip(),
        page_count=num_pages,
        extraction_method="pymupdf_text",  # Matches Phase 1 CHECK constraint pending OD-06.
        truncated=truncated,
    )


def _child_main() -> int:
    """Entrypoint invoked inside an isolated child Python subprocess or hardened container.

    Supports both:
    - Legacy 3-arg mode: ``<ext> <max_pages> <max_chars>``
    - Auto OCR/raster mode: ``--auto <ext> <max_pages> <max_chars> <max_image_pixels> <enable_ocr:0|1> <languages> <ocr_timeout_sec>``
    """
    if sys.platform == "linux":
        try:
            import resource

            cpu_limit = int(os.environ.get("NYAYA_PARSE_CPU_SEC", "20"))
            mem_limit = int(os.environ.get("NYAYA_PARSE_MEM_BYTES", str(512 * 1024 * 1024)))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_limit, cpu_limit))
            # Only cap RLIMIT_AS when not spawning external glibc/OpenMP binaries (cgroup enforces memory).
            if os.environ.get("NYAYA_APPLY_RLIMIT_AS", "1") == "1":
                resource.setrlimit(resource.RLIMIT_AS, (mem_limit, mem_limit))
            resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))
            resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
        except Exception:
            pass

    ocr_applied = False
    try:
        args = sys.argv[1:]
        auto_mode = bool(args and args[0] == "--auto")
        if auto_mode:
            file_extension = args[1]
            max_pages = int(args[2])
            max_chars = int(args[3])
            max_image_pixels = int(args[4])
            enable_ocr = args[5] == "1"
            languages = args[6]
            ocr_timeout_seconds = float(args[7])
        else:
            file_extension = args[0]
            max_pages = int(args[1])
            max_chars = int(args[2])
            max_image_pixels = 25_000_000
            enable_ocr = False
            languages = DEFAULT_OCR_LANGUAGES
            ocr_timeout_seconds = DEFAULT_OCR_TIMEOUT_SECONDS

        data = sys.stdin.buffer.read()
        if file_extension == ".pdf":
            if auto_mode and enable_ocr:
                parsed, ocr_applied = _extract_pdf_in_container_with_ocr(
                    data,
                    max_pages=max_pages,
                    max_chars=max_chars,
                    max_image_pixels=max_image_pixels,
                    languages=languages,
                    ocr_timeout_seconds=ocr_timeout_seconds,
                )
            else:
                parsed = _extract_pdf_text_in_worker(
                    data,
                    max_pages=max_pages,
                    max_chars=max_chars,
                )
        elif file_extension == ".docx":
            parsed = _extract_docx_text_in_worker(data, max_chars=max_chars)
        elif auto_mode and file_extension in (".png", ".jpg"):
            if not enable_ocr:
                parsed = ParsedDocumentContent(
                    text="",
                    page_count=1,
                    extraction_method="none",
                    truncated=False,
                )
            else:
                ocr = TesseractCliOcrService()
                raw_text = ocr.extract_text(
                    image_bytes=data,
                    file_extension=file_extension,
                    languages=languages,
                    timeout_seconds=ocr_timeout_seconds,
                )
                truncated = len(raw_text) > max_chars
                if truncated:
                    raw_text = raw_text[:max_chars]
                parsed = ParsedDocumentContent(
                    text=raw_text,
                    page_count=1,
                    extraction_method="ocr_tesseract",
                    truncated=truncated,
                )
                ocr_applied = True
        else:
            raise DocumentParseError(f"Unsupported extension in parser: {file_extension!r}")

        payload = {
            "ok": True,
            "text": parsed.text,
            "page_count": parsed.page_count,
            "extraction_method": parsed.extraction_method,
            "truncated": parsed.truncated,
            "ocr_applied": ocr_applied,
        }
    except Exception as exc:
        payload = {
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc)[:240],
        }
    sys.stdout.buffer.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    return 0


def _extract_pdf_in_container_with_ocr(
    data: bytes,
    *,
    max_pages: int,
    max_chars: int,
    max_image_pixels: int,
    languages: str,
    ocr_timeout_seconds: float,
    min_chars_per_page: int = 20,
) -> tuple[ParsedDocumentContent, bool]:
    """Container-local PDF text + sparse-page ``pdftoppm`` rasterization + ``tesseract`` OCR."""
    from pypdf import PdfReader
    import struct as _struct

    reader = PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        raise DocumentParseError("Password-protected PDFs are not supported.")
    num_pages = len(reader.pages)
    if num_pages > max_pages:
        raise DocumentParseError(
            f"PDF page count ({num_pages}) exceeds maximum allowed ({max_pages})."
        )
    if num_pages == 0:
        return ParsedDocumentContent(text="", page_count=0, extraction_method="pymupdf_text"), False

    rasterizer = PdftoppmPdfRasterizer()
    ocr = TesseractCliOcrService()
    page_texts: list[str] = []
    ocr_pages = 0
    text_pages = 0
    total_chars = 0
    truncated = False

    for idx, page in enumerate(reader.pages, start=1):
        embedded = (page.extract_text() or "").strip()
        if len(embedded) >= min_chars_per_page:
            chosen = embedded
            text_pages += 1
        else:
            png_bytes = rasterizer.render_page_png(
                pdf_bytes=data,
                page_number=idx,
                timeout_seconds=ocr_timeout_seconds,
            )
            if (
                len(png_bytes) >= 24
                and png_bytes.startswith(b"\x89PNG\r\n\x1a\n")
                and png_bytes[12:16] == b"IHDR"
            ):
                w, h = _struct.unpack(">II", png_bytes[16:24])
                if w * h > max_image_pixels:
                    raise DocumentParseError(
                        "Rasterized PDF page exceeds maximum image pixel limit."
                    )
            chosen = ocr.extract_text(
                image_bytes=png_bytes,
                file_extension=".png",
                languages=languages,
                timeout_seconds=ocr_timeout_seconds,
            )
            ocr_pages += 1

        if total_chars + len(chosen) + 1 > max_chars:
            remaining = max(0, max_chars - total_chars)
            if remaining > 0:
                page_texts.append(chosen[:remaining])
            truncated = True
            break
        page_texts.append(chosen)
        total_chars += len(chosen) + 1

    if ocr_pages > 0 and text_pages > 0:
        method = "mixed_pdf_ocr"
    elif ocr_pages > 0:
        method = "ocr_tesseract"
    else:
        method = "pymupdf_text"

    return (
        ParsedDocumentContent(
            text="\n".join(page_texts).strip(),
            page_count=num_pages,
            extraction_method=method,
            truncated=truncated,
        ),
        ocr_pages > 0,
    )


@runtime_checkable
class DocumentParserSandboxProtocol(Protocol):
    """Protocol for isolated untrusted PDF/DOCX text extraction."""

    def capabilities(self) -> ParserSandboxCapabilities:
        ...

    def parse(
        self,
        *,
        data: bytes,
        file_extension: str,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
        timeout_seconds: float = DEFAULT_PARSER_TIMEOUT_SECONDS,
    ) -> ParsedDocumentContent:
        ...


class SubprocessIsolatedParser:
    """Runs PDF/DOCX parsing in a disposable isolated subprocess (no DB, no keys, minimal env)."""

    def __init__(self, *, memory_limit_bytes: int = 512 * 1024 * 1024) -> None:
        self._memory_limit_bytes = memory_limit_bytes

    def capabilities(self) -> ParserSandboxCapabilities:
        return probe_parser_capabilities()

    def parse(
        self,
        *,
        data: bytes,
        file_extension: str,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
        timeout_seconds: float = DEFAULT_PARSER_TIMEOUT_SECONDS,
    ) -> ParsedDocumentContent:
        if file_extension not in (".pdf", ".docx"):
            raise DocumentParseError(f"Unsupported extension for text parser: {file_extension!r}")
        parser_script = str(Path(__file__).resolve())
        minimal_env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONDONTWRITEBYTECODE": "1",
            "NYAYA_PARSE_CPU_SEC": str(max(1, int(timeout_seconds))),
            "NYAYA_PARSE_MEM_BYTES": str(self._memory_limit_bytes),
        }
        if "SYSTEMROOT" in os.environ:
            minimal_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]

        with tempfile.TemporaryDirectory(prefix="nyaya_parse_") as tmp_dir:
            minimal_env["TMPDIR"] = tmp_dir
            minimal_env["TEMP"] = tmp_dir
            minimal_env["TMP"] = tmp_dir
            try:
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        parser_script,
                        file_extension,
                        str(int(max_pages)),
                        str(int(max_chars)),
                    ],
                    input=data,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=minimal_env,
                    cwd=tmp_dir,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise DocumentParseTimeoutError(
                    f"Document parser timed out after {timeout_seconds}s."
                ) from exc
            except OSError as exc:
                raise DocumentParseError("Failed to launch isolated parser subprocess.") from exc

        if proc.returncode != 0:
            raise DocumentParseError(
                f"Isolated parser subprocess exited abnormally (code={proc.returncode})."
            )
        try:
            payload = json.loads(proc.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DocumentParseError("Malformed JSON response from isolated parser.") from exc
        if not payload.get("ok"):
            raise DocumentParseError(
                payload.get("error") or "Document parsing failed."
            )
        return ParsedDocumentContent(
            text=str(payload["text"]),
            page_count=payload.get("page_count"),
            extraction_method=str(payload["extraction_method"]),
            truncated=bool(payload.get("truncated", False)),
        )


@runtime_checkable
class OcrServiceProtocol(Protocol):
    """Protocol for OCR extraction on validated image bytes."""

    def is_available(self) -> bool:
        ...

    def extract_text(
        self,
        *,
        image_bytes: bytes,
        file_extension: str,
        languages: str = DEFAULT_OCR_LANGUAGES,
        timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
    ) -> str:
        ...


class TesseractCliOcrService:
    """Real ``tesseract`` CLI adapter (OD-11) — zero shell interpolation, zero fake output."""

    def __init__(self, *, tesseract_cmd: str | None = None) -> None:
        self._tesseract_cmd = tesseract_cmd

    def _resolve_binary(self) -> str | None:
        if self._tesseract_cmd:
            return shutil.which(self._tesseract_cmd) or (
                self._tesseract_cmd if Path(self._tesseract_cmd).is_file() else None
            )
        return shutil.which("tesseract")

    def is_available(self) -> bool:
        return self._resolve_binary() is not None

    def extract_text(
        self,
        *,
        image_bytes: bytes,
        file_extension: str,
        languages: str = DEFAULT_OCR_LANGUAGES,
        timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
    ) -> str:
        binary = self._resolve_binary()
        if binary is None:
            raise OcrUnavailableError(
                "Tesseract OCR binary is not installed or configured on this host."
            )
        if file_extension not in (".png", ".jpg"):
            raise OcrError(f"Unsupported OCR input extension: {file_extension!r}")

        with tempfile.TemporaryDirectory(prefix="nyaya_ocr_") as tmp_dir:
            minimal_env = {
                "PATH": os.environ.get("PATH", ""),
                "TMPDIR": tmp_dir,
                "TEMP": tmp_dir,
                "TMP": tmp_dir,
            }
            if "SYSTEMROOT" in os.environ:
                minimal_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
            try:
                proc = subprocess.run(
                    [binary, "stdin", "stdout", "-l", languages, "--oem", "1"],
                    input=image_bytes,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=minimal_env,
                    cwd=tmp_dir,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise OcrTimeoutError(
                    f"Tesseract OCR timed out after {timeout_seconds}s."
                ) from exc
            except OSError as exc:
                raise OcrUnavailableError("Failed to execute Tesseract OCR binary.") from exc

        if proc.returncode != 0:
            raise OcrError(f"Tesseract OCR exited with code {proc.returncode}.")
        return proc.stdout.decode("utf-8", errors="replace").strip()


@runtime_checkable
class PdfRasterizerProtocol(Protocol):
    """Protocol for rendering individual PDF pages to PNG bytes for OCR fallback."""

    def is_available(self) -> bool:
        ...

    def render_page_png(
        self,
        *,
        pdf_bytes: bytes,
        page_number: int,
        dpi: int = 200,
        timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
    ) -> bytes:
        ...


class PdftoppmPdfRasterizer:
    """Real ``pdftoppm`` CLI PDF page rasterizer — zero shell interpolation, bounded temp dir."""

    def __init__(self, *, pdftoppm_cmd: str | None = None) -> None:
        self._pdftoppm_cmd = pdftoppm_cmd

    def _resolve_binary(self) -> str | None:
        if self._pdftoppm_cmd:
            return shutil.which(self._pdftoppm_cmd) or (
                self._pdftoppm_cmd if Path(self._pdftoppm_cmd).is_file() else None
            )
        return shutil.which("pdftoppm")

    def is_available(self) -> bool:
        return self._resolve_binary() is not None

    def render_page_png(
        self,
        *,
        pdf_bytes: bytes,
        page_number: int,
        dpi: int = 200,
        timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
    ) -> bytes:
        if type(page_number) is not int or page_number <= 0:
            raise DocumentParseError("page_number must be a 1-indexed positive integer.")
        if type(dpi) is not int or dpi < 72 or dpi > 300:
            raise DocumentParseError("dpi must be between 72 and 300.")
        binary = self._resolve_binary()
        if binary is None:
            raise RasterizerUnavailableError(
                "pdftoppm binary is not installed or configured on this host."
            )
        with tempfile.TemporaryDirectory(prefix="nyaya_rast_") as tmp_dir:
            in_pdf = Path(tmp_dir) / "input.pdf"
            out_prefix = Path(tmp_dir) / "page"
            in_pdf.write_bytes(pdf_bytes)
            minimal_env = {
                "PATH": os.environ.get("PATH", ""),
                "TMPDIR": tmp_dir,
                "TEMP": tmp_dir,
                "TMP": tmp_dir,
            }
            if "SYSTEMROOT" in os.environ:
                minimal_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
            try:
                proc = subprocess.run(
                    [
                        binary,
                        "-png",
                        "-r",
                        str(dpi),
                        "-f",
                        str(page_number),
                        "-l",
                        str(page_number),
                        "-singlefile",
                        str(in_pdf),
                        str(out_prefix),
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=minimal_env,
                    cwd=tmp_dir,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired as exc:
                raise DocumentParseTimeoutError(
                    f"PDF rasterization timed out after {timeout_seconds}s."
                ) from exc
            except OSError as exc:
                raise RasterizerUnavailableError("Failed to execute pdftoppm binary.") from exc
            if proc.returncode != 0:
                raise DocumentParseError(
                    f"pdftoppm exited abnormally (code={proc.returncode})."
                )
            out_png = Path(f"{out_prefix}.png")
            if not out_png.is_file():
                raise DocumentParseError("pdftoppm produced no PNG output for page.")
            return out_png.read_bytes()


def extract_pdf_with_ocr_fallback(
    *,
    pdf_bytes: bytes,
    parser: DocumentParserSandboxProtocol,
    ocr_service: OcrServiceProtocol,
    rasterizer: PdfRasterizerProtocol,
    max_pages: int = DEFAULT_MAX_PDF_PAGES,
    max_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
    max_image_pixels: int = 25_000_000,
    min_chars_per_page: int = 20,
    languages: str = DEFAULT_OCR_LANGUAGES,
    parser_timeout_seconds: float = DEFAULT_PARSER_TIMEOUT_SECONDS,
    ocr_timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
) -> tuple[ParsedDocumentContent, bool]:
    """Extract PDF text, rasterizing and OCR-ing pages ONLY when embedded text is sparse.

    Returns ``(parsed_content, ocr_applied)``. Never fabricates OCR output; propagates
    ``RasterizerUnavailableError`` / ``OcrUnavailableError`` when binaries are absent.
    """
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(pdf_bytes), strict=False)
    if reader.is_encrypted:
        raise DocumentParseError("Password-protected PDFs are not supported.")
    num_pages = len(reader.pages)
    if num_pages > max_pages:
        raise DocumentParseError(
            f"PDF page count ({num_pages}) exceeds maximum allowed ({max_pages})."
        )

    base = parser.parse(
        data=pdf_bytes,
        file_extension=".pdf",
        max_pages=max_pages,
        max_chars=max_chars,
        timeout_seconds=parser_timeout_seconds,
    )
    if num_pages == 0:
        return base, False

    page_texts: list[str] = []
    ocr_pages = 0
    text_pages = 0
    total_chars = 0
    truncated = base.truncated

    for idx, page in enumerate(reader.pages, start=1):
        embedded = (page.extract_text() or "").strip()
        if len(embedded) >= min_chars_per_page:
            chosen = embedded
            text_pages += 1
        else:
            # Rasterize ONLY sparse/scanned pages inside configured pixel/timeout limits.
            png_bytes = rasterizer.render_page_png(
                pdf_bytes=pdf_bytes,
                page_number=idx,
                timeout_seconds=ocr_timeout_seconds,
            )
            # Enforce image pixel cap before invoking OCR.
            import struct as _struct

            if len(png_bytes) >= 24 and png_bytes.startswith(b"\x89PNG\r\n\x1a\n") and png_bytes[12:16] == b"IHDR":
                w, h = _struct.unpack(">II", png_bytes[16:24])
                if w * h > max_image_pixels:
                    raise DocumentParseError(
                        "Rasterized PDF page exceeds maximum image pixel limit."
                    )
            chosen = ocr_service.extract_text(
                image_bytes=png_bytes,
                file_extension=".png",
                languages=languages,
                timeout_seconds=ocr_timeout_seconds,
            )
            ocr_pages += 1

        if total_chars + len(chosen) + 1 > max_chars:
            remaining = max(0, max_chars - total_chars)
            if remaining > 0:
                page_texts.append(chosen[:remaining])
            truncated = True
            break
        page_texts.append(chosen)
        total_chars += len(chosen) + 1

    if ocr_pages > 0 and text_pages > 0:
        method = "mixed_pdf_ocr"
    elif ocr_pages > 0:
        method = "ocr_tesseract"
    else:
        method = base.extraction_method

    return (
        ParsedDocumentContent(
            text="\n".join(page_texts).strip(),
            page_count=num_pages,
            extraction_method=method,
            truncated=truncated,
        ),
        ocr_pages > 0,
    )


class DockerContainerSandboxParser:
    """Hardened Docker container parser + OCR sandbox (OD-05 / C-24 / OD-07 / OD-11).

    Executes PDF text extraction, sparse-page ``pdftoppm`` rasterization, DOCX XML parsing,
    and ``tesseract`` OCR strictly inside an ephemeral, non-root, read-only, network-none,
    cap-dropped, seccomp-restricted container with zero secrets, zero DB credentials, zero
    host mounts, and zero Docker socket access.
    """

    DEFAULT_IMAGE = "nyayaai-parser-sandbox:local"
    DEFAULT_MAX_STDOUT_BYTES = 4 * 1024 * 1024

    def __init__(
        self,
        *,
        image: str = DEFAULT_IMAGE,
        seccomp_profile_path: str | Path | None = None,
        memory_limit: str = "512m",
        cpus: str = "1.0",
        pids_limit: int = 32,
        tmpfs_size: str = "64m",
        max_stdout_bytes: int = DEFAULT_MAX_STDOUT_BYTES,
    ) -> None:
        self._image = image
        self._seccomp_path = (
            Path(seccomp_profile_path)
            if seccomp_profile_path is not None
            else Path(__file__).resolve().parents[3]
            / "infrastructure"
            / "parser-sandbox"
            / "seccomp-parser.json"
        )
        self._memory_limit = memory_limit
        self._cpus = cpus
        self._pids_limit = int(pids_limit)
        self._tmpfs_size = tmpfs_size
        self._max_stdout_bytes = int(max_stdout_bytes)

    def capabilities(self) -> ParserSandboxCapabilities:
        has_docker = shutil.which("docker") is not None
        has_seccomp = self._seccomp_path.is_file()
        return ParserSandboxCapabilities(
            platform_system=platform.system(),
            has_posix_rlimits=True,
            has_container_seccomp=has_docker and has_seccomp,
            sandbox_production_ready=has_docker and has_seccomp,
            notes=(
                f"Docker container sandbox image={self._image} seccomp={has_seccomp} "
                f"docker_cli={has_docker}."
            ),
        )

    def parse(
        self,
        *,
        data: bytes,
        file_extension: str,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
        timeout_seconds: float = DEFAULT_PARSER_TIMEOUT_SECONDS,
    ) -> ParsedDocumentContent:
        parsed, _ocr_applied = self.parse_or_ocr(
            data=data,
            file_extension=file_extension,
            max_pages=max_pages,
            max_chars=max_chars,
            max_image_pixels=25_000_000,
            enable_ocr=False,
            languages=DEFAULT_OCR_LANGUAGES,
            timeout_seconds=timeout_seconds,
            ocr_timeout_seconds=DEFAULT_OCR_TIMEOUT_SECONDS,
        )
        return parsed

    def parse_or_ocr(
        self,
        *,
        data: bytes,
        file_extension: str,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
        max_image_pixels: int = 25_000_000,
        enable_ocr: bool = True,
        languages: str = DEFAULT_OCR_LANGUAGES,
        timeout_seconds: float = DEFAULT_PARSER_TIMEOUT_SECONDS,
        ocr_timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
    ) -> tuple[ParsedDocumentContent, bool]:
        """Run PDF/DOCX/image extraction + OCR inside an isolated ephemeral container."""
        import uuid as _uuid

        if file_extension not in (".pdf", ".docx", ".png", ".jpg"):
            raise DocumentParseError(f"Unsupported extension for container sandbox: {file_extension!r}")
        docker_bin = shutil.which("docker")
        if docker_bin is None:
            raise ParserSandboxUnavailableError("Docker CLI is unavailable for parser sandbox.")
        if not self._seccomp_path.is_file():
            raise ParserSandboxUnavailableError("Parser sandbox seccomp profile not found.")

        container_name = f"nyaya_parse_{_uuid.uuid4().hex[:16]}"
        cmd = [
            docker_bin,
            "run",
            "--rm",
            "-i",
            "--name",
            container_name,
            "--user",
            "10001:10001",
            "--read-only",
            "--network",
            "none",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges:true",
            "--security-opt",
            f"seccomp={self._seccomp_path}",
            "--pids-limit",
            str(self._pids_limit),
            "--memory",
            self._memory_limit,
            "--memory-swap",
            self._memory_limit,
            "--cpus",
            self._cpus,
            "--tmpfs",
            f"/tmp:rw,noexec,nosuid,nodev,size={self._tmpfs_size}",
            "-e",
            "TMPDIR=/tmp",
            "-e",
            "OMP_THREAD_LIMIT=1",
            "-e",
            "NYAYA_APPLY_RLIMIT_AS=0",
            "-e",
            f"NYAYA_PARSE_CPU_SEC={max(1, int(max(timeout_seconds, ocr_timeout_seconds)))}",
            self._image,
            "--auto",
            file_extension,
            str(int(max_pages)),
            str(int(max_chars)),
            str(int(max_image_pixels)),
            "1" if enable_ocr else "0",
            languages,
            str(float(ocr_timeout_seconds)),
        ]
        try:
            proc = subprocess.run(
                cmd,
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            try:
                subprocess.run(
                    [docker_bin, "rm", "-f", container_name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=5.0,
                    check=False,
                )
            except Exception:
                pass
            raise DocumentParseTimeoutError(
                f"Container parser sandbox timed out after {timeout_seconds}s."
            ) from exc
        except OSError as exc:
            raise ParserSandboxUnavailableError("Failed to launch container parser sandbox.") from exc

        if proc.returncode != 0:
            err_preview = proc.stderr.decode("utf-8", errors="replace").strip()[:200]
            if proc.returncode == 125 and ("No such image" in err_preview or "Unable to find image" in err_preview):
                raise ParserSandboxUnavailableError(
                    f"Parser sandbox image {self._image!r} is not available."
                )
            raise DocumentParseError(
                f"Container parser sandbox exited abnormally (code={proc.returncode})."
            )
        if len(proc.stdout) > self._max_stdout_bytes:
            raise DocumentParseError("Parser sandbox output exceeded maximum allowed size.")
        try:
            payload = json.loads(proc.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DocumentParseError("Malformed JSON response from container parser sandbox.") from exc

        if not payload.get("ok"):
            err_type = payload.get("error_type", "")
            err_msg = payload.get("error") or "Document parsing failed in sandbox."
            if err_type == "OcrUnavailableError":
                raise OcrUnavailableError(err_msg)
            if err_type == "OcrTimeoutError":
                raise OcrTimeoutError(err_msg)
            if err_type == "RasterizerUnavailableError":
                raise RasterizerUnavailableError(err_msg)
            if err_type == "DocumentParseTimeoutError":
                raise DocumentParseTimeoutError(err_msg)
            raise DocumentParseError(err_msg)

        return (
            ParsedDocumentContent(
                text=str(payload["text"]),
                page_count=payload.get("page_count"),
                extraction_method=str(payload["extraction_method"]),
                truncated=bool(payload.get("truncated", False)),
            ),
            bool(payload.get("ocr_applied", False)),
        )


if __name__ == "__main__":
    raise SystemExit(_child_main())
