"""Offline & hybrid side-by-side retrieval benchmark runner (v1 vs. Chunker v2)."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from .dual_retriever import IsolatedCorpusRetriever, VectorSearchFn
from .metrics import aggregate_query_metrics, compute_metric_deltas, score_query_evaluations
from .relevance import (
    ChunkEvaluation,
    EvalQuery,
    derive_slice_c_tracks,
    evaluate_v1_chunk,
    evaluate_v2_chunk,
)

SLICE_A = "overlap_pp32_224"
SLICE_B = "v2_only_pp225_402"
SLICE_C = "synthetic_omitted_provision_handling"
V1_SYNTHETIC_UNAVAILABLE_REASON = (
    "v1 contains no synthetic Article 238 explanatory record (a Chunker v2 artifact). "
    "Exact synthetic-record retrieval is therefore unavailable for v1 (N/A), never scored."
)
V1_UNAVAILABLE_REASON = (
    "PDF pages 225-402 are not indexed in v1 (truncated corpus stops at page 224). "
    "Reported as unavailable (None), never assigned 0."
)


def load_jsonl_corpus(jsonl_path: Path) -> list[dict[str, Any]]:
    """Load chunks from a `.jsonl` file cleanly."""
    if not jsonl_path.exists():
        raise FileNotFoundError(f"Corpus JSONL not found: {jsonl_path}")
    return [
        json.loads(line)
        for line in jsonl_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load_eval_dataset(dataset_path: Path) -> tuple[dict[str, Any], list[EvalQuery]]:
    """Load and parse `constitution_eval_v1.json`."""
    if not dataset_path.exists():
        raise FileNotFoundError(f"Evaluation dataset not found: {dataset_path}")
    raw = json.loads(dataset_path.read_text(encoding="utf-8"))
    queries = [EvalQuery.from_dict(item) for item in raw.get("queries", [])]
    return raw, queries


def _serialize_hit(hit: dict[str, Any], ce: ChunkEvaluation) -> dict[str, Any]:
    return {
        "chunk_id": hit["id"],
        "rank": hit["rank"],
        "source_system": hit.get("source_system", ""),
        "bm25_rank": hit.get("bm25_rank"),
        "bm25_score": hit.get("bm25_score"),
        "vector_rank": hit.get("vector_rank"),
        "vector_score": hit.get("vector_score"),
        "rrf_score": hit.get("rrf_score"),
        "is_synthetic": ce.is_synthetic,
        "is_relevant": ce.is_relevant,
        "matched_targets": sorted(ce.matched_targets),
        "is_front_matter_leak": ce.is_front_matter_leak,
        "is_running_header_leak": ce.is_running_header_leak,
        "is_raw_footnote_leak": ce.is_raw_footnote_leak,
        "pdf_pages": ce.pdf_pages,
        "attribution_reason": ce.attribution_reason,
        "snippet": str(hit.get("content", ""))[:220],
    }


def _evaluate_hits(
    hits: list[dict[str, Any]],
    query: EvalQuery,
    *,
    system_kind: str,
    ks: tuple[int, ...],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    eval_fn = evaluate_v1_chunk if system_kind == "v1" else evaluate_v2_chunk
    chunk_evals = [eval_fn(h, query) for h in hits]
    scored = score_query_evaluations(query, chunk_evals, ks=ks)
    serialized = [_serialize_hit(h, ce) for h, ce in zip(hits, chunk_evals)]
    return scored, serialized


class BenchmarkRunner:
    """Side-by-side retrieval evaluator keeping Slice A, Slice B, and Synthetic Art. 238 separate."""

    def __init__(
        self,
        *,
        v1_chunks: list[dict[str, Any]],
        v2_chunks: list[dict[str, Any]],
        v1_vector_search_fn: VectorSearchFn | None = None,
        v2_vector_search_fn: VectorSearchFn | None = None,
    ) -> None:
        self.v1_chunks = v1_chunks
        self.v2_chunks = v2_chunks
        self.v1_retriever = IsolatedCorpusRetriever(
            "v1", v1_chunks, vector_search_fn=v1_vector_search_fn
        )
        self.v2_retriever = IsolatedCorpusRetriever(
            "v2", v2_chunks, vector_search_fn=v2_vector_search_fn
        )

    def _run_retriever(
        self,
        retriever: IsolatedCorpusRetriever,
        query_text: str,
        *,
        modes: Sequence[str],
        k: int,
        candidate_k: int,
        rrf_constant: int,
        exclude_synthetic: bool,
        query_vector: list[float] | None,
    ) -> dict[str, list[dict[str, Any]]]:
        needs_vector = any(m in ("vector", "hybrid_rrf") for m in modes)
        if needs_vector:
            if query_vector is None:
                raise RuntimeError("Vector or hybrid_rrf mode requires a pre-computed query_vector.")
            bundle = retriever.search_hybrid(
                query_text,
                query_vector,
                k=k,
                candidate_k=candidate_k,
                rrf_constant=rrf_constant,
                exclude_synthetic=exclude_synthetic,
            )
            return {m: bundle[m] for m in modes}

        return {
            "bm25": retriever.search_bm25(
                query_text, k=k, exclude_synthetic=exclude_synthetic
            )
        }

    def run(
        self,
        queries: Sequence[EvalQuery],
        *,
        modes: Sequence[str] = ("bm25",),
        top_k: int = 10,
        candidate_k: int = 20,
        rrf_constant: int = 60,
        ks: tuple[int, ...] = (1, 3, 5, 10),
        query_vectors: dict[str, list[float]] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Execute identical queries across v1 and v2 and return `(detailed, summary)`."""
        for m in modes:
            if m not in ("bm25", "vector", "hybrid_rrf"):
                raise ValueError(f"Unsupported evaluation mode: {m}")

        detailed_queries: list[dict[str, Any]] = []

        # Buckets keyed by mode -> list of per-query metric dicts
        a_excl_v1: dict[str, list[dict[str, Any]]] = {m: [] for m in modes}
        a_excl_v2: dict[str, list[dict[str, Any]]] = {m: [] for m in modes}
        a_incl_v1: dict[str, list[dict[str, Any]]] = {m: [] for m in modes}
        a_incl_v2: dict[str, list[dict[str, Any]]] = {m: [] for m in modes}
        b_v2: dict[str, list[dict[str, Any]]] = {m: [] for m in modes}

        # Category buckets
        cat_a_excl_v1: dict[str, dict[str, list[dict[str, Any]]]] = {m: {} for m in modes}
        cat_a_excl_v2: dict[str, dict[str, list[dict[str, Any]]]] = {m: {} for m in modes}
        cat_b_v2: dict[str, dict[str, list[dict[str, Any]]]] = {m: {} for m in modes}

        synthetic_isolation_records: list[dict[str, Any]] = []
        slice_c_records: dict[str, list[dict[str, Any]]] = {m: [] for m in modes}

        for q in queries:
            q_vec = query_vectors.get(q.query_id) if query_vectors else None

            if q.slice == SLICE_C:
                notice_q, synthetic_q = derive_slice_c_tracks(q)
                retr_kwargs = dict(
                    modes=modes,
                    k=top_k,
                    candidate_k=candidate_k,
                    rrf_constant=rrf_constant,
                    query_vector=q_vec,
                )
                c_v1 = self._run_retriever(
                    self.v1_retriever, q.query, exclude_synthetic=False, **retr_kwargs
                )
                c_v2x = self._run_retriever(
                    self.v2_retriever, q.query, exclude_synthetic=True, **retr_kwargs
                )
                c_v2i = self._run_retriever(
                    self.v2_retriever, q.query, exclude_synthetic=False, **retr_kwargs
                )
                per_mode_c: dict[str, Any] = {}
                for m in modes:
                    n_v1_s, n_v1_h = _evaluate_hits(c_v1[m], notice_q, system_kind="v1", ks=ks)
                    n_x_s, n_x_h = _evaluate_hits(c_v2x[m], notice_q, system_kind="v2", ks=ks)
                    n_i_s, n_i_h = _evaluate_hits(c_v2i[m], notice_q, system_kind="v2", ks=ks)
                    s_x_s, s_x_h = _evaluate_hits(c_v2x[m], synthetic_q, system_kind="v2", ks=ks)
                    s_i_s, s_i_h = _evaluate_hits(c_v2i[m], synthetic_q, system_kind="v2", ks=ks)
                    per_mode_c[m] = {
                        "part_omission_notice": {
                            "track": "source_level_part_omission_notice",
                            "targets": sorted(
                                f"part_omission_notice:{p}" for p in q.expected_part_omission_notices
                            ),
                            "v1": {"available": True, "metrics": n_v1_s, "hits": n_v1_h},
                            "v2_excluding_synthetic": {"metrics": n_x_s, "hits": n_x_h},
                            "v2_including_synthetic": {"metrics": n_i_s, "hits": n_i_h},
                        },
                        "synthetic_article_record": {
                            "track": "exact_synthetic_article_record",
                            "targets": sorted(
                                f"synthetic_article:{a}" for a in q.expected_synthetic_articles
                            ),
                            "v1": None,
                            "v1_unavailable_reason": V1_SYNTHETIC_UNAVAILABLE_REASON,
                            "v2_excluding_synthetic": {"metrics": s_x_s, "hits": s_x_h},
                            "v2_including_synthetic": {"metrics": s_i_s, "hits": s_i_h},
                        },
                    }
                    slice_c_records[m].append(
                        {
                            "query_id": q.query_id,
                            "notice": {"v1": n_v1_s, "v2x": n_x_s, "v2i": n_i_s},
                            "synthetic": {"v2x": s_x_s, "v2i": s_i_s},
                        }
                    )
                detailed_queries.append(
                    {
                        "query_id": q.query_id,
                        "query": q.query,
                        "slice": q.slice,
                        "category": q.category,
                        "expected_unit_type": q.expected_unit_type,
                        "expected_articles": q.expected_articles,
                        "expected_part_omission_notices": q.expected_part_omission_notices,
                        "expected_synthetic_articles": q.expected_synthetic_articles,
                        "expected_pdf_pages": q.expected_pdf_pages,
                        "is_synthetic_query": q.is_synthetic_query,
                        "allow_synthetic": q.allow_synthetic,
                        "results_by_mode": per_mode_c,
                    }
                )
                continue
            v2_excl_bundle = self._run_retriever(
                self.v2_retriever,
                q.query,
                modes=modes,
                k=top_k,
                candidate_k=candidate_k,
                rrf_constant=rrf_constant,
                exclude_synthetic=True,
                query_vector=q_vec,
            )
            v2_incl_bundle = self._run_retriever(
                self.v2_retriever,
                q.query,
                modes=modes,
                k=top_k,
                candidate_k=candidate_k,
                rrf_constant=rrf_constant,
                exclude_synthetic=False,
                query_vector=q_vec,
            )

            if q.slice == SLICE_A:
                v1_bundle = self._run_retriever(
                    self.v1_retriever,
                    q.query,
                    modes=modes,
                    k=top_k,
                    candidate_k=candidate_k,
                    rrf_constant=rrf_constant,
                    exclude_synthetic=False,
                    query_vector=q_vec,
                )
            else:
                v1_bundle = None

            per_mode_results: dict[str, Any] = {}
            for m in modes:
                v2_excl_scored, v2_excl_hits = _evaluate_hits(
                    v2_excl_bundle[m], q, system_kind="v2", ks=ks
                )
                v2_incl_scored, v2_incl_hits = _evaluate_hits(
                    v2_incl_bundle[m], q, system_kind="v2", ks=ks
                )

                if v1_bundle is not None:
                    v1_scored, v1_hits = _evaluate_hits(
                        v1_bundle[m], q, system_kind="v1", ks=ks
                    )
                    v1_payload: dict[str, Any] | None = {
                        "available": True,
                        "metrics": v1_scored,
                        "hits": v1_hits,
                    }

                    a_incl_v1[m].append(v1_scored)
                    a_incl_v2[m].append(v2_incl_scored)
                    if not q.is_synthetic_query:
                        a_excl_v1[m].append(v1_scored)
                        a_excl_v2[m].append(v2_excl_scored)
                        cat_a_excl_v1[m].setdefault(q.category, []).append(v1_scored)
                        cat_a_excl_v2[m].setdefault(q.category, []).append(v2_excl_scored)
                    else:
                        synthetic_isolation_records.append(
                            {
                                "query_id": q.query_id,
                                "query": q.query,
                                "mode": m,
                                "v1_metrics": v1_scored,
                                "v2_excluding_synthetic": v2_excl_scored,
                                "v2_including_synthetic": v2_incl_scored,
                            }
                        )
                else:
                    # Slice B: v1 does NOT contain these pages -> unavailable (None), never 0
                    v1_payload = None
                    b_v2[m].append(v2_excl_scored)
                    cat_b_v2[m].setdefault(q.category, []).append(v2_excl_scored)

                per_mode_results[m] = {
                    "v1": v1_payload,
                    "v1_unavailable_reason": None if v1_payload else V1_UNAVAILABLE_REASON,
                    "v2_excluding_synthetic": {
                        "metrics": v2_excl_scored,
                        "hits": v2_excl_hits,
                    },
                    "v2_including_synthetic": {
                        "metrics": v2_incl_scored,
                        "hits": v2_incl_hits,
                    },
                }

            detailed_queries.append(
                {
                    "query_id": q.query_id,
                    "query": q.query,
                    "slice": q.slice,
                    "category": q.category,
                    "expected_unit_type": q.expected_unit_type,
                    "expected_articles": q.expected_articles,
                    "expected_schedules": q.expected_schedules,
                    "expected_appendices": q.expected_appendices,
                    "expected_pdf_pages": q.expected_pdf_pages,
                    "is_synthetic_query": q.is_synthetic_query,
                    "allow_synthetic": q.allow_synthetic,
                    "results_by_mode": per_mode_results,
                }
            )

        # Build mode-indexed summaries strictly separating comparable metrics & coverage
        slice_a_queries = [q for q in queries if q.slice == SLICE_A]
        slice_b_queries = [q for q in queries if q.slice == SLICE_B]
        slice_c_queries = [q for q in queries if q.slice == SLICE_C]

        notice_v1 = notice_v2 = synth_v2 = 0
        for q in slice_c_queries:
            nq, sq = derive_slice_c_tracks(q)
            if any(evaluate_v1_chunk({**c, "rank": 1}, nq).is_relevant for c in self.v1_chunks):
                notice_v1 += 1
            if any(evaluate_v2_chunk({**c, "rank": 1}, nq).is_relevant for c in self.v2_chunks):
                notice_v2 += 1
            if any(evaluate_v2_chunk({**c, "rank": 1}, sq).is_relevant for c in self.v2_chunks):
                synth_v2 += 1

        v1_pages = {
            int(c.get("metadata", {}).get("page_number", 0))
            for c in self.v1_chunks
            if int(c.get("metadata", {}).get("page_number", 0)) > 0
        }
        v1_body_pages = {p for p in v1_pages if p >= 32}

        modes_summary: dict[str, Any] = {}
        for m in modes:
            agg_a_excl_v1 = aggregate_query_metrics(a_excl_v1[m], ks=ks)
            agg_a_excl_v2 = aggregate_query_metrics(a_excl_v2[m], ks=ks)
            agg_a_incl_v1 = aggregate_query_metrics(a_incl_v1[m], ks=ks)
            agg_a_incl_v2 = aggregate_query_metrics(a_incl_v2[m], ks=ks)
            agg_b_v2 = aggregate_query_metrics(b_v2[m], ks=ks)

            # Win/Loss/Tie on Slice A excluding synthetic (by MRR@10 then P@5)
            wins = losses = ties = 0
            per_query_diffs: list[dict[str, Any]] = []
            for dq in detailed_queries:
                if dq["slice"] != SLICE_A or dq["is_synthetic_query"]:
                    continue
                r1 = dq["results_by_mode"][m]["v1"]["metrics"]
                r2 = dq["results_by_mode"][m]["v2_excluding_synthetic"]["metrics"]
                mrr_d = round(r2["mrr_at_10"] - r1["mrr_at_10"], 6)
                p5_d = round(
                    r2["k_metrics"]["5"]["precision"] - r1["k_metrics"]["5"]["precision"],
                    6,
                )
                r5_d = round(
                    r2["k_metrics"]["5"]["recall"] - r1["k_metrics"]["5"]["recall"],
                    6,
                )
                if mrr_d > 0 or (mrr_d == 0 and (p5_d > 0 or r5_d > 0)):
                    wins += 1
                elif mrr_d < 0 or (mrr_d == 0 and (p5_d < 0 or r5_d < 0)):
                    losses += 1
                else:
                    ties += 1
                per_query_diffs.append(
                    {
                        "query_id": dq["query_id"],
                        "query": dq["query"],
                        "category": dq["category"],
                        "v1_mrr": r1["mrr_at_10"],
                        "v2_mrr": r2["mrr_at_10"],
                        "mrr_delta": mrr_d,
                        "v1_p5": r1["k_metrics"]["5"]["precision"],
                        "v2_p5": r2["k_metrics"]["5"]["precision"],
                        "p5_delta": p5_d,
                        "v1_r5": r1["k_metrics"]["5"]["recall"],
                        "v2_r5": r2["k_metrics"]["5"]["recall"],
                        "r5_delta": r5_d,
                    }
                )

            cat_summary_a: dict[str, Any] = {}
            for cat in sorted(cat_a_excl_v2[m].keys()):
                c_v1 = aggregate_query_metrics(cat_a_excl_v1[m].get(cat, []), ks=ks)
                c_v2 = aggregate_query_metrics(cat_a_excl_v2[m].get(cat, []), ks=ks)
                cat_summary_a[cat] = {
                    "v1": c_v1,
                    "v2": c_v2,
                    "delta": compute_metric_deltas(c_v2, c_v1),
                }

            cat_summary_b: dict[str, Any] = {}
            for cat in sorted(cat_b_v2[m].keys()):
                cat_summary_b[cat] = {
                    "v1": None,
                    "v2": aggregate_query_metrics(cat_b_v2[m][cat], ks=ks),
                    "delta": None,
                }

            c_recs = slice_c_records[m]
            slice_c_mode = {
                "slice": SLICE_C,
                "query_count": len(c_recs),
                "query_ids": [r["query_id"] for r in c_recs],
                "design_note": (
                    "Two independent targets, never merged into one metric: (1) source-level "
                    "part_omission_notice (PDF p.142, comparable with v1; no Article target so "
                    "Exact Article Hit is N/A); (2) exact synthetic Article 238 record (v2 only)."
                ),
                "part_omission_notice": {
                    "v1": aggregate_query_metrics([r["notice"]["v1"] for r in c_recs], ks=ks),
                    "v2_excluding_synthetic": aggregate_query_metrics(
                        [r["notice"]["v2x"] for r in c_recs], ks=ks
                    ),
                    "v2_including_synthetic": aggregate_query_metrics(
                        [r["notice"]["v2i"] for r in c_recs], ks=ks
                    ),
                },
                "synthetic_article_record": {
                    "v1": None,
                    "v1_status": "unavailable",
                    "v1_unavailable_reason": V1_SYNTHETIC_UNAVAILABLE_REASON,
                    "v2_excluding_synthetic": aggregate_query_metrics(
                        [r["synthetic"]["v2x"] for r in c_recs], ks=ks
                    ),
                    "v2_including_synthetic": aggregate_query_metrics(
                        [r["synthetic"]["v2i"] for r in c_recs], ks=ks
                    ),
                    "delta": None,
                },
            }

            modes_summary[m] = {
                "slice_a_comparable_excluding_synthetic": {
                    "slice": SLICE_A,
                    "synthetic_included": False,
                    "query_count": len(a_excl_v2[m]),
                    "v1": agg_a_excl_v1,
                    "v2": agg_a_excl_v2,
                    "delta": compute_metric_deltas(agg_a_excl_v2, agg_a_excl_v1),
                    "win_loss_tie": {"v2_wins": wins, "v1_wins": losses, "ties": ties},
                    "per_query_deltas": per_query_diffs,
                },
                "slice_a_comparable_including_synthetic": {
                    "slice": SLICE_A,
                    "synthetic_included": True,
                    "query_count": len(a_incl_v2[m]),
                    "v1": agg_a_incl_v1,
                    "v2": agg_a_incl_v2,
                    "delta": compute_metric_deltas(agg_a_incl_v2, agg_a_incl_v1),
                },
                "slice_b_v2_only": {
                    "slice": SLICE_B,
                    "v1_status": "unavailable",
                    "v1_unavailable_reason": V1_UNAVAILABLE_REASON,
                    "query_count": len(b_v2[m]),
                    "v1": None,
                    "v2": agg_b_v2,
                    "delta": None,
                },
                "category_breakdown_slice_a_comparable": cat_summary_a,
                "category_breakdown_slice_b_v2_only": cat_summary_b,
                "slice_c": slice_c_mode,
            }

        v2_source_count = sum(
            1 for c in self.v2_chunks if not c.get("metadata", {}).get("is_synthetic", False)
        )
        v2_synth_count = len(self.v2_chunks) - v2_source_count

        summary = {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "evaluation_phase": "stage2_phase_2a_offline" if list(modes) == ["bm25"] else "stage2_hybrid",
            "modes_evaluated": list(modes),
            "retrieval_config": {
                "top_k": top_k,
                "candidate_k": candidate_k,
                "rrf_constant": rrf_constant,
                "ks": list(ks),
            },
            "query_counts": {
                "total": len(queries),
                "slice_a_total": len(slice_a_queries),
                "slice_a_source_derived": len(slice_a_queries),
                "slice_b_v2_only": len(slice_b_queries),
                "slice_c_synthetic_omitted_provision_handling": len(slice_c_queries),
            },
            "corpus_coverage": {
                "v1": {
                    "total_chunks": len(self.v1_chunks),
                    "front_matter_chunks_pp1_31": sum(
                        1
                        for c in self.v1_chunks
                        if 1 <= int(c.get("metadata", {}).get("page_number", 0)) <= 31
                    ),
                    "body_chunks_pp32_plus": len(self.v1_chunks)
                    - sum(
                        1
                        for c in self.v1_chunks
                        if 1 <= int(c.get("metadata", {}).get("page_number", 0)) <= 31
                    ),
                    "pdf_page_min": min(v1_pages) if v1_pages else None,
                    "pdf_page_max": max(v1_pages) if v1_pages else None,
                    "body_page_count": len(v1_body_pages),
                    "source_level_targets_covered": len(slice_a_queries) + notice_v1,
                    "source_level_targets_missing": len(slice_b_queries)
                    + (len(slice_c_queries) - notice_v1),
                    "synthetic_targets_covered": 0,
                    "eval_coverage_pct": round(
                        ((len(slice_a_queries) + notice_v1) / float(len(queries)) * 100.0)
                        if queries
                        else 0.0,
                        2,
                    ),
                },
                "v2": {
                    "total_chunks": len(self.v2_chunks),
                    "source_derived_chunks": v2_source_count,
                    "synthetic_chunks": v2_synth_count,
                    "source_level_targets_covered": len(slice_a_queries)
                    + len(slice_b_queries)
                    + notice_v2,
                    "source_level_targets_missing": len(slice_c_queries) - notice_v2,
                    "synthetic_targets_covered": synth_v2,
                    "eval_coverage_pct": round(
                        ((len(slice_a_queries) + len(slice_b_queries) + notice_v2)
                         / float(len(queries)) * 100.0)
                        if queries
                        else 0.0,
                        2,
                    ),
                },
            },
            "modes": modes_summary,
        }

        detailed = {
            "generated_at_utc": summary["generated_at_utc"],
            "modes_evaluated": list(modes),
            "retrieval_config": summary["retrieval_config"],
            "queries": detailed_queries,
        }
        return detailed, summary


