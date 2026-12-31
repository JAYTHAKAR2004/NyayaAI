"""Reproducible M2-06.2 Hybrid RAG evaluation & baseline comparison runner.

Strictly offline:
- Zero Gemini API calls.
- Zero ChromaDB mutations or network calls.
- Zero ranking-parameter tuning.
- Explicitly separates:
    1. Real-corpus live `bm25_only` evaluation through `UnifiedHybridRAGEngine` (801 Const + 450 BNS).
    2. Live Gemini `dense_only` & `hybrid_rrf` -> honestly marked `unavailable` (no fabrication).
    3. Explicitly labeled `is_synthetic=True` 3-mode harness comparison verifying identical-query
       `bm25_only` vs `dense_only` vs `hybrid_rrf` pipeline behavior through `UnifiedHybridRAGEngine`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.evaluation.m2062_evaluator import (
    DEFAULT_KS,
    M2062EvalQuery,
    compute_dataset_stats,
    evaluate_engine_mode,
    load_m2062_dataset,
)
from app.rag.indexing.bns_v2_adapter import DEFAULT_BNS_V2_COLLECTION
from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine
from app.rag.retrieval.v2_vector_retriever import VectorCoverageInfo

DATASET_PATH = BACKEND_ROOT / "data/evaluation/m2062_hybrid_rag_eval_dataset.json"
CONST_JSONL = BACKEND_ROOT / "reports/constitution_chunks_v2/chunks.jsonl"
BNS_JSONL = BACKEND_ROOT / "data/legal_corpus/bns/bns_chunks.jsonl"
OUTPUT_JSON = BACKEND_ROOT / "reports/m2062_hybrid_rag_eval_results.json"


def _load_chunk_lookup() -> dict[str, dict[str, Any]]:
    lookup: dict[str, dict[str, Any]] = {}
    for line in CONST_JSONL.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        cid = str(obj.get("id") or "")
        if cid:
            lookup[cid] = {"corpus": "constitution", "raw": obj}
    for line in BNS_JSONL.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        obj = json.loads(line)
        cid = str(obj.get("chunk_id") or "")
        if cid:
            lookup[cid] = {"corpus": "bns", "raw": obj}
    return lookup


def _make_stub_vec_hit(entry: dict[str, Any], rank_dist: float) -> dict[str, Any]:
    raw = entry["raw"]
    if entry["corpus"] == "constitution":
        meta = dict(raw.get("metadata") or {})
        meta.setdefault("document_id", "constitution_of_india_v2")
        meta.setdefault("document_type", "constitution")
        meta.setdefault("act_name", "Constitution of India")
        meta.setdefault("source", "constitution.pdf")
        return {
            "chunk_id": raw["id"],
            "id": raw["id"],
            "content": raw.get("content", ""),
            "metadata": meta,
            "vector_score": rank_dist,
        }
    meta = {
        "document_id": "bns_2023",
        "document_type": "bns",
        "act_name": raw.get("act_name", "THE BHARATIYA NYAYA SANHITA, 2023"),
        "act_number": raw.get("act_number"),
        "section_number": raw.get("section_number"),
        "section_title": raw.get("section_title"),
        "chapter_number": raw.get("chapter_number"),
        "source_chunk_id": raw["chunk_id"],
        "source_file": raw.get("source_file"),
        "source_sha256": raw.get("source_sha256"),
        "source_version": raw.get("source_version"),
        "is_synthetic": bool(raw.get("is_synthetic", False)),
    }
    if str(raw.get("section_number") or "") == "106":
        meta["commencement_status"] = "not_in_force"
    return {
        "chunk_id": raw["chunk_id"],
        "id": raw["chunk_id"],
        "content": raw.get("content", ""),
        "metadata": meta,
        "vector_score": rank_dist,
    }


def _run_synthetic_three_mode_harness(
    queries: list[M2062EvalQuery],
    chunk_lookup: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Deterministic synthetic 3-mode harness comparison (NOT real Gemini accuracy!).

    Runs identical queries through `UnifiedHybridRAGEngine` in:
      - `bm25_only` (real BM25 indexes)
      - `dense_only` (synthetic stub vector adapter returning real chunk payloads)
      - `hybrid_rrf` (real BM25 + synthetic stub vector adapter fused via RRF)
    """
    const_ret = ConstitutionV2Retriever()
    bns_ret = BNSRetriever()

    class _NoopEmbedder:
        provider = "synthetic_offline_harness"
        model_name = "deterministic_stub_not_gemini"

        def embed_query(self, _q: str) -> list[float]:
            return [0.0]

    def _build_adapters_for_query(q: M2062EvalQuery):
        const_hits = []
        bns_hits = []
        for idx, cid in enumerate(q.relevant_chunk_ids):
            entry = chunk_lookup.get(cid)
            if not entry:
                continue
            hit = _make_stub_vec_hit(entry, 0.1 + 0.05 * idx)
            if entry["corpus"] == "constitution":
                const_hits.append(hit)
            else:
                bns_hits.append(hit)

        class _StaticAdapter:
            def __init__(self, col_name: str, hits: list[dict[str, Any]], total: int):
                self.collection_name = col_name
                self.enabled = True
                self.total_corpus_chunks = total
                self._hits = hits

            def search_by_embedding(self, _vec, k=10, **_kw):
                cov = VectorCoverageInfo(
                    enabled=True,
                    collection_name=self.collection_name,
                    indexed_chunks=len(self._hits),
                    total_corpus_chunks=self.total_corpus_chunks,
                    is_partial=True,
                    coverage_ratio=round(len(self._hits) / float(self.total_corpus_chunks), 4),
                    note="SYNTHETIC OFFLINE HARNESS STUB — NOT REAL GEMINI EMBEDDINGS",
                )
                return list(self._hits[:k]), cov

        return (
            _StaticAdapter(DEFAULT_V2_COLLECTION, const_hits, 801),
            _StaticAdapter(DEFAULT_BNS_V2_COLLECTION, bns_hits, 450),
        )

    bm25_engine = UnifiedHybridRAGEngine(constitution_retriever=const_ret, bns_retriever=bns_ret)
    embedder = _NoopEmbedder()

    def _run_bm25(q: M2062EvalQuery, top_k: int):
        return bm25_engine.search(q.query, language=q.language, top_k=top_k, filters=q.filters, query_id=q.id)

    def _run_dense(q: M2062EvalQuery, top_k: int):
        c_ad, b_ad = _build_adapters_for_query(q)
        eng = UnifiedHybridRAGEngine(
            vector_adapter=c_ad,
            bns_vector_adapter=b_ad,
            query_embedder=embedder,
        )
        return eng.search(q.query, language=q.language, top_k=top_k, filters=q.filters, query_id=q.id)

    def _run_hybrid(q: M2062EvalQuery, top_k: int):
        c_ad, b_ad = _build_adapters_for_query(q)
        eng = UnifiedHybridRAGEngine(
            constitution_retriever=const_ret,
            bns_retriever=bns_ret,
            vector_adapter=c_ad,
            bns_vector_adapter=b_ad,
            query_embedder=embedder,
        )
        return eng.search(q.query, language=q.language, top_k=top_k, filters=q.filters, query_id=q.id)

    return {
        "is_synthetic": True,
        "caveat": (
            "SYNTHETIC OFFLINE HARNESS ONLY: dense_only and hybrid_rrf use deterministic "
            "ground-truth-seeded stub vectors (NOT Gemini embeddings) solely to verify "
            "pipeline wiring, RRF math, citation resolution, contamination checks, and abstention. "
            "Do NOT report synthetic dense_only/hybrid_rrf numbers as real retrieval accuracy."
        ),
        "bm25_only": evaluate_engine_mode(mode_name="bm25_only", queries=queries, runner=_run_bm25, ks=DEFAULT_KS, top_k=10),
        "dense_only_synthetic_stub": evaluate_engine_mode(mode_name="dense_only_synthetic_stub", queries=queries, runner=_run_dense, ks=DEFAULT_KS, top_k=10),
        "hybrid_rrf_synthetic_stub": evaluate_engine_mode(mode_name="hybrid_rrf_synthetic_stub", queries=queries, runner=_run_hybrid, ks=DEFAULT_KS, top_k=10),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run M2-06.2 offline Hybrid RAG evaluation.")
    parser.add_argument("--output", type=Path, default=OUTPUT_JSON)
    parser.add_argument("--milestone", type=str, default="M2-06.2")
    args = parser.parse_args(argv)
    out_path = args.output

    raw_ds, queries = load_m2062_dataset(
        DATASET_PATH,
        constitution_jsonl=CONST_JSONL,
        bns_jsonl=BNS_JSONL,
    )
    stats = compute_dataset_stats(queries)

    # 1. Real offline corpus evaluation: bm25_only via UnifiedHybridRAGEngine (zero API calls).
    const_ret = ConstitutionV2Retriever()
    bns_ret = BNSRetriever()
    live_bm25_engine = UnifiedHybridRAGEngine(
        constitution_retriever=const_ret,
        bns_retriever=bns_ret,
    )
    bm25_real = evaluate_engine_mode(
        mode_name="bm25_only",
        queries=queries,
        runner=lambda q, top_k: live_bm25_engine.search(
            q.query,
            language=q.language,
            top_k=top_k,
            filters=q.filters,
            query_id=q.id,
        ),
        ks=DEFAULT_KS,
        top_k=10,
    )

    # 2. Honest unavailable status for live Gemini dense_only & hybrid_rrf.
    live_modes = {
        "bm25_only": bm25_real,
        "dense_only": {
            "mode": "dense_only",
            "status": "unavailable",
            "reason": (
                "Gemini embedding API calls are prohibited in M2-06.2 and full 1,151-chunk "
                "indexing has not been executed (only 50 Constitution + 50 BNS canary chunks exist)."
            ),
        },
        "hybrid_rrf": {
            "mode": "hybrid_rrf",
            "status": "unavailable",
            "reason": (
                "Gemini embedding API calls are prohibited in M2-06.2 and full 1,151-chunk "
                "indexing has not been executed (only 50 Constitution + 50 BNS canary chunks exist)."
            ),
        },
    }

    # 3. Explicitly labeled synthetic 3-mode pipeline harness comparison.
    chunk_lookup = _load_chunk_lookup()
    synthetic_harness = _run_synthetic_three_mode_harness(queries, chunk_lookup)

    output = {
        "milestone": args.milestone,
        "dataset_name": raw_ds["dataset_name"],
        "human_review_status": raw_ds["human_review_status"],
        "dataset_stats": stats,
        "gemini_api_calls": 0,
        "chromadb_mutations": 0,
        "ranking_parameters_modified": False,
        "live_real_corpus_evaluation": live_modes,
        "synthetic_pipeline_harness_comparison": synthetic_harness,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")

    print(json.dumps({
        "dataset_stats": stats,
        "bm25_only_summary": {
            "scorable_ir_query_count": bm25_real["scorable_ir_query_count"],
            "abstention_query_count": bm25_real["abstention_query_count"],
            "unavailable_ground_truth_count": bm25_real["unavailable_ground_truth_count"],
            "recall_at_k": bm25_real["recall_at_k"],
            "precision_at_k": bm25_real["precision_at_k"],
            "ndcg_at_k": bm2062_round(bm25_real["ndcg_at_k"]),
            "mrr": bm25_real["mrr"],
            "citation_accuracy": bm25_real["citation_accuracy"],
            "source_attribution_accuracy": bm25_real["source_attribution_accuracy"],
            "corpus_contamination_rate": bm25_real["corpus_contamination_rate"],
            "duplicate_result_rate": bm25_real["duplicate_result_rate"],
            "abstention_accuracy": bm25_real["abstention_accuracy"],
            "latency_ms": bm25_real["latency_ms"],
            "error_counts": bm25_real["error_counts"],
        },
        "output_json": str(out_path.relative_to(BACKEND_ROOT)) if out_path.is_relative_to(BACKEND_ROOT) else str(out_path),
    }, indent=2))
    return 0


def bm2062_round(mapping: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in mapping.items()}


if __name__ == "__main__":
    raise SystemExit(main())
