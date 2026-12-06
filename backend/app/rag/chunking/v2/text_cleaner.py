"""Page cleaning, header/footnote separation, and inline marker extraction."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .models import AmendmentNote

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
    r"PART\s+(?:[IVX]+[A-Z]?|[A-F])\b(.*)$"
)
CHAPTER_HEADING_RE = re.compile(
    r"^\s*(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[|[\*†]+\s*)?"
    r"CHAPTER\s+([IVX]+[A-Z]?)\.?[—–\-\s]*(.*)$"
)

FOOTNOTE_START_RE = re.compile(
    r"^\s*(?:"
    r"(?:(\d{1,2})\.|(\d{1,2})(?=\s+(?:Subs?\.|Ins\.|Omitted|Added|Rep\.)))\s+"
    r"(?:Subs?\.|Ins\.|Omitted|Added|Rep\.|Repealed|Cls?\.|Clause|Sub-clause|"
    r"Arts?\.?|Articles?|"
    r"The\s+(?:words?|first|second|third|fourth|proviso|clause|sub-clause|sub-clauses|"
    r"article|articles|explanation|paragraph|entry|entries|item|items|"
    r"brackets|figures|letters|heading)\b|"
    r"Certain\s+words|Re-numbered|Amended|Original|"
    r"See\s+|Now\s+|Substituted|Inserted|Proviso|Explanation|"
    r"(?:First|Second|Third)\s+proviso|"
    r"Paragraph\s+\d+[A-Z]{0,3}\s+(?:has\s+been\b|was\b|omitted\b|ins\.|subs?\.|renumbered\b|substituted\b|inserted\b|added\b|repealed\b)|"
    r"Para\.|"
    r"(?:\*{1,2}\s*)?Entr(?:y|ies)\b|Item|Heading|Part\s+|Chapter\s+|For\s+|"
    r"In\s+(?:its\s+application|relation\s+to|article|clause|sub-clause|paragraph|sub-paragraph|entry|item|exercise\s+of\s+the\s+powers)\b|"
    r"Section\s+|s\.|w\.e\.f\.|This\s+article|Came\s+into|Notification|"
    r"Read\s+with|Extended|Modified|Applicable|As\s+from|"
    r"(?:(?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth)\s+)?Schedule\b|"
    r"\(w\.e\.f\.|Act,\s+\d{4}|Ibid\.)"
    r"|([\*†]+)\s+(?=[A-Za-z“\"'])"
    r")",
    re.IGNORECASE,
)

# Inline editorial footnote markers inside legal text: 1[, 2[, 3*[, 1***, 2***, *
INLINE_MARKER_RE = re.compile(
    r"(?<!\w)(?:(?P<digit_bracket>\d{1,2})(?=\*?\[)|"
    r"(?P<digit_stars>\d{1,2})(?=\*{3})|"
    r"(?P<sym>[\*]{1,2})(?=\d*\[|\s+(?:The|This|In|For|Every|No|All|A)\b))"
)


@dataclass
class CleanedPage:
    """Cleaned representation of one PDF page with preserved footnote dictionary."""

    pdf_page_index: int
    pdf_page_number: int
    printed_page_number: str | None
    classification: str
    running_header: str | None
    raw_text: str
    body_text: str
    footnote_text: str
    footnotes: dict[str, str] = field(default_factory=dict)


def parse_page_footnotes(footnote_text: str) -> dict[str, str]:
    """Parse bottom-of-page footnote text into a marker -> note dictionary."""
    if not footnote_text.strip():
        return {}

    footnotes: dict[str, str] = {}
    current_key: str | None = None
    buffer: list[str] = []

    for line in footnote_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        m_start = re.match(
            r"^(?:(\d{1,2})\.|(\d{1,2})(?=\s+(?:Subs?\.|Ins\.|Omitted|Added|Rep\.))|([\*†]+))\s+(.*)$",
            stripped,
        )
        if m_start and (FOOTNOTE_START_RE.match(stripped) or m_start.group(3)):
            if current_key is not None and buffer:
                footnotes[current_key] = re.sub(r"\s+", " ", " ".join(buffer)).strip()
            current_key = m_start.group(1) or m_start.group(2) or m_start.group(3)
            buffer = [m_start.group(4)]
        elif current_key is not None:
            buffer.append(stripped)

    if current_key is not None and buffer:
        footnotes[current_key] = re.sub(r"\s+", " ", " ".join(buffer)).strip()

    return footnotes


def _find_footnote_block_start(lines: list[str]) -> int | None:
    """Locate the start line index of trailing footnotes on a page."""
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

    # Walk backward across contiguous footnote entries (including multi-line wrapped notes)
    first_fn = candidate_indices[-1]
    for idx in reversed(candidate_indices[:-1]):
        gap_lines = [ln.strip() for ln in lines[idx + 1 : first_fn] if ln.strip()]
        if len(gap_lines) <= 25 and not any(
            PART_HEADING_RE.match(g)
            or CHAPTER_HEADING_RE.match(g)
            or (
                re.match(r"^\s*\d+[A-Z]?\.\s+[A-Z][a-z]+.*[—–]", g)
                and not FOOTNOTE_START_RE.match(g)
            )
            for g in gap_lines
        ):
            first_fn = idx
        else:
            break

    non_empty_total = sum(1 for ln in lines if ln.strip())
    non_empty_before = sum(1 for ln in lines[:first_fn] if ln.strip())
    if non_empty_total > 10 and non_empty_before < max(2, int(non_empty_total * 0.3)):
        first_fn_line = lines[first_fn].strip()
        preceded_by_blank = first_fn > 0 and not lines[first_fn - 1].strip()
        starts_footnote_seq = bool(
            re.match(r"^(?:1(?:\.|\s+(?:Subs?\.|Ins\.|Omitted|Added|Rep\.))|[\*†]+)\s+", first_fn_line)
        )
        if not (non_empty_before >= 4 and preceded_by_blank and starts_footnote_seq):
            return None

    return first_fn


def clean_page_record(raw_record: dict) -> CleanedPage:
    """Clean one `page_text.jsonl` record, separating headers and footnotes from body."""
    raw_text: str = raw_record.get("text", "")
    classification: str = raw_record.get("classification", "Other / Unclassified")
    raw_lines = raw_text.splitlines()
    cleaned_lines: list[str] = []

    for idx, line in enumerate(raw_lines):
        s = line.strip()
        if idx < 5:
            if RUNNING_HEADER_MAIN_RE.match(s) or RUNNING_HEADER_SUB_RE.match(s):
                continue
            if STANDALONE_PAGE_NUM_RE.match(s) and classification in (
                "Contents",
                "Main Constitution",
                "Schedules I–XII",
                "Appendices I–III",
            ):
                continue
        cleaned_lines.append(line.rstrip())

    # Strip occasional wrapped footnote continuation lines at very top of page
    # only if they explicitly start with a footnote citation pattern like "1. The words..."
    while cleaned_lines and FOOTNOTE_START_RE.match(cleaned_lines[0].strip()):
        # Move to footnote zone rather than silently dropping
        break

    footnote_start_idx = _find_footnote_block_start(cleaned_lines)
    if footnote_start_idx is not None:
        body_lines = cleaned_lines[:footnote_start_idx]
        foot_lines = cleaned_lines[footnote_start_idx:]
    else:
        body_lines = cleaned_lines
        foot_lines = []

    # Strip isolated footnote carryovers at very top of page (before body starts)
    top_footnotes: list[str] = []
    if (
        classification in ("Main Constitution", "Schedules I–XII", "Appendices I–III")
        and body_lines
    ):
        top_idx = 0
        while top_idx < min(6, len(body_lines)):
            s = body_lines[top_idx].strip()
            if not s:
                top_idx += 1
                continue
            if FOOTNOTE_START_RE.match(s) or re.match(r"^\(date\s+yet\b", s, re.I):
                top_footnotes.append(body_lines[top_idx])
                top_idx += 1
                while top_idx < len(body_lines) and body_lines[top_idx].strip():
                    nxt_s = body_lines[top_idx].strip()
                    if (
                        PART_HEADING_RE.match(nxt_s)
                        or CHAPTER_HEADING_RE.match(nxt_s)
                        or re.match(
                            r"^\s*(?:(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[)+|[\*†]+)?\s*\d+[A-Z]{0,3}\.\s+",
                            nxt_s,
                        )
                        or re.match(r"^\(\d+\)\s", nxt_s)
                    ):
                        break
                    top_footnotes.append(body_lines[top_idx])
                    top_idx += 1
                continue
            break
        if top_footnotes:
            body_lines = body_lines[top_idx:]

    body_text = "\n".join(body_lines).strip()
    footnote_text = "\n".join(top_footnotes + foot_lines).strip()
    footnotes = parse_page_footnotes(footnote_text)

    return CleanedPage(
        pdf_page_index=int(raw_record["pdf_page_index"]),
        pdf_page_number=int(raw_record["pdf_page_number"]),
        printed_page_number=raw_record.get("printed_page_number"),
        classification=classification,
        running_header=raw_record.get("running_header"),
        raw_text=raw_text,
        body_text=body_text,
        footnote_text=footnote_text,
        footnotes=footnotes,
    )


def load_cleaned_pages(page_text_jsonl_path: Path) -> dict[int, CleanedPage]:
    """Load and clean all pages from `page_text.jsonl` keyed by 1-based PDF page."""
    if not page_text_jsonl_path.exists():
        raise FileNotFoundError(f"page_text.jsonl not found: {page_text_jsonl_path}")

    pages: dict[int, CleanedPage] = {}
    open_schedule_footnote = False
    with page_text_jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            cleaned = clean_page_record(rec)
            if cleaned.classification == "Schedules I–XII" and cleaned.body_text:
                is_explicit_cont = bool(
                    re.match(r"^\(Foot-note\s+Continue\)", cleaned.body_text, re.I)
                )
                is_lower_cont = bool(
                    open_schedule_footnote
                    and re.match(r"^[a-z]", cleaned.body_text.lstrip())
                )
                if is_explicit_cont or is_lower_cont:
                    cleaned.footnote_text = (
                        f"{cleaned.body_text}\n{cleaned.footnote_text}".strip()
                    )
                    cleaned.body_text = ""
                    cleaned.footnotes = parse_page_footnotes(cleaned.footnote_text)
                    open_schedule_footnote = not bool(
                        re.search(r'(?:”\.|"\.)\s*$', cleaned.footnote_text)
                    )
                else:
                    open_schedule_footnote = False
            else:
                open_schedule_footnote = False
            pages[cleaned.pdf_page_number] = cleaned
    return pages


def extract_inline_footnote_markers(text_slice: str) -> list[tuple[str, int]]:
    """Return ordered (marker, char_offset) pairs found in a cleaned page text slice."""
    found: list[tuple[str, int]] = []
    for m in INLINE_MARKER_RE.finditer(text_slice):
        marker = m.group("digit_bracket") or m.group("digit_stars") or m.group("sym")
        if marker:
            found.append((marker, m.start()))
    return found


def resolve_page_footnotes(
    text_slice: str,
    page: CleanedPage,
    extra_markers: list[tuple[str, int]] | None = None,
) -> tuple[list[AmendmentNote], list[AmendmentNote]]:
    """Resolve inline markers strictly against `page.footnotes` on the same PDF page.

    Never silently attaches footnotes from other pages when ambiguous or missing.
    """
    markers = extract_inline_footnote_markers(text_slice)
    if extra_markers:
        markers = list(extra_markers) + markers

    resolved: list[AmendmentNote] = []
    unresolved: list[AmendmentNote] = []
    seen_resolved: set[tuple[int, str]] = set()
    seen_unresolved: set[tuple[int, str]] = set()

    for marker, offset in markers:
        if marker in page.footnotes:
            key = (page.pdf_page_number, marker)
            if key not in seen_resolved:
                seen_resolved.add(key)
                resolved.append(
                    AmendmentNote(
                        pdf_page_number=page.pdf_page_number,
                        marker=marker,
                        text=page.footnotes[marker],
                        source_offset=offset,
                        resolution_status="resolved_same_page",
                    )
                )
        else:
            # Handle multi-asterisk markers like "**" matching "*" if single symbol exists
            norm_sym = marker[0] if set(marker) <= {"*", ""} else None
            if norm_sym and norm_sym in page.footnotes and len(marker) > 1:
                key = (page.pdf_page_number, norm_sym)
                if key not in seen_resolved:
                    seen_resolved.add(key)
                    resolved.append(
                        AmendmentNote(
                            pdf_page_number=page.pdf_page_number,
                            marker=marker,
                            text=page.footnotes[norm_sym],
                            source_offset=offset,
                            resolution_status="resolved_same_page",
                            note=f"Matched normalized symbol '{norm_sym}' on same page",
                        )
                    )
                continue

            key = (page.pdf_page_number, marker)
            if key not in seen_unresolved:
                seen_unresolved.add(key)
                unresolved.append(
                    AmendmentNote(
                        pdf_page_number=page.pdf_page_number,
                        marker=marker,
                        text="",
                        source_offset=offset,
                        resolution_status="unresolved",
                        note=(
                            f"Marker '{marker}' on PDF p.{page.pdf_page_number} "
                            "not found in same-page footnote block (possible page wrap)"
                        ),
                    )
                )

    return resolved, unresolved
