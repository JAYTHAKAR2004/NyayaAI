"""Chunkers for Preamble, Schedules I–XII, and Appendices I–III."""

from __future__ import annotations

import json
import re
from typing import Any

from .models import (
    DEFAULT_CORPUS_VERSION,
    DEFAULT_SOURCE_PDF,
    RECONSTRUCTION_VERSION,
    AmendmentNote,
    LegalChunkV2,
    SourceSpan,
    compute_source_hash,
    make_chunk_id,
)
from .text_cleaner import CleanedPage, resolve_page_footnotes

OVERSIZED_APPENDIX_I_PARENT_ID = "const_v2_0d042a88bafa3438bd05eed7"
APPENDIX_I_PART_III_CHILD_LABELS = (
    "Agreement extracts — 16 May 1974",
    "Protocol extracts — West Bengal",
    "Protocol extracts — Meghalaya and Assam",
    "Exchangeable enclaves list",
)


def _split_appendix_i_part_iii_chunk(
    *,
    full_region_text: str,
    slice_start: int,
    slice_end: int,
    full_spans: list[SourceSpan],
    resolved_notes: list[AmendmentNote],
    unresolved_notes: list[AmendmentNote],
    parent_chunk_id: str,
    parent_chunk_index: int,
    app_num: str,
    app_title: str,
    corpus_version: str,
    source_pdf: str,
) -> list[LegalChunkV2]:
    """Split oversized Appendix I Part III / Third Schedule at exact statutory headings."""
    raw_slice = full_region_text[slice_start:slice_end]
    lead_ws = len(raw_slice) - len(raw_slice.lstrip())
    base_start = slice_start + lead_ws
    clean_body = raw_slice.strip()
    if full_region_text[base_start : base_start + len(clean_body)] != clean_body:
        raise ValueError("Appendix I Part III source slice offset alignment check failed.")

    m2 = re.search(r"(?m)^II\.\s+EXTRACTS\s+FROM\s+THE\s+PROTOCOL\b", clean_body)
    m3 = re.search(r"(?m)^\(b\)\s+Meghalaya\s+Sector\b", clean_body)
    m4 = re.search(r"(?m)^III\.\s+LIST\s+OF\s+EXCHANGE\s+OF\s+ENCLAVES\b", clean_body)
    if not (m2 and m3 and m4 and 0 < m2.start() < m3.start() < m4.start() < len(clean_body)):
        raise ValueError(
            "Unable to locate exact legal heading boundaries inside Appendix I Part III chunk."
        )

    cuts = [
        (APPENDIX_I_PART_III_CHILD_LABELS[0], 0, m2.start()),
        (APPENDIX_I_PART_III_CHILD_LABELS[1], m2.start(), m3.start()),
        (APPENDIX_I_PART_III_CHILD_LABELS[2], m3.start(), m4.start()),
        (APPENDIX_I_PART_III_CHILD_LABELS[3], m4.start(), len(clean_body)),
    ]
    if "".join(clean_body[s:e] for _, s, e in cuts) != clean_body:
        raise ValueError("Appendix I Part III split segments do not reconstruct original text.")

    children: list[LegalChunkV2] = []
    total_children = len(cuts)
    for child_idx, (child_label, s, e) in enumerate(cuts):
        raw_seg = clean_body[s:e]
        seg_clean = raw_seg.strip()
        seg_lead = len(raw_seg) - len(raw_seg.lstrip())
        abs_s = base_start + s + seg_lead
        abs_e = abs_s + len(seg_clean)
        if full_region_text[abs_s:abs_e] != seg_clean:
            raise ValueError(f"Offset mismatch in Appendix I child #{child_idx}.")

        child_spans = _spans_for_slice(abs_s, abs_e, full_spans)
        if not child_spans:
            raise ValueError(f"Empty source_spans for Appendix I child #{child_idx}.")

        header = f"[Appendix {app_num} | {app_title} | Part III / Third Schedule | {child_label}]\n"
        child_content = header + seg_clean
        section_label = f"Appendix {app_num} | Part III / Third Schedule | {child_label}"
        breadcrumb = f"Appendix {app_num} > {app_title} > PART III > THE THIRD SCHEDULE > {child_label}"

        children.append(
            _build_region_chunk(
                corpus_version=corpus_version,
                source_pdf=source_pdf,
                document_region="appendix",
                unit_type="appendix_section",
                unit_id=f"Appendix_{app_num}",
                section_label=section_label,
                content=child_content,
                chunk_index=child_idx,
                total_chunks=total_children,
                spans=child_spans,
                resolved_notes=resolved_notes,
                unresolved_notes=unresolved_notes,
                extra_metadata={
                    "appendix_number": app_num,
                    "appendix_title": app_title,
                    "appendix_part": "PART III",
                    "appendix_schedule": "THE THIRD SCHEDULE",
                    "parent_section_breadcrumb": breadcrumb,
                    "parent_chunk_id": parent_chunk_id,
                    "parent_chunk_index": parent_chunk_index,
                    "child_index": child_idx,
                    "child_total": total_children,
                    "schedule_number": "",
                    "schedule_section": "",
                    "article_number": "",
                    "part_number": "",
                    "chapter_number": "",
                },
            )
        )

    return children


