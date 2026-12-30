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
# Empirically calibrated on synthetic single-line & Indic fixtures:
# rotated English OSD scored 1.34-1.53 while mispredicted Gujarati scored 0.23.
DEFAULT_MIN_OSD_CONFIDENCE = 1.0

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
    auto_orient: bool = True,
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
                auto_orient=auto_orient,
                max_image_pixels=max_image_pixels,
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


def parse_tesseract_osd(osd_output: str) -> tuple[int, float]:
    """Parse ``Rotate`` angle (0/90/180/270) and ``Orientation confidence`` from Tesseract OSD."""
    import re as _re

    rot_match = _re.search(r"Rotate:\s*(0|90|180|270)\b", osd_output)
    conf_match = _re.search(r"Orientation confidence:\s*([0-9]+(?:\.[0-9]+)?)", osd_output)
    if not rot_match or not conf_match:
        return 0, 0.0
    try:
        angle = int(rot_match.group(1))
        confidence = float(conf_match.group(1))
    except ValueError:
        return 0, 0.0
    if angle not in (0, 90, 180, 270) or confidence < 0.0:
        return 0, 0.0
    return angle, confidence


def _estimate_micro_skew_angle(gray_im) -> float:
    """Estimate small skew in [-6, +6] degrees via horizontal row-projection variance."""
    thumb = gray_im.copy()
    thumb.thumbnail((512, 512))
    best_angle = 0.0
    best_score = -1.0
    baseline_score = -1.0
    for angle in (-6.0, -4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0, 6.0):
        rotated = thumb if angle == 0.0 else thumb.rotate(angle, resample=0, expand=False, fillcolor=255)
        w, h = rotated.size
        pixels = rotated.tobytes()
        # Sum dark pixel density per row; sharp horizontal text lines maximize row-sum variance.
        row_sums = [0] * h
        step = max(1, w // 128)
        for y in range(h):
            off = y * w
            dark = 0
            for x in range(0, w, step):
                if pixels[off + x] < 180:
                    dark += 1
            row_sums[y] = dark
        mean = sum(row_sums) / max(1, h)
        score = sum((v - mean) ** 2 for v in row_sums) / max(1, h)
        if angle == 0.0:
            baseline_score = score
        if score > best_score:
            best_score = score
            best_angle = angle
    # Only apply micro-deskew when variance improves meaningfully (>10%).
    if best_angle != 0.0 and baseline_score > 0.0 and best_score >= baseline_score * 1.10:
        return best_angle
    return 0.0


def _correct_image_orientation_if_supported(
    *,
    image_bytes: bytes,
    osd_detect_fn,
    min_confidence: float = DEFAULT_MIN_OSD_CONFIDENCE,
    max_image_pixels: int = 25_000_000,
) -> tuple[bytes, int, float, float]:
    """Apply EXIF transpose, OSD 90/180/270 correction, and micro-deskew when Pillow exists.

    Returns ``(image_bytes, applied_osd_angle, osd_confidence, applied_skew_angle)``.
    If Pillow is absent or OSD fails/is low-confidence, returns the original bytes safely.
    """
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return image_bytes, 0, 0.0, 0.0

    try:
        with Image.open(io.BytesIO(image_bytes)) as opened:
            if opened.width * opened.height > max_image_pixels:
                raise DocumentParseError("Image exceeds maximum allowed pixel count.")
            im = ImageOps.exif_transpose(opened).convert("RGB")
    except DocumentParseError:
        raise
    except Exception:
        return image_bytes, 0, 0.0, 0.0

    applied_angle = 0
    osd_conf = 0.0
    try:
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png_for_osd = buf.getvalue()
        osd_out = osd_detect_fn(png_for_osd)
        angle, conf = parse_tesseract_osd(osd_out)
        osd_conf = conf
        if angle in (90, 180, 270) and conf >= min_confidence:
            # Tesseract reports clockwise degrees needed to make text upright; Pillow rotates CCW.
            im = im.rotate(-angle, expand=True, fillcolor="white")
            applied_angle = angle
    except Exception:
        pass

    applied_skew = 0.0
    try:
        gray = im.convert("L")
        # Skip skew search on mostly blank pages.
        if gray.getextrema()[0] < 200:
            skew = _estimate_micro_skew_angle(gray)
            if skew != 0.0:
                im = im.rotate(skew, expand=True, fillcolor="white")
                applied_skew = skew
    except Exception:
        pass

    if applied_angle == 0 and applied_skew == 0.0:
        return image_bytes, 0, osd_conf, 0.0

    out_buf = io.BytesIO()
    im.save(out_buf, format="PNG")
    return out_buf.getvalue(), applied_angle, osd_conf, applied_skew


def _detect_osd_with_tesseract(
    *,
    binary: str,
    image_bytes: bytes,
    timeout_seconds: float,
) -> str:
    """Run ``tesseract stdin stdout --psm 0 -l osd`` safely with bounded timeout."""
    with tempfile.TemporaryDirectory(prefix="nyaya_osd_") as tmp_dir:
        minimal_env = {
            "PATH": os.environ.get("PATH", ""),
            "TMPDIR": tmp_dir,
            "TEMP": tmp_dir,
            "TMP": tmp_dir,
            "OMP_THREAD_LIMIT": "1",
        }
        if "SYSTEMROOT" in os.environ:
            minimal_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        proc = subprocess.run(
            [binary, "stdin", "stdout", "--psm", "0", "-l", "osd"],
            input=image_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=minimal_env,
            cwd=tmp_dir,
            timeout=min(timeout_seconds, 10.0),
            check=False,
        )
        if proc.returncode != 0:
            return ""
        return proc.stdout.decode("utf-8", errors="replace")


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
        auto_orient: bool = True,
        min_orientation_confidence: float = DEFAULT_MIN_OSD_CONFIDENCE,
        max_image_pixels: int = 25_000_000,
    ) -> str:
        binary = self._resolve_binary()
        if binary is None:
            raise OcrUnavailableError(
                "Tesseract OCR binary is not installed or configured on this host."
            )
        if file_extension not in (".png", ".jpg"):
            raise OcrError(f"Unsupported OCR input extension: {file_extension!r}")

        working_bytes = image_bytes
        if auto_orient:
            working_bytes, _angle, _conf, _skew = _correct_image_orientation_if_supported(
                image_bytes=image_bytes,
                osd_detect_fn=lambda b: _detect_osd_with_tesseract(
                    binary=binary,
                    image_bytes=b,
                    timeout_seconds=timeout_seconds,
                ),
                min_confidence=min_orientation_confidence,
                max_image_pixels=max_image_pixels,
            )

        with tempfile.TemporaryDirectory(prefix="nyaya_ocr_") as tmp_dir:
            minimal_env = {
                "PATH": os.environ.get("PATH", ""),
                "TMPDIR": tmp_dir,
                "TEMP": tmp_dir,
                "TMP": tmp_dir,
                "OMP_THREAD_LIMIT": "1",
            }
            if "SYSTEMROOT" in os.environ:
                minimal_env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
            try:
                proc = subprocess.run(
                    [binary, "stdin", "stdout", "-l", languages, "--oem", "1"],
                    input=working_bytes,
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


class SidecarParserClient:
    """Authenticated HTTP client for the dedicated hardened parser sidecar service.

    Production Docker-outside-of-Docker alternative: avoids mounting ``/var/run/docker.sock``
    into the FastAPI container. Never silently falls back to unisolated host parsing.
    """

    DEFAULT_MAX_REQUEST_BYTES = 16 * 1024 * 1024
    DEFAULT_MAX_RESPONSE_BYTES = 4 * 1024 * 1024

    def __init__(
        self,
        *,
        base_url: str,
        auth_token: str,
        default_timeout_seconds: float = DEFAULT_OCR_TIMEOUT_SECONDS,
        max_request_bytes: int = DEFAULT_MAX_REQUEST_BYTES,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        min_token_length: int = 16,
    ) -> None:
        from urllib.parse import urlparse as _urlparse
        import math as _math
        import threading as _threading

        cleaned_url = (base_url or "").strip().rstrip("/")
        try:
            parsed_url = _urlparse(cleaned_url)
            port = parsed_url.port
        except ValueError as exc:
            raise ValueError("Sidecar base_url is malformed or contains an invalid port.") from exc
        if (
            (parsed_url.scheme or "").lower() not in ("http", "https")
            or not parsed_url.hostname
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
            or parsed_url.params
            or any(ch.isspace() for ch in cleaned_url)
        ):
            raise ValueError(
                "Sidecar base_url must be a valid http:// or https:// URL without credentials, query, or fragment."
            )
        if port is not None and (port < 1 or port > 65535):
            raise ValueError("Sidecar base_url port must be between 1 and 65535.")
        if not isinstance(auth_token, str) or len(auth_token.strip()) < int(min_token_length):
            raise ValueError(f"Sidecar auth_token must be at least {int(min_token_length)} characters.")
        if (
            isinstance(default_timeout_seconds, bool)
            or not _math.isfinite(float(default_timeout_seconds))
            or float(default_timeout_seconds) <= 0.0
            or float(default_timeout_seconds) > 300.0
        ):
            raise ValueError("Sidecar default_timeout_seconds must be between 0 (exclusive) and 300.")
        if type(max_request_bytes) is not int or max_request_bytes <= 0 or max_request_bytes > 67_108_864:
            raise ValueError("Sidecar max_request_bytes must be between 1 and 67108864.")
        if type(max_response_bytes) is not int or max_response_bytes < 1024 or max_response_bytes > 16_777_216:
            raise ValueError("Sidecar max_response_bytes must be between 1024 and 16777216.")

        self._base_url = cleaned_url
        self._auth_token = auth_token.strip()
        self._default_timeout_seconds = float(default_timeout_seconds)
        self._max_request_bytes = int(max_request_bytes)
        self._max_response_bytes = int(max_response_bytes)
        self._client_lock = _threading.Lock()
        self._client = None
        self._closed = False

    @classmethod
    def from_settings(cls, app_settings) -> "SidecarParserClient":
        """Construct a validated instance strictly from application ``Settings``."""
        url = getattr(app_settings, "PARSER_SIDECAR_URL", None) or ""
        secret = getattr(app_settings, "PARSER_SIDECAR_TOKEN", None)
        token = secret.get_secret_value() if hasattr(secret, "get_secret_value") else (secret or "")
        min_len = 32 if getattr(app_settings, "ENVIRONMENT", "") == "production" else 16
        return cls(
            base_url=url,
            auth_token=token,
            default_timeout_seconds=float(app_settings.PARSER_SIDECAR_TIMEOUT_SECONDS),
            max_request_bytes=int(app_settings.PARSER_MAX_REQUEST_BYTES),
            max_response_bytes=int(app_settings.PARSER_MAX_RESPONSE_BYTES),
            min_token_length=min_len,
        )

    def _get_client(self):
        import httpx

        with self._client_lock:
            if self._closed:
                raise ParserSandboxUnavailableError("Parser sidecar client has been closed.")
            if self._client is None:
                self._client = httpx.Client(
                    timeout=self._default_timeout_seconds,
                    follow_redirects=False,
                )
            return self._client

    def close(self) -> None:
        """Close the instance-owned HTTP connection pool idempotently."""
        with self._client_lock:
            self._closed = True
            client = self._client
            self._client = None
        if client is not None:
            client.close()

    def capabilities(self) -> ParserSandboxCapabilities:
        return ParserSandboxCapabilities(
            platform_system=platform.system(),
            has_posix_rlimits=True,
            has_container_seccomp=True,
            sandbox_production_ready=True,
            notes="Authenticated isolated parser sidecar service (no docker.sock required).",
        )

    @staticmethod
    def _sanitize_error_message(message: object, fallback: str) -> str:
        import re as _re

        text = str(message or "").strip()
        if not text:
            return fallback
        # Never expose Unix/Windows filesystem paths, stack traces, or oversized payloads.
        text = _re.sub(r"(/[A-Za-z0-9._-]+){2,}", "[path]", text)
        text = _re.sub(r"[A-Za-z]:\\[A-Za-z0-9._\\-]+", "[path]", text)
        text = " ".join(text.split())
        if "Traceback" in text or "File \"" in text:
            return fallback
        return text[:200] or fallback

    def parse(
        self,
        *,
        data: bytes,
        file_extension: str,
        max_pages: int = DEFAULT_MAX_PDF_PAGES,
        max_chars: int = DEFAULT_MAX_EXTRACTED_TEXT_CHARS,
        timeout_seconds: float | None = None,
    ) -> ParsedDocumentContent:
        parsed, _ocr = self.parse_or_ocr(
            data=data,
            file_extension=file_extension,
            max_pages=max_pages,
            max_chars=max_chars,
            max_image_pixels=25_000_000,
            enable_ocr=False,
            languages=DEFAULT_OCR_LANGUAGES,
            timeout_seconds=timeout_seconds,
            ocr_timeout_seconds=self._default_timeout_seconds,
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
        timeout_seconds: float | None = None,
        ocr_timeout_seconds: float | None = None,
        auto_orient: bool = True,
    ) -> tuple[ParsedDocumentContent, bool]:
        import httpx

        if not isinstance(data, (bytes, bytearray, memoryview)) or len(data) == 0:
            raise DocumentParseError("Document payload must be non-empty bytes.")
        if len(data) > self._max_request_bytes:
            raise DocumentParseError("Document payload exceeds maximum parser request size.")
        if file_extension not in (".pdf", ".docx", ".png", ".jpg"):
            raise DocumentParseError(f"Unsupported extension for parser sidecar: {file_extension!r}")

        effective_timeout = (
            self._default_timeout_seconds
            if timeout_seconds is None
            else min(max(0.1, float(timeout_seconds)), 300.0)
        )
        effective_ocr_timeout = (
            self._default_timeout_seconds
            if ocr_timeout_seconds is None
            else min(max(1.0, float(ocr_timeout_seconds)), 120.0)
        )

        headers = {
            "Authorization": f"Bearer {self._auth_token}",
            "Content-Type": "application/octet-stream",
            "X-Nyaya-Ext": file_extension,
            "X-Nyaya-Max-Pages": str(int(max_pages)),
            "X-Nyaya-Max-Chars": str(int(max_chars)),
            "X-Nyaya-Max-Pixels": str(int(max_image_pixels)),
            "X-Nyaya-Enable-Ocr": "1" if enable_ocr else "0",
            "X-Nyaya-Languages": languages,
            "X-Nyaya-Ocr-Timeout": str(effective_ocr_timeout),
            "X-Nyaya-Auto-Orient": "1" if auto_orient else "0",
        }

        client = self._get_client()
        raw_chunks: list[bytes] = []
        total_read = 0
        try:
            with client.stream(
                "POST",
                f"{self._base_url}/parse",
                content=bytes(data),
                headers=headers,
                timeout=effective_timeout,
            ) as resp:
                status_code = resp.status_code
                content_type = (resp.headers.get("content-type") or "").lower()
                cl_header = resp.headers.get("content-length")
                if cl_header:
                    try:
                        if int(cl_header) > self._max_response_bytes:
                            raise DocumentParseError(
                                "Parser sidecar response exceeded maximum allowed size."
                            )
                    except ValueError:
                        pass
                for chunk in resp.iter_bytes():
                    total_read += len(chunk)
                    if total_read > self._max_response_bytes:
                        raise DocumentParseError(
                            "Parser sidecar response exceeded maximum allowed size."
                        )
                    raw_chunks.append(chunk)
        except DocumentParseError:
            raise
        except httpx.TimeoutException as exc:
            raise DocumentParseTimeoutError(
                f"Parser sidecar timed out after {effective_timeout}s."
            ) from exc
        except httpx.HTTPError as exc:
            raise ParserSandboxUnavailableError("Parser sidecar service unavailable.") from exc

        if status_code in (401, 403):
            raise ParserSandboxUnavailableError("Parser sidecar rejected authentication token.")
        if status_code in (408, 504):
            raise DocumentParseTimeoutError("Parser sidecar timed out.")
        if status_code == 413:
            raise DocumentParseError("Document payload exceeds maximum parser request size.")
        if status_code >= 500:
            raise ParserSandboxUnavailableError(f"Parser sidecar returned HTTP {status_code}.")
        if "application/json" not in content_type:
            raise DocumentParseError("Parser sidecar returned unexpected content type.")

        try:
            payload = json.loads(b"".join(raw_chunks).decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise DocumentParseError("Malformed JSON response from parser sidecar.") from exc

        if not isinstance(payload, dict):
            raise DocumentParseError("Malformed JSON object from parser sidecar.")

        ok_flag = payload.get("ok")
        if ok_flag is not True:
            err_type = payload.get("error_type", "")
            err_msg = self._sanitize_error_message(
                payload.get("error"),
                "Document parsing failed in sidecar.",
            )
            if err_type == "OcrUnavailableError":
                raise OcrUnavailableError(err_msg)
            if err_type == "OcrTimeoutError":
                raise OcrTimeoutError(err_msg)
            if err_type == "RasterizerUnavailableError":
                raise RasterizerUnavailableError(err_msg)
            if err_type == "DocumentParseTimeoutError":
                raise DocumentParseTimeoutError(err_msg)
            raise DocumentParseError(err_msg)

        text_val = payload.get("text")
        method_val = payload.get("extraction_method")
        page_count_val = payload.get("page_count")
        truncated_val = payload.get("truncated", False)
        ocr_applied_val = payload.get("ocr_applied", False)

        if not isinstance(text_val, str):
            raise DocumentParseError("Malformed parser sidecar response: invalid text field.")
        if not isinstance(method_val, str) or not method_val.strip():
            raise DocumentParseError(
                "Malformed parser sidecar response: invalid extraction_method field."
            )
        if page_count_val is not None and (type(page_count_val) is not int or page_count_val < 0):
            raise DocumentParseError(
                "Malformed parser sidecar response: invalid page_count field."
            )
        if type(truncated_val) is not bool or type(ocr_applied_val) is not bool:
            raise DocumentParseError(
                "Malformed parser sidecar response: invalid boolean metadata field."
            )

        return (
            ParsedDocumentContent(
                text=text_val,
                page_count=page_count_val,
                extraction_method=method_val.strip(),
                truncated=truncated_val,
            ),
            ocr_applied_val,
        )


if __name__ == "__main__":
    raise SystemExit(_child_main())