def _fmt_metric(val: float | None) -> str:
    if val is None:
        return "N/A"
    return f"{val:.4f}"


def _fmt_delta(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.4f}"


def render_comparison_markdown(summary: dict[str, Any]) -> str:
    """Render human-readable comparison report clearly separating Slice A, Slice B, and Coverage."""
    qc = summary["query_counts"]
    cov = summary["corpus_coverage"]

    lines: list[str] = [
        "# NyayaAI Retrieval Evaluation Report — v1 vs. Constitution Chunker v2",
        "",
        f"- **Evaluation Scope:** `{summary['evaluation_phase']}`",
        f"- **Modes Evaluated:** `{', '.join(summary['modes_evaluated'])}`",
        f"- **Queries Total:** {qc['total']} "
        f"(Slice A Comparable: {qc['slice_a_total']} source-derived | "
        f"Slice B v2-Only: {qc['slice_b_v2_only']} | "
        f"Slice C Synthetic/Omitted Provision Handling: {qc['slice_c_synthetic_omitted_provision_handling']})",
        "",
        "> [!IMPORTANT]",
        "> **Fair Evaluation Rule:** Slice B covers PDF pages 225–402 (`82` Articles, `12` Schedules, `3` Appendices) ",
        "> that are **not indexed** in the truncated v1 corpus (v1 stops at page 224). Slice B therefore reports ",
        "> **v1 as `N/A (not indexed in v1)`** and **never assigns v1 a zero retrieval score**.",
        "",
        "---",
        "",
        "## 1. Corpus Coverage Summary (Reported Separately from Retrieval Metrics)",
        "",
        "| Metric | v1 (`rag_corpus.jsonl`) | v2 (`chunks.jsonl`) |",
        "| :--- | ---: | ---: |",
        f"| Total Indexed Chunks | {cov['v1']['total_chunks']} | {cov['v2']['total_chunks']} |",
        f"| Source-Derived Body Chunks | {cov['v1']['body_chunks_pp32_plus']} | {cov['v2']['source_derived_chunks']} |",
        f"| Front-Matter / TOC Chunks (pp. 1–31) | {cov['v1']['front_matter_chunks_pp1_31']} | 0 |",
        f"| Synthetic Explanatory Records (Art. 238) | 0 | {cov['v2']['synthetic_chunks']} |",
        f"| PDF Page Coverage | pp. {cov['v1']['pdf_page_min']}–{cov['v1']['pdf_page_max']} | pp. 32–402 (+ Art. 238 notice) |",
        f"| Source-Level Benchmark Targets Covered | {cov['v1']['source_level_targets_covered']} / {qc['total']} ({cov['v1']['eval_coverage_pct']}%) | {cov['v2']['source_level_targets_covered']} / {qc['total']} ({cov['v2']['eval_coverage_pct']}%) |",
        f"| Synthetic Targets Covered (Art. 238 record) | N/A (no synthetic record in v1) | {cov['v2']['synthetic_targets_covered']} / 1 |",
        "",
    ]

    for mode in summary["modes_evaluated"]:
        m_data = summary["modes"][mode]
        a_excl = m_data["slice_a_comparable_excluding_synthetic"]
        a_incl = m_data["slice_a_comparable_including_synthetic"]
        b_only = m_data["slice_b_v2_only"]

        lines.extend(
            [
                f"## 2. Mode `{mode}` — Slice A: Comparable Retrieval (`overlap_pp32_224`)",
                "",
                f"### 2A. Comparable Slice A — v2 Index Excluding Synthetic Record ({a_excl['query_count']} Source-Derived Queries)",
                "",
                f"- **Win / Loss / Tie (v2 vs. v1):** "
                f"{a_excl['win_loss_tie']['v2_wins']} wins / "
                f"{a_excl['win_loss_tie']['v1_wins']} losses / "
                f"{a_excl['win_loss_tie']['ties']} ties",
                "",
                "| Metric | v1 | v2 (excl. synthetic) | Delta (v2 - v1) |",
                "| :--- | ---: | ---: | ---: |",
                f"| MRR@10 | {_fmt_metric(a_excl['v1']['mrr_at_10'])} | {_fmt_metric(a_excl['v2']['mrr_at_10'])} | {_fmt_delta(a_excl['delta']['mrr_at_10_delta'])} |",
            ]
        )
        for k_str in ("1", "3", "5", "10"):
            v1k = a_excl["v1"]["k_metrics"][k_str]
            v2k = a_excl["v2"]["k_metrics"][k_str]
            dk = a_excl["delta"]["k_metrics"][k_str]
            lines.append(
                f"| Precision@{k_str} | {_fmt_metric(v1k['precision'])} | {_fmt_metric(v2k['precision'])} | {_fmt_delta(dk['precision'])} |"
            )
            lines.append(
                f"| Recall@{k_str} (deduped) | {_fmt_metric(v1k['recall'])} | {_fmt_metric(v2k['recall'])} | {_fmt_delta(dk['recall'])} |"
            )
            lines.append(
                f"| Exact Article Hit@{k_str} | {_fmt_metric(v1k['exact_article_hit_rate'])} | {_fmt_metric(v2k['exact_article_hit_rate'])} | {_fmt_delta(dk['exact_article_hit_rate'])} |"
            )
        lines.extend(
            [
                f"| Multi-Page Coverage@5 | {_fmt_metric(a_excl['v1']['k_metrics']['5']['multi_page_coverage'])} | {_fmt_metric(a_excl['v2']['k_metrics']['5']['multi_page_coverage'])} | {_fmt_delta(a_excl['delta']['k_metrics']['5']['multi_page_coverage'])} |",
                f"| Front-Matter / TOC Leak@10 | {_fmt_metric(a_excl['v1']['k_metrics']['10']['front_matter_leak_rate'])} | {_fmt_metric(a_excl['v2']['k_metrics']['10']['front_matter_leak_rate'])} | {_fmt_delta(a_excl['delta']['k_metrics']['10']['front_matter_leak_rate'])} |",
                f"| Running-Header Leak@10 | {_fmt_metric(a_excl['v1']['k_metrics']['10']['running_header_leak_rate'])} | {_fmt_metric(a_excl['v2']['k_metrics']['10']['running_header_leak_rate'])} | {_fmt_delta(a_excl['delta']['k_metrics']['10']['running_header_leak_rate'])} |",
                f"| Raw-Footnote Leak@10 | {_fmt_metric(a_excl['v1']['k_metrics']['10']['raw_footnote_leak_rate'])} | {_fmt_metric(a_excl['v2']['k_metrics']['10']['raw_footnote_leak_rate'])} | {_fmt_delta(a_excl['delta']['k_metrics']['10']['raw_footnote_leak_rate'])} |",
                "",
                f"### 2B. Comparable Slice A — v2 Index Including Synthetic Record as Potential Distractor ({a_incl['query_count']} Queries)",
                "",
                "| Metric | v1 | v2 (incl. synthetic) | Delta (v2 - v1) |",
                "| :--- | ---: | ---: | ---: |",
                f"| MRR@10 | {_fmt_metric(a_incl['v1']['mrr_at_10'])} | {_fmt_metric(a_incl['v2']['mrr_at_10'])} | {_fmt_delta(a_incl['delta']['mrr_at_10_delta'])} |",
                f"| Precision@5 | {_fmt_metric(a_incl['v1']['k_metrics']['5']['precision'])} | {_fmt_metric(a_incl['v2']['k_metrics']['5']['precision'])} | {_fmt_delta(a_incl['delta']['k_metrics']['5']['precision'])} |",
                f"| Recall@5 | {_fmt_metric(a_incl['v1']['k_metrics']['5']['recall'])} | {_fmt_metric(a_incl['v2']['k_metrics']['5']['recall'])} | {_fmt_delta(a_incl['delta']['k_metrics']['5']['recall'])} |",
                f"| Exact Article Hit@5 | {_fmt_metric(a_incl['v1']['k_metrics']['5']['exact_article_hit_rate'])} | {_fmt_metric(a_incl['v2']['k_metrics']['5']['exact_article_hit_rate'])} | {_fmt_delta(a_incl['delta']['k_metrics']['5']['exact_article_hit_rate'])} |",
                "",
                f"## 3. Mode `{mode}` — Slice B: v2-Only Retrieval & Coverage (`v2_only_pp225_402`, {b_only['query_count']} Queries)",
                "",
                f"*{b_only['v1_unavailable_reason']}*",
                "",
                "| Metric | v1 (Not Indexed) | v2 | Delta |",
                "| :--- | ---: | ---: | ---: |",
                f"| MRR@10 | N/A | {_fmt_metric(b_only['v2']['mrr_at_10'])} | N/A |",
                f"| Precision@1 | N/A | {_fmt_metric(b_only['v2']['k_metrics']['1']['precision'])} | N/A |",
                f"| Recall@1 | N/A | {_fmt_metric(b_only['v2']['k_metrics']['1']['recall'])} | N/A |",
                f"| Precision@5 | N/A | {_fmt_metric(b_only['v2']['k_metrics']['5']['precision'])} | N/A |",
                f"| Recall@5 | N/A | {_fmt_metric(b_only['v2']['k_metrics']['5']['recall'])} | N/A |",
                f"| Exact Article Hit@5 | N/A | {_fmt_metric(b_only['v2']['k_metrics']['5']['exact_article_hit_rate'])} | N/A |",
                f"| Recall@10 | N/A | {_fmt_metric(b_only['v2']['k_metrics']['10']['recall'])} | N/A |",
                "",
                f"### Category Breakdown (Slice A Comparable — Excluding Synthetic, `{mode}`)",
                "",
                "| Category | Queries | v1 MRR@10 | v2 MRR@10 | Delta | v1 R@5 | v2 R@5 |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for cat, cdata in m_data["category_breakdown_slice_a_comparable"].items():
            lines.append(
                f"| {cat} | {cdata['v2']['query_count']} | "
                f"{_fmt_metric(cdata['v1']['mrr_at_10'])} | "
                f"{_fmt_metric(cdata['v2']['mrr_at_10'])} | "
                f"{_fmt_delta(cdata['delta']['mrr_at_10_delta'])} | "
                f"{_fmt_metric(cdata['v1']['k_metrics']['5']['recall'])} | "
                f"{_fmt_metric(cdata['v2']['k_metrics']['5']['recall'])} |"
            )

        sorted_diffs = sorted(a_excl["per_query_deltas"], key=lambda x: (x["mrr_delta"], x["p5_delta"]), reverse=True)
        lines.extend(
            [
                "",
                f"### Top v2 Wins vs. Regressions on Slice A (`{mode}`)",
                "",
                "| Query ID | Category | v1 MRR | v2 MRR | MRR Delta | v1 R@5 | v2 R@5 |",
                "| :--- | :--- | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        shown = sorted_diffs[:5] + [d for d in sorted_diffs[-5:] if d["mrr_delta"] < 0 or d["p5_delta"] < 0]
        for row in shown:
            lines.append(
                f"| {row['query_id']} | {row['category']} | {row['v1_mrr']:.4f} | "
                f"{row['v2_mrr']:.4f} | {_fmt_delta(row['mrr_delta'])} | "
                f"{row['v1_r5']:.4f} | {row['v2_r5']:.4f} |"
            )
        lines.append("")

    for mode in summary["modes_evaluated"]:
        c = summary["modes"][mode]["slice_c"]
        n = c["part_omission_notice"]
        s = c["synthetic_article_record"]
        lines.extend(
            [
                f"## 4. Mode `{mode}` — Slice C: Synthetic / Omitted Provision Handling "
                f"({c['query_count']} query: {', '.join(c['query_ids'])})",
                "",
                "> [!NOTE]",
                f"> {c['design_note']}",
                "> The two tracks below are **not** combined into a single metric and are **not** "
                "> included in Slice A or Slice B aggregates.",
                "",
                "### 4A. Source-Level Part VII Omission Notice (PDF p.142) — Comparable with v1",
                "",
                "v1 receives credit only for the Part-level notice; no Exact Article 238 hit is awarded "
                "(no Article target exists on this track, so Exact Article Hit is N/A). "
                "The synthetic record never qualifies as a source-level notice.",
                "",
                "| Metric | v1 | v2 (excl. synthetic) | v2 (incl. synthetic in index) |",
                "| :--- | ---: | ---: | ---: |",
                f"| MRR@10 | {_fmt_metric(n['v1']['mrr_at_10'])} | {_fmt_metric(n['v2_excluding_synthetic']['mrr_at_10'])} | {_fmt_metric(n['v2_including_synthetic']['mrr_at_10'])} |",
                f"| Precision@1 | {_fmt_metric(n['v1']['k_metrics']['1']['precision'])} | {_fmt_metric(n['v2_excluding_synthetic']['k_metrics']['1']['precision'])} | {_fmt_metric(n['v2_including_synthetic']['k_metrics']['1']['precision'])} |",
                f"| Recall@5 | {_fmt_metric(n['v1']['k_metrics']['5']['recall'])} | {_fmt_metric(n['v2_excluding_synthetic']['k_metrics']['5']['recall'])} | {_fmt_metric(n['v2_including_synthetic']['k_metrics']['5']['recall'])} |",
                f"| Exact Article Hit@5 | {_fmt_metric(n['v1']['k_metrics']['5']['exact_article_hit_rate'])} | {_fmt_metric(n['v2_excluding_synthetic']['k_metrics']['5']['exact_article_hit_rate'])} | {_fmt_metric(n['v2_including_synthetic']['k_metrics']['5']['exact_article_hit_rate'])} |",
                "",
                "### 4B. Exact Synthetic Article 238 Record Retrieval — v2 Only",
                "",
                f"*{s['v1_unavailable_reason']}*",
                "",
                "| Metric | v1 | v2 (excl. synthetic) | v2 (incl. synthetic) |",
                "| :--- | ---: | ---: | ---: |",
                f"| MRR@10 | N/A | {_fmt_metric(s['v2_excluding_synthetic']['mrr_at_10'])} (record excluded by construction) | {_fmt_metric(s['v2_including_synthetic']['mrr_at_10'])} |",
                f"| Precision@1 | N/A | {_fmt_metric(s['v2_excluding_synthetic']['k_metrics']['1']['precision'])} | {_fmt_metric(s['v2_including_synthetic']['k_metrics']['1']['precision'])} |",
                f"| Recall@1 | N/A | {_fmt_metric(s['v2_excluding_synthetic']['k_metrics']['1']['recall'])} | {_fmt_metric(s['v2_including_synthetic']['k_metrics']['1']['recall'])} |",
                "",
            ]
        )

    return "\n".join(lines) + "\n"


def run_offline_bm25_benchmark(
    *,
    dataset_path: Path,
    v1_corpus_path: Path,
    v2_chunks_path: Path,
    output_dir: Path,
    top_k: int = 10,
    candidate_k: int = 20,
    rrf_constant: int = 60,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run strictly offline BM25-only v1 vs. v2 benchmark and write the 3 deliverables."""
    _, queries = load_eval_dataset(dataset_path)
    v1_chunks = load_jsonl_corpus(v1_corpus_path)
    v2_chunks = load_jsonl_corpus(v2_chunks_path)

    runner = BenchmarkRunner(v1_chunks=v1_chunks, v2_chunks=v2_chunks)
    detailed, summary = runner.run(
        queries,
        modes=("bm25",),
        top_k=top_k,
        candidate_k=candidate_k,
        rrf_constant=rrf_constant,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "eval_results_detailed.json").write_text(
        json.dumps(detailed, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (output_dir / "eval_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    (output_dir / "comparison_report.md").write_text(
        render_comparison_markdown(summary),
        encoding="utf-8",
    )
    return detailed, summary