def _collect_region_pages(
    cleaned_pages: dict[int, CleanedPage],
    start_page: int,
    end_page: int,
) -> tuple[str, list[SourceSpan], list[AmendmentNote], list[AmendmentNote]]:
    """Stitch cleaned pages for a Schedule/Appendix range with spans and footnotes."""
    parts: list[str] = []
    spans: list[SourceSpan] = []
    resolved: list[AmendmentNote] = []
    unresolved: list[AmendmentNote] = []
    cursor = 0

    for pno in range(start_page, end_page + 1):
        page = cleaned_pages.get(pno)
        if page is None:
            continue
        text = page.body_text
        if parts:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(text)
        cursor += len(text)
        spans.append(
            SourceSpan(
                pdf_page_number=pno,
                printed_page_number=page.printed_page_number,
                char_start=start,
                char_end=cursor,
                source_char_start=0,
                source_char_end=len(text),
            )
        )
        res, unres = resolve_page_footnotes(text, page)
        resolved.extend(res)
        unresolved.extend(unres)

    return "".join(parts).strip(), spans, resolved, unresolved


def _spans_for_slice(
    char_start: int,
    char_end: int,
    full_spans: list[SourceSpan],
) -> list[SourceSpan]:
    """Slice page `SourceSpan`s for a sub-chunk within a stitched region."""
    sub: list[SourceSpan] = []
    for sp in full_spans:
        ov_start = max(char_start, sp.char_start)
        ov_end = min(char_end, sp.char_end)
        if ov_start < ov_end:
            sub.append(
                SourceSpan(
                    pdf_page_number=sp.pdf_page_number,
                    printed_page_number=sp.printed_page_number,
                    char_start=ov_start - char_start,
                    char_end=ov_end - char_start,
                    source_char_start=sp.source_char_start + (ov_start - sp.char_start),
                    source_char_end=sp.source_char_start + (ov_end - sp.char_start),
                )
            )
    return sub


def _notes_for_pages(
    notes: list[AmendmentNote],
    page_numbers: set[int],
) -> list[AmendmentNote]:
    return [n for n in notes if n.pdf_page_number in page_numbers]


