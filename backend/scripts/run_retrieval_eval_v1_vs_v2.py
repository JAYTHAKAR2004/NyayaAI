"""Offline CLI to run v1 vs. Constitution Chunker v2 retrieval evaluation (Phase 2A BM25-only)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.evaluation.benchmark_runner import run_offline_bm25_benchmark


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run Stage 2 Phase 2A offline v1 vs. v2 retrieval evaluation."
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/evaluation/constitution_eval_v1.json"),
    )
    parser.add_argument(
        "--v1-corpus",
        type=Path,
        default=Path("storage/rag_corpus.jsonl"),
    )
    parser.add_argument(
        "--v2-chunks",
        type=Path,
        default=Path("reports/constitution_chunks_v2/chunks.jsonl"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/retrieval_eval_v1_vs_v2"),
    )
    parser.add_argument(
        "--mode",
        choices=["bm25", "vector", "all"],
        default="bm25",
        help="Phase 2A permits only 'bm25' offline mode. 'vector' and 'all' require Phase 2B/2C.",
    )
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--candidate-k", type=int, default=20)
    parser.add_argument("--rrf-constant", type=int, default=60)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.mode != "bm25":
        print(
            f"ERROR: --mode {args.mode} is disabled in Phase 2A (requires Gemini/ChromaDB). "
            "Use --mode bm25 for offline evaluation.",
            file=sys.stderr,
        )
        return 2

    _, summary = run_offline_bm25_benchmark(
        dataset_path=args.dataset,
        v1_corpus_path=args.v1_corpus,
        v2_chunks_path=args.v2_chunks,
        output_dir=args.output_dir,
        top_k=args.top_k,
        candidate_k=args.candidate_k,
        rrf_constant=args.rrf_constant,
    )

    m = summary["modes"]["bm25"]
    a_excl = m["slice_a_comparable_excluding_synthetic"]
    b_only = m["slice_b_v2_only"]
    print(
        f"Phase 2A BM25 Evaluation Complete: "
        f"queries={summary['query_counts']['total']} "
        f"(Slice A excl.synth={a_excl['query_count']}, Slice B={b_only['query_count']}) | "
        f"Slice A MRR: v1={a_excl['v1']['mrr_at_10']:.4f}, v2={a_excl['v2']['mrr_at_10']:.4f} | "
        f"Slice B v2 MRR={b_only['v2']['mrr_at_10']:.4f} (v1=N/A)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

