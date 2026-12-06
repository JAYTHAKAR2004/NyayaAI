"""Structural audit tool for the Indian Constitution PDF.

Scans every page of `backend/data/legal_docs/constitution.pdf` using `pypdf`,
classifies document regions, separates body text from page footnotes, extracts
constitutional hierarchy (Parts, Chapters, Articles, Schedules, Appendices)
without mutating or ingesting into ChromaDB, and writes machine-readable audit
artifacts (including a manual-review CSV) to `backend/reports/constitution_audit/`.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pypdf import PdfReader

logger = logging.getLogger("audit_constitution")

# ---------------------------------------------------------------------------
# Reference Knowledge & Validation Tables (Separately Maintained)
# ---------------------------------------------------------------------------

KNOWN_OMITTED_OR_REPEALED_ARTICLES: dict[str, dict[str, str]] = {
    "2A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Thirty-sixth Amendment) Act, 1975, s. 5 (w.e.f. 26-4-1975)",
    },
    "31": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-fourth Amendment) Act, 1978, s. 6 (w.e.f. 20-6-1979)",
    },
    "31D": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-third Amendment) Act, 1977, s. 2 (w.e.f. 13-4-1978)",
    },
    "32A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-third Amendment) Act, 1977, s. 3 (w.e.f. 13-4-1978)",
    },
    "131A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-third Amendment) Act, 1977, s. 4 (w.e.f. 13-4-1978)",
    },
    "144A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-third Amendment) Act, 1977, s. 5 (w.e.f. 13-4-1978)",
    },
    "226A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-third Amendment) Act, 1977, s. 7 (w.e.f. 13-4-1978)",
    },
    "228A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-third Amendment) Act, 1977, s. 9 (w.e.f. 13-4-1978)",
    },
    "232": {
        "status": "omitted",
        "basis": "Substituted (with Arts. 230-231) by Constitution (Seventh Amendment) Act, 1956, s. 16",
    },
    "238": {
        "status": "omitted",
        "basis": "Omitted (entire Part VII omitted) by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956); no standalone Article 238 heading appears in the PDF",
    },
    "242": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "257A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-fourth Amendment) Act, 1978, s. 33 (w.e.f. 20-6-1979)",
    },
    "259": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "268A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (One Hundred and First Amendment) Act, 2016, s. 7 (w.e.f. 16-9-2016)",
    },
    "272": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Eightieth Amendment) Act, 2000, s. 4 (w.e.f. 9-6-2000)",
    },
    "278": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "291": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Twenty-sixth Amendment) Act, 1971, s. 2 (w.e.f. 28-12-1971)",
    },
    "306": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "314": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Twenty-eighth Amendment) Act, 1972, s. 3 (w.e.f. 29-8-1972)",
    },
    "329A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Forty-fourth Amendment) Act, 1978, s. 36 (w.e.f. 20-6-1979)",
    },
    "359A": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Sixty-third Amendment) Act, 1989, s. 3 (w.e.f. 6-1-1990)",
    },
    "362": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Twenty-sixth Amendment) Act, 1971, s. 2 (w.e.f. 28-12-1971)",
    },
    "379": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "380": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "381": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "382": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "383": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "384": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "385": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "386": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "387": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "388": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "389": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "390": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
    "391": {
        "status": "omitted",
        "basis": "Omitted by Constitution (Seventh Amendment) Act, 1956, s. 29 and Sch. (w.e.f. 1-11-1956)",
    },
}

EXPECTED_PART_ARTICLE_RANGES: dict[str, tuple[int, int]] = {
    "I": (1, 4),
    "II": (5, 11),
    "III": (12, 35),
    "IV": (36, 51),
    "IVA": (51, 51),
    "V": (52, 151),
    "VI": (152, 237),
    "VII": (238, 238),
    "VIII": (239, 242),
    "IX": (243, 243),
    "IXA": (243, 243),
    "IXB": (243, 243),
    "X": (244, 244),
    "XI": (245, 263),
    "XII": (264, 300),
    "XIII": (301, 307),
    "XIV": (308, 323),
    "XIVA": (323, 323),
    "XV": (324, 329),
    "XVI": (330, 342),
    "XVII": (343, 351),
    "XVIII": (352, 360),
    "XIX": (361, 367),
    "XX": (368, 368),
    "XXI": (369, 392),
    "XXII": (393, 395),
}

# Manually verified cases from PDF inspection (keyed by (pdf_page_number, candidate_number))
VERIFIED_MANUAL_REVIEW_CASES: dict[tuple[int, str], dict[str, str]] = {
    (49, "31D"): {
        "verification_status": "verified_accepted",
        "expected_status": "omitted",
        "expected_origin": "inserted",
        "expected_footnote_marker": "7",
        "note": (
            "Verified against PDF p.49: prefix '731D' has footnote marker 7; "
            "Art. 31D omitted by Constitution (Forty-third Amendment) Act, 1977, s. 2."
        ),
    },
    (50, "32A"): {
        "verification_status": "verified_accepted",
        "expected_status": "omitted",
        "expected_origin": "inserted",
        "expected_footnote_marker": "1",
        "note": (
            "Verified against PDF p.50: prefix '132A' has footnote marker 1; "
            "Art. 32A omitted by Constitution (Forty-third Amendment) Act, 1977, s. 3."
        ),
    },
    (184, "268A"): {
        "verification_status": "verified_accepted",
        "expected_status": "omitted",
        "expected_origin": "inserted",
        "expected_footnote_marker": "4",
        "note": (
            "Verified against PDF p.184: prefix '4268A' has footnote marker 4; "
            "Art. 268A omitted by Constitution (One Hundred and First Amendment) Act, 2016, s. 7."
        ),
    },
    (219, "329A"): {
        "verification_status": "verified_accepted",
        "expected_status": "omitted",
        "expected_origin": "inserted",
        "expected_footnote_marker": "3",
        "note": (
            "Verified against PDF p.219: prefix '3329A' has footnote marker 3; "
            "Art. 329A omitted by Constitution (Forty-fourth Amendment) Act, 1978, s. 36."
        ),
    },
    (221, "330A"): {
        "verification_status": "verified_accepted",
        "expected_status": "active",
        "expected_origin": "inserted",
        "expected_footnote_marker": "1",
        "note": (
            "Verified against PDF p.221: prefix '1[330A' has footnote marker 1; "
            "uses ASCII '.-' delimiter; active Art. 330A inserted by 106th Amendment Act, 2023."
        ),
    },
    (248, "359A"): {
        "verification_status": "verified_accepted",
        "expected_status": "omitted",
        "expected_origin": "inserted",
        "expected_footnote_marker": "3",
        "note": (
            "Verified against PDF p.248: prefix '3359A' has footnote marker 3; "
            "Art. 359A omitted by Constitution (Sixty-third Amendment) Act, 1989, s. 3."
        ),
    },
    (88, "3"): {
        "verification_status": "verified_rejected",
        "note": (
            "Verified against PDF p.88: '3. The first proviso was omitted by s. 2, ibid.' "
            "is a footnote explaining the omitted proviso to Article 124, not an Article."
        ),
    },
    (187, "4"): {
        "verification_status": "verified_rejected",
        "note": (
            "Verified against PDF p.187: '4. (w.e.f. 9-6-2000).' is a continuation line "
            "of the amendment footnote for omitted Article 272, not an Article."
        ),
    },
}

# ---------------------------------------------------------------------------
# Constants & Regex Patterns
# ---------------------------------------------------------------------------

SCHEDULE_ORDINALS: list[tuple[str, str]] = [
    ("FIRST", "I"),
    ("SECOND", "II"),
    ("THIRD", "III"),
    ("FOURTH", "IV"),
    ("FIFTH", "V"),
    ("SIXTH", "VI"),
    ("SEVENTH", "VII"),
    ("EIGHTH", "VIII"),
    ("NINTH", "IX"),
    ("TENTH", "X"),
    ("ELEVENTH", "XI"),
    ("TWELFTH", "XII"),
]
ORDINAL_TO_ROMAN = dict(SCHEDULE_ORDINALS)

RUNNING_HEADER_MAIN_RE = re.compile(
    r"^\s*(?:(\d{1,3})\s+)?THE CONSTITUTION OF INDIA\s*$"
)
RUNNING_HEADER_SUB_RE = re.compile(
    r"^\s*\((?:Part\s+[IVX]+[A-Z]?\.?|First|Second|Third|Fourth|Fifth|Sixth|"
    r"Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth|Appendix)[^)]*\)\s*$",
    re.IGNORECASE,
)
STANDALONE_PAGE_NUM_RE = re.compile(
    r"^\s*(?:\(([ivxlcdm]+)\)|(\d{1,3}))\s*$", re.IGNORECASE
)

PART_HEADING_RE = re.compile(
    r"^\s*(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[|[\*†]+\s*)?"
    r"PART\s+([IVX]+[A-Z]?)\b(.*)$"
)
CHAPTER_HEADING_RE = re.compile(
    r"^\s*(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[|[\*†]+\s*)?"
    r"CHAPTER\s+([IVX]+[A-Z]?)\.?[—–\-\s]*(.*)$"
)
SCHEDULE_HEADING_RE = re.compile(
    r"^\s*(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[|[\*†]+\s*)?"
    r"(FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|SEVENTH|EIGHTH|NINTH|TENTH|"
    r"ELEVENTH|TWELFTH)\s+SCHEDULE\b(.*)$"
)
APPENDIX_HEADING_RE = re.compile(
    r"^\s*(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[|[\*†]+\s*)?APPENDIX\s+([IVX]+)\b(.*)$"
)

# Footnote editorial indicators at the bottom of pages
FOOTNOTE_START_RE = re.compile(
    r"^\s*(?:(\d{1,2})\.|([\*†]+))\s+"
    r"(?:Subs\.|Ins\.|Omitted|Added|Rep\.|Repealed|Cl\.|Clause|Sub-clause|"
    r"Art\.|Article|The\s+words|Certain\s+words|Re-numbered|Amended|Original|"
    r"See\s+|Now\s+|Substituted|Inserted|Proviso|Explanation|Paragraph|Para\.|"
    r"Entry|Entries|Item|Heading|Part\s+|Chapter\s+|The\s+heading|For\s+|In\s+|"
    r"Section\s+|s\.|w\.e\.f\.|This\s+article|Came\s+into|Notification|"
    r"Read\s+with|Extended|Modified|Applicable|As\s+from|Schedule)",
    re.IGNORECASE,
)
FOOTNOTE_ARTICLE_LOOKALIKE_RE = re.compile(
    r"^\s*(?:\d{1,2}\.|[\*†]+)\s+.*?\b(?:art\.|article|articles)\s+"
    r"([1-9]\d{0,2}(?:-?[A-Z]{1,2})?)\b",
    re.IGNORECASE,
)

# Article heading candidates (line-start or inline after sentence punctuation)
# Allows up to 4 digits so glued footnote superscripts like 4268A. / 3329A. are caught
ARTICLE_CANDIDATE_RE = re.compile(
    r"(?:(?<=^)|(?<=[.!?\]”\"\)]))\s+"
    r"(?P<prefix>(?:(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[)+|[\*†]+)\s*)?"
    r"(?P<num>[1-9]\d{0,3}(?:-?[A-Z]{1,2})?)\.\s+"
    r"(?P<rest>[^\n]{2,})",
    re.MULTILINE,
)

ARTICLE_LINE_START_RE = re.compile(
    r"^(?P<prefix>(?:(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[)+|[\*†]+)\s*)?"
    r"(?P<num>[1-9]\d{0,3}(?:-?[A-Z]{1,2})?)\.\s+"
    r"(?P<rest>.+)$",
    re.MULTILINE,
)

# Heading title delimiter: em-dash, en-dash, or ASCII ".-" (e.g. Art. 330A)
HEADING_DELIMITER_RE = re.compile(r"\s*[—–]\s*|\.-(?=\s|$|\()")

# Explicit omission/repeal markers immediately following the heading delimiter
POST_DASH_OMITTED_RE = re.compile(
    r"^\s*(?:Omitted(?:\s+by)?\b|Articles?\s+[\d,\sand]+subs\.\s+by\b)",
    re.IGNORECASE,
)
POST_DASH_REPEALED_RE = re.compile(
    r"^\s*(?:Rep\.|Repealed)(?:\s+by)?\b",
    re.IGNORECASE,
)
POST_DASH_ONLY_ASTERISKS_RE = re.compile(
    r"^\s*(?:\d+\s*)?(?:\[\s*)?\*(?:\s*\*){2,}[\s*\].]*$"
)

EDITORIAL_TITLE_NOISE_RE = re.compile(
    r"^(?:Subs\.|Ins\.|Added|See\s+|Clause|Sub-clause|The\s+words|For\s+|"
    r"Omitted\s+by|Repealed\s+by|Rep\.\s+by)",
    re.IGNORECASE,
)

SCHEDULE_INTERNAL_RE = re.compile(
    r"^\s*(?:(?:\d+\s*\*?\s*\[)+|[\*†]\s*)?"
    r"(?:(?:PART|LIST)\s+[IVX0-9]+[A-Z]?\b.*|"
    r"[IVX]+\.\s+[A-Z][A-Z\s,]+|"
    r"TABLE\b.*|"
    r"Paragraph\s+\d+.*|\d+\.\s+[A-Z][^\n]{3,80}[—–\-])"
)

APPENDIX_INTERNAL_RE = re.compile(
    r"^\s*(?:(?:\d+\s*\*?\s*\[)+|[\*†]\s*)?"
    r"(?:THE\s+CONSTITUTION\s+\([^\n]+|DECLARATION\s+UNDER[^\n]+|"
    r"C\.O\.\s*\d+|PART\s+[IVX]+\b.*|\d+\.\s+Short\s+title[^\n]*)"
)


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------


@dataclass
class PageRecord:
    pdf_page_index: int
    pdf_page_number: int
    printed_page_number: str | None
    region: str
    char_count: int
    line_count: int
    running_header: str | None
    detected_part: str | None = None
    detected_chapter: str | None = None
    detected_articles: list[str] = field(default_factory=list)
    detected_schedule: str | None = None
    detected_appendix: str | None = None
    extraction_warnings: list[str] = field(default_factory=list)
    raw_text: str = ""
    body_text: str = ""
    footnote_text: str = ""
    footnotes: dict[str, str] = field(default_factory=dict)


@dataclass
class PartRecord:
    part_number: str
    title: str
    start_page: int
    end_page: int | None = None
    is_omitted: bool = False
    is_bracketed_inserted: bool = False
    chapters: list[str] = field(default_factory=list)
    articles: list[str] = field(default_factory=list)


@dataclass
class ChapterRecord:
    chapter_number: str
    title: str
    part_number: str | None
    start_page: int
    end_page: int | None = None
    articles: list[str] = field(default_factory=list)


@dataclass
class ArticleRecord:
    article_number: str
    base_number: int
    suffix: str
    title: str
    part_number: str | None
    chapter_number: str | None
    start_page: int
    end_page: int | None = None
    pages: list[int] = field(default_factory=list)
    provision_status: str = "active"  # active | omitted | repealed | uncertain
    editorial_origin: str = "original"  # original | inserted | substituted | uncertain
    is_omitted: bool = False
    is_repealed: bool = False
    is_omitted_or_repealed: bool = False
    is_inserted: bool = False
    is_substituted: bool = False
    footnote_marker: str | None = None
    has_leading_bracket: bool = False
    omission_evidence: str | None = None
    inline_detected: bool = False
    confidence: str = "high"  # high | medium | low
    uncertain_boundaries: bool = False
    uncertainty_reasons: list[str] = field(default_factory=list)
    parsing_notes: list[str] = field(default_factory=list)
    manual_review_status: str | None = None
    manual_review_note: str | None = None
    raw_heading: str = ""
    start_offset: int = 0


@dataclass
class ScheduleRecord:
    schedule_number: str
    ordinal: str
    referenced_articles: str | None
    start_page: int
    end_page: int | None = None
    internal_sections: list[str] = field(default_factory=list)


@dataclass
class AppendixRecord:
    appendix_number: str
    title: str
    start_page: int
    end_page: int | None = None
    internal_headings: list[str] = field(default_factory=list)


@dataclass
class ManualReviewCandidate:
    pdf_page_number: int
    candidate_number: str
    disposition: str  # verified_manual_review | accepted_uncertain | rejected_ambiguous | footnote_false_positive
    classification_reason: str
    confidence: str  # high | medium | low
    part_number: str | None
    raw_heading: str
    verification_status: str = "unverified"  # verified_accepted | verified_rejected | unverified
    verification_note: str = ""


# ---------------------------------------------------------------------------
# Extraction & Region Classification
# ---------------------------------------------------------------------------


def extract_pages(pdf_path: Path) -> list[PageRecord]:
    """Extract text and page-level extraction diagnostics from every PDF page."""
    if not pdf_path.exists():
        raise FileNotFoundError(f"Constitution PDF not found: {pdf_path}")

    reader = PdfReader(str(pdf_path))
    total_pages = len(reader.pages)
    logger.info("Opened %s (%d pages)", pdf_path, total_pages)

    pages: list[PageRecord] = []
    for idx, page in enumerate(reader.pages):
        pdf_page_num = idx + 1
        warnings: list[str] = []
        try:
            raw_text = page.extract_text() or ""
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.exception("Failed extracting page %d: %s", pdf_page_num, exc)
            raw_text = ""
            warnings.append(f"extraction_error:{type(exc).__name__}")

        stripped = raw_text.strip()
        char_count = len(stripped)
        lines = [line.rstrip() for line in raw_text.splitlines()]
        non_empty_lines = [line.strip() for line in lines if line.strip()]

        if char_count == 0:
            warnings.append("empty_text")
        elif char_count < 120:
            warnings.append(f"very_short_text:{char_count}_chars")

        replacement_chars = raw_text.count("\ufffd")
        if replacement_chars > 3:
            warnings.append(f"replacement_chars:{replacement_chars}")

        printed_page, running_header = _detect_running_header_and_printed_page(
            non_empty_lines
        )

        pages.append(
            PageRecord(
                pdf_page_index=idx,
                pdf_page_number=pdf_page_num,
                printed_page_number=printed_page,
                region="Other / Unclassified",
                char_count=char_count,
                line_count=len(non_empty_lines),
                running_header=running_header,
                extraction_warnings=warnings,
                raw_text=raw_text,
            )
        )

    return pages


def _detect_running_header_and_printed_page(
    non_empty_lines: list[str],
) -> tuple[str | None, str | None]:
    """Separate printed book page numbers and running headers from body lines."""
    if not non_empty_lines:
        return None, None

    printed_page: str | None = None
    header_parts: list[str] = []

    for line in non_empty_lines[:4]:
        m_main = RUNNING_HEADER_MAIN_RE.match(line)
        if m_main:
            if m_main.group(1):
                printed_page = m_main.group(1)
            header_parts.append(line)
            continue

        m_sub = RUNNING_HEADER_SUB_RE.match(line)
        if m_sub:
            header_parts.append(line)
            continue

        m_num = STANDALONE_PAGE_NUM_RE.match(line)
        if m_num and printed_page is None:
            printed_page = m_num.group(1) or m_num.group(2)

    running_header = " | ".join(header_parts) if header_parts else None
    return printed_page, running_header


def classify_pages(pages: list[PageRecord]) -> list[dict[str, Any]]:
    """Classify every PDF page into its primary document region."""
    current_region = "Other / Unclassified"

    for page in pages:
        lines = [line.strip() for line in page.raw_text.splitlines() if line.strip()]
        top_text = "\n".join(lines[:10])
        full_text = page.raw_text

        if page.pdf_page_number == 1 and (
            "भारत का संविधान" in full_text or "CONSTITUTION OF INDIA" in full_text
        ):
            page.region = "Cover"
            continue

        if re.search(r"(?m)^PREFACE\s*$", top_text):
            current_region = "Preface"
        elif re.search(r"(?m)^LIST OF ABBREVIATIONS USED\s*$", top_text):
            current_region = "Abbreviations"
        elif re.search(r"(?m)^CONTENTS\s*$", top_text):
            current_region = "Contents"
        elif re.search(r"(?m)^PREAMBLE\s*$", top_text):
            current_region = "Preamble"
        elif current_region in ("Preamble", "Contents") and re.search(
            r"(?m)^\s*PART\s+I\s*$", top_text
        ):
            current_region = "Main Constitution"
        elif current_region == "Main Constitution" and any(
            SCHEDULE_HEADING_RE.match(line) for line in lines[:8]
        ):
            current_region = "Schedules I–XII"
        elif current_region in ("Main Constitution", "Schedules I–XII") and any(
            APPENDIX_HEADING_RE.match(line) for line in lines[:6]
        ):
            current_region = "Appendices I–III"

        page.region = current_region

    regions: list[dict[str, Any]] = []
    for page in pages:
        if regions and regions[-1]["region"] == page.region:
            regions[-1]["end_page"] = page.pdf_page_number
            regions[-1]["page_count"] += 1
        else:
            regions.append(
                {
                    "region": page.region,
                    "start_page": page.pdf_page_number,
                    "end_page": page.pdf_page_number,
                    "page_count": 1,
                }
            )
    return regions


# ---------------------------------------------------------------------------
# Body vs. Footnote Separation & Footnote Parsing
# ---------------------------------------------------------------------------


def parse_page_footnotes(footnote_text: str) -> dict[str, str]:
    """Parse numbered/asterisked footnote text into a marker -> editorial note map."""
    if not footnote_text.strip():
        return {}

    footnotes: dict[str, str] = {}
    current_key: str | None = None
    buffer: list[str] = []

    for line in footnote_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m_start = re.match(r"^(?:(\d{1,2})\.|([\*†]+))\s+(.*)$", stripped)
        if m_start and (FOOTNOTE_START_RE.match(stripped) or m_start.group(2)):
            if current_key is not None and buffer:
                footnotes[current_key] = re.sub(r"\s+", " ", " ".join(buffer)).strip()
            current_key = m_start.group(1) or m_start.group(2)
            buffer = [m_start.group(3)]
        elif current_key is not None:
            buffer.append(stripped)

    if current_key is not None and buffer:
        footnotes[current_key] = re.sub(r"\s+", " ", " ".join(buffer)).strip()

    return footnotes


def split_body_and_footnotes(
    pages: list[PageRecord],
    review_candidates: list[ManualReviewCandidate],
) -> list[dict[str, Any]]:
    """Strip running headers for parsing and separate bottom footnote zones."""
    footnote_false_positives: list[dict[str, Any]] = []

    for page in pages:
        raw_lines = page.raw_text.splitlines()
        cleaned_lines: list[str] = []

        for idx, line in enumerate(raw_lines):
            s = line.strip()
            if idx < 5:
                if RUNNING_HEADER_MAIN_RE.match(s) or RUNNING_HEADER_SUB_RE.match(s):
                    continue
                if STANDALONE_PAGE_NUM_RE.match(s) and page.region in (
                    "Contents",
                    "Main Constitution",
                    "Schedules I–XII",
                    "Appendices I–III",
                ):
                    continue
            cleaned_lines.append(line.rstrip())

        footnote_start_idx = _find_footnote_block_start(cleaned_lines)
        if footnote_start_idx is not None:
            body_lines = cleaned_lines[:footnote_start_idx]
            foot_lines = cleaned_lines[footnote_start_idx:]
        else:
            body_lines = cleaned_lines
            foot_lines = []

        page.body_text = "\n".join(body_lines).strip()
        page.footnote_text = "\n".join(foot_lines).strip()
        page.footnotes = parse_page_footnotes(page.footnote_text)

        for fline in foot_lines:
            fstripped = fline.strip()
            if not fstripped:
                continue
            m_art = FOOTNOTE_ARTICLE_LOOKALIKE_RE.match(fstripped)
            m_num = re.match(r"^\s*(\d{1,3})\.\s+(.+)$", fstripped)
            if m_num or m_art:
                cand_num = m_num.group(1) if m_num else (m_art.group(1) if m_art else "")
                footnote_false_positives.append(
                    {
                        "pdf_page_number": page.pdf_page_number,
                        "candidate": fstripped[:160],
                        "reason": "Located inside page footnote zone",
                    }
                )
                if page.region == "Main Constitution":
                    review_candidates.append(
                        ManualReviewCandidate(
                            pdf_page_number=page.pdf_page_number,
                            candidate_number=cand_num,
                            disposition="footnote_false_positive",
                            classification_reason="Located inside page footnote zone",
                            confidence="high",
                            part_number=None,
                            raw_heading=fstripped[:160],
                        )
                    )

    return footnote_false_positives


def _find_footnote_block_start(lines: list[str]) -> int | None:
    """Locate the starting index of trailing footnotes at the bottom of a page."""
    if not lines:
        return None

    candidate_indices = [
        i
        for i, line in enumerate(lines)
        if FOOTNOTE_START_RE.match(line.strip())
        and not PART_HEADING_RE.match(line.strip())
        and not CHAPTER_HEADING_RE.match(line.strip())
    ]
    if not candidate_indices:
        return None

    first_fn = candidate_indices[-1]
    for idx in reversed(candidate_indices[:-1]):
        gap_lines = [ln.strip() for ln in lines[idx + 1 : first_fn] if ln.strip()]
        if len(gap_lines) <= 5 and not any(
            PART_HEADING_RE.match(g) or CHAPTER_HEADING_RE.match(g) for g in gap_lines
        ):
            first_fn = idx
        else:
            break

    non_empty_total = sum(1 for ln in lines if ln.strip())
    non_empty_before = sum(1 for ln in lines[:first_fn] if ln.strip())
    if non_empty_total > 10 and non_empty_before < max(2, int(non_empty_total * 0.3)):
        return None

    return first_fn


# ---------------------------------------------------------------------------
# Heading Detection, Omission Status & Editorial Origin Helpers
# ---------------------------------------------------------------------------


def _parse_article_key(article_num: str) -> tuple[int, str]:
    match = re.match(r"^(\d+)(-?[A-Z]*)$", article_num)
    if not match:
        return 0, ""
    return int(match.group(1)), match.group(2).lstrip("-")


def _extract_footnote_marker(prefix: str) -> tuple[str | None, bool]:
    """Separate editorial footnote marker digits/symbols from leading brackets."""
    has_bracket = "[" in prefix
    m_digit = re.search(r"(\d+)\s*(?:\[|$)", prefix)
    if m_digit:
        return m_digit.group(1), has_bracket
    m_sym = re.search(r"([\*†]+)", prefix)
    if m_sym:
        return m_sym.group(1), has_bracket
    return None, has_bracket


def _try_strip_glued_footnote_marker(
    art_num: str,
    last_base_num: int,
    rest: str,
    page_footnotes: dict[str, str],
    active_part: str | None,
) -> tuple[str, str | None, bool]:
    """Strip a single leading superscript digit only when PDF context corroborates it.

    Checks sequence continuity, expected Part article range, and either a matching
    footnote marker on the page or bracketed omitted-heading formatting.
    """
    base_num, _ = _parse_article_key(art_num)
    if (
        last_base_num < 10
        or (base_num <= 395 and base_num <= last_base_num + 40)
        or len(art_num) < 2
        or not art_num[0].isdigit()
    ):
        return art_num, None, False

    marker_digit = art_num[0]
    stripped_num = art_num[1:]
    s_base, _ = _parse_article_key(stripped_num)

    if not (1 <= s_base <= 395 and last_base_num <= s_base <= last_base_num + 10):
        return art_num, None, False

    if active_part in EXPECTED_PART_ARTICLE_RANGES:
        p_min, p_max = EXPECTED_PART_ARTICLE_RANGES[active_part]
        if not (p_min <= s_base <= p_max):
            return art_num, None, False

    has_corroboration = marker_digit in page_footnotes or rest.lstrip().startswith("[")
    if not has_corroboration:
        return art_num, None, False

    return stripped_num, marker_digit, True


def _parse_article_heading(
    text_after_num: str,
    next_lines: list[str],
) -> dict[str, Any]:
    """Parse an Article heading, validate delimiter structure, and classify status.

    Never searches arbitrary continuation text for "Omitted"; omission/repeal
    status is determined strictly from the text immediately following the
    heading delimiter.
    """
    lines_joined: list[str] = [text_after_num.strip()]
    for cont in next_lines[:2]:
        c_strip = cont.strip()
        if not c_strip:
            break
        if (
            PART_HEADING_RE.match(c_strip)
            or CHAPTER_HEADING_RE.match(c_strip)
            or ARTICLE_LINE_START_RE.match(c_strip)
        ):
            break
        lines_joined.append(c_strip)

    combined = " ".join(lines_joined)
    combined_norm = re.sub(r"\s+", " ", combined).strip()

    # Locate heading delimiter only within plausible heading span
    delim_match = HEADING_DELIMITER_RE.search(combined_norm)
    used_ascii_dash = False
    if delim_match:
        pre_delim = combined_norm[: delim_match.start()].strip()
        post_delim = combined_norm[delim_match.end() :].strip()
        used_ascii_dash = delim_match.group(0).startswith(".-")
    else:
        # Handle bracketed omission without standard dash (e.g. "[Title.]. Omitted by ...")
        m_no_dash_omit = re.match(
            r"^(\[[^\]]+\]\.?)\s*(Omitted\s+by\b.*|(?:Rep\.|Repealed)\s+by\b.*)$",
            combined_norm,
            re.IGNORECASE,
        )
        if m_no_dash_omit:
            pre_delim = m_no_dash_omit.group(1).strip()
            post_delim = m_no_dash_omit.group(2).strip()
        else:
            return {
                "valid": False,
                "reason": "no_heading_delimiter_in_header_window",
                "title": combined_norm[:100],
            }

    # Reject if pre-delimiter span is too long or already entered a numbered clause
    if len(pre_delim) > 220:
        return {
            "valid": False,
            "reason": f"title_too_long_before_delimiter:{len(pre_delim)}_chars",
            "title": pre_delim[:120],
        }
    if re.search(r"\(\d+\)|;\s*\([a-z]\)", pre_delim):
        return {
            "valid": False,
            "reason": "clause_marker_before_delimiter",
            "title": pre_delim[:120],
        }

    # Verify heading starts with an uppercase title or bracketed omitted title
    clean_start = pre_delim.lstrip("[1234567890*† ")
    if clean_start and clean_start[0].islower():
        return {
            "valid": False,
            "reason": "lowercase_fragment_before_delimiter",
            "title": pre_delim[:120],
        }

    # Determine omission / repeal strictly from immediate post-delimiter text
    is_omitted = False
    is_repealed = False
    omission_evidence: str | None = None

    if POST_DASH_REPEALED_RE.match(post_delim):
        is_repealed = True
        omission_evidence = post_delim[:160]
    elif POST_DASH_OMITTED_RE.match(post_delim):
        is_omitted = True
        omission_evidence = post_delim[:160]
    elif POST_DASH_ONLY_ASTERISKS_RE.match(post_delim):
        is_omitted = True
        omission_evidence = post_delim[:120]

    # Clean trailing period inside bracketed omitted titles like "[Compulsory acquisition...]."
    title = pre_delim.strip()
    if title.endswith("."):
        title = title[:-1].strip()

    return {
        "valid": True,
        "title": title,
        "is_omitted": is_omitted,
        "is_repealed": is_repealed,
        "omission_evidence": omission_evidence,
        "used_ascii_dash": used_ascii_dash,
        "reason": "valid_heading",
    }


def _classify_editorial_origin(
    base_number: int,
    suffix: str,
    footnote_marker: str | None,
    has_leading_bracket: bool,
    page_footnotes: dict[str, str],
) -> tuple[str, bool, bool]:
    """Distinguish original, inserted, and substituted provisions using footnotes and suffixes."""
    fn_text = page_footnotes.get(footnote_marker, "") if footnote_marker else ""
    fn_lower = fn_text.lower()

    is_inserted = False
    is_substituted = False

    if suffix:
        is_inserted = True

    if fn_text:
        if re.search(r"(?:\bins\.|\binserted\b|\badded\b)", fn_lower):
            is_inserted = True
        if re.search(r"(?:\bsubs\.|\bsubstituted\b)", fn_lower):
            is_substituted = True
            # Only treat as inserted if it also has a suffix (e.g., inserted then later substituted)
            if not suffix:
                is_inserted = False

    if is_inserted and not is_substituted:
        origin = "inserted"
    elif is_substituted:
        origin = "substituted"
    elif is_inserted:
        origin = "inserted"
    elif has_leading_bracket or footnote_marker:
        # Base article with bracket/marker whose footnote wrapped or is ambiguous
        origin = "original" if base_number <= 395 and not suffix else "uncertain"
    else:
        origin = "original"

    return origin, is_inserted, is_substituted


def _is_substantive_preceding_text(preceding_text: str) -> bool:
    """Return True if text preceding an Article heading on a page looks like spillover body text."""
    stripped = preceding_text.strip()
    if not stripped:
        return False

    remaining_lines: list[str] = []
    for line in stripped.splitlines():
        s = line.strip()
        if not s:
            continue
        if (
            PART_HEADING_RE.match(s)
            or CHAPTER_HEADING_RE.match(s)
            or RUNNING_HEADER_MAIN_RE.match(s)
            or RUNNING_HEADER_SUB_RE.match(s)
            or STANDALONE_PAGE_NUM_RE.match(s)
        ):
            continue
        # Short title-cased sub-headings (e.g., "General", "Right to Equality", "The Executive")
        if len(s) <= 70 and not s.endswith((".", ";", ":", "—", "–")) and "(" not in s:
            words = s.lstrip("1234567890[* ").split()
            if len(words) <= 9 and words and words[0][0].isupper():
                continue
        remaining_lines.append(s)

    return bool(remaining_lines)


# ---------------------------------------------------------------------------
# Hierarchy Extraction (Main Constitution — Reading Order)
# ---------------------------------------------------------------------------


def extract_main_constitution_hierarchy(
    pages: list[PageRecord],
    footnote_false_positives: list[dict[str, Any]],
    review_candidates: list[ManualReviewCandidate],
) -> tuple[list[PartRecord], list[ChapterRecord], list[ArticleRecord]]:
    """Extract Parts, Chapters, and Articles in exact page reading order."""
    main_pages = [p for p in pages if p.region == "Main Constitution"]
    if not main_pages:
        return [], [], []

    parts: list[PartRecord] = []
    chapters: list[ChapterRecord] = []
    articles: list[ArticleRecord] = []

    active_part: PartRecord | None = None
    active_chapter: ChapterRecord | None = None
    last_base_num = 0

    for page in main_pages:
        body = page.body_text
        lines = body.splitlines()
        page_num = page.pdf_page_number

        # Compute line offsets so Parts, Chapters, and Articles process in exact reading order
        line_offsets: list[int] = []
        cursor = 0
        for ln in lines:
            line_offsets.append(cursor)
            cursor += len(ln) + 1

        events: list[tuple[int, int, dict[str, Any]]] = []

        # 1. Part & Chapter events
        for idx, line in enumerate(lines):
            stripped_ln = line.strip()
            offset = line_offsets[idx]

            m_part = PART_HEADING_RE.match(stripped_ln)
            if m_part:
                events.append(
                    (
                        offset,
                        0,
                        {"kind": "part", "idx": idx, "match": m_part, "line": stripped_ln},
                    )
                )

            m_chap = CHAPTER_HEADING_RE.match(stripped_ln)
            if m_chap:
                events.append(
                    (
                        offset,
                        1,
                        {"kind": "chapter", "idx": idx, "match": m_chap, "line": stripped_ln},
                    )
                )

        # 2. Article candidate events (line-start + inline)
        seen_positions: set[int] = set()
        for match in ARTICLE_LINE_START_RE.finditer(body):
            pos = match.start()
            seen_positions.add(pos)
            line_end = body.find("\n", pos)
            after_lines = body[line_end + 1 :].splitlines() if line_end != -1 else []
            events.append(
                (
                    pos,
                    2,
                    {
                        "kind": "article",
                        "offset": pos,
                        "prefix": match.group("prefix") or "",
                        "num": match.group("num"),
                        "rest": match.group("rest"),
                        "is_inline": False,
                        "after_lines": after_lines,
                    },
                )
            )

        for match in ARTICLE_CANDIDATE_RE.finditer(body):
            token_start = (
                match.start("prefix") if match.group("prefix") else match.start("num")
            )
            if token_start in seen_positions or any(
                abs(token_start - p) < 4 for p in seen_positions
            ):
                continue
            seen_positions.add(token_start)
            line_end = body.find("\n", token_start)
            after_lines = (
                body[line_end + 1 :].splitlines() if line_end != -1 else []
            )
            events.append(
                (
                    token_start,
                    2,
                    {
                        "kind": "article",
                        "offset": token_start,
                        "prefix": match.group("prefix") or "",
                        "num": match.group("num"),
                        "rest": match.group("rest"),
                        "is_inline": True,
                        "after_lines": after_lines,
                    },
                )
            )

        events.sort(key=lambda item: (item[0], item[1]))

        first_part_on_page: str | None = None
        first_chap_on_page: str | None = None

        for _, _, ev in events:
            kind = ev["kind"]

            if kind == "part":
                idx = ev["idx"]
                m_part = ev["match"]
                part_num = m_part.group(1)
                title_lines: list[str] = []
                for look in lines[idx + 1 : idx + 5]:
                    ls = look.strip()
                    if not ls:
                        continue
                    if (
                        CHAPTER_HEADING_RE.match(ls)
                        or ARTICLE_LINE_START_RE.match(ls)
                        or re.match(r"^\d+\.\s", ls)
                    ):
                        break
                    if ls.isupper() or ls.startswith("[") or ls.startswith("1["):
                        title_lines.append(ls)
                    elif not title_lines and ls.endswith("."):
                        # Skip stray wrapped word (e.g. "India." before Part XXII heading)
                        continue
                    else:
                        break
                part_title = re.sub(r"\s+", " ", " ".join(title_lines)).strip()
                is_omitted_part = "Omitted" in page.footnote_text and part_num == "VII"
                is_bracketed = "[" in ev["line"] or ev["line"].startswith("1[")

                if active_part is not None:
                    active_part.end_page = max(active_part.start_page, page_num - 1)
                if active_chapter is not None:
                    active_chapter.end_page = max(
                        active_chapter.start_page, page_num - 1
                    )
                    active_chapter = None

                new_part = PartRecord(
                    part_number=part_num,
                    title=part_title or f"Part {part_num}",
                    start_page=page_num,
                    is_omitted=is_omitted_part,
                    is_bracketed_inserted=is_bracketed,
                )
                parts.append(new_part)
                active_part = new_part
                if first_part_on_page is None:
                    first_part_on_page = part_num

            elif kind == "chapter":
                idx = ev["idx"]
                m_chap = ev["match"]
                chap_num = m_chap.group(1)
                chap_title = m_chap.group(2).strip()
                if idx + 1 < len(lines):
                    nxt = lines[idx + 1].strip()
                    if (
                        nxt
                        and (nxt.isupper() or nxt.endswith("]"))
                        and not ARTICLE_LINE_START_RE.match(nxt)
                        and not CHAPTER_HEADING_RE.match(nxt)
                    ):
                        chap_title = f"{chap_title} {nxt}".strip()

                if active_chapter is not None:
                    active_chapter.end_page = max(
                        active_chapter.start_page, page_num - 1
                    )

                new_chap = ChapterRecord(
                    chapter_number=chap_num,
                    title=re.sub(r"\s+", " ", chap_title),
                    part_number=active_part.part_number if active_part else None,
                    start_page=page_num,
                )
                chapters.append(new_chap)
                active_chapter = new_chap
                if active_part is not None and chap_num not in active_part.chapters:
                    active_part.chapters.append(chap_num)
                if first_chap_on_page is None:
                    first_chap_on_page = chap_num

            elif kind == "article":
                prefix: str = ev["prefix"]
                art_num: str = ev["num"]
                rest: str = ev["rest"]
                is_inline: bool = ev["is_inline"]
                after_lines: list[str] = ev["after_lines"]
                raw_cand = f"{prefix}{art_num}. {rest[:140]}".strip()

                base_num, suffix = _parse_article_key(art_num)
                current_part_num = active_part.part_number if active_part else None
                art_num, glued_marker, glued_superscript = _try_strip_glued_footnote_marker(
                    art_num=art_num,
                    last_base_num=last_base_num,
                    rest=rest,
                    page_footnotes=page.footnotes,
                    active_part=current_part_num,
                )
                if glued_superscript and glued_marker:
                    prefix = f"{prefix}{glued_marker}"
                    base_num, suffix = _parse_article_key(art_num)

                if base_num < 1 or base_num > 395:
                    review_candidates.append(
                        ManualReviewCandidate(
                            pdf_page_number=page_num,
                            candidate_number=art_num,
                            disposition="rejected_ambiguous",
                            classification_reason=f"base_number_out_of_range:{base_num}",
                            confidence="low",
                            part_number=active_part.part_number if active_part else None,
                            raw_heading=raw_cand,
                        )
                    )
                    continue

                if EDITORIAL_TITLE_NOISE_RE.match(rest.strip()):
                    footnote_false_positives.append(
                        {
                            "pdf_page_number": page_num,
                            "candidate": raw_cand,
                            "reason": "Editorial note phrase matched numbered pattern",
                        }
                    )
                    review_candidates.append(
                        ManualReviewCandidate(
                            pdf_page_number=page_num,
                            candidate_number=art_num,
                            disposition="footnote_false_positive",
                            classification_reason="Editorial note phrase matched numbered pattern",
                            confidence="high",
                            part_number=active_part.part_number if active_part else None,
                            raw_heading=raw_cand,
                        )
                    )
                    continue

                parsed = _parse_article_heading(rest, after_lines)
                if not parsed["valid"]:
                    verified_entry = VERIFIED_MANUAL_REVIEW_CASES.get((page_num, art_num))
                    if (
                        verified_entry
                        and verified_entry["verification_status"] == "verified_rejected"
                    ):
                        review_candidates.append(
                            ManualReviewCandidate(
                                pdf_page_number=page_num,
                                candidate_number=art_num,
                                disposition="verified_manual_review",
                                classification_reason=parsed["reason"],
                                confidence="high",
                                part_number=current_part_num,
                                raw_heading=raw_cand,
                                verification_status="verified_rejected",
                                verification_note=verified_entry["note"],
                            )
                        )
                    elif not (last_base_num >= 10 and base_num < last_base_num - 5):
                        # Only log plausible close-to-sequence candidates for review
                        review_candidates.append(
                            ManualReviewCandidate(
                                pdf_page_number=page_num,
                                candidate_number=art_num,
                                disposition="rejected_ambiguous",
                                classification_reason=parsed["reason"],
                                confidence="low",
                                part_number=current_part_num,
                                raw_heading=raw_cand,
                            )
                        )
                    continue

                # Guard against numbered clauses/paragraphs (e.g. "1. ...", "2. ...")
                if last_base_num >= 10 and base_num < last_base_num - 5:
                    footnote_false_positives.append(
                        {
                            "pdf_page_number": page_num,
                            "candidate": raw_cand,
                            "reason": (
                                f"Out-of-sequence numbered item ({base_num}) after "
                                f"Article {last_base_num}"
                            ),
                        }
                    )
                    verified_entry = VERIFIED_MANUAL_REVIEW_CASES.get((page_num, art_num))
                    if (
                        verified_entry
                        and verified_entry["verification_status"] == "verified_rejected"
                    ):
                        review_candidates.append(
                            ManualReviewCandidate(
                                pdf_page_number=page_num,
                                candidate_number=art_num,
                                disposition="verified_manual_review",
                                classification_reason=(
                                    f"out_of_sequence_numbered_clause_after_art_{last_base_num}"
                                ),
                                confidence="high",
                                part_number=current_part_num,
                                raw_heading=raw_cand,
                                verification_status="verified_rejected",
                                verification_note=verified_entry["note"],
                            )
                        )
                    else:
                        review_candidates.append(
                            ManualReviewCandidate(
                                pdf_page_number=page_num,
                                candidate_number=art_num,
                                disposition="rejected_ambiguous",
                                classification_reason=(
                                    f"out_of_sequence_numbered_clause_after_art_{last_base_num}"
                                ),
                                confidence="medium",
                                part_number=current_part_num,
                                raw_heading=raw_cand,
                            )
                        )
                    continue

                fn_marker, has_bracket = _extract_footnote_marker(prefix)
                origin, is_inserted, is_substituted = _classify_editorial_origin(
                    base_number=base_num,
                    suffix=suffix,
                    footnote_marker=fn_marker,
                    has_leading_bracket=has_bracket,
                    page_footnotes=page.footnotes,
                )

                is_omitted = bool(parsed["is_omitted"])
                is_repealed = bool(parsed["is_repealed"])
                if is_repealed:
                    prov_status = "repealed"
                elif is_omitted:
                    prov_status = "omitted"
                else:
                    prov_status = "active"

                parsing_notes: list[str] = []
                uncertainty_reasons: list[str] = []
                if is_inline:
                    parsing_notes.append("inline_article_heading")
                    uncertainty_reasons.append("inline_article_heading")
                if glued_superscript:
                    parsing_notes.append("glued_footnote_superscript_stripped")
                    uncertainty_reasons.append("glued_footnote_superscript_stripped")
                if parsed.get("used_ascii_dash"):
                    parsing_notes.append("ascii_dot_hyphen_delimiter")
                    uncertainty_reasons.append("ascii_dot_hyphen_delimiter")
                if base_num > last_base_num + 20 and last_base_num > 0:
                    uncertainty_reasons.append(
                        f"large_article_jump_from_{last_base_num}_to_{base_num}"
                    )

                if current_part_num in EXPECTED_PART_ARTICLE_RANGES:
                    p_min, p_max = EXPECTED_PART_ARTICLE_RANGES[current_part_num]
                    if not (p_min <= base_num <= p_max):
                        uncertainty_reasons.append(
                            f"impossible_part_association:Part_{current_part_num}_expects_{p_min}-{p_max}"
                        )

                verified_entry = VERIFIED_MANUAL_REVIEW_CASES.get((page_num, art_num))
                manual_review_status: str | None = None
                manual_review_note: str | None = None

                if (
                    verified_entry
                    and verified_entry["verification_status"] == "verified_accepted"
                ):
                    if prov_status != verified_entry["expected_status"]:
                        raise ValueError(
                            f"Verified Article {art_num} on p.{page_num} expected status "
                            f"{verified_entry['expected_status']} but parsed {prov_status}"
                        )
                    manual_review_status = "verified_manual_review"
                    manual_review_note = verified_entry["note"]
                    # Clear uncertainty only for verified structural edge cases unless impossible part/jump
                    uncertainty_reasons = [
                        r
                        for r in uncertainty_reasons
                        if r.startswith("impossible_part") or r.startswith("large_article")
                    ]

                confidence = (
                    "low"
                    if any(
                        r.startswith("impossible_part") or r.startswith("large_article")
                        for r in uncertainty_reasons
                    )
                    else ("medium" if uncertainty_reasons else "high")
                )

                art_record = ArticleRecord(
                    article_number=art_num,
                    base_number=base_num,
                    suffix=suffix,
                    title=parsed["title"],
                    part_number=current_part_num,
                    chapter_number=(
                        active_chapter.chapter_number if active_chapter else None
                    ),
                    start_page=page_num,
                    pages=[page_num],
                    provision_status=prov_status,
                    editorial_origin=origin,
                    is_omitted=is_omitted,
                    is_repealed=is_repealed,
                    is_omitted_or_repealed=is_omitted or is_repealed,
                    is_inserted=is_inserted,
                    is_substituted=is_substituted,
                    footnote_marker=fn_marker,
                    has_leading_bracket=has_bracket,
                    omission_evidence=parsed["omission_evidence"],
                    inline_detected=is_inline,
                    confidence=confidence,
                    uncertain_boundaries=bool(uncertainty_reasons),
                    uncertainty_reasons=uncertainty_reasons,
                    parsing_notes=parsing_notes,
                    manual_review_status=manual_review_status,
                    manual_review_note=manual_review_note,
                    raw_heading=raw_cand,
                    start_offset=ev["offset"],
                )
                articles.append(art_record)
                last_base_num = max(last_base_num, base_num)

                if manual_review_status == "verified_manual_review":
                    review_candidates.append(
                        ManualReviewCandidate(
                            pdf_page_number=page_num,
                            candidate_number=art_num,
                            disposition="verified_manual_review",
                            classification_reason="; ".join(parsing_notes) or "verified_edge_case",
                            confidence=confidence,
                            part_number=current_part_num,
                            raw_heading=raw_cand,
                            verification_status="verified_accepted",
                            verification_note=manual_review_note or "",
                        )
                    )
                elif uncertainty_reasons:
                    review_candidates.append(
                        ManualReviewCandidate(
                            pdf_page_number=page_num,
                            candidate_number=art_num,
                            disposition="accepted_uncertain",
                            classification_reason="; ".join(uncertainty_reasons),
                            confidence=confidence,
                            part_number=current_part_num,
                            raw_heading=raw_cand,
                        )
                    )

                page.detected_articles.append(art_num)
                if active_part is not None and art_num not in active_part.articles:
                    active_part.articles.append(art_num)
                if (
                    active_chapter is not None
                    and art_num not in active_chapter.articles
                ):
                    active_chapter.articles.append(art_num)

        page.detected_part = first_part_on_page or (
            active_part.part_number if active_part else None
        )
        page.detected_chapter = first_chap_on_page or (
            active_chapter.chapter_number if active_chapter else None
        )

    # Finalize end_page for Parts, Chapters, and Articles
    last_main_page = main_pages[-1].pdf_page_number
    if active_part is not None and active_part.end_page is None:
        active_part.end_page = last_main_page
    if active_chapter is not None and active_chapter.end_page is None:
        active_chapter.end_page = last_main_page

    page_map = {p.pdf_page_number: p for p in main_pages}

    for idx, art in enumerate(articles):
        if idx + 1 < len(articles):
            nxt = articles[idx + 1]
            if nxt.start_page == art.start_page:
                art.end_page = art.start_page
            elif nxt.start_page > art.start_page:
                preceding = page_map[nxt.start_page].body_text[: nxt.start_offset]
                if _is_substantive_preceding_text(preceding):
                    art.end_page = nxt.start_page
                else:
                    art.end_page = nxt.start_page - 1
            else:
                art.end_page = art.start_page
                art.uncertain_boundaries = True
                art.uncertainty_reasons.append("non_monotonic_page_order")
        else:
            art.end_page = last_main_page

        art.pages = list(range(art.start_page, (art.end_page or art.start_page) + 1))

        if (art.end_page - art.start_page) > 10:
            art.uncertain_boundaries = True
            art.uncertainty_reasons.append(
                f"unusually_long_page_span:{art.start_page}-{art.end_page}"
            )
            art.confidence = "medium" if art.confidence == "high" else art.confidence

    for art in articles:
        for pno in art.pages:
            if pno in page_map and art.article_number not in page_map[pno].detected_articles:
                page_map[pno].detected_articles.append(art.article_number)

    return parts, chapters, articles


# ---------------------------------------------------------------------------
# Schedules & Appendices Extraction
# ---------------------------------------------------------------------------


def extract_schedules(pages: list[PageRecord]) -> list[ScheduleRecord]:
    """Extract Schedules I–XII and internal section headings."""
    sched_pages = [p for p in pages if p.region == "Schedules I–XII"]
    if not sched_pages:
        return []

    schedules: list[ScheduleRecord] = []
    active_sched: ScheduleRecord | None = None

    for page in sched_pages:
        lines = [line.strip() for line in page.body_text.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            m_sched = SCHEDULE_HEADING_RE.match(line)
            if m_sched:
                ordinal = m_sched.group(1).upper()
                roman = ORDINAL_TO_ROMAN.get(ordinal, ordinal)
                ref_articles: str | None = None
                if idx + 1 < len(lines) and "Article" in lines[idx + 1]:
                    ref_articles = lines[idx + 1]

                if active_sched is not None:
                    active_sched.end_page = max(
                        active_sched.start_page, page.pdf_page_number - 1
                    )

                active_sched = ScheduleRecord(
                    schedule_number=roman,
                    ordinal=ordinal,
                    referenced_articles=ref_articles,
                    start_page=page.pdf_page_number,
                )
                schedules.append(active_sched)
                continue

            if active_sched is not None and SCHEDULE_INTERNAL_RE.match(line):
                cleaned = re.sub(r"\s+", " ", line)[:120]
                if cleaned not in active_sched.internal_sections:
                    active_sched.internal_sections.append(cleaned)

        if active_sched is not None:
            page.detected_schedule = f"Schedule {active_sched.schedule_number}"

    if active_sched is not None and active_sched.end_page is None:
        active_sched.end_page = sched_pages[-1].pdf_page_number

    return schedules


def extract_appendices(pages: list[PageRecord]) -> list[AppendixRecord]:
    """Extract Appendices I–III and internal headings."""
    app_pages = [p for p in pages if p.region == "Appendices I–III"]
    if not app_pages:
        return []

    appendices: list[AppendixRecord] = []
    active_app: AppendixRecord | None = None

    for page in app_pages:
        lines = [line.strip() for line in page.body_text.splitlines() if line.strip()]
        for idx, line in enumerate(lines):
            m_app = APPENDIX_HEADING_RE.match(line)
            if m_app:
                app_num = m_app.group(1)
                title_lines: list[str] = []
                for look in lines[idx + 1 : idx + 4]:
                    if STANDALONE_PAGE_NUM_RE.match(look):
                        continue
                    title_lines.append(look)
                    if ")" in look or "201" in look or "C.O." in look:
                        break
                title = re.sub(r"\s+", " ", " ".join(title_lines)).strip()

                if active_app is not None:
                    active_app.end_page = max(
                        active_app.start_page, page.pdf_page_number - 1
                    )

                active_app = AppendixRecord(
                    appendix_number=app_num,
                    title=title or f"Appendix {app_num}",
                    start_page=page.pdf_page_number,
                )
                appendices.append(active_app)
                continue

            if active_app is not None and APPENDIX_INTERNAL_RE.match(line):
                cleaned = re.sub(r"\s+", " ", line)[:120]
                if cleaned not in active_app.internal_headings:
                    active_app.internal_headings.append(cleaned)

        if active_app is not None:
            page.detected_appendix = f"Appendix {active_app.appendix_number}"

    if active_app is not None and active_app.end_page is None:
        active_app.end_page = app_pages[-1].pdf_page_number

    return appendices


# ---------------------------------------------------------------------------
# Validation & Reporting
# ---------------------------------------------------------------------------


def run_validations(
    pages: list[PageRecord],
    parts: list[PartRecord],
    chapters: list[ChapterRecord],
    articles: list[ArticleRecord],
    schedules: list[ScheduleRecord],
    appendices: list[AppendixRecord],
    footnote_false_positives: list[dict[str, Any]],
    review_candidates: list[ManualReviewCandidate],
) -> dict[str, Any]:
    """Validate structural completeness, sequence, Part alignment, and editorial accuracy."""
    article_counts = Counter(a.article_number for a in articles)
    duplicate_articles = {
        art: [a.start_page for a in articles if a.article_number == art]
        for art, count in article_counts.items()
        if count > 1
    }

    for art in articles:
        if art.article_number in duplicate_articles:
            art.uncertain_boundaries = True
            art.confidence = "low"
            art.uncertainty_reasons.append(
                f"duplicate_detection_on_pages:{duplicate_articles[art.article_number]}"
            )

    # Sequence & Part-association checks
    sequence_anomalies: list[dict[str, Any]] = []
    impossible_part_associations: list[dict[str, Any]] = []
    prev_base = 0
    for art in articles:
        if art.base_number < prev_base:
            sequence_anomalies.append(
                {
                    "article_number": art.article_number,
                    "start_page": art.start_page,
                    "previous_base_number": prev_base,
                }
            )
        prev_base = art.base_number

        if art.part_number in EXPECTED_PART_ARTICLE_RANGES:
            p_min, p_max = EXPECTED_PART_ARTICLE_RANGES[art.part_number]
            if not (p_min <= art.base_number <= p_max):
                impossible_part_associations.append(
                    {
                        "article_number": art.article_number,
                        "detected_part": art.part_number,
                        "expected_range": f"{p_min}-{p_max}",
                        "start_page": art.start_page,
                    }
                )

    detected_map = {a.article_number: a for a in articles}
    detected_base_numbers = {a.base_number for a in articles}
    missing_base_numbers = [
        num for num in range(1, 396) if num not in detected_base_numbers
    ]

    expected_active_not_detected = [
        num for num in missing_base_numbers if str(num) not in KNOWN_OMITTED_OR_REPEALED_ARTICLES
    ]
    known_omitted_absent_from_pdf = [
        {
            "article_number": str(num),
            **KNOWN_OMITTED_OR_REPEALED_ARTICLES[str(num)],
        }
        for num in missing_base_numbers
        if str(num) in KNOWN_OMITTED_OR_REPEALED_ARTICLES
    ]

    omitted_detected = [a.article_number for a in articles if a.is_omitted]
    repealed_detected = [a.article_number for a in articles if a.is_repealed]
    inserted_articles = [a.article_number for a in articles if a.is_inserted]
    substituted_articles = [a.article_number for a in articles if a.is_substituted]
    active_articles = [a.article_number for a in articles if a.provision_status == "active"]

    # Compare detected omission status against reference list
    unexpected_omitted = [
        a.article_number
        for a in articles
        if a.is_omitted_or_repealed and a.article_number not in KNOWN_OMITTED_OR_REPEALED_ARTICLES
    ]
    known_omitted_marked_active = [
        num
        for num in KNOWN_OMITTED_OR_REPEALED_ARTICLES
        if num in detected_map and not detected_map[num].is_omitted_or_repealed
    ]

    uncertain_articles = [
        {
            "article_number": a.article_number,
            "start_page": a.start_page,
            "end_page": a.end_page,
            "confidence": a.confidence,
            "reasons": a.uncertainty_reasons,
        }
        for a in articles
        if a.uncertain_boundaries
    ]

    unclassified_pages = [
        p.pdf_page_number for p in pages if p.region == "Other / Unclassified"
    ]
    pages_with_warnings = [
        {
            "pdf_page_number": p.pdf_page_number,
            "region": p.region,
            "warnings": p.extraction_warnings,
        }
        for p in pages
        if p.extraction_warnings
    ]

    verified_accepted_cands = [
        {
            "article_number": c.candidate_number,
            "pdf_page_number": c.pdf_page_number,
            "classification_reason": c.classification_reason,
            "verification_note": c.verification_note,
        }
        for c in review_candidates
        if c.disposition == "verified_manual_review"
        and c.verification_status == "verified_accepted"
    ]
    verified_rejected_cands = [
        {
            "candidate_number": c.candidate_number,
            "pdf_page_number": c.pdf_page_number,
            "classification_reason": c.classification_reason,
            "verification_note": c.verification_note,
            "raw_heading": c.raw_heading,
        }
        for c in review_candidates
        if c.disposition == "verified_manual_review"
        and c.verification_status == "verified_rejected"
    ]
    unverified_rejected_count = sum(
        1 for c in review_candidates if c.disposition == "rejected_ambiguous"
    )
    footnote_review_count = sum(
        1 for c in review_candidates if c.disposition == "footnote_false_positive"
    )

    return {
        "total_pages_processed": len(pages),
        "unclassified_pages": unclassified_pages,
        "pages_with_extraction_warnings": pages_with_warnings,
        "parts_detected_count": len(parts),
        "chapters_detected_count": len(chapters),
        "total_article_detections": len(articles),
        "unique_articles_detected": len(article_counts),
        "active_articles_count": len(active_articles),
        "omitted_articles_detected": omitted_detected,
        "repealed_articles_detected": repealed_detected,
        "inserted_articles_detected": inserted_articles,
        "substituted_original_articles_detected": substituted_articles,
        "known_omitted_articles_absent_from_pdf": known_omitted_absent_from_pdf,
        "expected_active_articles_not_detected": expected_active_not_detected,
        "unexpected_omitted_detections": unexpected_omitted,
        "known_omitted_marked_active": known_omitted_marked_active,
        "duplicate_article_detections": duplicate_articles,
        "sequence_anomalies": sequence_anomalies,
        "impossible_part_associations": impossible_part_associations,
        "uncertain_boundary_articles": uncertain_articles,
        "unverified_uncertain_articles_count": len(uncertain_articles),
        "verified_manual_review_accepted_count": len(verified_accepted_cands),
        "verified_manual_review_rejected_count": len(verified_rejected_cands),
        "verified_manual_review_accepted": verified_accepted_cands,
        "verified_manual_review_rejected": verified_rejected_cands,
        "unverified_rejected_ambiguous_count": unverified_rejected_count,
        "footnote_review_candidates_count": footnote_review_count,
        "manual_review_candidates_count": len(review_candidates),
        "rejected_ambiguous_candidates_count": unverified_rejected_count,
        "schedules_detected_count": len(schedules),
        "appendices_detected_count": len(appendices),
        "potential_footnote_false_positives_count": len(footnote_false_positives),
    }


def write_outputs(
    output_dir: Path,
    pdf_path: Path,
    pages: list[PageRecord],
    regions: list[dict[str, Any]],
    parts: list[PartRecord],
    chapters: list[ChapterRecord],
    articles: list[ArticleRecord],
    schedules: list[ScheduleRecord],
    appendices: list[AppendixRecord],
    review_candidates: list[ManualReviewCandidate],
    validation: dict[str, Any],
) -> None:
    """Write all five audit artifacts to `output_dir`."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. page_inventory.csv
    csv_path = output_dir / "page_inventory.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "pdf_page_index",
                "pdf_page_number",
                "printed_page_number",
                "classification",
                "detected_part",
                "detected_chapter",
                "detected_articles",
                "detected_schedule",
                "detected_appendix",
                "char_count",
                "extraction_warnings",
            ]
        )
        for p in pages:
            writer.writerow(
                [
                    p.pdf_page_index,
                    p.pdf_page_number,
                    p.printed_page_number or "",
                    p.region,
                    p.detected_part or "",
                    p.detected_chapter or "",
                    "; ".join(p.detected_articles),
                    p.detected_schedule or "",
                    p.detected_appendix or "",
                    p.char_count,
                    "; ".join(p.extraction_warnings),
                ]
            )

    # 2. manual_review_candidates.csv
    review_csv_path = output_dir / "manual_review_candidates.csv"
    with review_csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "pdf_page_number",
                "candidate_number",
                "disposition",
                "verification_status",
                "classification_reason",
                "confidence",
                "part_number",
                "raw_heading",
                "verification_note",
            ]
        )
        for cand in review_candidates:
            writer.writerow(
                [
                    cand.pdf_page_number,
                    cand.candidate_number,
                    cand.disposition,
                    cand.verification_status,
                    cand.classification_reason,
                    cand.confidence,
                    cand.part_number or "",
                    cand.raw_heading,
                    cand.verification_note,
                ]
            )

    # 3. page_text.jsonl
    jsonl_path = output_dir / "page_text.jsonl"
    with jsonl_path.open("w", encoding="utf-8") as f:
        for p in pages:
            record = {
                "pdf_page_index": p.pdf_page_index,
                "pdf_page_number": p.pdf_page_number,
                "printed_page_number": p.printed_page_number,
                "classification": p.region,
                "running_header": p.running_header,
                "char_count": p.char_count,
                "extraction_warnings": p.extraction_warnings,
                "text": p.raw_text,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    # 4. constitution_structure.json
    structure_payload = {
        "metadata": {
            "source_pdf": str(pdf_path),
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "total_pages": len(pages),
        },
        "regions": regions,
        "parts": [asdict(pt) for pt in parts],
        "chapters": [asdict(ch) for ch in chapters],
        "articles": [
            {k: v for k, v in asdict(ar).items() if k != "start_offset"}
            for ar in articles
        ],
        "schedules": [asdict(sc) for sc in schedules],
        "appendices": [asdict(ap) for ap in appendices],
        "known_omitted_or_repealed_reference": KNOWN_OMITTED_OR_REPEALED_ARTICLES,
        "validation": validation,
    }
    json_path = output_dir / "constitution_structure.json"
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(structure_payload, f, indent=2, ensure_ascii=False)

    # 5. constitution_structure_report.md
    report_path = output_dir / "constitution_structure_report.md"
    report_md = _build_markdown_report(
        pdf_path=pdf_path,
        regions=regions,
        parts=parts,
        chapters=chapters,
        articles=articles,
        schedules=schedules,
        appendices=appendices,
        review_candidates=review_candidates,
        validation=validation,
    )
    report_path.write_text(report_md, encoding="utf-8")

    logger.info("Audit artifacts written to %s", output_dir)


def _build_markdown_report(
    pdf_path: Path,
    regions: list[dict[str, Any]],
    parts: list[PartRecord],
    chapters: list[ChapterRecord],
    articles: list[ArticleRecord],
    schedules: list[ScheduleRecord],
    appendices: list[AppendixRecord],
    review_candidates: list[ManualReviewCandidate],
    validation: dict[str, Any],
) -> str:
    lines: list[str] = [
        "# Indian Constitution PDF Structural Audit Report",
        "",
        f"- **Source PDF:** `{pdf_path}`",
        f"- **Total PDF Pages Processed:** {validation['total_pages_processed']}",
        f"- **Parts Detected:** {validation['parts_detected_count']}",
        f"- **Chapters Detected:** {validation['chapters_detected_count']}",
        f"- **Unique Articles Detected:** {validation['unique_articles_detected']} "
        f"(Total detections: {validation['total_article_detections']})",
        f"- **Active Articles:** {validation['active_articles_count']}",
        f"- **Omitted Articles Detected:** {len(validation['omitted_articles_detected'])}",
        f"- **Repealed Articles Detected:** {len(validation['repealed_articles_detected'])}",
        f"- **Inserted Articles Detected:** {len(validation['inserted_articles_detected'])}",
        f"- **Substituted Original Articles Detected:** {len(validation['substituted_original_articles_detected'])}",
        f"- **Schedules Detected:** {validation['schedules_detected_count']}",
        f"- **Appendices Detected:** {validation['appendices_detected_count']}",
        f"- **Unclassified Pages:** {len(validation['unclassified_pages'])}",
        "",
        "> **Validation Caveat:** Absence of duplicate Article numbers does not by itself guarantee 100% extraction accuracy. Inspect `manual_review_candidates.csv` and the validation findings below to verify uncertain headings, page boundaries, and editorial statuses.",
        "",
        "---",
        "",
        "## 1. Document Regions",
        "",
        "| Region | PDF Start Page | PDF End Page | Page Count |",
        "| :--- | ---: | ---: | ---: |",
    ]
    for r in regions:
        lines.append(
            f"| {r['region']} | {r['start_page']} | {r['end_page']} | {r['page_count']} |"
        )

    lines.extend(
        [
            "",
            "## 2. Constitutional Parts (I–XXII)",
            "",
            "| Part | Title | PDF Pages | Omitted | Chapters | Articles Count |",
            "| :--- | :--- | :--- | :---: | :--- | ---: |",
        ]
    )
    for pt in parts:
        ch_str = ", ".join(pt.chapters) if pt.chapters else "—"
        lines.append(
            f"| Part {pt.part_number} | {pt.title} | {pt.start_page}–{pt.end_page} | "
            f"{'Yes' if pt.is_omitted else 'No'} | {ch_str} | {len(pt.articles)} |"
        )

    lines.extend(
        [
            "",
            "## 3. Schedules (I–XII)",
            "",
            "| Schedule | Referenced Articles | PDF Pages | Internal Sections Detected |",
            "| :--- | :--- | :--- | ---: |",
        ]
    )
    for sc in schedules:
        lines.append(
            f"| {sc.ordinal.title()} Schedule ({sc.schedule_number}) | "
            f"{sc.referenced_articles or '—'} | {sc.start_page}–{sc.end_page} | "
            f"{len(sc.internal_sections)} |"
        )

    lines.extend(
        [
            "",
            "## 4. Appendices (I–III)",
            "",
            "| Appendix | Title | PDF Pages | Internal Headings |",
            "| :--- | :--- | :--- | ---: |",
        ]
    )
    for ap in appendices:
        lines.append(
            f"| Appendix {ap.appendix_number} | {ap.title} | "
            f"{ap.start_page}–{ap.end_page} | {len(ap.internal_headings)} |"
        )

    lines.extend(
        [
            "",
            "## 5. Missing, Omitted, Inserted & Substituted Breakdown",
            "",
            f"- **Expected Active Base Articles (1–395) Not Detected:** "
            f"{validation['expected_active_articles_not_detected'] or 'None'}",
            f"- **Known Omitted Base Articles Absent From PDF (no standalone heading):** "
            f"{', '.join(x['article_number'] for x in validation['known_omitted_articles_absent_from_pdf']) or 'None'}",
            f"- **Omitted Articles Detected in PDF ({len(validation['omitted_articles_detected'])}):** "
            f"{', '.join(validation['omitted_articles_detected']) or 'None'}",
            f"- **Repealed Articles Detected in PDF ({len(validation['repealed_articles_detected'])}):** "
            f"{', '.join(validation['repealed_articles_detected']) or 'None'}",
            f"- **Inserted Articles Detected ({len(validation['inserted_articles_detected'])}):** "
            f"{', '.join(validation['inserted_articles_detected']) or 'None'}",
            f"- **Substituted Original Articles Detected ({len(validation['substituted_original_articles_detected'])}):** "
            f"{', '.join(validation['substituted_original_articles_detected']) or 'None'}",
            "",
            "## 6. Validation & Manual-Review Findings",
            "",
            f"- **Unexpected Omitted Detections (not in reference list):** "
            f"{validation['unexpected_omitted_detections'] or 'None'}",
            f"- **Known Omitted Articles Marked Active:** "
            f"{validation['known_omitted_marked_active'] or 'None'}",
            f"- **Duplicate Article Detections:** "
            f"{json.dumps(validation['duplicate_article_detections']) if validation['duplicate_article_detections'] else 'None'}",
            f"- **Sequence Anomalies:** "
            f"{json.dumps(validation['sequence_anomalies']) if validation['sequence_anomalies'] else 'None'}",
            f"- **Impossible Part Associations:** "
            f"{json.dumps(validation['impossible_part_associations']) if validation['impossible_part_associations'] else 'None'}",
            f"- **Uncertain Detections / Boundaries ({len(validation['uncertain_boundary_articles'])}):**",
        ]
    )
    if validation["uncertain_boundary_articles"]:
        for ua in validation["uncertain_boundary_articles"]:
            lines.append(
                f"  - Article `{ua['article_number']}` (PDF pages {ua['start_page']}–{ua['end_page']}, "
                f"confidence={ua['confidence']}): {', '.join(ua['reasons'])}"
            )
    else:
        lines.append("  - None")

    lines.append(
        f"- **Verified Manual-Review Accepted Articles ({validation['verified_manual_review_accepted_count']}):**"
    )
    for va in validation["verified_manual_review_accepted"]:
        lines.append(
            f"  - Article `{va['article_number']}` (PDF page {va['pdf_page_number']}, "
            f"{va['classification_reason']}): {va['verification_note']}"
        )

    lines.append(
        f"- **Verified Manual-Review Rejected Candidates ({validation['verified_manual_review_rejected_count']}):**"
    )
    for vr in validation["verified_manual_review_rejected"]:
        lines.append(
            f"  - PDF Page {vr['pdf_page_number']} (candidate `{vr['candidate_number']}`): "
            f"{vr['verification_note']}"
        )

    rejected = [c for c in review_candidates if c.disposition == "rejected_ambiguous"]
    lines.append(f"- **Unverified Rejected Ambiguous Candidates:** {len(rejected)}")
    for cand in rejected[:15]:
        lines.append(
            f"  - PDF Page {cand.pdf_page_number} (`{cand.candidate_number}`, "
            f"{cand.classification_reason}): `{cand.raw_heading[:110]}`"
        )

    lines.append(
        f"- **Footnote-Zone Review Candidates (Main Constitution):** "
        f"{validation['footnote_review_candidates_count']} "
        f"(All regions footnote-zone lines: {validation['potential_footnote_false_positives_count']})"
    )
    lines.append(
        f"- **Total Rows in `manual_review_candidates.csv`:** {len(review_candidates)}"
    )
    lines.extend(
        [
            "",
            f"- **Total Chapters Extracted:** {len(chapters)}",
            f"- **Total Article Entries Extracted:** {len(articles)}",
        ]
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI Entry Point
# ---------------------------------------------------------------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Structural audit tool for the Indian Constitution PDF."
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        default=Path("data/legal_docs/constitution.pdf"),
        help="Path to constitution.pdf (default: data/legal_docs/constitution.pdf)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/constitution_audit"),
        help="Output directory for audit reports (default: reports/constitution_audit)",
    )
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args()

    try:
        review_candidates: list[ManualReviewCandidate] = []
        pages = extract_pages(args.pdf)
        regions = classify_pages(pages)
        footnote_fps = split_body_and_footnotes(pages, review_candidates)
        parts, chapters, articles = extract_main_constitution_hierarchy(
            pages, footnote_fps, review_candidates
        )
        schedules = extract_schedules(pages)
        appendices = extract_appendices(pages)
        validation = run_validations(
            pages=pages,
            parts=parts,
            chapters=chapters,
            articles=articles,
            schedules=schedules,
            appendices=appendices,
            footnote_false_positives=footnote_fps,
            review_candidates=review_candidates,
        )
        write_outputs(
            output_dir=args.output_dir,
            pdf_path=args.pdf,
            pages=pages,
            regions=regions,
            parts=parts,
            chapters=chapters,
            articles=articles,
            schedules=schedules,
            appendices=appendices,
            review_candidates=review_candidates,
            validation=validation,
        )
    except Exception as exc:
        logger.error("Constitution structural audit failed: %s", exc)
        return 1

    logger.info(
        "Audit complete: %d pages | %d parts | %d chapters | %d unique articles "
        "(active=%d, omitted=%d, inserted=%d, substituted=%d) | missing expected active: %s",
        validation["total_pages_processed"],
        validation["parts_detected_count"],
        validation["chapters_detected_count"],
        validation["unique_articles_detected"],
        validation["active_articles_count"],
        len(validation["omitted_articles_detected"]),
        len(validation["inserted_articles_detected"]),
        len(validation["substituted_original_articles_detected"]),
        validation["expected_active_articles_not_detected"],
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
