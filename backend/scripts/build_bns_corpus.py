"""Offline CLI to build and validate the Phase 9.2 BNS corpus.

Reads ONLY the verified original Gazette PDF:
  `backend/data/legal_docs/bns_2023_official_gazette_original.pdf`

Verifies its SHA-256 against:
  `backend/data/legal_sources/bns/bns_source_manifest.json`

Writes outputs strictly under `backend/data/legal_corpus/bns/`:
  - `bns_sections.jsonl`
  - `bns_chunks.jsonl`
  - `bns_extraction_manifest.json`
  - `bns_extraction_warnings.json`

Does NOT touch Gemini, embeddings, ChromaDB, PostgreSQL, Constitution, or BNSS.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean, median

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.chunking.bns import (  # noqa: E402
    BNS_ACT_NAME,
    BNS_ACT_NUMBER,
    BNS_DOCUMENT_ID,
    BNS_EXTRACTION_METHOD,
    BNS_GAZETTE_IDENTIFIER,
    BNS_SOURCE_FILE,
    BNS_SOURCE_VERSION,
    chunk_bns_sections,
    compute_bytes_sha256,
    extract_bns_pdf_pages,
    parse_bns_sections,
    serialize_jsonl_bytes,
    validate_bns_corpus,
    verify_source_pdf_hash,
)
from app.rag.chunking.bns.validator import validate_written_jsonl_file  # noqa: E402


def run_bns_pipeline(
    pdf_path: Path,
    source_manifest_path: Path,
    output_dir: Path,
    target_chunk_size: int = 1400,
    max_chunk_size: int = 1800,
) -> dict:
    """Execute BNS extraction, parsing, chunking, reproducibility check, and validation."""
    source_sha256 = verify_source_pdf_hash(pdf_path, source_manifest_path)

    # Pass 1
    pages_1, ext_warnings_1 = extract_bns_pdf_pages(pdf_path)
    sections_1, parse_warnings_1 = parse_bns_sections(
        pages_1, source_sha256=source_sha256, initial_warnings=ext_warnings_1
    )
    chunks_1, chunk_warnings_1 = chunk_bns_sections(
        sections_1,
        target_chunk_size=target_chunk_size,
        max_chunk_size=max_chunk_size,
    )
    all_warnings = parse_warnings_1 + chunk_warnings_1

    sections_bytes_1 = serialize_jsonl_bytes([s.to_dict() for s in sections_1])
    chunks_bytes_1 = serialize_jsonl_bytes([c.to_dict() for c in chunks_1])

    # Pass 2 (deterministic reproducibility check from scratch)
    pages_2, ext_warnings_2 = extract_bns_pdf_pages(pdf_path)
    sections_2, _ = parse_bns_sections(
        pages_2, source_sha256=source_sha256, initial_warnings=ext_warnings_2
    )
    chunks_2, _ = chunk_bns_sections(
        sections_2,
        target_chunk_size=target_chunk_size,
        max_chunk_size=max_chunk_size,
    )
    sections_bytes_2 = serialize_jsonl_bytes([s.to_dict() for s in sections_2])
    chunks_bytes_2 = serialize_jsonl_bytes([c.to_dict() for c in chunks_2])

    validation = validate_bns_corpus(
        sections=sections_1,
        chunks=chunks_1,
        expected_source_sha256=source_sha256,
        sections_jsonl_bytes=sections_bytes_1,
        chunks_jsonl_bytes=chunks_bytes_1,
        recheck_sections_bytes=sections_bytes_2,
        recheck_chunks_bytes=chunks_bytes_2,
    )
    if not validation["valid"]:
        raise RuntimeError(f"BNS corpus validation failed: {validation['errors']}")

    output_dir.mkdir(parents=True, exist_ok=True)
    sections_path = output_dir / "bns_sections.jsonl"
    chunks_path = output_dir / "bns_chunks.jsonl"
    warnings_path = output_dir / "bns_extraction_warnings.json"
    manifest_path = output_dir / "bns_extraction_manifest.json"

    sections_path.write_bytes(sections_bytes_1)
    chunks_path.write_bytes(chunks_bytes_1)

    sections_written_cnt = validate_written_jsonl_file(sections_path)
    chunks_written_cnt = validate_written_jsonl_file(chunks_path)

    warning_dicts = [w.to_dict() for w in all_warnings]
    warnings_bytes = (
        json.dumps(
            {
                "document_id": BNS_DOCUMENT_ID,
                "total_warnings": len(warning_dicts),
                "by_code": dict(Counter(w.code for w in all_warnings)),
                "by_severity": dict(Counter(w.severity for w in all_warnings)),
                "warnings": warning_dicts,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    ).encode("utf-8")
    warnings_path.write_bytes(warnings_bytes)

    char_lengths = [len(c.content) for c in chunks_1]
    extraction_manifest = {
        "schema_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "document_id": BNS_DOCUMENT_ID,
        "act_name": BNS_ACT_NAME,
        "act_number": BNS_ACT_NUMBER,
        "gazette_identifier": BNS_GAZETTE_IDENTIFIER,
        "source_file": BNS_SOURCE_FILE,
        "source_sha256": source_sha256,
        "source_version": BNS_SOURCE_VERSION,
        "extraction_method": BNS_EXTRACTION_METHOD,
        "chunker_config": {
            "target_chunk_size": target_chunk_size,
            "max_chunk_size": max_chunk_size,
        },
        "counts": {
            "pdf_pages": len(pages_1),
            "chapters_extracted": validation["chapters_count"],
            "sections_extracted": sections_written_cnt,
            "chunks_generated": chunks_written_cnt,
            "multi_chunk_sections": sum(
                1 for sec_n in set(c.section_number for c in chunks_1)
                if sum(1 for c in chunks_1 if c.section_number == sec_n) > 1
            ),
            "chunk_type_distribution": dict(Counter(c.chunk_type for c in chunks_1)),
            "explanations_total": sum(s.explanation_count for s in sections_1),
            "illustrations_total": sum(s.illustration_count for s in sections_1),
            "provisos_total": sum(s.proviso_count for s in sections_1),
            "warnings_total": len(warning_dicts),
        },
        "chunk_char_stats": {
            "min": min(char_lengths),
            "median": int(median(char_lengths)),
            "mean": round(mean(char_lengths), 1),
            "max": max(char_lengths),
        },
        "output_hashes_sha256": {
            "bns_sections.jsonl": compute_bytes_sha256(sections_bytes_1),
            "bns_chunks.jsonl": compute_bytes_sha256(chunks_bytes_1),
            "bns_extraction_warnings.json": compute_bytes_sha256(warnings_bytes),
        },
        "validation": validation,
    }
    manifest_bytes = (
        json.dumps(extraction_manifest, indent=2, ensure_ascii=False) + "\n"
    ).encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)

    return extraction_manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Build offline deterministic BNS corpus.")
    parser.add_argument(
        "--pdf",
        type=Path,
        default=BACKEND_ROOT / "data" / "legal_docs" / "bns_2023_official_gazette_original.pdf",
    )
    parser.add_argument(
        "--source-manifest",
        type=Path,
        default=BACKEND_ROOT / "data" / "legal_sources" / "bns" / "bns_source_manifest.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=BACKEND_ROOT / "data" / "legal_corpus" / "bns",
    )
    parser.add_argument("--target-chunk-size", type=int, default=1400)
    parser.add_argument("--max-chunk-size", type=int, default=1800)
    args = parser.parse_args()

    manifest = run_bns_pipeline(
        pdf_path=args.pdf,
        source_manifest_path=args.source_manifest,
        output_dir=args.output_dir,
        target_chunk_size=args.target_chunk_size,
        max_chunk_size=args.max_chunk_size,
    )
    print(json.dumps(manifest["counts"], indent=2))
    print(json.dumps(manifest["output_hashes_sha256"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
