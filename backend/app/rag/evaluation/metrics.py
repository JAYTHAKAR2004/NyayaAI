"""Pure IR and legal-quality metric computations for Stage 2 evaluation."""

from __future__ import annotations

from typing import Any, Sequence

from .relevance import ChunkEvaluation, EvalQuery, expected_target_ids


def precision_at_k(relevances: Sequence[bool], k: int) -> float:
    """Compute Precision@K using fixed denominator K (standard IR convention)."""
    if k <= 0:
        raise ValueError("k must be positive.")
    top_k = list(relevances[:k])
    return sum(1 for r in top_k if r) / float(k)


def recall_at_k(
    matched_target_sets: Sequence[set[str]],
    expected_targets: set[str],
    k: int,
) -> float:
    """Compute target-deduplicated Recall@K so multiple chunks of one Article never exceed 1.0."""
    if k <= 0:
        raise ValueError("k must be positive.")
    if not expected_targets:
        return 0.0
    covered: set[str] = set()
    for targets in matched_target_sets[:k]:
        covered.update(targets & expected_targets)
    return len(covered) / float(len(expected_targets))


def reciprocal_rank(relevances: Sequence[bool], max_k: int = 10) -> float:
    """Compute Reciprocal Rank of the first relevant result within `max_k`."""
    for idx, is_rel in enumerate(relevances[:max_k], start=1):
        if is_rel:
            return 1.0 / float(idx)
    return 0.0


def exact_article_hit_at_k(
    matched_target_sets: Sequence[set[str]],
    expected_articles: Sequence[str],
    k: int,
) -> float | None:
    """Return 1.0 if at least one expected Article is matched in top-K, else 0.0 (None if non-Article query)."""
    if not expected_articles:
        return None
    expected_art_ids = {f"article:{a}" for a in expected_articles}
    for targets in matched_target_sets[:k]:
        if targets & expected_art_ids:
            return 1.0
    return 0.0


def multi_page_coverage_at_k(
    chunk_evals: Sequence[ChunkEvaluation],
    expected_pdf_pages: Sequence[int],
    k: int,
) -> float | None:
    """On multi-page provisions, compute fraction of expected PDF pages covered in top-K relevant hits."""
    unique_expected = {p for p in expected_pdf_pages if p > 0}
    if len(unique_expected) <= 1:
        return None
    covered_pages: set[int] = set()
    for ce in chunk_evals[:k]:
        if ce.is_relevant:
            covered_pages.update(p for p in ce.pdf_pages if p in unique_expected)
    return len(covered_pages) / float(len(unique_expected))


def leak_rate_at_k(flags: Sequence[bool], k: int) -> float:
    """Fraction of retrieved items in top-K exhibiting a given leak/noise condition."""
    top_k = list(flags[:k])
    if not top_k:
        return 0.0
    return sum(1 for f in top_k if f) / float(len(top_k))


def score_query_evaluations(
    query: EvalQuery,
    chunk_evals: Sequence[ChunkEvaluation],
    ks: tuple[int, ...] = (1, 3, 5, 10),
) -> dict[str, Any]:
    """Compute all per-query IR and diagnostic metrics for one system."""
    relevances = [ce.is_relevant for ce in chunk_evals]
    matched_sets = [ce.matched_targets for ce in chunk_evals]
    exp_targets = expected_target_ids(query)
    front_flags = [ce.is_front_matter_leak for ce in chunk_evals]
    hdr_flags = [ce.is_running_header_leak for ce in chunk_evals]
    fn_flags = [ce.is_raw_footnote_leak for ce in chunk_evals]

    metrics_by_k: dict[str, dict[str, float | None]] = {}
    for k in ks:
        metrics_by_k[str(k)] = {
            "precision": round(precision_at_k(relevances, k), 6),
            "recall": round(recall_at_k(matched_sets, exp_targets, k), 6),
            "exact_article_hit": exact_article_hit_at_k(
                matched_sets, query.expected_articles, k
            ),
            "multi_page_coverage": multi_page_coverage_at_k(
                chunk_evals, query.expected_pdf_pages, k
            ),
            "front_matter_leak_rate": round(leak_rate_at_k(front_flags, k), 6),
            "running_header_leak_rate": round(leak_rate_at_k(hdr_flags, k), 6),
            "raw_footnote_leak_rate": round(leak_rate_at_k(fn_flags, k), 6),
        }

    return {
        "mrr_at_10": round(reciprocal_rank(relevances, max_k=10), 6),
        "first_relevant_rank": next(
            (i for i, r in enumerate(relevances[:10], start=1) if r),
            None,
        ),
        "k_metrics": metrics_by_k,
    }


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / float(len(values)), 6)


