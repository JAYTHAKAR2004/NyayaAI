"""M2-05 Hybrid RAG evaluation framework reusing existing IR metrics (zero fabrication).

Compares:
1. ``bm25_only``
2. ``vector_only``
3. ``hybrid_rrf``
4. ``hybrid_rrf_reranked``

Explicitly tags ``is_synthetic`` on every dataset and report so synthetic software
correctness fixtures are never misrepresented as real legal retrieval accuracy.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
import time
from typing import Any, Callable, Sequence

from app.rag.evaluation.metrics import precision_at_k, reciprocal_rank


def ndcg_at_k(grades: Sequence[float], k: int) -> float:
    """Compute normalized Discounted Cumulative Gain (nDCG@K) for graded relevance."""
    if k <= 0:
        raise ValueError("k must be positive.")
    top_k = list(grades[:k])
    if not top_k:
        return 0.0
    dcg = sum(((2.0 ** float(g)) - 1.0) / math.log2(idx + 2.0) for idx, g in enumerate(top_k))
    ideal = sorted((float(g) for g in grades), reverse=True)[:k]
    idcg = sum(((2.0 ** g) - 1.0) / math.log2(idx + 2.0) for idx, g in enumerate(ideal))
    if idcg <= 0.0:
        return 0.0
    return dcg / idcg


def hit_rate_at_k(relevances: Sequence[bool], k: int) -> float:
    """Return 1.0 if at least one relevant chunk appears in top-K, else 0.0."""
    if k <= 0:
        raise ValueError("k must be positive.")
    return 1.0 if any(relevances[:k]) else 0.0


def recall_by_chunk_ids_at_k(
    retrieved_ids: Sequence[str],
    relevant_ids: set[str],
    k: int,
) -> float:
    if k <= 0:
        raise ValueError("k must be positive.")
    if not relevant_ids:
        return 0.0
    hits = set(retrieved_ids[:k]) & relevant_ids
    return len(hits) / float(len(relevant_ids))


@dataclass(frozen=True, slots=True)
class HybridEvalCase:
    """One labeled query evaluation record."""

    query_id: str
    query: str
    language: str
    expected_document_type: str | None
    expected_provision: str | None
    relevant_chunk_ids: frozenset[str]
    relevance_grades: dict[str, float]


@dataclass(frozen=True, slots=True)
class ModeEvalSummary:
    mode: str
    query_count: int
    k: int
    recall_at_k: float
    precision_at_k: float
    mrr: float
    ndcg_at_k: float
    hit_rate_at_k: float
    mean_latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_retrieval_modes(
    *,
    dataset_name: str,
    is_synthetic: bool,
    cases: Sequence[HybridEvalCase],
    mode_runners: dict[str, Callable[[HybridEvalCase, int], list[str]]],
    k: int = 5,
) -> dict[str, Any]:
    """Evaluate one or more named retrieval modes across labeled evaluation cases."""
    if not cases:
        raise ValueError("Evaluation dataset must not be empty.")
    summaries: dict[str, dict[str, Any]] = {}
    for mode_name, runner in mode_runners.items():
        recalls: list[float] = []
        precisions: list[float] = []
        mrrs: list[float] = []
        ndcgs: list[float] = []
        hits: list[float] = []
        latencies: list[float] = []

        for case in cases:
            t0 = time.monotonic()
            retrieved_ids = list(runner(case, k))
            latencies.append((time.monotonic() - t0) * 1000.0)

            rel_bools = [cid in case.relevant_chunk_ids for cid in retrieved_ids]
            # Build graded list covering retrieved + missed relevant items for true IDCG.
            retrieved_grades = [float(case.relevance_grades.get(cid, 1.0 if cid in case.relevant_chunk_ids else 0.0)) for cid in retrieved_ids]
            missed_grades = [
                float(case.relevance_grades.get(cid, 1.0))
                for cid in case.relevant_chunk_ids
                if cid not in retrieved_ids[:k]
            ]
            # Compute DCG strictly on top-k retrieved, IDCG on union of retrieved + missed.
            top_dcg = sum(((2.0 ** g) - 1.0) / math.log2(i + 2.0) for i, g in enumerate(retrieved_grades[:k]))
            ideal = sorted(retrieved_grades[:k] + missed_grades, reverse=True)[:k]
            idcg = sum(((2.0 ** g) - 1.0) / math.log2(i + 2.0) for i, g in enumerate(ideal))
            ndcg_val = (top_dcg / idcg) if idcg > 0.0 else 0.0

            recalls.append(recall_by_chunk_ids_at_k(retrieved_ids, set(case.relevant_chunk_ids), k))
            precisions.append(precision_at_k(rel_bools, k))
            mrrs.append(reciprocal_rank(rel_bools, max_k=k))
            ndcgs.append(ndcg_val)
            hits.append(hit_rate_at_k(rel_bools, k))

        n = float(len(cases))
        summaries[mode_name] = ModeEvalSummary(
            mode=mode_name,
            query_count=len(cases),
            k=k,
            recall_at_k=round(sum(recalls) / n, 6),
            precision_at_k=round(sum(precisions) / n, 6),
            mrr=round(sum(mrrs) / n, 6),
            ndcg_at_k=round(sum(ndcgs) / n, 6),
            hit_rate_at_k=round(sum(hits) / n, 6),
            mean_latency_ms=round(sum(latencies) / n, 3),
        ).to_dict()

    return {
        "dataset_name": dataset_name,
        "is_synthetic": bool(is_synthetic),
        "caveat": (
            "Synthetic fixture evaluation verifies software correctness only — NOT real-world legal retrieval accuracy."
            if is_synthetic
            else "Human-labeled legal evaluation dataset."
        ),
        "k": k,
        "query_count": len(cases),
        "modes": summaries,
    }
