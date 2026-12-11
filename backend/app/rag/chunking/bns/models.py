"""Data models, provenance constants, and deterministic ID utilities for BNS corpus."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

BNS_DOCUMENT_ID = "bns_2023"
BNS_DOCUMENT_TYPE = "statute"
BNS_ACT_NAME = "THE BHARATIYA NYAYA SANHITA, 2023"
BNS_ACT_NUMBER = "No. 45 of 2023"
BNS_YEAR = 2023
BNS_GAZETTE_IDENTIFIER = "CG-DL-E-25122023-250883"
BNS_SOURCE_FILE = "bns_2023_official_gazette_original.pdf"
BNS_SOURCE_VERSION = "official_gazette_enacted_2023_12_25"
BNS_EXTRACTION_METHOD = "pypdf_coordinate_layout_v1"

ChunkType = Literal[
    "section_full",
    "section_intro",
    "subsection_block",
    "clause_block",
    "proviso_block",
    "explanation_block",
    "illustration_block",
    "section_continuation",
]


def compute_bytes_sha256(data: bytes) -> str:
    """Return full lowercase hex SHA-256 digest for binary content."""
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file cleanly in fixed chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def load_manifest_expected_sha256(manifest_path: Path) -> str:
    """Read expected original PDF SHA-256 from Phase 9.1 source manifest."""
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    artifacts = data.get("artifacts", {})
    orig = artifacts.get("original_official_binary", {})
    expected = orig.get("sha256")
    if not expected or not isinstance(expected, str):
        raise ValueError(
            f"Source manifest {manifest_path} missing artifacts.original_official_binary.sha256"
        )
    return expected.strip().lower()


def verify_source_pdf_hash(pdf_path: Path, manifest_path: Path) -> str:
    """Verify source PDF exists and matches Phase 9.1 SHA-256 before extraction."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Required BNS source PDF not found: {pdf_path}")
    if not manifest_path.exists():
        raise FileNotFoundError(f"Required BNS source manifest not found: {manifest_path}")

    actual = compute_file_sha256(pdf_path)
    expected = load_manifest_expected_sha256(manifest_path)
    if actual != expected:
        raise ValueError(
            f"SHA-256 mismatch for {pdf_path.name}: expected {expected}, got {actual}"
        )
    return actual


def make_bns_chunk_id(
    source_version: str,
    section_number: str,
    chunk_index: int,
    content: str,
) -> str:
    """Generate a deterministic chunk ID from document version, section, index, and content."""
    normalized = " ".join(content.split())
    payload = f"{source_version}|{BNS_DOCUMENT_ID}|{section_number}|{chunk_index}|{normalized}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    sec_tag = f"{int(section_number):03d}" if section_number.isdigit() else section_number
    return f"bns_2023_s{sec_tag}_c{chunk_index:02d}_{digest}"


@dataclass(frozen=True)
class PositionedLine:
    """A horizontally joined PDF text line with page bounding anchors."""

    y: float
    x_min: float
    text: str


@dataclass
class ExtractedBnsPage:
    """Coordinate-separated page content from the official BNS Gazette PDF."""

    page_number: int
    body_lines: list[PositionedLine]
    outer_margin_lines: list[PositionedLine]
    inner_margin_citations: list[PositionedLine] = field(default_factory=list)
    stripped_header_lines: int = 0
    stripped_krutidev_lines: int = 0


@dataclass
class BnsExtractionWarning:
    """Structured audit warning recorded without silently dropping statutory text."""

    code: str
    severity: Literal["info", "warning", "error"]
    page_number: int | None
    section_number: str | None
    message: str
    raw_excerpt: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BnsSectionRecord:
    """Parsed canonical record representing one of the 358 Sections of BNS, 2023."""

    document_id: str
    document_type: str
    act_name: str
    act_number: str
    year: int
    chapter_number: str
    chapter_title: str
    section_number: str
    section_title: str | None
    topic_subheading: str | None
    subsection_numbers: list[str]
    clause_numbers: list[str]
    explanation_count: int
    illustration_count: int
    proviso_count: int
    inner_citations: list[str]
    content: str
    raw_body_text: str
    source_file: str
    source_page_start: int
    source_page_end: int
    gazette_identifier: str
    source_sha256: str
    source_version: str
    extraction_method: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class BnsChunkRecord:
    """Deterministic retrieval chunk carrying full statutory provenance metadata."""

    document_id: str
    document_type: str
    act_name: str
    act_number: str
    year: int
    chapter_number: str
    chapter_title: str
    section_number: str
    section_title: str | None
    subsection_number: str | None
    clause_number: str | None
    chunk_id: str
    chunk_index: int
    chunk_type: ChunkType
    content: str
    source_file: str
    source_page_start: int
    source_page_end: int
    gazette_identifier: str
    source_sha256: str
    source_version: str
    extraction_method: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
