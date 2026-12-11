"""Section-aware statutory hierarchy parser for Bharatiya Nyaya Sanhita, 2023."""

from __future__ import annotations

import re
from typing import Sequence

from app.rag.chunking.bns.models import (
    BNS_ACT_NAME,
    BNS_ACT_NUMBER,
    BNS_DOCUMENT_ID,
    BNS_DOCUMENT_TYPE,
    BNS_EXTRACTION_METHOD,
    BNS_GAZETTE_IDENTIFIER,
    BNS_SOURCE_FILE,
    BNS_SOURCE_VERSION,
    BNS_YEAR,
    BnsExtractionWarning,
    BnsSectionRecord,
    ExtractedBnsPage,
    PositionedLine,
)
from app.rag.chunking.bns.pdf_extractor import normalize_chapter_heading_text

CHAPTER_HEADER_RE = re.compile(r"^CHAPTER\s+([IVXLC]+)\s*$")
SECTION_START_RE = re.compile(r"^(\d{1,3})\.\s*(.*)$")
SUBSECTION_OPEN_RE = re.compile(r"^\((\d+)\)\s*(?=[A-Za-z“\"'])")
CLAUSE_OPEN_RE = re.compile(r"^\(([a-z]{1,3}|[ivxlc]+)\)\s*(?=[A-Za-z“\"'])")
EXPLANATION_RE = re.compile(r"\bExplanation(?:\s+\d+)?\.—")
ILLUSTRATION_RE = re.compile(r"\bIllustrations?\.—|\bIllustrations?\.")
PROVISO_RE = re.compile(r"\bProvided\s+that\b")

SECTION_X_MAX = 165.0
SUBHEADING_X_MIN = 115.0
MARGIN_START_Y_TOL = 6.5
MARGIN_BAND_BOTTOM_PAD = 4.5
MARGIN_LINE_GAP_MAX = 12.5


def _pair_page_section_headings(
    page: ExtractedBnsPage,
    section_anchors: list[tuple[int, float]],
) -> tuple[dict[int, str], list[BnsExtractionWarning]]:
    """Pair outer side-margin heading blocks with sections starting on the same page."""
    headings: dict[int, str] = {}
    warnings: list[BnsExtractionWarning] = []
    used_y: set[float] = set()

    for idx, (snum, sy) in enumerate(section_anchors):
        next_sy = section_anchors[idx + 1][1] if idx + 1 < len(section_anchors) else -999.0
        candidates = [
            ml
            for ml in page.outer_margin_lines
            if next_sy + MARGIN_BAND_BOTTOM_PAD < ml.y <= sy + MARGIN_START_Y_TOL
        ]

        block: list[PositionedLine] = []
        for ml in candidates:
            if not block:
                if abs(ml.y - sy) <= MARGIN_START_Y_TOL:
                    block.append(ml)
                    used_y.add(ml.y)
            else:
                prev = block[-1]
                if (prev.y - ml.y) <= MARGIN_LINE_GAP_MAX and not prev.text.endswith("."):
                    block.append(ml)
                    used_y.add(ml.y)
                else:
                    break

        if block:
            headings[snum] = " ".join(part.text for part in block).strip()
        else:
            warnings.append(
                BnsExtractionWarning(
                    code="MISSING_SECTION_TITLE",
                    severity="warning",
                    page_number=page.page_number,
                    section_number=str(snum),
                    message=f"No coordinate-aligned outer margin heading matched Section {snum}.",
                    raw_excerpt=None,
                )
            )

    leftover = [ml for ml in page.outer_margin_lines if ml.y not in used_y]
    if leftover:
        warnings.append(
            BnsExtractionWarning(
                code="UNCONSUMED_MARGIN_TEXT",
                severity="warning",
                page_number=page.page_number,
                section_number=None,
                message=f"{len(leftover)} outer margin line(s) on page {page.page_number} were not paired to a section.",
                raw_excerpt=" | ".join(ml.text for ml in leftover[:5]),
            )
        )

    return headings, warnings


def _extract_hierarchy_markers(raw_body: str) -> tuple[list[str], list[str], int, int, int]:
    """Identify subsection numbers, statutory clause letters, explanations, illustrations, and provisos."""
    subsections: list[str] = []
    clauses: list[str] = []
    lines = [ln.strip() for ln in raw_body.splitlines() if ln.strip()]
    in_illustration = False

    for i, ln in enumerate(lines):
        # On line 0, strip leading section number prefix (`1. (1) ...`) before checking subsection
        target = ln
        if i == 0:
            sec_m = SECTION_START_RE.match(ln)
            if sec_m:
                target = sec_m.group(2).strip()
        if ILLUSTRATION_RE.match(target):
            in_illustration = True
            continue
        if EXPLANATION_RE.match(target):
            in_illustration = False
        sub_m = SUBSECTION_OPEN_RE.match(target)
        if sub_m:
            in_illustration = False
            num = sub_m.group(1)
            if not subsections or num != subsections[-1]:
                subsections.append(num)
            continue
        if not in_illustration:
            cl_m = CLAUSE_OPEN_RE.match(target)
            if cl_m:
                clauses.append(cl_m.group(1))

    exp_count = len(EXPLANATION_RE.findall(raw_body))
    ill_count = len(ILLUSTRATION_RE.findall(raw_body))
    prov_count = len(PROVISO_RE.findall(raw_body))
    return subsections, clauses, exp_count, ill_count, prov_count


