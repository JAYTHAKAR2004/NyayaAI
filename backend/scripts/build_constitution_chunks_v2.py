"""Offline CLI to build Production Legal-Aware Chunker v2 artifacts.

Reads `reports/constitution_audit/constitution_structure.json` and
`reports/constitution_audit/page_text.jsonl`, reconstructs the Constitution
into clean v2 chunks, verifies deterministic IDs across runs, and writes:
- `reports/constitution_chunks_v2/chunks.jsonl`
- `reports/constitution_chunks_v2/chunk_stats.json`
- `reports/constitution_chunks_v2/chunk_audit_report.md`

Does NOT touch ChromaDB, existing vectors, or ingestion_service.py.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

# Ensure `backend/` is importable when invoked as `python scripts/build_constitution_chunks_v2.py`
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.chunking.v2 import ChunkingReport, ConstitutionChunkerV2, LegalChunkV2

logger = logging.getLogger("build_constitution_chunks_v2")


def _render_markdown_report(
    report: ChunkingReport,
    deterministic_second_run: bool,
) -> str:
    ac = report.article_coverage
    sd = report.chunk_size_distribution
    cc = report.contamination_checks

    lines: list[str] = [
        "# NyayaAI Constitution Chunker v2 — Stage 1 Audit Report",
        "",
        f"- **Reconstruction Version:** `{report.reconstruction_version}`",
        f"- **Corpus Version:** `{report.corpus_version}`",
        f"- **Source PDF:** `{report.source_pdf}`",
        f"- **Total Chunks Emitted:** {report.total_chunks} "
        f"(Source-derived: {report.source_derived_chunks}, "
        f"Synthetic explanatory: {report.synthetic_records_count})",
        f"- **Deterministic ID Verified (Cross-Run Identical):** {deterministic_second_run and report.deterministic_id_verified}",
        f"- **ChromaDB Scalar Metadata Valid:** {report.metadata_scalar_valid}",
        "",
        "---",
        "",
        "## 1. Coverage Summary",
        "",
        "### Chunks by Document Region",
        "",
        "| Region | Chunk Count |",
        "| :--- | ---: |",
    ]
    for reg, cnt in report.chunks_by_region.items():
        lines.append(f"| {reg} | {cnt} |")

    lines.extend(
        [
            "",
            "### Chunks by Unit Type",
            "",
            "| Unit Type | Chunk Count |",
            "| :--- | ---: |",
        ]
    )
    for utype, cnt in report.chunks_by_unit_type.items():
        lines.append(f"| {utype} | {cnt} |")

    lines.extend(
        [
            "",
            "### Article Coverage & Multi-Page Reconstruction",
            "",
            f"- **Audited Articles in `constitution_structure.json`:** {ac['audited_articles_total']}",
            f"- **Reconstructed Articles:** {ac['reconstructed_articles_total']}",
            f"- **Unique Articles Chunked:** {ac['chunked_unique_articles']}",
            f"- **Missing From Chunks:** {ac['missing_from_chunks'] or 'None'}",
            f"- **Multi-Page Articles Reconstructed:** {report.multi_page_articles_reconstructed}",
            f"- **Active Articles:** {ac['active_articles']} | **Omitted Articles:** {ac['omitted_articles']} | "
            f"**Inserted:** {ac['inserted_articles']} | **Substituted:** {ac['substituted_articles']}",
            "",
            "### Schedule & Appendix Coverage",
            "",
            "| Schedule | Chunks |",
            "| :--- | ---: |",
        ]
    )
    for sc in report.schedule_coverage:
        lines.append(f"| Schedule {sc['schedule_number']} | {sc['chunks']} |")

    lines.extend(
        [
            "",
            "| Appendix | Chunks |",
            "| :--- | ---: |",
        ]
    )
    for ap in report.appendix_coverage:
        lines.append(f"| Appendix {ap['appendix_number']} | {ap['chunks']} |")

    lines.extend(
        [
            "",
            "## 2. Chunk Size Distribution (Source-Derived Chunks)",
            "",
            f"- **Count:** {sd['count']}",
            f"- **Min:** {sd['min']} chars | **Median:** {sd['median']} chars | "
            f"**Mean:** {sd['mean']} chars | **P95:** {sd['p95']} chars | **Max:** {sd['max']} chars",
            f"- **Chunks > 1,200 chars (soft target):** {sd['above_1200_count']}",
            f"- **Chunks > 1,500 chars (soft max):** {sd['above_1500_count']}",
            f"- **Chunks < 150 chars:** {sd['below_150_count']}",
            "",
            "## 3. Contamination & Integrity Checks",
            "",
            f"- **Running Header Leaks (`THE CONSTITUTION OF INDIA`):** {cc['running_header_leaks']}",
            f"- **Front-Matter / Contents Leaks (pp. 1–31):** {cc['front_matter_or_contents_leaks']}",
            f"- **Raw Footnote Block Leaks:** {cc['footnote_block_leaks']}",
            f"- **Duplicate Chunk IDs:** {cc['duplicate_chunk_ids']}",
            "",
            "## 4. Uncertain / Overlapping Boundaries",
            "",
            f"- **Count:** {len(report.uncertain_or_overlapping_boundaries)}",
        ]
    )
    for ub in report.uncertain_or_overlapping_boundaries[:25]:
        lines.append(
            f"  - Article `{ub['article_number']}` ({ub['status']}, pages {ub['pdf_pages']}): "
            f"{'; '.join(ub['notes'])}"
        )

    lines.extend(
        [
            "",
            "## 5. Unresolved / Ambiguous Footnote Associations",
            "",
            f"- **Total Unresolved Marker Instances:** {len(report.unresolved_or_ambiguous_footnotes)}",
        ]
    )
    for fn in report.unresolved_or_ambiguous_footnotes[:30]:
        lines.append(
            f"  - `{fn['unit_type']}` `{fn['unit_id']}` (PDF p.{fn['pdf_page_number']}, "
            f"marker `{fn['marker']}`): {fn['note']}"
        )

    lines.extend(
        [
            "",
            "## 6. Ambiguous Clause Markers Flagged",
            "",
            f"- **Count:** {len(report.ambiguous_clause_markers)}",
        ]
    )
    for ac_item in report.ambiguous_clause_markers[:20]:
        lines.append(
            f"  - Article `{ac_item['article_number']}` path `{ac_item['path']}`: "
            f"{ac_item['reason']}"
        )

    zl = report.zero_text_loss_validation or {}
    lines.extend(
        [
            "",
            "## 7. Zero-Text-Loss Validation (All 505 Articles)",
            "",
            f"- **Total Articles Checked:** {zl.get('total_articles', 0)}",
            f"- **Passed (`pass`):** {zl.get('passed_articles', 0)}",
            f"- **Failed:** {zl.get('failed_articles', 0)}",
            f"- **Uncertain:** {zl.get('uncertain_articles', 0)}",
            f"- **Total Missing Characters:** {zl.get('total_missing_characters', 0)}",
            f"- **Total Duplicate Characters:** {zl.get('total_duplicate_characters', 0)}",
            f"- **Total Unmatched Characters:** {zl.get('total_unmatched_characters', 0)}",
        ]
    )
    mismatches = zl.get("mismatches", [])
    if mismatches:
        lines.append("")
        lines.append("### Mismatches / Uncertain Cases")
        lines.append("")
        for mm in mismatches:
            lines.append(
                f"- Article `{mm['article_number']}` (`{mm['validation_status']}`): "
                f"recon={mm['reconstructed_characters']}, emit={mm['emitted_characters']}, "
                f"missing={mm['missing_characters']}, dup={mm['duplicate_characters']}, "
                f"unmatched={mm['unmatched_characters']}"
            )

    lines.extend(
        [
            "",
            "### Full Article Audit Table",
            "",
            "| article_number | reconstructed_characters | emitted_characters | missing_characters | duplicate_characters | validation_status |",
            "| :--- | ---: | ---: | ---: | ---: | :--- |",
        ]
    )
    for row in zl.get("articles", []):
        lines.append(
            f"| {row['article_number']} | {row['reconstructed_characters']} | "
            f"{row['emitted_characters']} | {row['missing_characters']} | "
            f"{row['duplicate_characters']} | {row['validation_status']} |"
        )

    return "\n".join(lines) + "\n"


def write_deliverables(
    output_dir: Path,
    chunks: list[LegalChunkV2],
    report: ChunkingReport,
    deterministic_second_run: bool,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    # 1. chunks.jsonl
    chunks_path = output_dir / "chunks.jsonl"
    with chunks_path.open("w", encoding="utf-8") as f:
        for ch in chunks:
            f.write(json.dumps(ch.to_jsonl_dict(), ensure_ascii=False) + "\n")

    # 2. chunk_stats.json
    stats_payload = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "deterministic_second_run_verified": deterministic_second_run,
        **asdict(report),
    }
    stats_path = output_dir / "chunk_stats.json"
    with stats_path.open("w", encoding="utf-8") as f:
        json.dump(stats_payload, f, indent=2, ensure_ascii=False)

    # 3. chunk_audit_report.md
    report_path = output_dir / "chunk_audit_report.md"
    report_path.write_text(
        _render_markdown_report(report, deterministic_second_run),
        encoding="utf-8",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build offline Constitution Chunker v2 artifacts (Stage 1)."
    )
    parser.add_argument(
        "--structure",
        type=Path,
        default=Path("reports/constitution_audit/constitution_structure.json"),
    )
    parser.add_argument(
        "--page-text",
        type=Path,
        default=Path("reports/constitution_audit/page_text.jsonl"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/constitution_chunks_v2"),
    )
    parser.add_argument("--target-size", type=int, default=1200)
    parser.add_argument("--soft-max", type=int, default=1500)
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args()

    chunker = ConstitutionChunkerV2(
        target_chunk_size=args.target_size,
        soft_max_chunk_size=args.soft_max,
    )
    chunks_run1, report = chunker.run(args.structure, args.page_text)
    chunks_run2, _ = chunker.run(args.structure, args.page_text)

    deterministic_second_run = [c.id for c in chunks_run1] == [c.id for c in chunks_run2]
    if not deterministic_second_run:
        logger.error("Determinism check failed: chunk IDs differed across two runs!")
        return 1

    write_deliverables(args.output_dir, chunks_run1, report, deterministic_second_run)

    zl = report.zero_text_loss_validation or {}
    logger.info(
        "Chunker v2 complete: %d total chunks (%d source-derived, %d synthetic) | "
        "articles=%d/%d | multi-page=%d | zero_loss=%d/%d | deterministic=%s | scalar_valid=%s",
        report.total_chunks,
        report.source_derived_chunks,
        report.synthetic_records_count,
        report.article_coverage["chunked_unique_articles"],
        report.article_coverage["audited_articles_total"],
        report.multi_page_articles_reconstructed,
        zl.get("passed_articles", 0),
        zl.get("total_articles", 0),
        deterministic_second_run,
        report.metadata_scalar_valid,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

