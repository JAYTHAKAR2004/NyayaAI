"""Offline tests for Phase 9.2 BNS extraction, parsing, chunking, and validation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.chunking.bns import (  # noqa: E402
    BNS_GAZETTE_IDENTIFIER,
    BNS_SOURCE_FILE,
    BNS_SOURCE_VERSION,
    ExtractedBnsPage,
    PositionedLine,
    chunk_bns_sections,
    compute_bytes_sha256,
    extract_bns_pdf_pages,
    normalize_chapter_heading_text,
    parse_bns_sections,
    serialize_jsonl_bytes,
    validate_bns_corpus,
    verify_source_pdf_hash,
)
from app.rag.chunking.bns.validator import REQUIRED_CHUNK_FIELDS  # noqa: E402

CORPUS_DIR = BACKEND_ROOT / "data" / "legal_corpus" / "bns"
BNS_PDF = BACKEND_ROOT / "data" / "legal_docs" / "bns_2023_official_gazette_original.pdf"
SOURCE_MANIFEST = BACKEND_ROOT / "data" / "legal_sources" / "bns" / "bns_source_manifest.json"


def _make_sample_pages() -> list[ExtractedBnsPage]:
    """Build deterministic coordinate-separated synthetic pages testing odd/even margins and page continuation."""
    return [
        ExtractedBnsPage(
            page_number=1,
            body_lines=[
                PositionedLine(y=200.0, x_min=260.0, text="CHAPTER I"),
                PositionedLine(y=182.0, x_min=265.0, text="PRELIMINARY"),
                PositionedLine(y=160.0, x_min=141.6, text="1. (1) Short test clause one."),
                PositionedLine(y=142.0, x_min=141.6, text="(2) Continues across page boundary to page 2."),
            ],
            outer_margin_lines=[
                PositionedLine(y=160.0, x_min=485.5, text="Short title and"),
                PositionedLine(y=150.4, x_min=485.5, text="commencement."),
            ],
        ),
        ExtractedBnsPage(
            page_number=2,
            body_lines=[
                PositionedLine(y=750.0, x_min=117.6, text="(3) Every person shall obey this continuation."),
                PositionedLine(y=710.0, x_min=141.6, text="2. In this test, unless context requires,—"),
                PositionedLine(y=692.0, x_min=141.6, text="(1) “act” denotes a single act;"),
                PositionedLine(y=674.0, x_min=141.6, text="(2)“animal” means living creature."),
                PositionedLine(y=656.0, x_min=141.6, text="(a) domestic creature;"),
                PositionedLine(y=638.0, x_min=141.6, text="(b) wild creature."),
                PositionedLine(y=620.0, x_min=141.6, text="Provided that exceptions apply hereunder."),
                PositionedLine(y=602.0, x_min=141.6, text="Explanation.—Applies across all sections."),
                PositionedLine(y=584.0, x_min=260.0, text="Illustrations."),
                PositionedLine(y=566.0, x_min=141.6, text="(a) Illustration one."),
            ],
            outer_margin_lines=[
                PositionedLine(y=710.0, x_min=57.6, text="Definitions."),
            ],
            inner_margin_citations=[
                PositionedLine(y=692.0, x_min=486.5, text="45 of 1860."),
            ],
        ),
    ]


def test_chapter_heading_normalization() -> None:
    """Normalizes kerning gap in Chapter VIII and double spaces in Chapter numbers."""
    norm_navy, changed_navy = normalize_chapter_heading_text(
        "OF OFFENCES RELATING TO THE ARMY, NAV Y AND AIR FORCE"
    )
    assert changed_navy is True
    assert norm_navy == "OF OFFENCES RELATING TO THE ARMY, NAVY AND AIR FORCE"

    norm_ch, changed_ch = normalize_chapter_heading_text("CHAPTER  X")
    assert changed_ch is True
    assert norm_ch == "CHAPTER X"


def test_section_boundary_marginal_heading_and_multipage_continuation() -> None:
    """Associates outer-margin titles cleanly and continues multi-page sections intact."""
    pages = _make_sample_pages()
    sections, warnings = parse_bns_sections(pages, source_sha256="deadbeef" * 8)

    assert len(sections) == 2
    s1, s2 = sections
    assert s1.section_number == "1"
    assert s1.section_title == "Short title and commencement."
    assert s1.source_page_start == 1
    assert s1.source_page_end == 2
    assert "(3) Every person shall obey this continuation." in s1.raw_body_text

    assert s2.section_number == "2"
    assert s2.section_title == "Definitions."
    assert s2.subsection_numbers == ["1", "2"]
    assert s2.clause_numbers == ["a", "b"]
    assert s2.proviso_count == 1
    assert s2.explanation_count == 1
    assert s2.illustration_count == 1
    assert "45 of 1860." in s2.inner_citations
    assert not [w for w in warnings if w.code == "MISSING_SECTION_TITLE"]


def test_non_sequential_inline_number_does_not_split_section() -> None:
    """An inline reference like '338.' wrapped onto the left margin must stay inside Section 1."""
    pages = [
        ExtractedBnsPage(
            page_number=1,
            body_lines=[
                PositionedLine(y=300.0, x_min=260.0, text="CHAPTER I"),
                PositionedLine(y=280.0, x_min=265.0, text="PRELIMINARY"),
                PositionedLine(y=250.0, x_min=141.6, text="1. Punishable under section"),
                PositionedLine(y=235.0, x_min=117.6, text="338. Continued sentence."),
            ],
            outer_margin_lines=[
                PositionedLine(y=250.0, x_min=485.5, text="Test offence."),
            ],
        )
    ]
    sections, warnings = parse_bns_sections(pages, source_sha256="a" * 64)
    assert len(sections) == 1
    assert "338. Continued sentence." in sections[0].raw_body_text
    assert any(w.code == "NON_SEQUENTIAL_SECTION_LINE_KEPT_IN_BODY" for w in warnings)


def test_deterministic_chunk_ids_and_atomic_explanations() -> None:
    """Chunking long sections keeps Explanations and Illustrations intact and produces reproducible IDs."""
    pages = _make_sample_pages()
    secs_a, _ = parse_bns_sections(pages, source_sha256="b" * 64)
    secs_b, _ = parse_bns_sections(pages, source_sha256="b" * 64)

    chunks_a, _ = chunk_bns_sections(secs_a, target_chunk_size=180, max_chunk_size=220)
    chunks_b, _ = chunk_bns_sections(secs_b, target_chunk_size=180, max_chunk_size=220)

    assert len(chunks_a) > 2
    assert [c.chunk_id for c in chunks_a] == [c.chunk_id for c in chunks_b]
    assert serialize_jsonl_bytes([c.to_dict() for c in chunks_a]) == serialize_jsonl_bytes(
        [c.to_dict() for c in chunks_b]
    )
    # Explanation stays intact inside a single chunk
    exp_chunks = [c for c in chunks_a if "Explanation.—" in c.content]
    assert len(exp_chunks) == 1
    assert "Applies across all sections." in exp_chunks[0].content
    # Illustration stays intact
    ill_chunks = [c for c in chunks_a if "Illustrations." in c.content]
    assert len(ill_chunks) == 1
    assert "(a) Illustration one." in ill_chunks[0].content


def test_validator_catches_missing_and_duplicate_sections() -> None:
    """Validation rejects missing sections, duplicate sections, or fabricated empty chunks."""
    pages = _make_sample_pages()
    secs, _ = parse_bns_sections(pages, source_sha256="c" * 64)
    chunks, _ = chunk_bns_sections(secs)
    result = validate_bns_corpus(
        sections=secs,
        chunks=chunks,
        expected_source_sha256="c" * 64,
    )
    assert result["valid"] is False
    assert len(result["missing_sections"]) == 356

    # Check duplicate detection
    dup_res = validate_bns_corpus(
        sections=secs + [secs[0]],
        chunks=chunks,
        expected_source_sha256="c" * 64,
    )
    assert 1 in dup_res["duplicate_sections"]


def test_source_hash_mismatch_rejected(tmp_path: Path) -> None:
    """Pipeline must refuse extraction if the PDF hash differs from the Phase 9.1 manifest."""
    fake_pdf = tmp_path / "bns.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\nfake")
    bad_manifest = tmp_path / "manifest.json"
    bad_manifest.write_text(
        json.dumps({"artifacts": {"original_official_binary": {"sha256": "0" * 64}}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        verify_source_pdf_hash(fake_pdf, bad_manifest)


def test_persisted_bns_corpus_integrity_and_reproducibility() -> None:
    """Verify full generated 358-section / 20-chapter BNS corpus artifacts and manifest hashes."""
    assert CORPUS_DIR.exists(), "Run scripts/build_bns_corpus.py first"
    sections_path = CORPUS_DIR / "bns_sections.jsonl"
    chunks_path = CORPUS_DIR / "bns_chunks.jsonl"
    manifest_path = CORPUS_DIR / "bns_extraction_manifest.json"
    warnings_path = CORPUS_DIR / "bns_extraction_warnings.json"

    for artifact in (sections_path, chunks_path, manifest_path, warnings_path):
        assert artifact.exists(), f"Missing artifact: {artifact}"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_sha = verify_source_pdf_hash(BNS_PDF, SOURCE_MANIFEST)
    assert manifest["source_sha256"] == source_sha
    assert manifest["gazette_identifier"] == BNS_GAZETTE_IDENTIFIER
    assert manifest["source_file"] == BNS_SOURCE_FILE
    assert manifest["source_version"] == BNS_SOURCE_VERSION

    sec_records = [
        json.loads(ln)
        for ln in sections_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]
    chk_records = [
        json.loads(ln)
        for ln in chunks_path.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]

    assert len(sec_records) == 358
    assert [int(s["section_number"]) for s in sec_records] == list(range(1, 359))
    assert all(s["section_title"] for s in sec_records)
    assert len({c["chunk_id"] for c in chk_records}) == len(chk_records)
    assert all(REQUIRED_CHUNK_FIELDS.issubset(c.keys()) for c in chk_records)

    # Verify SHA-256 hashes recorded in extraction manifest match actual persisted files
    assert (
        compute_bytes_sha256(sections_path.read_bytes())
        == manifest["output_hashes_sha256"]["bns_sections.jsonl"]
    )
    assert (
        compute_bytes_sha256(chunks_path.read_bytes())
        == manifest["output_hashes_sha256"]["bns_chunks.jsonl"]
    )
    assert (
        compute_bytes_sha256(warnings_path.read_bytes())
        == manifest["output_hashes_sha256"]["bns_extraction_warnings.json"]
    )
    assert manifest["validation"]["valid"] is True
    assert manifest["validation"]["reproducible"] is True
    assert len(sec_records[1]["subsection_numbers"]) == 39


def test_header_footer_and_krutidev_removal_via_mock_pdf(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Coordinate extractor removes running Gazette headers, KrutiDev Page-1 text, and underscores."""
    from app.rag.chunking.bns import pdf_extractor

    class _FakePage:
        def __init__(self, runs: list[tuple[float, float, str]]) -> None:
            self._runs = runs

        def extract_text(self, visitor_text=None):
            if visitor_text:
                for x, y, txt in self._runs:
                    visitor_text(txt, [1.0, 0.0, 0.0, 1.0, 0.0, 0.0], [1.0, 0.0, 0.0, 1.0, x, y], {}, 10.0)
            return ""

    class _FakeReader:
        def __init__(self, _path: str) -> None:
            self.pages = [
                _FakePage([
                    (200.0, 590.0, "vlk/kkj.k"),
                    (200.0, 580.0, "xxxGIDHxxx"),
                    (260.0, 285.0, "THE BHARATIYA NYAYA SANHITA, 2023"),
                    (260.0, 163.0, "CHAPTER I"),
                    (260.0, 145.0, "PRELIMINARY"),
                    (141.6, 127.0, "1. Short text body."),
                    (485.5, 127.0, "Short title."),
                    (200.0, 770.0, "THE GAZETTE OF INDIA EXTRAORDINARY"),
                    (0.0, -6.0, "________________________________________"),
                ]),
                _FakePage([
                    (290.0, 770.0, "2"),
                    (141.6, 750.0, "(2) Continuation line."),
                    (200.0, 212.0, "DIWAKAR SINGH,"),
                ]),
            ]

    monkeypatch.setattr(pdf_extractor.pypdf, "PdfReader", _FakeReader)
    pages, warnings = extract_bns_pdf_pages(tmp_path / "dummy.pdf")
    assert len(pages) == 2
    p1_texts = [ln.text for ln in pages[0].body_lines]
    assert "vlk/kkj.k" not in " ".join(p1_texts)
    assert "THE GAZETTE OF INDIA EXTRAORDINARY" not in " ".join(p1_texts)
    assert p1_texts == ["CHAPTER I", "PRELIMINARY", "1. Short text body."]
    assert [ln.text for ln in pages[0].outer_margin_lines] == ["Short title."]
    assert any(w.code == "PAGE1_ENACTING_PREAMBLE_SKIPPED" for w in warnings)
    assert [ln.text for ln in pages[1].body_lines] == ["(2) Continuation line."]


def test_missing_marginal_title_and_orphan_lines_recorded_as_warnings() -> None:
    """Missing marginal titles stay None (never fabricated) and orphan lines emit warnings."""
    pages = [
        ExtractedBnsPage(
            page_number=1,
            body_lines=[
                PositionedLine(y=300.0, x_min=117.6, text="Stray orphan text before chapter"),
                PositionedLine(y=260.0, x_min=260.0, text="CHAPTER I"),
                PositionedLine(y=240.0, x_min=260.0, text="PRELIMINARY"),
                PositionedLine(y=210.0, x_min=141.6, text="1. Enacted wording without heading."),
            ],
            outer_margin_lines=[],
        )
    ]
    sections, warnings = parse_bns_sections(pages, source_sha256="d" * 64)
    assert len(sections) == 1
    assert sections[0].section_title is None
    assert any(w.code == "ORPHAN_LINE_OUTSIDE_SECTION" for w in warnings)
    assert any(w.code == "MISSING_SECTION_TITLE" for w in warnings)
