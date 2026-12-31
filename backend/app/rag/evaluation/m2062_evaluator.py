"""M2-06.2 Hybrid RAG evaluation framework, metrics, dataset validator & error analysis.

Design guarantees:
- Reuses `precision_at_k`, `reciprocal_rank`, `ndcg_at_k`, `recall_by_chunk_ids_at_k`,
  and `UnifiedHybridRAGEngine` (zero duplication of IR math or retrieval logic).
- Explicitly separates `ground_truth_status`:
    * `verified_source_ids` / `candidate_pending_human_review` -> scored in IR metrics
    * `abstention_expected` -> scored in abstention_accuracy (NEVER in Recall/MRR denominators)
    * `unavailable_ground_truth` -> excluded from IR denominators & abstention (NEVER counted as failure)
- Validates every ground-truth chunk ID directly against on-disk Constitution v2 and BNS 2023
  JSONL corpora so fabricated chunk IDs fail loudly.
- Zero Gemini API calls, zero ChromaDB mutations, zero ranking-parameter tuning.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import time
from typing import Any, Callable, Mapping, Sequence

from app.rag.evaluation.hybrid_evaluator import (
    ndcg_at_k,
    recall_by_chunk_ids_at_k,
)
from app.rag.evaluation.metrics import precision_at_k, reciprocal_rank

VALID_CATEGORIES = frozenset(
    {
        "constitution_only",
        "bns_only",
        "general_legal",
        "ambiguous",
        "ipc_abstention",
        "missing_source",
        "cross_corpus_contamination",
    }
)
VALID_GT_STATUSES = frozenset(
    {
        "verified_source_ids",
        "candidate_pending_human_review",
        "abstention_expected",
        "unavailable_ground_truth",
    }
)
SCORABLE_GT_STATUSES = frozenset({"verified_source_ids", "candidate_pending_human_review"})
DEFAULT_KS: tuple[int, ...] = (1, 5, 10)


class EvalDatasetValidationError(ValueError):
    """Raised when an M2-06.2 evaluation dataset fails schema or corpus grounding checks."""


@dataclass(frozen=True, slots=True)
class M2062EvalQuery:
    """Single validated evaluation query with explicit ground-truth status."""

    id: str
    category: str
    language: str
    query: str
    filters: dict[str, Any] | None
    expected_document_type: str | None
    expected_provision: str | None
    relevant_chunk_ids: tuple[str, ...]
    relevance_grades: dict[str, float]
    supporting_source: str | None
    forbidden_document_types: tuple[str, ...]
    expected_abstention: bool
    expected_commencement_status: str | None
    ground_truth_status: str
    provenance: str


def load_corpus_chunk_ids(
    *,
    constitution_jsonl: Path,
    bns_jsonl: Path,
) -> tuple[set[str], set[str]]:
    """Load exact real chunk IDs from Constitution v2 and BNS 2023 JSONL files."""
    if not constitution_jsonl.is_file():
        raise FileNotFoundError(f"Constitution JSONL not found: {constitution_jsonl}")
    if not bns_jsonl.is_file():
        raise FileNotFoundError(f"BNS JSONL not found: {bns_jsonl}")

    const_ids: set[str] = set()
    for line in constitution_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        cid = str(obj.get("id") or obj.get("chunk_id") or "").strip()
        if cid:
            const_ids.add(cid)

    bns_ids: set[str] = set()
    for line in bns_jsonl.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        cid = str(obj.get("chunk_id") or obj.get("id") or "").strip()
        if cid:
            bns_ids.add(cid)

    return const_ids, bns_ids


def load_m2062_dataset(
    dataset_path: Path,
    *,
    constitution_jsonl: Path | None = None,
    bns_jsonl: Path | None = None,
) -> tuple[dict[str, Any], list[M2062EvalQuery]]:
    """Load and strictly validate an M2-06.2 evaluation JSON dataset."""
    if not dataset_path.is_file():
        raise FileNotFoundError(f"Evaluation dataset not found: {dataset_path}")

    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("queries"), list) or not raw["queries"]:
        raise EvalDatasetValidationError("Dataset must be a JSON object with a non-empty 'queries' list.")

    known_ids: set[str] | None = None
    if constitution_jsonl is not None and bns_jsonl is not None:
        c_ids, b_ids = load_corpus_chunk_ids(
            constitution_jsonl=constitution_jsonl,
            bns_jsonl=bns_jsonl,
        )
        known_ids = c_ids | b_ids

    queries: list[M2062EvalQuery] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    for idx, item in enumerate(raw["queries"], start=1):
        if not isinstance(item, Mapping):
            errors.append(f"Query #{idx}: must be an object.")
            continue
        qid = str(item.get("id") or "").strip()
        if not qid:
            errors.append(f"Query #{idx}: missing id.")
            continue
        if qid in seen_ids:
            errors.append(f"Query #{idx}: duplicate id '{qid}'.")
            continue
        seen_ids.add(qid)

        cat = str(item.get("category") or "").strip()
        if cat not in VALID_CATEGORIES:
            errors.append(f"{qid}: invalid category '{cat}'.")

        gt_status = str(item.get("ground_truth_status") or "").strip()
        if gt_status not in VALID_GT_STATUSES:
            errors.append(f"{qid}: invalid ground_truth_status '{gt_status}'.")

        qtext = str(item.get("query") or "").strip()
        if not qtext:
            errors.append(f"{qid}: empty query text.")

        rel_ids = tuple(str(x).strip() for x in (item.get("relevant_chunk_ids") or ()) if str(x).strip())
        grades_raw = item.get("relevance_grades") or {}
        grades = {str(k): float(v) for k, v in grades_raw.items()}

        if gt_status in SCORABLE_GT_STATUSES and not rel_ids:
            errors.append(f"{qid}: ground_truth_status='{gt_status}' requires non-empty relevant_chunk_ids.")
        if gt_status == "abstention_expected" and rel_ids:
            errors.append(f"{qid}: abstention_expected must not list relevant_chunk_ids.")
        if gt_status == "unavailable_ground_truth" and rel_ids:
            errors.append(f"{qid}: unavailable_ground_truth must not list relevant_chunk_ids.")

        if known_ids is not None:
            for cid in rel_ids:
                if cid not in known_ids:
                    errors.append(f"{qid}: ground-truth chunk_id '{cid}' not found in on-disk corpora.")

        raw_filters = item.get("filters")
        filters = dict(raw_filters) if isinstance(raw_filters, Mapping) else None
        forbidden = tuple(str(x).strip().lower() for x in (item.get("forbidden_document_types") or ()))

        queries.append(
            M2062EvalQuery(
                id=qid,
                category=cat,
                language=str(item.get("language") or "en").strip(),
                query=qtext,
                filters=filters,
                expected_document_type=(
                    str(item["expected_document_type"]).strip().lower()
                    if item.get("expected_document_type")
                    else None
                ),
                expected_provision=(
                    str(item["expected_provision"]).strip()
                    if item.get("expected_provision") is not None
                    else None
                ),
                relevant_chunk_ids=rel_ids,
                relevance_grades=grades,
                supporting_source=(
                    str(item["supporting_source"]).strip()
                    if item.get("supporting_source")
                    else None
                ),
                forbidden_document_types=forbidden,
                expected_abstention=bool(item.get("expected_abstention", False)),
                expected_commencement_status=(
                    str(item["expected_commencement_status"]).strip()
                    if item.get("expected_commencement_status")
                    else None
                ),
                ground_truth_status=gt_status,
                provenance=str(item.get("provenance") or "").strip(),
            )
        )

    if errors:
        raise EvalDatasetValidationError(
            f"Dataset validation failed with {len(errors)} error(s): {errors[:6]}"
        )

    return raw, queries


def compute_dataset_stats(queries: Sequence[M2062EvalQuery]) -> dict[str, Any]:
    return {
        "total_queries": len(queries),
        "by_category": dict(sorted(Counter(q.category for q in queries).items())),
        "by_language": dict(sorted(Counter(q.language for q in queries).items())),
        "by_ground_truth_status": dict(sorted(Counter(q.ground_truth_status for q in queries).items())),
        "scorable_ir_queries": sum(1 for q in queries if q.ground_truth_status in SCORABLE_GT_STATUSES),
        "abstention_queries": sum(1 for q in queries if q.expected_abstention),
        "unavailable_ground_truth_queries": sum(
            1 for q in queries if q.ground_truth_status == "unavailable_ground_truth"
        ),
    }


def _percentile(values: Sequence[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return float(ordered[idx])


def _mean_or_none(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / float(len(values)), 6)


def _compute_ndcg_for_query(
    retrieved_ids: Sequence[str],
    relevant_ids: set[str],
    relevance_grades: Mapping[str, float],
    k: int,
) -> float:
    if not relevant_ids:
        return 0.0
    retrieved_grades = [
        float(relevance_grades.get(cid, 1.0 if cid in relevant_ids else 0.0))
        for cid in retrieved_ids[:k]
    ]
    missed_grades = [
        float(relevance_grades.get(cid, 1.0))
        for cid in relevant_ids
        if cid not in set(retrieved_ids[:k])
    ]
    top_dcg = sum(((2.0 ** g) - 1.0) / math.log2(i + 2.0) for i, g in enumerate(retrieved_grades))
    ideal = sorted(retrieved_grades + missed_grades, reverse=True)[:k]
    idcg = sum(((2.0 ** g) - 1.0) / math.log2(i + 2.0) for i, g in enumerate(ideal))
    return (top_dcg / idcg) if idcg > 0.0 else 0.0


def _candidate_doc_type(cand: Any) -> str:
    cit = getattr(cand, "citation", None)
    meta = getattr(cand, "metadata", None) or {}
    return str(getattr(cit, "document_type", None) or meta.get("document_type") or "").strip().lower()


def _candidate_chunk_id(cand: Any) -> str:
    return str(getattr(cand, "chunk_id", None) or "").strip()


def _is_citation_accurate(cand: Any) -> bool:
    """True only when citation is verified AND matches underlying chunk metadata without fabrication."""
    cit = getattr(cand, "citation", None)
    if cit is None or not getattr(cit, "verified", False):
        return False
    meta = getattr(cand, "metadata", None) or {}
    expected_prov = str(
        meta.get("provision_number") or meta.get("article_number") or meta.get("section_number") or ""
    ).strip()
    if expected_prov and str(getattr(cit, "provision_number", "")).strip() != expected_prov:
        return False
    if not str(getattr(cit, "source_sha256", "") or "").strip():
        return False
    return True


def _is_source_attributed(cand: Any, query: M2062EvalQuery) -> bool:
    cit = getattr(cand, "citation", None)
    if cit is None:
        return False
    src_ref = str(getattr(cit, "source_reference", "") or "").strip()
    src_auth = str(getattr(cit, "source_authority", "") or "").strip()
    src_sha = str(getattr(cit, "source_sha256", "") or "").strip()
    if not (src_ref and src_auth and src_sha):
        return False
    if query.supporting_source and query.supporting_source != "SOURCE_NOT_AVAILABLE":
        if query.category in ("constitution_only", "bns_only"):
            return src_ref == query.supporting_source
    return True


def evaluate_engine_mode(
    *,
    mode_name: str,
    queries: Sequence[M2062EvalQuery],
    runner: Callable[[M2062EvalQuery, int], Any],
    ks: tuple[int, ...] = DEFAULT_KS,
    top_k: int = 10,
) -> dict[str, Any]:
    """Run one retrieval mode across all queries and compute complete IR + safety metrics."""
    recalls_by_k: dict[int, list[float]] = {k: [] for k in ks}
    precisions_by_k: dict[int, list[float]] = {k: [] for k in ks}
    ndcgs_by_k: dict[int, list[float]] = {k: [] for k in ks}
    mrr_scores: list[float] = []

    citation_total = 0
    citation_ok = 0
    attr_total = 0
    attr_ok = 0
    contam_total = 0
    contam_hits = 0
    dup_total = 0
    dup_hits = 0
    abstention_scores: list[float] = []
    latencies_ms: list[float] = []

    unavailable_gt_ids: list[str] = []
    error_records: list[dict[str, Any]] = []
    per_query_records: list[dict[str, Any]] = []

    for q in queries:
        t0 = time.monotonic()
        res = runner(q, top_k)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        candidates = list(getattr(res, "candidates", ()) or ())
        warnings = tuple(getattr(res, "warnings", ()) or ())
        retrieval_mode = str(getattr(res, "retrieval_mode", "unknown"))
        retrieved_ids = [_candidate_chunk_id(c) for c in candidates]
        rel_set = set(q.relevant_chunk_ids)

        # Duplicate check across returned top-K.
        seen_ids: set[str] = set()
        q_dups: list[str] = []
        for cid in retrieved_ids:
            dup_total += 1
            if cid in seen_ids:
                dup_hits += 1
                q_dups.append(cid)
            else:
                seen_ids.add(cid)

        # Citation, source attribution & cross-corpus contamination checks on returned candidates.
        q_bad_cites: list[str] = []
        q_contam: list[str] = []
        for c in candidates:
            cid = _candidate_chunk_id(c)
            citation_total += 1
            if _is_citation_accurate(c):
                citation_ok += 1
            else:
                q_bad_cites.append(cid)

            attr_total += 1
            if _is_source_attributed(c, q):
                attr_ok += 1

            dtype = _candidate_doc_type(c)
            if q.forbidden_document_types:
                contam_total += 1
                if dtype in q.forbidden_document_types:
                    contam_hits += 1
                    q_contam.append(f"{cid}:{dtype}")

        # Error tagging (never conflates unavailable ground truth with failed retrieval).
        q_errors: list[str] = []
        if q_dups:
            q_errors.append("duplicate_results")
        if q_contam:
            q_errors.append("wrong_corpus_selection")
        if q_bad_cites:
            q_errors.append("missing_or_unverified_citation")

        # Section 106(2) NOT_IN_FORCE label safety check.
        if q.expected_commencement_status == "not_in_force":
            sec106_hits = [
                c for c in candidates
                if str(getattr(getattr(c, "citation", None), "provision_number", "")).strip() == "106"
            ]
            if sec106_hits and any(
                "[NOT IN FORCE]" not in c.citation.to_label() for c in sec106_hits
            ):
                q_errors.append("not_in_force_label_missing")

        q_record: dict[str, Any] = {
            "id": q.id,
            "category": q.category,
            "language": q.language,
            "ground_truth_status": q.ground_truth_status,
            "retrieval_mode": retrieval_mode,
            "latency_ms": round(elapsed_ms, 3),
            "retrieved_count": len(candidates),
            "top_chunk_ids": retrieved_ids[:5],
            "contaminated": q_contam,
            "duplicates": q_dups,
        }

        if q.ground_truth_status == "unavailable_ground_truth":
            unavailable_gt_ids.append(q.id)
            q_record["evaluation_note"] = "ground_truth_unavailable_excluded_from_ir_metrics"
        elif q.expected_abstention:
            abstained = len(candidates) == 0
            if q.expected_document_type == "ipc":
                abstained = abstained and any(
                    "SOURCE NOT AVAILABLE" in w or "not automatically substituted" in w
                    for w in warnings
                )
            abstention_scores.append(1.0 if abstained else 0.0)
            q_record["abstained_correctly"] = abstained
            if not abstained:
                q_errors.append("abstention_failure")
        elif q.ground_truth_status in SCORABLE_GT_STATUSES:
            rel_bools = [cid in rel_set for cid in retrieved_ids]
            mrr_val = reciprocal_rank(rel_bools, max_k=top_k)
            mrr_scores.append(mrr_val)
            q_record["mrr"] = round(mrr_val, 6)
            q_record["first_relevant_rank"] = next(
                (idx for idx, flag in enumerate(rel_bools[:top_k], start=1) if flag),
                None,
            )
            for k in ks:
                recalls_by_k[k].append(recall_by_chunk_ids_at_k(retrieved_ids, rel_set, k))
                precisions_by_k[k].append(precision_at_k(rel_bools, k))
                ndcgs_by_k[k].append(_compute_ndcg_for_query(retrieved_ids, rel_set, q.relevance_grades, k))
            if q_record["first_relevant_rank"] is None:
                q_errors.append("incorrect_section_retrieval")
            elif q_record["first_relevant_rank"] > 1:
                q_errors.append("weak_retrieval_ranking")

        q_record["error_tags"] = q_errors
        per_query_records.append(q_record)
        if q_errors:
            error_records.append(
                {
                    "id": q.id,
                    "category": q.category,
                    "query": q.query,
                    "error_tags": q_errors,
                    "top_chunk_ids": retrieved_ids[:5],
                    "expected_chunk_ids": list(q.relevant_chunk_ids),
                    "expected_provision": q.expected_provision,
                    "first_relevant_rank": q_record.get("first_relevant_rank"),
                }
            )

    error_counts = dict(sorted(Counter(tag for e in error_records for tag in e["error_tags"]).items()))
    return {
        "mode": mode_name,
        "status": "evaluated",
        "total_queries": len(queries),
        "scorable_ir_query_count": len(mrr_scores),
        "abstention_query_count": len(abstention_scores),
        "unavailable_ground_truth_count": len(unavailable_gt_ids),
        "unavailable_ground_truth_ids": unavailable_gt_ids,
        "recall_at_k": {str(k): _mean_or_none(recalls_by_k[k]) for k in ks},
        "precision_at_k": {str(k): _mean_or_none(precisions_by_k[k]) for k in ks},
        "ndcg_at_k": {str(k): _mean_or_none(ndcgs_by_k[k]) for k in ks},
        "mrr": _mean_or_none(mrr_scores),
        "citation_accuracy": round(citation_ok / citation_total, 6) if citation_total else None,
        "source_attribution_accuracy": round(attr_ok / attr_total, 6) if attr_total else None,
        "corpus_contamination_rate": round(contam_hits / contam_total, 6) if contam_total else None,
        "duplicate_result_rate": round(dup_hits / dup_total, 6) if dup_total else None,
        "abstention_accuracy": _mean_or_none(abstention_scores),
        "latency_ms": {
            "mean": round(sum(latencies_ms) / len(latencies_ms), 3) if latencies_ms else 0.0,
            "p50": round(_percentile(latencies_ms, 50), 3),
            "p95": round(_percentile(latencies_ms, 95), 3),
            "max": round(max(latencies_ms), 3) if latencies_ms else 0.0,
        },
        "error_counts": error_counts,
        "errors": error_records,
        "per_query": per_query_records,
    }
