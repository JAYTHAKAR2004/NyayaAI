"""Stage 2 offline evaluation and isolated v2 indexing framework."""

from .benchmark_runner import BenchmarkRunner, run_offline_bm25_benchmark
from .dual_retriever import IsolatedCorpusRetriever
from .metrics import (
    aggregate_query_metrics,
    compute_metric_deltas,
    exact_article_hit_at_k,
    leak_rate_at_k,
    multi_page_coverage_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
    score_query_evaluations,
)
from .relevance import (
    ChunkEvaluation,
    EvalQuery,
    evaluate_v1_chunk,
    evaluate_v2_chunk,
    expected_target_ids,
)
from .v2_indexer import (
    DEFAULT_V2_COLLECTION,
    DEFAULT_V2_CORPUS_FILE,
    V1_PROTECTED_COLLECTION,
    DryRunValidationResult,
    ProvenanceCheckResult,
    assert_safe_target_collection,
    load_and_validate_v2_chunks,
    prepare_dry_run_plan,
    verify_v1_embedding_provenance,
)

__all__ = [
    "BenchmarkRunner",
    "ChunkEvaluation",
    "DEFAULT_V2_COLLECTION",
    "DEFAULT_V2_CORPUS_FILE",
    "DryRunValidationResult",
    "EvalQuery",
    "IsolatedCorpusRetriever",
    "ProvenanceCheckResult",
    "V1_PROTECTED_COLLECTION",
    "aggregate_query_metrics",
    "assert_safe_target_collection",
    "compute_metric_deltas",
    "evaluate_v1_chunk",
    "evaluate_v2_chunk",
    "exact_article_hit_at_k",
    "expected_target_ids",
    "leak_rate_at_k",
    "load_and_validate_v2_chunks",
    "multi_page_coverage_at_k",
    "precision_at_k",
    "prepare_dry_run_plan",
    "recall_at_k",
    "reciprocal_rank",
    "run_offline_bm25_benchmark",
    "score_query_evaluations",
    "verify_v1_embedding_provenance",
]