def parse_bns_sections(
    pages: Sequence[ExtractedBnsPage],
    source_sha256: str,
    initial_warnings: Sequence[BnsExtractionWarning] | None = None,
) -> tuple[list[BnsSectionRecord], list[BnsExtractionWarning]]:
    """Parse extracted BNS pages into sequential Section 1..358 records."""
    warnings: list[BnsExtractionWarning] = list(initial_warnings or [])
    sections: list[BnsSectionRecord] = []

    current_chapter_num = ""
    current_chapter_title = ""
    pending_topic_subheading: str | None = None
    seen_chapters: list[str] = []

    active_section_meta: dict[str, object] | None = None
    active_lines: list[str] = []
    last_section_num = 0

    def flush_active_section() -> None:
        nonlocal active_section_meta, active_lines
        if active_section_meta is None:
            return
        raw_body = "\n".join(active_lines).strip()
        subsections, clauses, exp_cnt, ill_cnt, prov_cnt = _extract_hierarchy_markers(raw_body)
        sec_num = str(active_section_meta["section_number"])
        sec_title = active_section_meta["section_title"]
        assert sec_title is None or isinstance(sec_title, str)

        content = f"{sec_num}. {sec_title}\n{raw_body}" if sec_title else f"{sec_num}.\n{raw_body}"

        if sec_num == "106":
            warnings.append(
                BnsExtractionWarning(
                    code="SECTION_106_2_NOT_IN_FORCE",
                    severity="info",
                    page_number=int(active_section_meta["source_page_start"]),
                    section_number="106",
                    message=(
                        "Section 106(2) is present in the enacted Gazette text but excluded "
                        "from commencement under MHA Notification S.O. 850(E) dated 2024-02-23 "
                        "(not in force as of audit date 2026-12-11)."
                    ),
                    raw_excerpt=None,
                )
            )

        sections.append(
            BnsSectionRecord(
                document_id=BNS_DOCUMENT_ID,
                document_type=BNS_DOCUMENT_TYPE,
                act_name=BNS_ACT_NAME,
                act_number=BNS_ACT_NUMBER,
                year=BNS_YEAR,
                chapter_number=str(active_section_meta["chapter_number"]),
                chapter_title=str(active_section_meta["chapter_title"]),
                section_number=sec_num,
                section_title=sec_title,
                topic_subheading=active_section_meta["topic_subheading"],  # type: ignore[arg-type]
                subsection_numbers=subsections,
                clause_numbers=clauses,
                explanation_count=exp_cnt,
                illustration_count=ill_cnt,
                proviso_count=prov_cnt,
                inner_citations=list(active_section_meta["inner_citations"]),  # type: ignore[arg-type]
                content=content,
                raw_body_text=raw_body,
                source_file=BNS_SOURCE_FILE,
                source_page_start=int(active_section_meta["source_page_start"]),
                source_page_end=int(active_section_meta["source_page_end"]),
                gazette_identifier=BNS_GAZETTE_IDENTIFIER,
                source_sha256=source_sha256,
                source_version=BNS_SOURCE_VERSION,
                extraction_method=BNS_EXTRACTION_METHOD,
            )
        )
        active_section_meta = None
        active_lines = []

    for page in pages:
        # Step 1: Identify section anchor Ys on this page and pair marginal titles
        anchors: list[tuple[int, float]] = []
        for ln in page.body_lines:
            sec_m = SECTION_START_RE.match(ln.text)
            if sec_m and ln.x_min < SECTION_X_MAX:
                cand = int(sec_m.group(1))
                if 1 <= cand <= 358 and cand == last_section_num + 1 + len(anchors):
                    anchors.append((cand, ln.y))

        page_headings, page_warnings = _pair_page_section_headings(page, anchors)
        warnings.extend(page_warnings)
        anchor_map = {(sy, snum) for snum, sy in anchors}

        # Pre-map inner margin Act citations onto page for active sections
        page_inner_cits = list(page.inner_margin_citations)

        i = 0
        lines = page.body_lines
        while i < len(lines):
            ln = lines[i]

            # Check Chapter heading
            ch_norm_line, ch_hdr_fixed = normalize_chapter_heading_text(ln.text)
            ch_m = CHAPTER_HEADER_RE.match(ch_norm_line)
            if ch_m:
                flush_active_section()
                roman = ch_m.group(1)
                current_chapter_num = roman
                title_parts: list[str] = []
                j = i + 1
                while j < len(lines):
                    nxt = lines[j]
                    nxt_sec = SECTION_START_RE.match(nxt.text)
                    if nxt_sec and nxt.x_min < SECTION_X_MAX:
                        break
                    if CHAPTER_HEADER_RE.match(normalize_chapter_heading_text(nxt.text)[0]):
                        break
                    # Uppercase chapter title lines (with optional kerning noise)
                    letters = [c for c in nxt.text if c.isalpha()]
                    if letters and sum(1 for c in letters if c.isupper()) / len(letters) >= 0.8:
                        title_parts.append(nxt.text)
                        j += 1
                    else:
                        break

                raw_ch_title = " ".join(title_parts).strip()
                norm_ch_title, title_fixed = normalize_chapter_heading_text(raw_ch_title)
                current_chapter_title = norm_ch_title
                if ch_hdr_fixed or title_fixed or len(title_parts) > 1:
                    warnings.append(
                        BnsExtractionWarning(
                            code="CHAPTER_HEADING_NORMALIZED",
                            severity="info",
                            page_number=page.page_number,
                            section_number=None,
                            message=(
                                f"Normalized Chapter {roman} heading spacing/wrapping: "
                                f"'{ln.text} {raw_ch_title}' -> 'CHAPTER {roman} {norm_ch_title}'."
                            ),
                            raw_excerpt=f"{ln.text} | {raw_ch_title}",
                        )
                    )
                if roman not in seen_chapters:
                    seen_chapters.append(roman)
                pending_topic_subheading = None
                i = j
                continue

            # Check section start anchor on this line
            sec_m = SECTION_START_RE.match(ln.text)
            if sec_m and ln.x_min < SECTION_X_MAX and (ln.y, int(sec_m.group(1))) in anchor_map:
                flush_active_section()
                snum = int(sec_m.group(1))
                last_section_num = snum
                top_y = ln.y
                # Collect inner citations within vertical span on starting page
                cits_here = [
                    cit.text
                    for cit in page_inner_cits
                    if cit.y <= top_y + 8.0
                ]
                active_section_meta = {
                    "chapter_number": current_chapter_num,
                    "chapter_title": current_chapter_title,
                    "section_number": str(snum),
                    "section_title": page_headings.get(snum),
                    "topic_subheading": pending_topic_subheading,
                    "source_page_start": page.page_number,
                    "source_page_end": page.page_number,
                    "inner_citations": cits_here,
                }
                pending_topic_subheading = None
                active_lines = [ln.text]
                i += 1
                continue

            # Check centered "Of ..." / "of ..." italic topic subheading right before a section start
            next_sec_m = (
                SECTION_START_RE.match(lines[i + 1].text)
                if i + 1 < len(lines)
                else None
            )
            if (
                ln.x_min >= SUBHEADING_X_MIN
                and ln.text.lower().startswith("of ")
                and not ln.text.endswith(".")
                and next_sec_m is not None
                and (lines[i + 1].y, int(next_sec_m.group(1))) in anchor_map
            ):
                flush_active_section()
                pending_topic_subheading = ln.text
                i += 1
                continue

            # Check unexpected section-like prefix that was NOT sequential
            if sec_m and ln.x_min < SECTION_X_MAX and 1 <= int(sec_m.group(1)) <= 358:
                warnings.append(
                    BnsExtractionWarning(
                        code="NON_SEQUENTIAL_SECTION_LINE_KEPT_IN_BODY",
                        severity="info",
                        page_number=page.page_number,
                        section_number=str(last_section_num) if last_section_num else None,
                        message=(
                            f"Line starting with '{sec_m.group(1)}.' treated as inline reference/text "
                            f"(expected sequential section {last_section_num + 1})."
                        ),
                        raw_excerpt=ln.text[:120],
                    )
                )

            # Append prose line to current active section
            if active_section_meta is not None:
                active_section_meta["source_page_end"] = page.page_number
                # Attach inner citations appearing near this continuation page
                for cit in page_inner_cits:
                    if cit.text not in active_section_meta["inner_citations"] and abs(cit.y - ln.y) <= 10.0:  # type: ignore[operator]
                        active_section_meta["inner_citations"].append(cit.text)  # type: ignore[attr-defined]
                active_lines.append(ln.text)
            else:
                # Unexpected orphan line outside any chapter/section
                warnings.append(
                    BnsExtractionWarning(
                        code="ORPHAN_LINE_OUTSIDE_SECTION",
                        severity="warning",
                        page_number=page.page_number,
                        section_number=None,
                        message="Line encountered outside any active BNS section.",
                        raw_excerpt=ln.text[:120],
                    )
                )
            i += 1

    flush_active_section()
    return sections, warnings
