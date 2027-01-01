"""Read-only M2-12 legal corpus governance, quality audit, review tracking, and dry-run preflight.

Guarantees:
- Strictly offline / read-only: NEVER calls Gemini APIs, NEVER mutates ChromaDB or PostgreSQL,
  NEVER activates indexing flags.
- Dry-run is the default and only execution mode supported by this module.
- Never fabricates official source URLs, legal approval, or billing charges.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[1]
UNVERIFIED_SOURCE_LABEL = "UNVERIFIED — OFFICIAL SOURCE EVIDENCE REQUIRED"

VALID_LEGAL_STATUSES = frozenset(
    {
        "in_force",
        "partially_in_force",
        "repealed",
        "superseded",
        "not_yet_effective",
        "unknown_unverified",
    }
)
VALID_REVIEW_STATUSES = frozenset(
    {
        "PENDING",
        "UNDER_REVIEW",
        "APPROVED",
        "REJECTED",
        "NEEDS_SOURCE_VERIFICATION",
    }
)

_WHITESPACE_RE = re.compile(r"\s+")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _normalize_for_dup_check(text: str) -> str:
    return hashlib.sha256(_WHITESPACE_RE.sub(" ", text.strip().lower()).encode("utf-8")).hexdigest()


def _estimate_tokens(chars: int, words: int) -> dict[str, int]:
    """Local heuristic token estimates (no Gemini API calls)."""
    return {
        "low": round(words * 1.35),
        "mid": round(chars / 4.0),
        "high": round(chars / 3.0),
    }


def _estimate_cost_usd(tokens: dict[str, int], price_per_1m: float = 0.15) -> dict[str, float]:
    """Approximate cost estimate only — NOT confirmed billing."""
    return {k: round((v / 1_000_000.0) * price_per_1m, 4) for k, v in tokens.items()}


def is_valid_iso_date(value: str | None) -> bool:
    if value is None:
        return True
    return bool(_ISO_DATE_RE.match(value.strip()))


def build_governance_source_registry(backend_root: Path = BACKEND_ROOT) -> list[dict[str, Any]]:
    """Return centralized 18-field legal source registry grounded in actual disk artifacts."""
    docs_dir = backend_root / "data/legal_docs"
    const_pdf = docs_dir / "constitution.pdf"
    bns_pdf = docs_dir / "bns_2023_official_gazette_original.pdf"
    bnss_pdf = docs_dir / "Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf"
    bns_manifest_path = backend_root / "data/legal_sources/bns/bns_source_manifest.json"

    bns_url = UNVERIFIED_SOURCE_LABEL
    bns_retrieved = None
    bns_pub = "2023-12-25"
    bns_comm = "2024-07-01"
    bns_manifest_sha = None
    if bns_manifest_path.is_file():
        manifest = json.loads(bns_manifest_path.read_text(encoding="utf-8"))
        orig = (manifest.get("artifacts") or {}).get("original_official_binary") or {}
        bns_url = orig.get("official_source_url") or UNVERIFIED_SOURCE_LABEL
        bns_retrieved = orig.get("download_timestamp_utc")
        bns_manifest_sha = orig.get("sha256")
        bns_pub = (manifest.get("document") or {}).get("gazette_publication_date") or bns_pub
        bns_comm = (manifest.get("commencement") or {}).get("general_commencement_date") or bns_comm

    return [
        {
            "source_id": "constitution_of_india_v2",
            "source_name": "The Constitution of India (Pocket 6th Ed. 2026)",
            "issuing_authority": "Legislative Department, Ministry of Law and Justice, Government of India",
            "official_source_url": UNVERIFIED_SOURCE_LABEL,
            "local_filename": "backend/data/legal_docs/constitution.pdf",
            "sha256_checksum": _sha256_file(const_pdf) if const_pdf.is_file() else None,
            "retrieval_timestamp": None,
            "publication_date": None,
            "commencement_date": "1950-01-26",
            "effective_date": "1950-01-26",
            "amendment_version": "constitution_2026_pocket_6th_ed",
            "language": "en",
            "jurisdiction": "India (Central / Constitutional)",
            "legal_status": "in_force",
            "supersedes_version": None,
            "source_format": "pdf",
            "provenance_status": "LOCAL_ARTIFACT_PRESENT_URL_UNVERIFIED",
            "legal_review_status": "PENDING",
        },
        {
            "source_id": "bns_2023",
            "source_name": "The Bharatiya Nyaya Sanhita, 2023 (Act No. 45 of 2023)",
            "issuing_authority": "Ministry of Law and Justice (Legislative Department), Government of India",
            "official_source_url": bns_url,
            "local_filename": "backend/data/legal_docs/bns_2023_official_gazette_original.pdf",
            "sha256_checksum": _sha256_file(bns_pdf) if bns_pdf.is_file() else bns_manifest_sha,
            "retrieval_timestamp": bns_retrieved,
            "publication_date": bns_pub,
            "commencement_date": bns_comm,
            "effective_date": bns_comm,
            "amendment_version": "official_gazette_enacted_2023_12_25",
            "language": "en",
            "jurisdiction": "India (Central / Criminal Substantive)",
            "legal_status": "partially_in_force",
            "supersedes_version": "ipc_1860 (subject to s.358 savings & s.106(2) non-commencement)",
            "source_format": "pdf",
            "provenance_status": "OFFICIAL_GAZETTE_CAPTURED_CA_CHAIN_NOT_OFFLINE_VERIFIED",
            "legal_review_status": "PENDING",
        },
        {
            "source_id": "bnss_2023",
            "source_name": "The Bharatiya Nagarik Suraksha Sanhita, 2023",
            "issuing_authority": "Ministry of Law and Justice, Government of India",
            "official_source_url": UNVERIFIED_SOURCE_LABEL,
            "local_filename": "backend/data/legal_docs/Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf",
            "sha256_checksum": _sha256_file(bnss_pdf) if bnss_pdf.is_file() else None,
            "retrieval_timestamp": None,
            "publication_date": None,
            "commencement_date": None,
            "effective_date": None,
            "amendment_version": "unextracted_deferred",
            "language": "en",
            "jurisdiction": "India (Central / Criminal Procedure)",
            "legal_status": "unknown_unverified",
            "supersedes_version": "CrPC 1973 (not ingested)",
            "source_format": "pdf",
            "provenance_status": UNVERIFIED_SOURCE_LABEL,
            "legal_review_status": "NEEDS_SOURCE_VERIFICATION",
        },
        {
            "source_id": "ipc_1860",
            "source_name": "The Indian Penal Code, 1860 (Act No. 45 of 1860)",
            "issuing_authority": "Government of India (Historical Statute)",
            "official_source_url": UNVERIFIED_SOURCE_LABEL,
            "local_filename": None,
            "sha256_checksum": None,
            "retrieval_timestamp": None,
            "publication_date": "1860-10-06",
            "commencement_date": "1862-01-01",
            "effective_date": "1862-01-01",
            "amendment_version": "source_missing",
            "language": "en",
            "jurisdiction": "India (Historical / Pre-2024-07-01)",
            "legal_status": "repealed",
            "supersedes_version": None,
            "source_format": None,
            "provenance_status": UNVERIFIED_SOURCE_LABEL,
            "legal_review_status": "NEEDS_SOURCE_VERIFICATION",
        },
        {
            "source_id": "bsa_2023",
            "source_name": "The Bharatiya Sakshya Adhiniyam, 2023",
            "issuing_authority": "Ministry of Law and Justice, Government of India",
            "official_source_url": UNVERIFIED_SOURCE_LABEL,
            "local_filename": None,
            "sha256_checksum": None,
            "retrieval_timestamp": None,
            "publication_date": None,
            "commencement_date": None,
            "effective_date": None,
            "amendment_version": "source_missing",
            "language": "en",
            "jurisdiction": "India (Central / Evidence)",
            "legal_status": "unknown_unverified",
            "supersedes_version": "Indian Evidence Act 1872 (not ingested)",
            "source_format": None,
            "provenance_status": UNVERIFIED_SOURCE_LABEL,
            "legal_review_status": "NEEDS_SOURCE_VERIFICATION",
        },
    ]


def build_legal_review_matrix() -> list[dict[str, Any]]:
    """Return tracked review items M205-Q01..Q09 and GEN-Q01..Q03 (zero fabricated approvals)."""
    items = [
        ("M205-Q01", "constitution_of_india_v2", "Article 21", "Verify clause completeness for Article 21 lookup.", "medium", "constitution.pdf", "PENDING"),
        ("M205-Q02", "constitution_of_india_v2", "Article 14", "Check whether Articles 15/16 should also be graded relevant.", "medium", "constitution.pdf", "PENDING"),
        ("M205-Q03", "constitution_of_india_v2", "Article 32", "Semantic writ jurisdiction query; technical BM25 fixed in M2-06.3, legal review pending (consider Art 226).", "high", "constitution.pdf", "PENDING"),
        ("M205-Q04", "bns_2023", "Section 103", "Confirm subsections (1)/(2) coverage for murder punishment.", "high", "bns_2023_official_gazette_original.pdf", "PENDING"),
        ("M205-Q05", "bns_2023", "Section 106(2)", "Verify NOT_IN_FORCE safeguard per S.O. 850(E) (2024-02-23).", "critical", "bns_2023_official_gazette_original.pdf", "PENDING"),
        ("M205-Q06", "bns_2023", "Section 303", "Verify theft provisos and penalties completeness.", "medium", "bns_2023_official_gazette_original.pdf", "PENDING"),
        ("M205-Q07", "constitution_of_india_v2", "Article 21 (hi)", "Verify Hindi Devanagari numeral normalization and legal meaning.", "medium", "constitution.pdf", "PENDING"),
        ("M205-Q08", "constitution_of_india_v2", "Article 32 (gu)", "Verify Gujarati numeral normalization and legal meaning.", "medium", "constitution.pdf", "PENDING"),
        ("M205-Q09", "ipc_1860", "Section 302", "Historical IPC statute source unavailable; confirm abstention without BNS substitution.", "critical", UNVERIFIED_SOURCE_LABEL, "NEEDS_SOURCE_VERIFICATION"),
        ("GEN-Q01", "constitution_of_india_v2", "Articles 14 & 21", "Unfiltered cross-corpus ranking review (BM25 fixed in M2-06.3; legal grading pending).", "medium", "constitution.pdf", "PENDING"),
        ("GEN-Q02", "bns_2023", "Section 351", "Verify criminal intimidation relevance & threat-to-kill subsection coverage.", "medium", "bns_2023_official_gazette_original.pdf", "PENDING"),
        ("GEN-Q03", "constitution_of_india_v2", "Article 226", "Verify High Court writ jurisdiction ranking alongside Article 32 (legal review pending).", "medium", "constitution.pdf", "PENDING"),
    ]
    return [
        {
            "review_id": rid,
            "document_id": doc,
            "provision": prov,
            "issue_description": desc,
            "severity": sev,
            "source_evidence": src,
            "reviewer": None,
            "review_status": status,
            "review_timestamp": None,
            "resolution_notes": "Pending qualified human legal review (automated tests do not constitute legal approval).",
        }
        for rid, doc, prov, desc, sev, src, status in items
    ]


def _validate_constitution_v2(chunks_path: Path) -> dict[str, Any]:
    rows = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [str(r.get("id") or "").strip() for r in rows]
    dup_ids = sorted(k for k, v in Counter(ids).items() if v > 1 or not k)
    empty_content = sum(1 for r in rows if not str(r.get("content") or "").strip())
    lengths = [len(str(r.get("content") or "")) for r in rows]
    total_chars = sum(lengths)
    total_words = sum(len(str(r.get("content") or "").split()) for r in rows)
    missing_meta = sum(1 for r in rows if not isinstance(r.get("metadata"), dict) or not r["metadata"])
    missing_spans = sum(1 for r in rows if not r.get("source_spans"))
    missing_span_ids = [str(r.get("id")) for r in rows if not r.get("source_spans")]
    synthetic_count = sum(1 for r in rows if (r.get("metadata") or {}).get("is_synthetic") is True)
    norm_hashes = Counter(_normalize_for_dup_check(str(r.get("content") or "")) for r in rows)
    near_dup_groups = sum(1 for v in norm_hashes.values() if v > 1)
    bns_leak = sum(
        1
        for r in rows
        if "bns_2023" in str(r.get("id") or "").lower()
        or str((r.get("metadata") or {}).get("document_type") or "").lower() == "bns"
    )
    return {
        "corpus": "constitution_of_india_v2",
        "path": str(chunks_path.relative_to(BACKEND_ROOT)),
        "sha256": _sha256_file(chunks_path),
        "chunk_count": len(rows),
        "synthetic_count": synthetic_count,
        "total_chars": total_chars,
        "total_words": total_words,
        "duplicate_or_blank_ids": dup_ids,
        "normalized_duplicate_text_groups": near_dup_groups,
        "empty_content_count": empty_content,
        "missing_metadata_count": missing_meta,
        "missing_source_spans_count": missing_spans,
        "missing_source_span_ids": missing_span_ids[:10],
        "cross_corpus_id_leaks": bns_leak,
        "min_chars": min(lengths) if lengths else 0,
        "max_chars": max(lengths) if lengths else 0,
        "mean_chars": round(total_chars / len(lengths), 1) if lengths else 0.0,
        "review_status": "PENDING",
        "notes": "Legal completeness & human legal review pending; 50/801 canary previously recorded in ChromaDB.",
    }


def _validate_bns_2023(chunks_path: Path, manifest_path: Path) -> dict[str, Any]:
    rows = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [str(r.get("chunk_id") or "").strip() for r in rows]
    dup_ids = sorted(k for k, v in Counter(ids).items() if v > 1 or not k)
    empty_content = sum(1 for r in rows if not str(r.get("content") or "").strip())
    lengths = [len(str(r.get("content") or "")) for r in rows]
    total_chars = sum(lengths)
    total_words = sum(len(str(r.get("content") or "").split()) for r in rows)
    missing_sha = sum(1 for r in rows if not str(r.get("source_sha256") or "").strip())
    missing_section_num = sum(1 for r in rows if not str(r.get("section_number") or "").strip())
    norm_hashes = Counter(_normalize_for_dup_check(str(r.get("content") or "")) for r in rows)
    near_dup_groups = sum(1 for v in norm_hashes.values() if v > 1)
    const_leak = sum(
        1
        for r in rows
        if "const_v2" in str(r.get("chunk_id") or "").lower()
        or str(r.get("document_type") or "").lower() in ("constitution", "ipc")
    )
    sections_int = sorted(
        {int(str(r["section_number"])) for r in rows if str(r.get("section_number") or "").isdigit()}
    )
    expected_range = set(range(1, 359))
    missing_sections_1_to_358 = sorted(expected_range - set(sections_int))

    manifest_sha: str | None = None
    not_in_force_refs: list[str] = []
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_sha = (
            ((manifest.get("artifacts") or {}).get("original_official_binary") or {}).get("sha256")
        )
        exc_list = (manifest.get("commencement") or {}).get("excluded_provisions") or []
        not_in_force_refs = [str(e.get("section") or e) for e in exc_list]

    sha_mismatch = (
        sum(1 for r in rows if r.get("source_sha256") != manifest_sha)
        if manifest_sha
        else 0
    )
    return {
        "corpus": "bns_2023",
        "path": str(chunks_path.relative_to(BACKEND_ROOT)),
        "sha256": _sha256_file(chunks_path),
        "chunk_count": len(rows),
        "distinct_sections": len(sections_int),
        "missing_sections_1_to_358": missing_sections_1_to_358,
        "missing_section_number_rows": missing_section_num,
        "total_chars": total_chars,
        "total_words": total_words,
        "duplicate_or_blank_ids": dup_ids,
        "normalized_duplicate_text_groups": near_dup_groups,
        "empty_content_count": empty_content,
        "missing_source_sha256_count": missing_sha,
        "manifest_source_sha256": manifest_sha,
        "manifest_sha256_mismatches": sha_mismatch,
        "cross_corpus_id_leaks": const_leak,
        "excluded_not_in_force_provisions": not_in_force_refs,
        "min_chars": min(lengths) if lengths else 0,
        "max_chars": max(lengths) if lengths else 0,
        "mean_chars": round(total_chars / len(lengths), 1) if lengths else 0.0,
        "review_status": "PENDING",
        "notes": "S.O. 850(E) general commencement 2024-07-01; Section 106(2) excluded NOT_IN_FORCE; 50/450 canary previously recorded in ChromaDB.",
    }


def detect_cross_corpus_contamination(rows: list[dict[str, Any]], expected_corpus: str) -> list[str]:
    """Flag obvious label/ID mismatches between Constitution, BNS, and IPC corpora."""
    issues: list[str] = []
    exp = expected_corpus.lower()
    for row in rows:
        cid = str(row.get("chunk_id") or row.get("id") or "").lower()
        dtype = str(row.get("document_type") or (row.get("metadata") or {}).get("document_type") or "").lower()
        if exp == "constitution" and ("bns_" in cid or dtype in ("bns", "ipc")):
            issues.append(cid or "<missing_id>")
        elif exp == "bns" and ("const_v2" in cid or dtype in ("constitution", "ipc")):
            issues.append(cid or "<missing_id>")
        elif exp == "ipc" and ("const_v2" in cid or "bns_" in cid or dtype in ("constitution", "bns")):
            issues.append(cid or "<missing_id>")
    return issues


def run_dry_run_preflight(
    const_rep: dict[str, Any],
    bns_rep: dict[str, Any],
    *,
    const_canary_count: int = 50,
    bns_canary_count: int = 50,
    batch_size: int = 50,
    dimensions: int = 3072,
    dry_run: bool = True,
) -> dict[str, Any]:
    """Build strictly offline indexing dry-run manifest (refuses non-dry-run mode)."""
    if not dry_run:
        raise RuntimeError(
            "Live indexing is prohibited in validate_corpus_governance.py; separate owner authorization required."
        )

    const_rem = max(0, const_rep["chunk_count"] - const_canary_count)
    bns_rem = max(0, bns_rep["chunk_count"] - bns_canary_count)
    total_rem = const_rem + bns_rem

    # Proportional char/word estimate for remaining chunks (actual exact exclusion of canary IDs in M2-05.7 plan)
    const_ratio = const_rem / const_rep["chunk_count"] if const_rep["chunk_count"] else 0.0
    bns_ratio = bns_rem / bns_rep["chunk_count"] if bns_rep["chunk_count"] else 0.0
    est_chars = round(const_rep["total_chars"] * const_ratio + bns_rep["total_chars"] * bns_ratio)
    est_words = round(const_rep["total_words"] * const_ratio + bns_rep["total_words"] * bns_ratio)
    est_tokens = _estimate_tokens(est_chars, est_words)
    est_cost = _estimate_cost_usd(est_tokens)
    raw_vector_mib = round((total_rem * dimensions * 4) / (1024 * 1024), 2)

    const_batches = (const_rem + batch_size - 1) // batch_size
    bns_batches = (bns_rem + batch_size - 1) // batch_size

    return {
        "dry_run": True,
        "mutated_chromadb": False,
        "mutated_postgres": False,
        "gemini_api_calls_made": 0,
        "authorized": False,
        "constitution_total": const_rep["chunk_count"],
        "constitution_canary_indexed": const_canary_count,
        "constitution_remaining": const_rem,
        "constitution_batches": const_batches,
        "bns_total": bns_rep["chunk_count"],
        "bns_canary_indexed": bns_canary_count,
        "bns_remaining": bns_rem,
        "bns_batches": bns_batches,
        "total_remaining_chunks": total_rem,
        "total_batches": const_batches + bns_batches,
        "batch_size": batch_size,
        "embedding_model": "gemini-embedding-001",
        "dimensions": dimensions,
        "estimated_remaining_chars": est_chars,
        "estimated_remaining_words": est_words,
        "estimated_input_tokens_heuristic": est_tokens,
        "estimated_cost_usd_at_0_15_per_1m": est_cost,
        "cost_disclaimer": "Heuristic estimate ONLY (NOT confirmed billing telemetry or live count_tokens output).",
        "estimated_raw_float32_vectors_mib": raw_vector_mib,
        "retry_strategy": "Fail fast on 400/401/403/404; exponential backoff 2-60s (max 5 retries) on 429/5xx.",
        "rate_limit_strategy": "Default conservative 32s pacing between batches (adjustable only after Tier verification).",
    }


def validate_all(backend_root: Path = BACKEND_ROOT) -> dict[str, Any]:
    const_res = _validate_constitution_v2(backend_root / "reports/constitution_chunks_v2/chunks.jsonl")
    bns_res = _validate_bns_2023(
        backend_root / "data/legal_corpus/bns/bns_chunks.jsonl",
        backend_root / "data/legal_sources/bns/bns_source_manifest.json",
    )
    registry = build_governance_source_registry(backend_root)
    review_matrix = build_legal_review_matrix()
    preflight = run_dry_run_preflight(const_res, bns_res)

    bnss_pdf = backend_root / "data/legal_docs/Bharatiya Nagarik Suraksha Sanhita (BNSS), 2023.pdf"
    raw_sources = [
        {"file": pdf.name, "size_bytes": pdf.stat().st_size, "sha256": _sha256_file(pdf)}
        for pdf in sorted((backend_root / "data/legal_docs").glob("*.pdf"))
    ]

    errors: list[str] = []
    for rep in (const_res, bns_res):
        if rep["duplicate_or_blank_ids"]:
            errors.append(f"{rep['corpus']}: duplicate/blank IDs")
        if rep["empty_content_count"]:
            errors.append(f"{rep['corpus']}: empty content rows")
        if rep["cross_corpus_id_leaks"]:
            errors.append(f"{rep['corpus']}: cross-corpus ID leak")
    if bns_res["manifest_sha256_mismatches"]:
        errors.append("bns_2023: manifest SHA-256 mismatch")
    if bns_res["missing_sections_1_to_358"]:
        errors.append(f"bns_2023: missing sections {bns_res['missing_sections_1_to_358'][:10]}")
    for src in registry:
        if src["legal_status"] not in VALID_LEGAL_STATUSES:
            errors.append(f"registry {src['source_id']}: invalid legal_status")
        if src["legal_review_status"] not in VALID_REVIEW_STATUSES:
            errors.append(f"registry {src['source_id']}: invalid legal_review_status")
        for dt_key in ("publication_date", "commencement_date", "effective_date"):
            if not is_valid_iso_date(src.get(dt_key)):
                errors.append(f"registry {src['source_id']}: invalid {dt_key}")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "source_registry": registry,
        "legal_review_matrix": review_matrix,
        "corpora": {
            "constitution_of_india_v2": const_res,
            "bns_2023": bns_res,
            "ipc_1860": {
                "corpus": "ipc_1860",
                "chunk_count": 0,
                "review_status": "NEEDS_SOURCE_VERIFICATION",
                "ingestion_status": "source_missing",
                "notes": "No authoritative IPC 1860 PDF or chunks present in repository. Never substitute BNS.",
            },
            "bnss_2023": {
                "corpus": "bnss_2023",
                "chunk_count": 0,
                "raw_pdf_present": bnss_pdf.is_file(),
                "raw_pdf_sha256": _sha256_file(bnss_pdf) if bnss_pdf.is_file() else None,
                "review_status": "NEEDS_SOURCE_VERIFICATION",
                "ingestion_status": "deferred",
                "notes": "Official PDF present on disk; extraction, legal review, and indexing deferred.",
            },
            "bsa_2023": {
                "corpus": "bsa_2023",
                "chunk_count": 0,
                "raw_pdf_present": False,
                "review_status": "NEEDS_SOURCE_VERIFICATION",
                "ingestion_status": "source_missing",
                "notes": "Bharatiya Sakshya Adhiniyam, 2023 not yet acquired.",
            },
        },
        "raw_pdf_artifacts": raw_sources,
        "indexing_plan_dry_run": preflight,
    }


def main() -> int:
    report = validate_all()
    print(json.dumps(report, indent=2))
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