def _group_blocks(
    blocks: list[tuple[str, int, int]],
    target_size: int,
    soft_max: int,
) -> list[tuple[str, int, int]]:
    """Group adjacent logical entries without splitting intact items unnecessarily."""
    if not blocks:
        return []
    grouped: list[tuple[str, int, int]] = []
    cur_texts: list[str] = []
    cur_start = blocks[0][1]
    cur_end = blocks[0][2]

    for blk_text, b_start, b_end in blocks:
        candidate_len = sum(len(t) for t in cur_texts) + len(cur_texts) + len(blk_text)
        if cur_texts and candidate_len > target_size and (
            sum(len(t) for t in cur_texts) >= int(target_size * 0.45)
            or candidate_len > soft_max
        ):
            grouped.append(("\n".join(cur_texts).strip(), cur_start, cur_end))
            cur_texts = [blk_text]
            cur_start = b_start
            cur_end = b_end
        else:
            if not cur_texts:
                cur_start = b_start
            cur_texts.append(blk_text)
            cur_end = b_end

    if cur_texts:
        grouped.append(("\n".join(cur_texts).strip(), cur_start, cur_end))
    return grouped


def _split_by_pattern_and_group(
    text: str,
    pattern: re.Pattern[str],
    target_size: int,
    soft_max: int,
) -> list[tuple[str, int, int]]:
    """Split text at regex boundaries and group adjacent entries near `target_size`."""
    matches = list(pattern.finditer(text))
    if not matches:
        if len(text) <= soft_max:
            return [(text, 0, len(text))]
        # Fallback line/paragraph grouping
        lines = text.splitlines(keepends=True)
        line_blocks: list[tuple[str, int, int]] = []
        pos = 0
        for ln in lines:
            stripped = ln.rstrip("\r\n")
            if stripped.strip():
                line_blocks.append((stripped, pos, pos + len(ln)))
            pos += len(ln)
        return _group_blocks(line_blocks, target_size, soft_max)

    blocks: list[tuple[str, int, int]] = []
    if matches[0].start() > 0 and text[: matches[0].start()].strip():
        blocks.append((text[: matches[0].start()].strip(), 0, matches[0].start()))

    for idx, m in enumerate(matches):
        b_start = m.start()
        b_end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunk_str = text[b_start:b_end].strip()
        if chunk_str:
            blocks.append((chunk_str, b_start, b_end))

    return _group_blocks(blocks, target_size, soft_max)


def _format_printed_range(spans: list[SourceSpan]) -> str:
    printed = [s.printed_page_number for s in spans if s.printed_page_number]
    if not printed:
        return ""
    return printed[0] if printed[0] == printed[-1] else f"{printed[0]}-{printed[-1]}"


def _build_region_chunk(
    *,
    corpus_version: str,
    source_pdf: str,
    document_region: str,
    unit_type: str,
    unit_id: str,
    section_label: str,
    content: str,
    chunk_index: int,
    total_chunks: int,
    spans: list[SourceSpan],
    resolved_notes: list[AmendmentNote],
    unresolved_notes: list[AmendmentNote],
    extra_metadata: dict[str, str | int | float | bool],
) -> LegalChunkV2:
    page_set = {s.pdf_page_number for s in spans}
    chunk_resolved = _notes_for_pages(resolved_notes, page_set)
    chunk_unresolved = _notes_for_pages(unresolved_notes, page_set)

    if chunk_unresolved:
        fn_status = "has_unresolved"
    elif chunk_resolved:
        fn_status = "all_resolved"
    else:
        fn_status = "none"

    pdf_start = min(page_set) if page_set else 0
    pdf_end = max(page_set) if page_set else 0

    amendment_summary = "; ".join(
        f"[p.{n.pdf_page_number} fn.{n.marker}] {n.text}" for n in chunk_resolved
    )

    metadata: dict[str, str | int | float | bool] = {
        "schema_version": "2.0",
        "reconstruction_version": RECONSTRUCTION_VERSION,
        "corpus_version": corpus_version,
        "source": source_pdf,
        "document_region": document_region,
        "unit_type": unit_type,
        "is_synthetic": False,
        "provision_status": "active",
        "editorial_origin": "original",
        "is_active": True,
        "is_omitted": False,
        "is_repealed": False,
        "is_inserted": False,
        "is_substituted": False,
        "chunk_index": chunk_index,
        "total_chunks": total_chunks,
        "chunk_type": f"{document_region}_block",
        "chunk_char_length": len(content),
        "pdf_start_page": pdf_start,
        "pdf_end_page": pdf_end,
        "printed_page_range": _format_printed_range(spans),
        "source_text_hash": compute_source_hash(content),
        "boundary_validation_status": "verified_exact",
        "footnote_resolution_status": fn_status,
        "footnote_markers_csv": "; ".join(n.marker for n in chunk_resolved),
        "amendment_notes_count": len(chunk_resolved),
        "unresolved_footnotes_count": len(chunk_unresolved),
        "amendment_notes": amendment_summary,
        "manual_review_status": "",
        **extra_metadata,
    }

    chunk_id = make_chunk_id(
        corpus_version=corpus_version,
        region_code=document_region,
        unit_type=unit_type,
        unit_id=unit_id,
        clause_scope=section_label,
        chunk_index=chunk_index,
        content=content,
    )

    return LegalChunkV2(
        id=chunk_id,
        content=content,
        metadata=metadata,
        source_spans=spans,
        clause_paths=[],
        amendments=chunk_resolved + chunk_unresolved,
    )


