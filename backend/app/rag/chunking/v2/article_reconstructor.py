"""Multi-page Article reconstructor guided by constitution_structure.json."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .clause_parser import parse_clause_hierarchy
from .models import (
    AmendmentNote,
    BoundaryStatus,
    EditorialOrigin,
    ProvisionStatus,
    ReconstructedArticle,
    SourceSpan,
    compute_source_hash,
)
from .text_cleaner import (
    CHAPTER_HEADING_RE,
    PART_HEADING_RE,
    CleanedPage,
    resolve_page_footnotes,
)


@dataclass
class PageSegment:
    pdf_page_number: int
    printed_page_number: str | None
    stream_start: int
    stream_end: int
    body_text: str


def _build_main_stream(
    cleaned_pages: dict[int, CleanedPage],
) -> tuple[str, list[PageSegment]]:
    """Concatenate cleaned Main Constitution pages while recording exact page offsets."""
    main_pages = sorted(
        (p for p in cleaned_pages.values() if p.classification == "Main Constitution"),
        key=lambda p: p.pdf_page_number,
    )
    parts: list[str] = []
    segments: list[PageSegment] = []
    cursor = 0

    for page in main_pages:
        text = page.body_text
        if parts:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(text)
        cursor += len(text)
        segments.append(
            PageSegment(
                pdf_page_number=page.pdf_page_number,
                printed_page_number=page.printed_page_number,
                stream_start=start,
                stream_end=cursor,
                body_text=text,
            )
        )

    return "".join(parts), segments


def _build_anchor_regex(article_meta: dict[str, Any]) -> re.Pattern[str]:
    """Build a precise anchor regex matching the verified Article heading in cleaned text."""
    art_num = article_meta["article_number"]
    raw_heading = article_meta.get("raw_heading", "")

    # Extract glued footnote digit if raw_heading starts with e.g. "731D." or "132A."
    glued_prefix = ""
    if "glued_footnote_superscript_stripped" in article_meta.get("parsing_notes", []):
        m_glued = re.match(r"^(\d)" + re.escape(art_num) + r"\.", raw_heading)
        if m_glued:
            glued_prefix = m_glued.group(1)

    num_token = re.escape(f"{glued_prefix}{art_num}")
    # Match first 1-3 title words BEFORE the heading delimiter (—, –, .-)
    after_dot = raw_heading.split(".", 1)[1].strip() if "." in raw_heading else ""
    title_only = re.split(r"\s*[—–]\s*|\.-(?=\s|$|\()", after_dot, maxsplit=1)[0]
    words = re.findall(r"[A-Za-z]+", title_only)[:3]
    if words:
        title_hint = r"[\W\s]{1,8}".join(re.escape(w) for w in words)
        pattern = (
            r"(?:(?<=^)|(?<=[\n.!?\)\]”\"\s]))"
            r"(?:(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[)+|[\*†]+)?\s*"
            + num_token
            + r"\.\s*(?:\d*\s*\[\s*)?"
            + title_hint
        )
    else:
        pattern = (
            r"(?:^|\s)"
            r"(?:(?:[\*†\s]*(?:\d+\s*)?[\*†\s]*\[)+|[\*†]+)?\s*"
            + num_token
            + r"\.\s+"
        )
    return re.compile(pattern, re.MULTILINE)


def _trim_trailing_structural_headers(
    slice_text: str,
) -> tuple[str, str | None]:
    """Strip trailing Part, Chapter, or topic subheadings belonging to the next Article."""
    lines = slice_text.splitlines()
    end_idx = len(lines)
    topic_subheading: str | None = None

    while end_idx > 0:
        line = lines[end_idx - 1].strip()
        if not line:
            end_idx -= 1
            continue

        # Check Part or Chapter heading (and multi-line uppercase titles below them)
        if PART_HEADING_RE.match(line) or CHAPTER_HEADING_RE.match(line):
            end_idx -= 1
            continue

        # Check trailing uppercase Part/Chapter continuation lines if preceded by Part/Chapter
        if line.isupper() or (line.startswith("[") and line.endswith("]") and len(line) < 90):
            # Look upward up to 4 lines to see if PART or CHAPTER header precedes it
            window = "\n".join(lines[max(0, end_idx - 5) : end_idx])
            if PART_HEADING_RE.search(window) or CHAPTER_HEADING_RE.search(window):
                end_idx -= 1
                continue

        # Check short title-cased topic subheading (e.g. "Right to Equality", "General",
        # "Disputes relating to Waters", "3[Saving of Certain Laws]")
        stripped_brackets = re.sub(r"^\d*\[|\]$", "", line).strip()
        words = stripped_brackets.split()
        is_topic = (
            1 <= len(words) <= 10
            and len(stripped_brackets) <= 75
            and not stripped_brackets.endswith((".", ";", ":", "—", "–", ","))
            and "(" not in stripped_brackets
            and not re.match(r"^\d", stripped_brackets)
            and words[0][0].isupper()
            and not stripped_brackets.lower().startswith(("provided ", "explanation"))
        )
        if is_topic and topic_subheading is None:
            topic_subheading = stripped_brackets
            end_idx -= 1
            continue

        break

    trimmed = "\n".join(lines[:end_idx]).strip()
    return trimmed, topic_subheading


def _map_offsets_to_spans(
    start_offset: int,
    end_offset: int,
    segments: list[PageSegment],
) -> list[SourceSpan]:
    """Map global Main Constitution stream offsets to page-level `SourceSpan`s."""
    spans: list[SourceSpan] = []
    rel_cursor = 0

    for seg in segments:
        ov_start = max(start_offset, seg.stream_start)
        ov_end = min(end_offset, seg.stream_end)
        if ov_start < ov_end:
            length = ov_end - ov_start
            spans.append(
                SourceSpan(
                    pdf_page_number=seg.pdf_page_number,
                    printed_page_number=seg.printed_page_number,
                    char_start=rel_cursor,
                    char_end=rel_cursor + length,
                    source_char_start=ov_start - seg.stream_start,
                    source_char_end=ov_end - seg.stream_start,
                )
            )
            rel_cursor += length + 1  # +1 for page newline join
    return spans


def reconstruct_articles(
    structure_data: dict[str, Any],
    cleaned_pages: dict[int, CleanedPage],
) -> list[ReconstructedArticle]:
    """Reconstruct all 505 audited Articles across page breaks using exact text anchors."""
    stream, segments = _build_main_stream(cleaned_pages)
    seg_by_page = {s.pdf_page_number: s for s in segments}

    parts_lookup = {
        p["part_number"]: p.get("title", "") for p in structure_data.get("parts", [])
    }
    chapters_lookup = {
        (c.get("part_number"), c["chapter_number"]): c.get("title", "")
        for c in structure_data.get("chapters", [])
    }

    audit_articles: list[dict[str, Any]] = structure_data.get("articles", [])
    anchors: list[tuple[int, dict[str, Any], BoundaryStatus, list[str]]] = []
    search_cursor = 0

    for art_meta in audit_articles:
        hint_page = int(art_meta["start_page"])
        anchor_re = _build_anchor_regex(art_meta)
        boundary_status: BoundaryStatus = "verified_exact"
        notes: list[str] = []

        # Search window anchored by audit start_page hint ([hint - 1, hint + 1])
        win_pages = [
            pno for pno in (hint_page, hint_page - 1, hint_page + 1) if pno in seg_by_page
        ]
        found_pos: int | None = None

        for pno in win_pages:
            seg = seg_by_page[pno]
            local_start = max(0, search_cursor - seg.stream_start)
            match = anchor_re.search(seg.body_text, local_start)
            if match is None and pno == hint_page:
                # Try from start of hint page in case of minor offset drift
                match = anchor_re.search(seg.body_text)
            if match is not None:
                candidate_pos = seg.stream_start + match.start()
                # Advance past leading whitespace or sentence punctuation captured in lookbehind
                while candidate_pos < seg.stream_end and stream[candidate_pos].isspace():
                    candidate_pos += 1
                found_pos = candidate_pos
                if pno != hint_page:
                    boundary_status = "uncertain_boundary"
                    notes.append(
                        f"Anchor matched on adjacent page {pno} instead of hint {hint_page}"
                    )
                break

        if found_pos is None:
            # Fallback: search forward in full Main stream
            m_fallback = anchor_re.search(stream, search_cursor)
            if m_fallback is not None:
                found_pos = m_fallback.start()
                while found_pos < len(stream) and stream[found_pos].isspace():
                    found_pos += 1
                boundary_status = "uncertain_boundary"
                notes.append(f"Anchor matched via fallback beyond hint page {hint_page}")
            else:
                # Last resort: pin to hint page start and flag uncertain
                found_pos = seg_by_page[hint_page].stream_start if hint_page in seg_by_page else search_cursor
                boundary_status = "uncertain_boundary"
                notes.append(f"Failed exact heading anchor on hint page {hint_page}")

        if anchors and found_pos < anchors[-1][0]:
            boundary_status = "overlapping_boundary"
            notes.append(
                f"Start offset {found_pos} precedes previous Article offset {anchors[-1][0]}"
            )
        else:
            search_cursor = max(search_cursor, found_pos + 1)

        anchors.append((found_pos, art_meta, boundary_status, notes))

    reconstructed: list[ReconstructedArticle] = []
    pending_topic_subheading: str | None = None

    for idx, (start_pos, art_meta, b_status, b_notes) in enumerate(anchors):
        end_pos = anchors[idx + 1][0] if idx + 1 < len(anchors) else len(stream)
        if end_pos < start_pos:
            b_status = "overlapping_boundary"
            b_notes.append(f"Computed end_offset {end_pos} < start_offset {start_pos}")
            end_pos = start_pos

        raw_slice = stream[start_pos:end_pos]
        clean_body, next_topic = _trim_trailing_structural_headers(raw_slice)
        effective_end = start_pos + len(clean_body)

        spans = _map_offsets_to_spans(start_pos, effective_end, segments)
        pdf_pages = [s.pdf_page_number for s in spans] or [int(art_meta["start_page"])]
        printed_pages = [s.printed_page_number for s in spans if s.printed_page_number]

        # Compare reconstructed pages against audit hint without silently ignoring mismatch
        hint_pages = art_meta.get("pages", [])
        if pdf_pages and hint_pages and pdf_pages != hint_pages:
            # Expected refinement when trailing Article didn't actually spill onto next page
            b_notes.append(f"Refined pages {pdf_pages} from audit hint {hint_pages}")

        # Associate page-local footnotes across every page span of this Article
        all_amendments: list[AmendmentNote] = []
        all_unresolved: list[AmendmentNote] = []
        heading_marker = art_meta.get("footnote_marker")

        for span_idx, span in enumerate(spans):
            page_obj = cleaned_pages[span.pdf_page_number]
            page_slice = page_obj.body_text[span.source_char_start : span.source_char_end]
            extra = (
                [(str(heading_marker), span.source_char_start)]
                if span_idx == 0 and heading_marker
                else None
            )
            res, unres = resolve_page_footnotes(page_slice, page_obj, extra_markers=extra)
            all_amendments.extend(res)
            all_unresolved.extend(unres)

        clauses, ambig_clauses = parse_clause_hierarchy(clean_body)

        part_num = art_meta.get("part_number") or ""
        chap_num = art_meta.get("chapter_number")
        prov_status: ProvisionStatus = art_meta["provision_status"]
        origin: EditorialOrigin = art_meta["editorial_origin"]
        is_omitted = bool(art_meta["is_omitted"])
        is_repealed = bool(art_meta["is_repealed"])
        is_inserted = bool(art_meta["is_inserted"])
        is_substituted = bool(art_meta["is_substituted"])
        is_active = prov_status == "active"

        reconstructed.append(
            ReconstructedArticle(
                article_number=art_meta["article_number"],
                base_number=int(art_meta["base_number"]),
                suffix=art_meta.get("suffix", ""),
                title=art_meta["title"],
                part_number=part_num,
                part_title=parts_lookup.get(part_num, ""),
                chapter_number=chap_num,
                chapter_title=chapters_lookup.get((part_num, chap_num)) if chap_num else None,
                topic_subheading=pending_topic_subheading,
                body_text=clean_body,
                source_spans=spans,
                pdf_pages=pdf_pages,
                printed_pages=printed_pages,
                clauses=clauses,
                ambiguous_clauses=ambig_clauses,
                amendments=all_amendments,
                unresolved_footnotes=all_unresolved,
                provision_status=prov_status,
                editorial_origin=origin,
                is_active=is_active,
                is_omitted=is_omitted,
                is_repealed=is_repealed,
                is_inserted=is_inserted,
                is_substituted=is_substituted,
                omission_evidence=art_meta.get("omission_evidence") or "",
                manual_review_status=art_meta.get("manual_review_status") or "",
                boundary_validation_status=b_status,
                boundary_notes=b_notes,
                source_text_hash=compute_source_hash(clean_body),
            )
        )

        pending_topic_subheading = next_topic

    return reconstructed
