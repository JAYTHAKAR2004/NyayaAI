"""Deterministic, structure-preserving chunker for Bharatiya Nyaya Sanhita, 2023."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.rag.chunking.bns.models import (
    BnsChunkRecord,
    BnsExtractionWarning,
    BnsSectionRecord,
    ChunkType,
    make_bns_chunk_id,
)

SUBSECTION_LINE_RE = re.compile(r"^(?:(\d{1,3})\.\s*)?\((\d+)\)\s*(?=[A-Za-z“\"'])")
CLAUSE_LINE_RE = re.compile(r"^\(([a-z]{1,3}|[ivxlc]+)\)\s*(?=[A-Za-z“\"'])")
EXPLANATION_START_RE = re.compile(r"^Explanation(?:\s+\d+)?\.—")
ILLUSTRATION_START_RE = re.compile(r"^Illustrations?\.—|^Illustrations?\.$")
PROVISO_START_RE = re.compile(r"^Provided\s+that\b")


@dataclass
class _StructuralUnit:
    unit_type: ChunkType
    subsection_number: str | None
    clause_number: str | None
    text: str


def _split_long_unit_by_sentences(
    text: str,
    max_chunk_size: int,
) -> list[str]:
    """Deterministic sentence-boundary fallback only when a single atomic block exceeds max size."""
    if len(text) <= max_chunk_size:
        return [text]

    parts: list[str] = []
    sentences = re.split(r"(?<=[.;:])\s+(?=[A-Z(“\"'])", text)
    if len(sentences) <= 1:
        # Word-safe split by lines if no clear sentence break exists
        sentences = text.splitlines()

    buf = ""
    for piece in sentences:
        candidate = f"{buf} {piece}".strip() if buf else piece
        if buf and len(candidate) > max_chunk_size:
            parts.append(buf)
            buf = piece
        else:
            buf = candidate
    if buf:
        parts.append(buf)
    return parts if parts else [text]


def _decompose_section_into_units(raw_body: str) -> list[_StructuralUnit]:
    """Split a long section cleanly at subsection, clause, proviso, explanation, and illustration boundaries."""
    lines = raw_body.splitlines()
    units: list[_StructuralUnit] = []
    buf: list[str] = []
    cur_type: ChunkType = "section_intro"
    cur_sub: str | None = None
    cur_clause: str | None = None

    def flush() -> None:
        if not buf:
            return
        text = "\n".join(buf).strip()
        if text:
            units.append(
                _StructuralUnit(
                    unit_type=cur_type,
                    subsection_number=cur_sub,
                    clause_number=cur_clause,
                    text=text,
                )
            )
        buf.clear()

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue

        # Top-level subsection start `(1)`, `(2)`, ... (including `2. (1)` on line 0)
        sub_m = SUBSECTION_LINE_RE.match(stripped)
        if sub_m and (idx > 0 or sub_m.group(1) is not None):
            flush()
            cur_sub = sub_m.group(2)
            cur_clause = None
            cur_type = "subsection_block"
            buf.append(stripped)
            continue

        # Proviso boundary
        if PROVISO_START_RE.match(stripped):
            flush()
            cur_type = "proviso_block"
            buf.append(stripped)
            continue

        # Explanation boundary (atomic)
        if EXPLANATION_START_RE.match(stripped):
            flush()
            cur_type = "explanation_block"
            buf.append(stripped)
            continue

        # Illustration block start (atomic)
        if ILLUSTRATION_START_RE.match(stripped):
            flush()
            cur_type = "illustration_block"
            buf.append(stripped)
            continue

        # Clause boundary `(a)`, `(b)`, `(c)` inside non-illustration body
        if cur_type != "illustration_block":
            cl_m = CLAUSE_LINE_RE.match(stripped)
            if cl_m:
                flush()
                cur_clause = cl_m.group(1)
                cur_type = "clause_block"
                buf.append(stripped)
                continue

        buf.append(stripped)

    flush()
    return units


def chunk_bns_sections(
    sections: list[BnsSectionRecord],
    target_chunk_size: int = 1400,
    max_chunk_size: int = 1800,
) -> tuple[list[BnsChunkRecord], list[BnsExtractionWarning]]:
    """Convert parsed BNS sections into deterministic retrieval chunks."""
    chunks: list[BnsChunkRecord] = []
    warnings: list[BnsExtractionWarning] = []

    for sec in sections:
        heading = f"{sec.section_number}. {sec.section_title}" if sec.section_title else f"{sec.section_number}."
        full_content = f"{heading}\n{sec.raw_body_text}"

        if len(full_content) <= max_chunk_size:
            cid = make_bns_chunk_id(sec.source_version, sec.section_number, 0, full_content)
            chunks.append(
                BnsChunkRecord(
                    document_id=sec.document_id,
                    document_type=sec.document_type,
                    act_name=sec.act_name,
                    act_number=sec.act_number,
                    year=sec.year,
                    chapter_number=sec.chapter_number,
                    chapter_title=sec.chapter_title,
                    section_number=sec.section_number,
                    section_title=sec.section_title,
                    subsection_number=sec.subsection_numbers[0]
                    if len(sec.subsection_numbers) == 1
                    else None,
                    clause_number=None,
                    chunk_id=cid,
                    chunk_index=0,
                    chunk_type="section_full",
                    content=full_content,
                    source_file=sec.source_file,
                    source_page_start=sec.source_page_start,
                    source_page_end=sec.source_page_end,
                    gazette_identifier=sec.gazette_identifier,
                    source_sha256=sec.source_sha256,
                    source_version=sec.source_version,
                    extraction_method=sec.extraction_method,
                )
            )
            continue

        # Long section: decompose cleanly at structural boundaries
        raw_units = _decompose_section_into_units(sec.raw_body_text)

        # Keep Explanations / Illustrations / Provisos intact; only split oversized plain clauses/subsections
        expanded_units: list[_StructuralUnit] = []
        for u in raw_units:
            if len(u.text) > max_chunk_size and u.unit_type not in (
                "explanation_block",
                "illustration_block",
                "proviso_block",
            ):
                pieces = _split_long_unit_by_sentences(u.text, max_chunk_size - len(heading) - 32)
                for p_text in pieces:
                    expanded_units.append(
                        _StructuralUnit(
                            unit_type=u.unit_type,
                            subsection_number=u.subsection_number,
                            clause_number=u.clause_number,
                            text=p_text,
                        )
                    )
            else:
                if len(u.text) > max_chunk_size:
                    warnings.append(
                        BnsExtractionWarning(
                            code="ATOMIC_EXPLANATION_OR_ILLUSTRATION_KEPT_INTACT",
                            severity="info",
                            page_number=sec.source_page_start,
                            section_number=sec.section_number,
                            message=(
                                f"Kept oversized atomic {u.unit_type} ({len(u.text)} chars) intact "
                                "without mid-block split."
                            ),
                            raw_excerpt=u.text[:120],
                        )
                    )
                expanded_units.append(u)

        # Group consecutive small structural units up to target_chunk_size
        groups: list[list[_StructuralUnit]] = []
        cur_group: list[_StructuralUnit] = []
        cur_len = 0
        header_reserve = len(heading) + 28

        for u in expanded_units:
            add_len = len(u.text) + (1 if cur_group else 0)
            if cur_group and (header_reserve + cur_len + add_len) > target_chunk_size:
                groups.append(cur_group)
                cur_group = [u]
                cur_len = len(u.text)
            else:
                cur_group.append(u)
                cur_len += add_len
        if cur_group:
            groups.append(cur_group)

        for idx, grp in enumerate(groups):
            body_text = "\n".join(u.text for u in grp)
            if idx == 0:
                chunk_text = f"{heading}\n{body_text}"
            else:
                chunk_text = f"[Continued: Section {heading}]\n{body_text}"

            subs = sorted({u.subsection_number for u in grp if u.subsection_number is not None})
            cls = sorted({u.clause_number for u in grp if u.clause_number is not None})
            sub_val = subs[0] if len(subs) == 1 else None
            clause_val = cls[0] if len(subs) <= 1 and len(cls) == 1 else None

            if len(grp) == 1:
                ctype: ChunkType = grp[0].unit_type
            elif sub_val is not None:
                ctype = "subsection_block"
            else:
                ctype = "section_continuation" if idx > 0 else "section_intro"

            cid = make_bns_chunk_id(sec.source_version, sec.section_number, idx, chunk_text)
            chunks.append(
                BnsChunkRecord(
                    document_id=sec.document_id,
                    document_type=sec.document_type,
                    act_name=sec.act_name,
                    act_number=sec.act_number,
                    year=sec.year,
                    chapter_number=sec.chapter_number,
                    chapter_title=sec.chapter_title,
                    section_number=sec.section_number,
                    section_title=sec.section_title,
                    subsection_number=sub_val,
                    clause_number=clause_val,
                    chunk_id=cid,
                    chunk_index=idx,
                    chunk_type=ctype,
                    content=chunk_text,
                    source_file=sec.source_file,
                    source_page_start=sec.source_page_start,
                    source_page_end=sec.source_page_end,
                    gazette_identifier=sec.gazette_identifier,
                    source_sha256=sec.source_sha256,
                    source_version=sec.source_version,
                    extraction_method=sec.extraction_method,
                )
            )

    return chunks, warnings