def chunk_preamble(
    cleaned_pages: dict[int, CleanedPage],
    regions: list[dict[str, Any]],
    corpus_version: str = DEFAULT_CORPUS_VERSION,
    source_pdf: str = DEFAULT_SOURCE_PDF,
) -> list[LegalChunkV2]:
    """Create a complete grounded chunk for the Preamble."""
    preamble_region = next(
        (r for r in regions if r["region"] == "Preamble"),
        None,
    )
    if preamble_region is None:
        return []

    text, spans, resolved, unresolved = _collect_region_pages(
        cleaned_pages,
        int(preamble_region["start_page"]),
        int(preamble_region["end_page"]),
    )
    if not text:
        return []

    return [
        _build_region_chunk(
            corpus_version=corpus_version,
            source_pdf=source_pdf,
            document_region="preamble",
            unit_type="preamble",
            unit_id="PREAMBLE",
            section_label="PREAMBLE",
            content=text,
            chunk_index=0,
            total_chunks=1,
            spans=spans,
            resolved_notes=resolved,
            unresolved_notes=unresolved,
            extra_metadata={
                "article_number": "",
                "article_title": "PREAMBLE",
                "part_number": "",
                "chapter_number": "",
                "schedule_number": "",
                "schedule_section": "",
                "appendix_number": "",
                "appendix_title": "",
            },
        )
    ]


