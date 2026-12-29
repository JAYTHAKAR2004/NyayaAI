"""Strict untrusted document validation and archive-bomb defenses (M2-04).

Supports ONLY the owner-approved formats:
- PDF (``.pdf``)
- PNG (``.png``)
- JPEG (``.jpg`` / ``.jpeg`` canonicalized to ``.jpg``)
- DOCX (``.docx``)

Explicitly rejects legacy ``.doc``, WebP, plain text, executables, mismatched magic bytes,
encrypted ZIP entries, DOCX ZIP bombs / path traversal entries, and images exceeding
``max_image_pixels`` (25 MP default) using pure-stdlib header parsing (zero full pixel decode).
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import os
import re
import struct
import zipfile

from app.models.document import normalize_document_extension

DEFAULT_MAX_FILE_SIZE_BYTES = 15 * 1024 * 1024
DEFAULT_MAX_IMAGE_PIXELS = 25_000_000
DEFAULT_MAX_DOCX_ENTRIES = 512
DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_DOCX_COMPRESSION_RATIO = 50.0

_PDF_MAGIC = b"%PDF-"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPEG_MAGIC = b"\xff\xd8\xff"
_ZIP_MAGIC = b"PK\x03\x04"
_OLE2_LEGACY_DOC_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_CANONICAL_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_JPEG_SOF_MARKERS = frozenset(
    {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
)


class DocumentValidationError(ValueError):
    """Raised when an uploaded document fails format, signature, size, or safety checks."""


@dataclass(frozen=True, slots=True)
class ValidatedDocumentMetadata:
    """Sanitized metadata derived from actual file content (never trusting client MIME)."""

    safe_filename: str
    file_extension: str
    content_type: str
    size_bytes: int
    image_width: int | None = None
    image_height: int | None = None


def sanitize_original_filename(raw_filename: str | None) -> str:
    """Strip directory components, NUL/control bytes, and unsafe chars from display filename."""
    if not isinstance(raw_filename, str):
        raise DocumentValidationError("Filename must be a string.")
    if "\x00" in raw_filename:
        raise DocumentValidationError("Filename contains prohibited NUL byte.")
    base = raw_filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not base or base in (".", ".."):
        raise DocumentValidationError("Filename is empty or invalid.")
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip(" .")
    if not cleaned:
        raise DocumentValidationError("Filename contains no valid characters.")
    if len(cleaned) > 255:
        stem, dot, ext = cleaned.rpartition(".")
        if dot and len(ext) <= 10:
            cleaned = f"{stem[: 255 - len(ext) - 1]}.{ext}"
        else:
            cleaned = cleaned[:255]
    return cleaned


def extract_canonical_extension(filename: str) -> str:
    """Extract and canonicalize file extension (mapping ``.jpeg`` -> ``.jpg``)."""
    _, dot, ext = filename.rpartition(".")
    if not dot or not ext:
        raise DocumentValidationError("Document filename must include a supported extension.")
    raw_ext = f".{ext.lower()}"
    if raw_ext == ".doc":
        raise DocumentValidationError("Legacy .doc files are not supported; upload .docx or .pdf.")
    try:
        return normalize_document_extension(raw_ext)
    except ValueError as exc:
        raise DocumentValidationError(str(exc)) from exc


def parse_png_dimensions(data: bytes) -> tuple[int, int]:
    """Read PNG (width, height) strictly from the IHDR chunk without decoding pixels."""
    if len(data) < 24 or not data.startswith(_PNG_MAGIC):
        raise DocumentValidationError("Invalid PNG header signature.")
    if data[12:16] != b"IHDR":
        raise DocumentValidationError("PNG missing required IHDR chunk.")
    width, height = struct.unpack(">II", data[16:24])
    if width <= 0 or height <= 0:
        raise DocumentValidationError("PNG image dimensions must be positive.")
    return int(width), int(height)


def parse_jpeg_dimensions(data: bytes) -> tuple[int, int]:
    """Read JPEG (width, height) strictly from SOF markers without decoding pixels."""
    if len(data) < 4 or not data.startswith(_JPEG_MAGIC):
        raise DocumentValidationError("Invalid JPEG header signature.")
    pos = 2
    length = len(data)
    while pos + 1 < length:
        if data[pos] != 0xFF:
            pos += 1
            continue
        while pos < length and data[pos] == 0xFF:
            pos += 1
        if pos >= length:
            break
        marker = data[pos]
        pos += 1
        if marker in (0xD8, 0xD9, 0x00) or (0xD0 <= marker <= 0xD7) or marker == 0x01:
            continue
        if pos + 2 > length:
            break
        seg_len = struct.unpack(">H", data[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > length:
            raise DocumentValidationError("Malformed JPEG segment length.")
        if marker in _JPEG_SOF_MARKERS:
            if seg_len < 7:
                raise DocumentValidationError("Malformed JPEG SOF header.")
            height, width = struct.unpack(">HH", data[pos + 3 : pos + 7])
            if width <= 0 or height <= 0:
                raise DocumentValidationError("JPEG image dimensions must be positive.")
            return int(width), int(height)
        pos += seg_len
    raise DocumentValidationError("JPEG missing frame dimensions (SOF marker).")


def validate_docx_archive(
    data: bytes,
    *,
    max_entries: int = DEFAULT_MAX_DOCX_ENTRIES,
    max_uncompressed_bytes: int = DEFAULT_MAX_DOCX_UNCOMPRESSED_BYTES,
    max_compression_ratio: float = DEFAULT_MAX_DOCX_COMPRESSION_RATIO,
) -> None:
    """Validate DOCX ZIP container against bombs, traversal paths, and encryption."""
    if data.startswith(_OLE2_LEGACY_DOC_MAGIC):
        raise DocumentValidationError("Legacy binary .doc format is rejected.")
    if not data.startswith(_ZIP_MAGIC):
        raise DocumentValidationError("File signature does not match a valid .docx archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(data), mode="r") as zf:
            infos = zf.infolist()
            if not infos or len(infos) > max_entries:
                raise DocumentValidationError("DOCX archive entry count exceeds safe limits.")
            names: set[str] = set()
            total_uncompressed = 0
            for info in infos:
                name = info.filename
                if (
                    "\x00" in name
                    or name.startswith("/")
                    or name.startswith("\\")
                    or "\\" in name
                    or ".." in name.split("/")
                ):
                    raise DocumentValidationError("DOCX archive contains unsafe entry path.")
                if info.flag_bits & 0x1:
                    raise DocumentValidationError("Encrypted DOCX archives are not supported.")
                if info.file_size < 0 or info.compress_size < 0:
                    raise DocumentValidationError("Malformed DOCX archive entry sizes.")
                total_uncompressed += info.file_size
                if total_uncompressed > max_uncompressed_bytes:
                    raise DocumentValidationError("DOCX expanded size exceeds safe limits.")
                if info.compress_size == 0 and info.file_size > 1024:
                    raise DocumentValidationError("DOCX contains suspicious zero-compressed entry.")
                if info.compress_size > 0 and (info.file_size / info.compress_size) > max_compression_ratio:
                    raise DocumentValidationError("DOCX compression ratio exceeds safe limits.")
                names.add(name)

            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                raise DocumentValidationError("Archive is missing required DOCX structure entries.")
    except DocumentValidationError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError, ValueError) as exc:
        raise DocumentValidationError("Malformed or corrupt DOCX archive.") from exc


def validate_document_bytes(
    *,
    data: bytes,
    filename: str,
    max_file_size_bytes: int = DEFAULT_MAX_FILE_SIZE_BYTES,
    max_image_pixels: int = DEFAULT_MAX_IMAGE_PIXELS,
    expected_extension: str | None = None,
) -> ValidatedDocumentMetadata:
    """Validate uploaded or decrypted document bytes strictly by content signature and limits."""
    safe_name = sanitize_original_filename(filename)
    ext = (
        normalize_document_extension(expected_extension)
        if expected_extension is not None
        else extract_canonical_extension(safe_name)
    )
    if not isinstance(data, (bytes, bytearray)) or len(data) == 0:
        raise DocumentValidationError("Document file must not be empty.")
    size_bytes = len(data)
    if size_bytes > max_file_size_bytes:
        raise DocumentValidationError(
            f"Document exceeds maximum allowed size ({max_file_size_bytes} bytes)."
        )

    width: int | None = None
    height: int | None = None

    if ext == ".pdf":
        # Allow leading whitespace/BOM before %PDF- only within first 1024 bytes per PDF spec.
        head = data[:1024]
        if _PDF_MAGIC not in head:
            raise DocumentValidationError("File content does not match PDF signature.")
    elif ext == ".png":
        width, height = parse_png_dimensions(bytes(data))
        if width * height > max_image_pixels:
            raise DocumentValidationError("PNG image pixel count exceeds maximum allowed limit.")
    elif ext == ".jpg":
        width, height = parse_jpeg_dimensions(bytes(data))
        if width * height > max_image_pixels:
            raise DocumentValidationError("JPEG image pixel count exceeds maximum allowed limit.")
    elif ext == ".docx":
        validate_docx_archive(bytes(data))
    else:
        raise DocumentValidationError(f"Unsupported document extension: {ext!r}.")

    return ValidatedDocumentMetadata(
        safe_filename=safe_name,
        file_extension=ext,
        content_type=_CANONICAL_CONTENT_TYPES[ext],
        size_bytes=size_bytes,
        image_width=width,
        image_height=height,
    )
