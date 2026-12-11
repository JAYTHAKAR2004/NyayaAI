"""Coordinate-aware PDF extractor for BNS 2023 official Gazette PDF.

Uses `pypdf`'s `visitor_text` matrix callbacks to cleanly separate:
- Running Gazette headers/footers (`THE GAZETTE OF INDIA EXTRAORDINARY`, underscore rules)
- Page-1 KrutiDev bilingual masthead lines and Page-102 closing Government Press imprint
- Outer side-margin section headings (left margin on even pages, right margin on odd pages)
- Inner side-margin statutory Act citations (e.g. `45 of 1860.`)
- Main body column lines (`110.0 <= x <= 480.0`)
"""

from __future__ import annotations

import re
from pathlib import Path

import pypdf

from app.rag.chunking.bns.models import (
    BnsExtractionWarning,
    ExtractedBnsPage,
    PositionedLine,
)

BODY_X_MIN = 110.0
BODY_X_MAX = 480.0
VALID_Y_MIN = 10.0
VALID_Y_MAX = 760.0
PAGE1_MASTHEAD_Y_CUTOFF = 295.0
PAGE102_FOOTER_Y_CUTOFF = 265.0
LINE_Y_TOLERANCE = 2.5

KRUTIDEV_PATTERNS = (
    "vlk/kkj.k",
    "xxxGIDHxxx",
    "xxxGIDExxx",
    "izkf/kdkj",
    "jftLVªh",
    "Hkkx",
)

ROMAN_CHAPTER_SPACES_RE = re.compile(r"^CHAPTER\s+([IVXLC]+)\b(.*)$")


def _group_runs_into_lines(
    runs: list[tuple[float, float, str]],
    y_tol: float = LINE_Y_TOLERANCE,
) -> list[PositionedLine]:
    """Group PDF text fragments sharing a baseline Y-band and sort left-to-right."""
    if not runs:
        return []

    buckets: list[list[object]] = []
    for x, y, text in sorted(runs, key=lambda item: (-item[1], item[0])):
        if not buckets or abs(float(buckets[-1][0]) - y) > y_tol:
            buckets.append([y, [(x, text)]])
        else:
            bucket_items = buckets[-1][1]
            assert isinstance(bucket_items, list)
            bucket_items.append((x, text))

    lines: list[PositionedLine] = []
    for bucket_y, items in buckets:
        assert isinstance(items, list)
        items.sort(key=lambda pair: pair[0])
        joined = "".join(fragment for _, fragment in items)
        normalized = " ".join(joined.split())
        if not normalized:
            continue
        lines.append(
            PositionedLine(
                y=round(float(bucket_y), 2),
                x_min=round(min(px for px, _ in items), 2),
                text=normalized,
            )
        )
    return lines


def normalize_chapter_heading_text(raw_text: str) -> tuple[str, bool]:
    """Normalize known PDF kerning/spacing artifacts in Chapter headings.

    Returns `(normalized_text, was_modified)`.
    """
    raw_stripped = raw_text.strip()
    cleaned = " ".join(raw_stripped.split())

    # Fix source PDF kerning gap in Chapter VIII ("NAV Y" -> "NAVY")
    cleaned = re.sub(r"\bNAV\s+Y\b", "NAVY", cleaned)
    # Normalize "CHAPTER  X" etc. to single space
    m = ROMAN_CHAPTER_SPACES_RE.match(cleaned)
    if m:
        suffix = f" {m.group(2).strip()}" if m.group(2).strip() else ""
        cleaned = f"CHAPTER {m.group(1)}{suffix}"

    return cleaned, cleaned != raw_stripped


def extract_bns_pdf_pages(
    pdf_path: Path,
) -> tuple[list[ExtractedBnsPage], list[BnsExtractionWarning]]:
    """Extract coordinate-separated body and side-margin lines from all 102 PDF pages."""
    reader = pypdf.PdfReader(str(pdf_path))
    pages: list[ExtractedBnsPage] = []
    warnings: list[BnsExtractionWarning] = []

    for pnum, page in enumerate(reader.pages, start=1):
        body_runs: list[tuple[float, float, str]] = []
        outer_margin_runs: list[tuple[float, float, str]] = []
        inner_margin_runs: list[tuple[float, float, str]] = []
        stripped_headers = 0
        stripped_krutidev = 0

        def visitor(
            text: str,
            cm: list[float],
            tm: list[float],
            font_dict: object,
            font_size: float,
        ) -> None:
            nonlocal stripped_headers, stripped_krutidev
            if not text or not text.strip():
                return

            # Apply CTM transform cleanly when present
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]

            # Exclude running Gazette top headers and off-page underscore ghosts
            if y < VALID_Y_MIN or y > VALID_Y_MAX:
                stripped_headers += 1
                return

            # Exclude Page-1 bilingual Gazette banner above enactment body
            if pnum == 1 and y > PAGE1_MASTHEAD_Y_CUTOFF:
                if any(pat in text for pat in KRUTIDEV_PATTERNS):
                    stripped_krutidev += 1
                else:
                    stripped_headers += 1
                return

            # Exclude Page-102 closing Government Press / Controller signature imprint
            if pnum == len(reader.pages) and y < PAGE102_FOOTER_Y_CUTOFF:
                stripped_headers += 1
                return

            if BODY_X_MIN <= x <= BODY_X_MAX:
                body_runs.append((x, y, text))
            else:
                is_outer = (x < BODY_X_MIN) if (pnum % 2 == 0) else (x > BODY_X_MAX)
                if is_outer:
                    outer_margin_runs.append((x, y, text))
                else:
                    inner_margin_runs.append((x, y, text))

        page.extract_text(visitor_text=visitor)

        body_lines = _group_runs_into_lines(body_runs)
        outer_lines = _group_runs_into_lines(outer_margin_runs)
        inner_lines = _group_runs_into_lines(inner_margin_runs)

        # Strip Page-1 enacting preamble lines before "CHAPTER I" while logging provenance
        if pnum == 1:
            filtered_body: list[PositionedLine] = []
            seen_chapter_1 = False
            masthead_skipped: list[str] = []
            for ln in body_lines:
                if not seen_chapter_1:
                    if ln.text.startswith("CHAPTER I"):
                        seen_chapter_1 = True
                        filtered_body.append(ln)
                    else:
                        masthead_skipped.append(ln.text)
                else:
                    filtered_body.append(ln)
            if masthead_skipped:
                warnings.append(
                    BnsExtractionWarning(
                        code="PAGE1_ENACTING_PREAMBLE_SKIPPED",
                        severity="info",
                        page_number=1,
                        section_number=None,
                        message=(
                            "Excluded Page 1 Gazette banner/enacting formula before CHAPTER I "
                            f"({stripped_krutidev} KrutiDev banner fragments)."
                        ),
                        raw_excerpt=" | ".join(masthead_skipped[:4]),
                    )
                )
            body_lines = filtered_body

        pages.append(
            ExtractedBnsPage(
                page_number=pnum,
                body_lines=body_lines,
                outer_margin_lines=outer_lines,
                inner_margin_citations=inner_lines,
                stripped_header_lines=stripped_headers,
                stripped_krutidev_lines=stripped_krutidev,
            )
        )

    return pages, warnings