def chunk_schedules(
    structure_data: dict[str, Any],
    cleaned_pages: dict[int, CleanedPage],
    target_size: int = 1200,
    soft_max: int = 1550,
    corpus_version: str = DEFAULT_CORPUS_VERSION,
    source_pdf: str = DEFAULT_SOURCE_PDF,
) -> list[LegalChunkV2]:
    """Chunk all 12 Schedules independently according to their internal structure."""
    chunks: list[LegalChunkV2] = []

    for sched in structure_data.get("schedules", []):
        sched_num = sched["schedule_number"]
        ordinal = sched["ordinal"]
        ref_arts = sched.get("referenced_articles") or ""
        start_p = int(sched["start_page"])
        end_p = int(sched["end_page"])

        text, spans, resolved, unresolved = _collect_region_pages(
            cleaned_pages, start_p, end_p
        )
        if not text:
            continue

        # Schedule-specific splitting patterns
        section_splits: list[tuple[str, str, int, int]] = []  # (section_label, subtext, start, end)

        if sched_num == "VII":
            # Strictly respect Union / State / Concurrent List boundaries
            list_re = re.compile(
                r"(?m)^\s*(List\s+(?:I|II|III)\s*[—–\-]\s*[^\n]+)$"
            )
            list_matches = list(list_re.finditer(text))
            for idx, m in enumerate(list_matches):
                l_start = m.start()
                l_end = list_matches[idx + 1].start() if idx + 1 < len(list_matches) else len(text)
                section_splits.append((m.group(1).strip(), text[l_start:l_end], l_start, l_end))
        elif sched_num == "I":
            sec_re = re.compile(r"(?m)^\s*((?:I|II)\.\s+THE\s+[^\n]+)$")
            sec_matches = list(sec_re.finditer(text))
            for idx, m in enumerate(sec_matches):
                s_start = m.start()
                s_end = sec_matches[idx + 1].start() if idx + 1 < len(sec_matches) else len(text)
                section_splits.append((m.group(1).strip(), text[s_start:s_end], s_start, s_end))
        elif sched_num in ("II", "V", "VI"):
            part_re = re.compile(
                r"(?m)^\s*(?:(?:\d+\s*)?\[)?(PART\s+[A-Z0-9]+(?:\s*[—–\-].*)?|TABLE)\b.*$"
            )
            part_matches = list(part_re.finditer(text))
            if part_matches:
                if part_matches[0].start() > 0 and text[: part_matches[0].start()].strip():
                    section_splits.append(
                        (
                            f"{ordinal.title()} Schedule Header",
                            text[: part_matches[0].start()],
                            0,
                            part_matches[0].start(),
                        )
                    )
                for idx, m in enumerate(part_matches):
                    p_start = m.start()
                    p_end = part_matches[idx + 1].start() if idx + 1 < len(part_matches) else len(text)
                    section_splits.append(
                        (m.group(0).strip()[:90], text[p_start:p_end], p_start, p_end)
                    )

                # Merge standalone heading-only splits (e.g. "TABLE") forward so no tiny orphan emits
                merged_splits: list[tuple[str, str, int, int]] = []
                idx_s = 0
                while idx_s < len(section_splits):
                    s_lbl, s_txt, s_start, s_end = section_splits[idx_s]
                    if s_txt.strip().upper() == "TABLE" and idx_s + 1 < len(section_splits):
                        n_lbl, n_txt, _, n_end = section_splits[idx_s + 1]
                        merged_splits.append(
                            (
                                f"{s_lbl} — {n_lbl}",
                                f"{s_txt.strip()}\n{n_txt.lstrip()}",
                                s_start,
                                n_end,
                            )
                        )
                        idx_s += 2
                    else:
                        merged_splits.append((s_lbl, s_txt, s_start, s_end))
                        idx_s += 1
                section_splits = merged_splits
        elif sched_num == "III":
            form_re = re.compile(r"(?m)^\s*([IVX]+(?:\s*[A-B])?)\s*\n\s*(Form\s+of\s+[^\n]+)")
            form_matches = list(form_re.finditer(text))
            for idx, m in enumerate(form_matches):
                f_start = m.start()
                f_end = form_matches[idx + 1].start() if idx + 1 < len(form_matches) else len(text)
                label = f"Form {m.group(1).strip()}: {m.group(2).strip()[:70]}"
                section_splits.append((label, text[f_start:f_end], f_start, f_end))

        if not section_splits:
            section_splits = [(f"{ordinal.title()} Schedule", text, 0, len(text))]

        entry_re = re.compile(r"(?m)^\s*(?:(?:\d+\s*)?\[)?\d{1,3}[A-Z]?\.\s+")
        raw_subchunks: list[tuple[str, str, int, int]] = []

        for sec_label, sec_text, sec_start, sec_end in section_splits:
            if len(sec_text.strip()) <= soft_max:
                raw_subchunks.append((sec_label, sec_text.strip(), sec_start, sec_end))
            else:
                grouped = _split_by_pattern_and_group(
                    sec_text, entry_re, target_size=target_size, soft_max=soft_max
                )
                for g_text, g_s, g_e in grouped:
                    tagged = (
                        g_text
                        if g_text.startswith(sec_label[:12])
                        else f"[{ordinal.title()} Schedule | {sec_label}]\n{g_text}"
                    )
                    raw_subchunks.append(
                        (sec_label, tagged, sec_start + g_s, sec_start + g_e)
                    )

        total_sc = len(raw_subchunks)
        for idx, (sec_label, content, c_start, c_end) in enumerate(raw_subchunks):
            sub_spans = _spans_for_slice(c_start, c_end, spans) or spans[:1]
            chunks.append(
                _build_region_chunk(
                    corpus_version=corpus_version,
                    source_pdf=source_pdf,
                    document_region="schedule",
                    unit_type="schedule_section",
                    unit_id=f"Schedule_{sched_num}",
                    section_label=sec_label,
                    content=content,
                    chunk_index=idx,
                    total_chunks=total_sc,
                    spans=sub_spans,
                    resolved_notes=resolved,
                    unresolved_notes=unresolved,
                    extra_metadata={
                        "schedule_number": sched_num,
                        "schedule_ordinal": ordinal,
                        "schedule_section": sec_label,
                        "referenced_articles": ref_arts,
                        "article_number": "",
                        "part_number": "",
                        "chapter_number": "",
                        "appendix_number": "",
                        "appendix_title": "",
                    },
                )
            )

    return chunks


