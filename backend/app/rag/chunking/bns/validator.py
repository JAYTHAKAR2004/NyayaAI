"""Automated integrity and reproducibility validator for BNS Phase 9.2 corpus."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.rag.chunking.bns.models import (
    BnsChunkRecord,
    BnsSectionRecord,
    compute_bytes_sha256,
)

EXPECTED_CHAPTERS = [
    "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
    "XI", "XII", "XIII", "XIV", "XV", "XVI", "XVII", "XVIII", "XIX", "XX",
]
EXPECTED_SECTION_COUNT = 358

REQUIRED_CHUNK_FIELDS = {
    "document_id",
    "document_type",
    "act_name",
    "act_number",
    "year",
    "chapter_number",
    "chapter_title",
    "section_number",
    "section_title",
    "subsection_number",
    "clause_number",
    "chunk_id",
    "chunk_index",
    "chunk_type",
    "content",
    "source_file",
    "source_page_start",
    "source_page_end",
    "gazette_identifier",
    "source_sha256",
    "source_version",
    "extraction_method",
}


def serialize_jsonl_bytes(records: list[dict[str, Any]]) -> bytes:
    """Serialize records into deterministic UTF-8 LF-delimited JSONL bytes."""
    lines = [json.dumps(rec, ensure_ascii=False) for rec in records]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _strip_chunk_header_prefix(content: str, sec: BnsSectionRecord) -> str:
    """Recover exact statutory body from a chunk's content for zero-text-loss validation."""
    lines = content.splitlines()
    if not lines:
        return ""
    first = lines[0]
    if first.startswith("[Continued: Section ") or re.match(rf"^{re.escape(sec.section_number)}\.\s*", first):
        return "\n".join(lines[1:]).strip()
    return content.strip()