def aggregate_query_metrics(
    query_metric_records: Sequence[dict[str, Any]],
    ks: tuple[int, ...] = (1, 3, 5, 10),
) -> dict[str, Any] | None:
    """Aggregate per-query metric dicts across a query subset."""
    if not query_metric_records:
        return None

    agg_k: dict[str, dict[str, float | None]] = {}
    for k in ks:
        k_key = str(k)
        p_vals = [float(r["k_metrics"][k_key]["precision"]) for r in query_metric_records]
        r_vals = [float(r["k_metrics"][k_key]["recall"]) for r in query_metric_records]
        hit_vals = [
            float(r["k_metrics"][k_key]["exact_article_hit"])
            for r in query_metric_records
            if r["k_metrics"][k_key]["exact_article_hit"] is not None
        ]
        mp_vals = [
            float(r["k_metrics"][k_key]["multi_page_coverage"])
            for r in query_metric_records
            if r["k_metrics"][k_key]["multi_page_coverage"] is not None
        ]
        fm_vals = [
            float(r["k_metrics"][k_key]["front_matter_leak_rate"])
            for r in query_metric_records
        ]
        rh_vals = [
            float(r["k_metrics"][k_key]["running_header_leak_rate"])
            for r in query_metric_records
        ]
        fn_vals = [
            float(r["k_metrics"][k_key]["raw_footnote_leak_rate"])
            for r in query_metric_records
        ]

        agg_k[k_key] = {
            "precision": _mean(p_vals),
            "recall": _mean(r_vals),
            "exact_article_hit_rate": _mean(hit_vals),
            "multi_page_coverage": _mean(mp_vals),
            "front_matter_leak_rate": _mean(fm_vals),
            "running_header_leak_rate": _mean(rh_vals),
            "raw_footnote_leak_rate": _mean(fn_vals),
            "article_query_count": len(hit_vals),
            "multi_page_query_count": len(mp_vals),
        }

    mrr_vals = [float(r["mrr_at_10"]) for r in query_metric_records]
    return {
        "query_count": len(query_metric_records),
        "mrr_at_10": _mean(mrr_vals),
        "k_metrics": agg_k,
    }


def compute_metric_deltas(
    v2_metrics: dict[str, Any] | None,
    v1_metrics: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Compute `v2 - v1` deltas ONLY when both systems have comparable metrics."""
    if v2_metrics is None or v1_metrics is None:
        return None

    delta_k: dict[str, dict[str, float | None]] = {}
    for k_key, v2_k in v2_metrics["k_metrics"].items():
        v1_k = v1_metrics["k_metrics"].get(k_key, {})
        delta_k[k_key] = {}
        for metric_name in (
            "precision",
            "recall",
            "exact_article_hit_rate",
            "multi_page_coverage",
            "front_matter_leak_rate",
            "running_header_leak_rate",
            "raw_footnote_leak_rate",
        ):
            a = v2_k.get(metric_name)
            b = v1_k.get(metric_name)
            delta_k[k_key][metric_name] = (
                round(float(a) - float(b), 6) if (a is not None and b is not None) else None
            )

    mrr2 = v2_metrics.get("mrr_at_10")
    mrr1 = v1_metrics.get("mrr_at_10")
    return {
        "mrr_at_10_delta": (
            round(float(mrr2) - float(mrr1), 6)
            if (mrr2 is not None and mrr1 is not None)
            else None
        ),
        "k_metrics": delta_k,
    }