def chunk_appendices(
    structure_data: dict[str, Any],
    cleaned_pages: dict[int, CleanedPage],
    target_size: int = 1200,
    soft_max: int = 1550,
    corpus_version: str = DEFAULT_CORPUS_VERSION,
    source_pdf: str = DEFAULT_SOURCE_PDF,
) -> list[LegalChunkV2]:
    """Chunk Appendices I–III independently."""
    chunks: list[LegalChunkV2] = []

    for app in structure_data.get("appendices", []):
        app_num = app["appendix_number"]
        app_title = app.get("title", f"Appendix {app_num}")
        start_p = int(app["start_page"])
        end_p = int(app["end_page"])

        text, spans, resolved, unresolved = _collect_region_pages(
            cleaned_pages, start_p, end_p
        )
        if not text:
            continue

        if len(text) <= soft_max:
            subchunks = [(f"Appendix {app_num}", text, 0, len(text))]
        else:
            sec_re = re.compile(
                r"(?m)^\s*(?:PART\s+[IVX]+|THE\s+FIRST\s+SCHEDULE|\d+\.\s+[A-Z][^\n]+)"
            )
            grouped = _split_by_pattern_and_group(
                text, sec_re, target_size=target_size, soft_max=soft_max
            )
            subchunks = [
                (
                    f"Appendix {app_num}",
                    g_text
                    if g_text.startswith("APPENDIX")
                    else f"[Appendix {app_num} | {app_title}]\n{g_text}",
                    g_s,
                    g_e,
                )
                for g_text, g_s, g_e in grouped
            ]

        total_ac = len(subchunks)
        for idx, (sec_label, content, c_start, c_end) in enumerate(subchunks):
            sub_spans = _spans_for_slice(c_start, c_end, spans) or spans[:1]
            candidate = _build_region_chunk(
                corpus_version=corpus_version,
                source_pdf=source_pdf,
                document_region="appendix",
                unit_type="appendix_section",
                unit_id=f"Appendix_{app_num}",
                section_label=sec_label,
                content=content,
                chunk_index=idx,
                total_chunks=total_ac,
                spans=sub_spans,
                resolved_notes=resolved,
                unresolved_notes=unresolved,
                extra_metadata={
                    "appendix_number": app_num,
                    "appendix_title": app_title,
                    "schedule_number": "",
                    "schedule_section": "",
                    "article_number": "",
                    "part_number": "",
                    "chapter_number": "",
                },
            )
            if app_num == "I" and candidate.id == OVERSIZED_APPENDIX_I_PARENT_ID:
                chunks.extend(
                    _split_appendix_i_part_iii_chunk(
                        full_region_text=text,
                        slice_start=c_start,
                        slice_end=c_end,
                        full_spans=spans,
                        resolved_notes=resolved,
                        unresolved_notes=unresolved,
                        parent_chunk_id=candidate.id,
                        parent_chunk_index=idx,
                        app_num=app_num,
                        app_title=app_title,
                        corpus_version=corpus_version,
                        source_pdf=source_pdf,
                    )
                )
            else:
                chunks.append(candidate)

    return chunks