def validate_bns_corpus(
    sections: list[BnsSectionRecord],
    chunks: list[BnsChunkRecord],
    expected_source_sha256: str,
    sections_jsonl_bytes: bytes | None = None,
    chunks_jsonl_bytes: bytes | None = None,
    recheck_sections_bytes: bytes | None = None,
    recheck_chunks_bytes: bytes | None = None,
) -> dict[str, Any]:
    """Run all 12 mandatory BNS Phase 9.2 corpus validation checks."""
    errors: list[str] = []

    # 1. Exactly 358 expected sections 1..358, no duplicates, no gaps
    sec_nums = [int(s.section_number) for s in sections if s.section_number.isdigit()]
    missing_sections = [n for n in range(1, EXPECTED_SECTION_COUNT + 1) if n not in sec_nums]
    duplicate_sections = sorted({n for n in sec_nums if sec_nums.count(n) > 1})
    if len(sections) != EXPECTED_SECTION_COUNT or missing_sections or duplicate_sections:
        errors.append(
            f"Section coverage invalid: count={len(sections)}, "
            f"missing={missing_sections}, duplicates={duplicate_sections}"
        )

    # 2. Exactly 20 expected chapters in sequence
    chapters_seen: list[str] = []
    for s in sections:
        if s.chapter_number not in chapters_seen:
            chapters_seen.append(s.chapter_number)
    if chapters_seen != EXPECTED_CHAPTERS:
        errors.append(f"Chapter sequence mismatch: got {chapters_seen}")

    # 3. Every section assigned to valid chapter + non-empty chapter title
    invalid_ch_sections = [
        s.section_number
        for s in sections
        if s.chapter_number not in EXPECTED_CHAPTERS or not s.chapter_title.strip()
    ]
    if invalid_ch_sections:
        errors.append(f"Sections with invalid/empty chapter assignment: {invalid_ch_sections}")

    # 4 & 5. Every chunk references existing section, has required metadata keys & non-empty content
    sec_by_num = {s.section_number: s for s in sections}
    orphan_chunks: list[str] = []
    empty_chunks: list[str] = []
    missing_fields_chunks: list[str] = []

    chunks_by_sec: dict[str, list[BnsChunkRecord]] = {}
    for ch in chunks:
        if ch.section_number not in sec_by_num:
            orphan_chunks.append(ch.chunk_id)
        if not ch.content.strip():
            empty_chunks.append(ch.chunk_id)
        rec = ch.to_dict()
        if not REQUIRED_CHUNK_FIELDS.issubset(rec.keys()):
            missing_fields_chunks.append(ch.chunk_id)
        if ch.source_sha256 != expected_source_sha256:
            errors.append(f"Chunk {ch.chunk_id} source_sha256 mismatch")
        chunks_by_sec.setdefault(ch.section_number, []).append(ch)

    if orphan_chunks:
        errors.append(f"Chunks referencing unknown sections: {orphan_chunks[:10]}")
    if empty_chunks:
        errors.append(f"Empty chunks detected: {empty_chunks[:10]}")
    if missing_fields_chunks:
        errors.append(f"Chunks missing required metadata fields: {missing_fields_chunks[:10]}")

    # 6. No synthetic legal sections
    synthetic = [
        s.section_number
        for s in sections
        if not s.section_number.isdigit() or not (1 <= int(s.section_number) <= EXPECTED_SECTION_COUNT)
    ]
    if synthetic:
        errors.append(f"Unexpected synthetic/non-canonical sections: {synthetic}")

    # 7. Missing section titles audit (must not silently fabricate)
    missing_titles = [s.section_number for s in sections if not s.section_title]
    if missing_titles:
        errors.append(f"Sections missing extracted marginal title: {missing_titles}")

    # 8. Zero-text-loss & structural marker preservation across chunks
    text_mismatches: list[str] = []
    for s in sections:
        sec_chunks = sorted(chunks_by_sec.get(s.section_number, []), key=lambda c: c.chunk_index)
        reconstructed = " ".join(
            " ".join(_strip_chunk_header_prefix(c.content, s).split())
            for c in sec_chunks
        ).strip()
        expected_body = " ".join(s.raw_body_text.split()).strip()
        if reconstructed != expected_body:
            text_mismatches.append(s.section_number)
    if text_mismatches:
        errors.append(f"Zero-text-loss mismatch in sections: {text_mismatches[:10]}")

    # 9. Source hash verification confirmed by caller hash match
    # 10. UTF-8 JSONL validity check
    if sections_jsonl_bytes is not None:
        try:
            for line in sections_jsonl_bytes.decode("utf-8").splitlines():
                if line.strip():
                    json.loads(line)
        except Exception as ex:
            errors.append(f"Invalid sections JSONL: {ex}")

    if chunks_jsonl_bytes is not None:
        try:
            for line in chunks_jsonl_bytes.decode("utf-8").splitlines():
                if line.strip():
                    json.loads(line)
        except Exception as ex:
            errors.append(f"Invalid chunks JSONL: {ex}")

    # 11. Unique deterministic chunk IDs
    chunk_ids = [c.chunk_id for c in chunks]
    if len(set(chunk_ids)) != len(chunk_ids):
        errors.append("Duplicate chunk_id values detected")

    # 12. Reproducibility verification across independent run
    reproducible: bool | None = None
    if sections_jsonl_bytes is not None and recheck_sections_bytes is not None:
        repro_sec = compute_bytes_sha256(sections_jsonl_bytes) == compute_bytes_sha256(
            recheck_sections_bytes
        )
        repro_chk = (
            chunks_jsonl_bytes is not None
            and recheck_chunks_bytes is not None
            and compute_bytes_sha256(chunks_jsonl_bytes)
            == compute_bytes_sha256(recheck_chunks_bytes)
        )
        reproducible = repro_sec and repro_chk
        if not reproducible:
            errors.append("Pipeline outputs were not byte-identical across consecutive runs")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "sections_count": len(sections),
        "chapters_count": len(chapters_seen),
        "chunks_count": len(chunks),
        "missing_sections": missing_sections,
        "duplicate_sections": duplicate_sections,
        "missing_titles": missing_titles,
        "text_mismatch_sections": text_mismatches,
        "unique_chunk_ids": len(set(chunk_ids)) == len(chunk_ids),
        "reproducible": reproducible,
    }


def validate_written_jsonl_file(path: Path) -> int:
    """Parse every line of a persisted UTF-8 JSONL file and return record count."""
    count = 0
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                json.loads(line)
                count += 1
    return count
