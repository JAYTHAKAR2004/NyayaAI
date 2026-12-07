"""Unit and integration tests for Stage 2 Phase 2A offline retrieval evaluation."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.evaluation.benchmark_runner import (
    SLICE_A,
    SLICE_B,
    SLICE_C,
    BenchmarkRunner,
    load_eval_dataset,
    load_jsonl_corpus,
    run_offline_bm25_benchmark,
)
from app.rag.evaluation.dual_retriever import IsolatedCorpusRetriever
from app.rag.evaluation.metrics import (
    aggregate_query_metrics,
    compute_metric_deltas,
    exact_article_hit_at_k,
    leak_rate_at_k,
    multi_page_coverage_at_k,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from app.rag.evaluation.relevance import (
    ChunkEvaluation,
    EvalQuery,
    derive_slice_c_tracks,
    evaluate_v1_chunk,
    evaluate_v2_chunk,
)
from app.rag.evaluation.v2_indexer import (
    V1_PROTECTED_COLLECTION,
    assert_safe_target_collection,
    prepare_dry_run_plan,
    verify_v1_embedding_provenance,
)

DATASET_PATH = BACKEND_ROOT / "data" / "evaluation" / "constitution_eval_v1.json"
V1_CORPUS_PATH = BACKEND_ROOT / "storage" / "rag_corpus.jsonl"
V2_CHUNKS_PATH = BACKEND_ROOT / "reports" / "constitution_chunks_v2" / "chunks.jsonl"
STRUCTURE_PATH = BACKEND_ROOT / "reports" / "constitution_audit" / "constitution_structure.json"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower()).strip()


def test_metrics_hand_verified_examples():
    """Verify Precision@K, deduplicated Recall@K, MRR, Exact Hit@K, Multi-Page Coverage, and Deltas."""
    # Precision@K uses fixed denominator K
    rels = [True, False, True, False, True]
    assert precision_at_k(rels, 1) == pytest.approx(1.0)
    assert precision_at_k(rels, 3) == pytest.approx(2.0 / 3.0)
    assert precision_at_k(rels, 5) == pytest.approx(3.0 / 5.0)
    assert precision_at_k([True], 5) == pytest.approx(1.0 / 5.0)

    # Recall@K deduplicates repeated hits of the same Article so recall never exceeds 1.0
    matched_sets = [
        {"article:226"},
        {"article:226"},
        {"article:32"},
    ]
    assert recall_at_k(matched_sets, {"article:226"}, k=3) == pytest.approx(1.0)
    assert recall_at_k(matched_sets, {"article:226", "article:32"}, k=2) == pytest.approx(0.5)
    assert recall_at_k(matched_sets, {"article:226", "article:32"}, k=3) == pytest.approx(1.0)

    # Reciprocal rank (MRR)
    assert reciprocal_rank([False, False, True, False], max_k=10) == pytest.approx(1.0 / 3.0)
    assert reciprocal_rank([False, False, False], max_k=10) == pytest.approx(0.0)
    assert reciprocal_rank([False, True], max_k=1) == pytest.approx(0.0)

    # Exact Article Hit@K
    assert exact_article_hit_at_k([set(), {"article:21"}], ["21"], k=1) == 0.0
    assert exact_article_hit_at_k([set(), {"article:21"}], ["21"], k=2) == 1.0
    assert exact_article_hit_at_k([{"schedule:VII"}], [], k=5) is None

    # Multi-page coverage
    evals = [
        ChunkEvaluation("c1", 1, True, {"article:356"}, False, False, False, False, [242, 243], "ok"),
        ChunkEvaluation("c2", 2, False, set(), False, False, False, False, [244], "wrong"),
        ChunkEvaluation("c3", 3, True, {"article:356"}, False, False, False, False, [244], "ok"),
    ]
    assert multi_page_coverage_at_k(evals, [242, 243, 244, 245], k=1) == pytest.approx(0.5)
    assert multi_page_coverage_at_k(evals, [242, 243, 244, 245], k=3) == pytest.approx(0.75)

    # Leak rate & None-safe deltas
    assert leak_rate_at_k([True, False, True, False], k=4) == pytest.approx(0.5)
    assert compute_metric_deltas({"mrr_at_10": 0.8, "k_metrics": {}}, None) is None
    assert aggregate_query_metrics([]) is None


def test_dual_retriever_preserves_independent_bm25_vector_and_rrf_scores():
    """IsolatedCorpusRetriever must retain exact BM25, Vector, and RRF ranks/scores without cross-talk."""
    chunks = [
        {
            "id": "doc_a",
            "content": "Article 21 protection of life and personal liberty.",
            "metadata": {"article_number": "21", "is_synthetic": False},
        },
        {
            "id": "doc_b",
            "content": "Article 19 freedom of speech and expression.",
            "metadata": {"article_number": "19", "is_synthetic": False},
        },
        {
            "id": "doc_c",
            "content": "Article 14 equality before law.",
            "metadata": {"article_number": "14", "is_synthetic": False},
        },
        {
            "id": "doc_d",
            "content": "Article 32 constitutional remedies in Supreme Court.",
            "metadata": {"article_number": "32", "is_synthetic": False},
        },
        {
            "id": "doc_synth",
            "content": "Article 238 Part VII synthetic notice liberty.",
            "metadata": {"article_number": "238", "is_synthetic": True},
        },
    ]

    def fake_vector_search(q_vec: list[float], fetch_k: int) -> list[dict]:
        # doc_b ranked 1st by vector, doc_a 2nd, doc_synth 3rd
        return [
            {**chunks[1], "score": 0.12},
            {**chunks[0], "score": 0.35},
            {**chunks[4], "score": 0.99},
        ][:fetch_k]

    retriever = IsolatedCorpusRetriever("v2", chunks, vector_search_fn=fake_vector_search)
    bundle = retriever.search_hybrid(
        "life personal liberty",
        [0.1, 0.2],
        k=3,
        candidate_k=10,
        rrf_constant=60,
        exclude_synthetic=True,
    )

    bm25_hits = bundle["bm25"]
    vec_hits = bundle["vector"]
    rrf_hits = bundle["hybrid_rrf"]

    assert bm25_hits[0]["id"] == "doc_a"
    assert bm25_hits[0]["bm25_rank"] == 1
    assert bm25_hits[0]["vector_rank"] is None
    assert vec_hits[0]["id"] == "doc_b"
    assert vec_hits[0]["vector_rank"] == 1
    assert vec_hits[0]["bm25_rank"] is None
    assert all(not h["is_synthetic"] for h in rrf_hits)

    # Check exact RRF score math for doc_a (BM25 rank 1, Vector rank 2)
    doc_a_rrf = next(h for h in rrf_hits if h["id"] == "doc_a")
    assert doc_a_rrf["bm25_rank"] == 1
    assert doc_a_rrf["vector_rank"] == 2
    assert doc_a_rrf["bm25_score"] > 0
    assert doc_a_rrf["vector_score"] == pytest.approx(0.35)
    assert doc_a_rrf["rrf_score"] == pytest.approx(1.0 / 61.0 + 1.0 / 62.0)

    # Synthetic search when exclude_synthetic=False finds doc_synth via BM25
    bm25_with_synth = retriever.search_bm25("Article 238 Part VII", k=3, exclude_synthetic=False)
    assert any(h["id"] == "doc_synth" and h["is_synthetic"] for h in bm25_with_synth)


def test_v2_indexer_safety_and_provenance_checks():
    """Dry-run validator rejects v1 collection and refuses unverified dimension-only provenance."""
    with pytest.raises(ValueError, match="protected v1 collection"):
        assert_safe_target_collection(V1_PROTECTED_COLLECTION)
    with pytest.raises(ValueError, match="protected v1 collection"):
        assert_safe_target_collection("NYAYAAI_LEGAL_DOCUMENTS")
    with pytest.raises(ValueError):
        assert_safe_target_collection("")

    # Equal vector dimension WITHOUT explicit model metadata must NEVER be auto-approved
    unverified = verify_v1_embedding_provenance(
        v1_collection=V1_PROTECTED_COLLECTION,
        v1_collection_metadata={},
        v1_vector_dimension=3072,
        configured_provider="gemini",
        configured_model="gemini-embedding-001",
        configured_dimension=3072,
    )
    assert unverified.status == "unverified_requires_explicit_confirmation"
    assert unverified.can_proceed_without_confirmation is False
    assert any("Equal vector dimension" in w for w in unverified.warnings)
    assert any(".env configuration does not prove" in w for w in unverified.warnings)

    # Dimension mismatch returns incompatible_mismatch
    mismatch = verify_v1_embedding_provenance(
        v1_collection=V1_PROTECTED_COLLECTION,
        v1_collection_metadata={"embedding_provider": "gemini", "embedding_model": "gemini-embedding-001"},
        v1_vector_dimension=768,
        configured_provider="gemini",
        configured_model="gemini-embedding-001",
        configured_dimension=3072,
    )
    assert mismatch.status == "incompatible_mismatch"
    assert mismatch.can_proceed_without_confirmation is False

    # Explicit matching provenance + dimension returns verified_compatible
    verified = verify_v1_embedding_provenance(
        v1_collection=V1_PROTECTED_COLLECTION,
        v1_collection_metadata={"embedding_provider": "gemini", "embedding_model": "gemini-embedding-001"},
        v1_vector_dimension=3072,
        configured_provider="gemini",
        configured_model="gemini-embedding-001",
        configured_dimension=3072,
    )
    assert verified.status == "verified_compatible"
    assert verified.can_proceed_without_confirmation is True

    # Offline dry-run validation against generated Chunker v2 chunks (801 total = 800 + 1 synthetic)
    plan = prepare_dry_run_plan(V2_CHUNKS_PATH, batch_size=50, pace_seconds=32)
    assert plan.total_chunks == 801
    assert plan.source_derived_chunks == 800
    assert plan.synthetic_chunks == 1
    assert plan.unique_ids_valid is True
    assert plan.scalar_metadata_valid is True
    assert plan.validation_errors == []
    assert plan.planned_batches == 17


def test_relevance_attribution_v1_and_v2():
    """Verify TOC leak rejection, same-page wrong-Article rejection, and synthetic policy."""
    q21 = EvalQuery(
        query_id="Q_T",
        query="life and personal liberty",
        slice=SLICE_A,
        category="direct_citation",
        expected_unit_type="article",
        expected_articles=["21"],
        expected_pdf_pages=[42],
        required_text_anchors=["Protection of life and personal liberty"],
    )

    # v1 TOC page (p.5) must be rejected as front-matter leak
    v1_toc = {
        "id": "toc",
        "rank": 1,
        "content": "21. Protection of life and personal liberty........ 11",
        "metadata": {"page_number": 5},
    }
    ev_toc = evaluate_v1_chunk(v1_toc, q21)
    assert ev_toc.is_relevant is False
    assert ev_toc.is_front_matter_leak is True

    # v1 same page (p.42) containing only Art. 20 must be rejected
    v1_wrong_art = {
        "id": "art20",
        "rank": 2,
        "content": "20. Protection in respect of conviction for offences.",
        "metadata": {"page_number": 42},
    }
    ev_wrong = evaluate_v1_chunk(v1_wrong_art, q21)
    assert ev_wrong.is_relevant is False
    assert ev_wrong.is_front_matter_leak is False

    # v1 p.42 body chunk matching Art. 21 anchor is accepted
    v1_good = {
        "id": "art21",
        "rank": 3,
        "content": "11 THE CONSTITUTION OF INDIA\n21. Protection of life and personal liberty.—No person...",
        "metadata": {"page_number": 42},
    }
    ev_good = evaluate_v1_chunk(v1_good, q21)
    assert ev_good.is_relevant is True
    assert ev_good.matched_targets == {"article:21"}
    assert ev_good.is_running_header_leak is True

    # v2 synthetic Art. 238 rejected when allow_synthetic=False, accepted when allow_synthetic=True
    v2_synth = {
        "id": "s238",
        "rank": 1,
        "content": "[Synthetic Explanatory Record] Article 238",
        "metadata": {
            "unit_type": "synthetic_explanatory_record",
            "article_number": "238",
            "is_synthetic": True,
            "pdf_start_page": 0,
            "pdf_end_page": 0,
        },
    }
    q238_no = EvalQuery(
        query_id="Q238_NO",
        query="Article 238",
        slice=SLICE_A,
        category="synthetic",
        expected_unit_type="article",
        expected_articles=["238"],
        allow_synthetic=False,
    )
    q238_yes = EvalQuery(
        query_id="Q238_YES",
        query="Article 238",
        slice=SLICE_C,
        category="synthetic_omitted_provision",
        expected_unit_type="synthetic_explanatory_record",
        expected_articles=[],
        expected_synthetic_articles=["238"],
        allow_synthetic=True,
    )
    assert evaluate_v2_chunk(v2_synth, q238_no).is_relevant is False
    assert evaluate_v2_chunk(v2_synth, q238_yes).is_relevant is True


def test_60_query_ground_truth_dataset_verified_against_constitution_source():
    """All 60 queries must pass structural & actual-text verification against v1 and v2 corpora."""
    raw, queries = load_eval_dataset(DATASET_PATH)
    assert len(queries) == 60
    assert len({q.query_id for q in queries}) == 60

    slice_a = [q for q in queries if q.slice == SLICE_A]
    slice_b = [q for q in queries if q.slice == SLICE_B]
    synth = [q for q in queries if q.is_synthetic_query]

    assert len(slice_a) == 39
    assert len(slice_b) == 20
    slice_c = [q for q in queries if q.slice == SLICE_C]
    assert [q.query_id for q in slice_c] == ["Q040"]
    assert len(synth) == 1
    assert synth[0].expected_articles == []
    assert synth[0].expected_synthetic_articles == ["238"]
    assert synth[0].expected_part_omission_notices == ["VII"]
    assert synth[0].allow_synthetic is True
    assert synth[0].slice == SLICE_C

    v1_chunks = load_jsonl_corpus(V1_CORPUS_PATH)
    v2_chunks = load_jsonl_corpus(V2_CHUNKS_PATH)
    structure = json.loads(STRUCTURE_PATH.read_text(encoding="utf-8"))
    audited_articles = {a["article_number"] for a in structure["articles"]}

    for q in queries:
        if q.slice == SLICE_C:
            continue  # verified in dedicated Slice C tests below
        for art in q.expected_articles:
            if not q.is_synthetic_query:
                assert art in audited_articles, f"{q.query_id}: unknown Article {art}"

        v2_rel = [c for c in v2_chunks if evaluate_v2_chunk({**c, "rank": 1}, q).is_relevant]
        assert v2_rel, f"{q.query_id}: expected target missing from chunks.jsonl"
        joined_v2 = _norm(" ".join(c["content"] for c in v2_rel))
        assert _norm(q.verified_source_excerpt) in joined_v2, (
            f"{q.query_id}: verified_source_excerpt not found in chunks.jsonl"
        )
        assert any(_norm(a) in joined_v2 for a in q.required_text_anchors), (
            f"{q.query_id}: required_text_anchors missing from chunks.jsonl"
        )

        v1_rel = [c for c in v1_chunks if evaluate_v1_chunk({**c, "rank": 1}, q).is_relevant]
        if q.slice == SLICE_A:
            assert all(1 <= p <= 224 for p in q.expected_pdf_pages)
            assert v1_rel, f"{q.query_id}: Slice A query has no body match in rag_corpus.jsonl"
        else:
            assert all(p >= 225 for p in q.expected_pdf_pages)
            assert v1_rel == [], f"{q.query_id}: Slice B query unexpectedly matched v1"


def test_slice_separation_and_offline_bm25_report_generation(tmp_path: Path):
    """BenchmarkRunner must separate Slice A/B, never score v1=0 on Slice B, and isolate Art. 238."""
    _, summary = run_offline_bm25_benchmark(
        dataset_path=DATASET_PATH,
        v1_corpus_path=V1_CORPUS_PATH,
        v2_chunks_path=V2_CHUNKS_PATH,
        output_dir=tmp_path,
    )

    assert summary["modes_evaluated"] == ["bm25"]
    assert summary["query_counts"] == {
        "total": 60,
        "slice_a_total": 39,
        "slice_a_source_derived": 39,
        "slice_b_v2_only": 20,
        "slice_c_synthetic_omitted_provision_handling": 1,
    }

    bm25 = summary["modes"]["bm25"]
    assert bm25["slice_a_comparable_excluding_synthetic"]["query_count"] == 39
    assert bm25["slice_a_comparable_including_synthetic"]["query_count"] == 39
    assert bm25["slice_b_v2_only"]["query_count"] == 20
    assert bm25["slice_b_v2_only"]["v1"] is None
    assert bm25["slice_b_v2_only"]["delta"] is None
    assert bm25["slice_b_v2_only"]["v2"]["mrr_at_10"] > 0.0

    detailed = json.loads((tmp_path / "eval_results_detailed.json").read_text(encoding="utf-8"))
    slice_b_rows = [q for q in detailed["queries"] if q["slice"] == SLICE_B]
    assert len(slice_b_rows) == 20
    for row in slice_b_rows:
        assert row["results_by_mode"]["bm25"]["v1"] is None

    # Slice C is reported separately (see dedicated Slice C tests)
    slice_c = bm25["slice_c"]
    assert slice_c["query_ids"] == ["Q040"]
    assert slice_c["synthetic_article_record"]["v1"] is None
    assert slice_c["synthetic_article_record"]["v2_excluding_synthetic"]["mrr_at_10"] == 0.0
    assert slice_c["synthetic_article_record"]["v2_including_synthetic"]["mrr_at_10"] > 0.0

    md = (tmp_path / "comparison_report.md").read_text(encoding="utf-8")
    assert "N/A" in md
    assert "Slice C: Synthetic / Omitted Provision Handling" in md
    assert (tmp_path / "eval_summary.json").exists()


def test_slice_c_q040_separation_and_v1_not_awarded_exact_article_hit(tmp_path: Path):
    """Q040 separates Part VII omission notice from synthetic Art. 238 record; v1 is N/A on synthetic."""
    _, queries = load_eval_dataset(DATASET_PATH)
    q040 = next(q for q in queries if q.query_id == "Q040")
    assert q040.slice == SLICE_C

    notice_q, synth_q = derive_slice_c_tracks(q040)
    assert notice_q.expected_articles == []
    assert notice_q.expected_synthetic_articles == []
    assert notice_q.expected_part_omission_notices == ["VII"]
    assert notice_q.allow_synthetic is False

    assert synth_q.expected_articles == []
    assert synth_q.expected_part_omission_notices == []
    assert synth_q.expected_synthetic_articles == ["238"]
    assert synth_q.allow_synthetic is True

    v1_chunks = load_jsonl_corpus(V1_CORPUS_PATH)
    v2_chunks = load_jsonl_corpus(V2_CHUNKS_PATH)

    # v1 page 142 Part VII omission notice matches ONLY part_omission_notice:VII, never article:238
    v1_p142 = [c for c in v1_chunks if c.get("metadata", {}).get("page_number") == 142]
    v1_notice_hits = [
        evaluate_v1_chunk({**c, "rank": 1}, notice_q)
        for c in v1_p142
    ]
    v1_relevant_notice = [ev for ev in v1_notice_hits if ev.is_relevant]
    assert len(v1_relevant_notice) == 1
    assert v1_relevant_notice[0].matched_targets == {"part_omission_notice:VII"}
    assert "article:238" not in v1_relevant_notice[0].matched_targets
    assert evaluate_v1_chunk({**v1_p142[0], "rank": 1}, synth_q).is_relevant is False

    # v2 synthetic Article 238 record is marked is_synthetic=True and matches ONLY synthetic_article:238
    synth_chunks = [c for c in v2_chunks if c.get("metadata", {}).get("is_synthetic")]
    assert len(synth_chunks) == 1
    ev_synth = evaluate_v2_chunk({**synth_chunks[0], "rank": 1}, synth_q)
    assert ev_synth.is_relevant is True
    assert ev_synth.is_synthetic is True
    assert ev_synth.matched_targets == {"synthetic_article:238"}
    assert evaluate_v2_chunk({**synth_chunks[0], "rank": 1}, notice_q).is_relevant is False

    # End-to-end BM25 benchmark verification for Slice C
    _, summary = run_offline_bm25_benchmark(
        dataset_path=DATASET_PATH,
        v1_corpus_path=V1_CORPUS_PATH,
        v2_chunks_path=V2_CHUNKS_PATH,
        output_dir=tmp_path,
    )
    detailed = json.loads((tmp_path / "eval_results_detailed.json").read_text(encoding="utf-8"))
    q040_row = next(q for q in detailed["queries"] if q["query_id"] == "Q040")
    bm25_row = q040_row["results_by_mode"]["bm25"]

    notice_res = bm25_row["part_omission_notice"]
    assert notice_res["v1"]["metrics"]["mrr_at_10"] == 1.0
    assert notice_res["v1"]["metrics"]["k_metrics"]["5"]["exact_article_hit"] is None  # N/A: never award Exact Article 238 hit to v1
    v1_notice_rel = [h for h in notice_res["v1"]["hits"] if h["is_relevant"]]
    assert v1_notice_rel[0]["matched_targets"] == ["part_omission_notice:VII"]
    assert notice_res["v2_excluding_synthetic"]["metrics"]["mrr_at_10"] == 0.0
    assert notice_res["v2_including_synthetic"]["metrics"]["mrr_at_10"] == 0.0

    synth_res = bm25_row["synthetic_article_record"]
    assert synth_res["v1"] is None  # N/A for v1
    assert synth_res["v2_excluding_synthetic"]["metrics"]["mrr_at_10"] == 0.0
    assert synth_res["v2_including_synthetic"]["metrics"]["mrr_at_10"] == 1.0
    v2_synth_rel = [h for h in synth_res["v2_including_synthetic"]["hits"] if h["is_relevant"]]
    assert v2_synth_rel[0]["is_synthetic"] is True
    assert v2_synth_rel[0]["matched_targets"] == ["synthetic_article:238"]


def test_59_non_q040_relevance_judgments_unchanged_against_baseline():
    """All 59 non-Q040 queries must retain identical v1/v2_excl/v2_incl relevant hits as baseline."""
    baseline_path = BACKEND_ROOT / "tests" / "fixtures" / "q59_relevance_baseline.json"
    detailed_path = BACKEND_ROOT / "reports" / "retrieval_eval_v1_vs_v2" / "eval_results_detailed.json"
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    detailed = json.loads(detailed_path.read_text(encoding="utf-8"))

    assert len(baseline) == 59
    by_id = {q["query_id"]: q for q in detailed["queries"]}
    assert "Q040" not in baseline
    assert set(baseline.keys()) == set(by_id.keys()) - {"Q040"}

    for qid, expected in baseline.items():
        row = by_id[qid]
        assert row["slice"] == expected["slice"], f"{qid}: slice changed"
        bm25 = row["results_by_mode"]["bm25"]

        if expected["v1"] is None:
            assert bm25["v1"] is None, f"{qid}: v1 unexpectedly present"
        else:
            actual_v1 = [[h["rank"], h["chunk_id"]] for h in bm25["v1"]["hits"] if h["is_relevant"]]
            assert actual_v1 == expected["v1"], f"{qid}: v1 relevant hits changed"

        actual_v2x = [
            [h["rank"], h["chunk_id"]]
            for h in bm25["v2_excluding_synthetic"]["hits"]
            if h["is_relevant"]
        ]
        actual_v2i = [
            [h["rank"], h["chunk_id"]]
            for h in bm25["v2_including_synthetic"]["hits"]
            if h["is_relevant"]
        ]
        assert actual_v2x == expected["v2_excl"], f"{qid}: v2_excl relevant hits changed"
        assert actual_v2i == expected["v2_incl"], f"{qid}: v2_incl relevant hits changed"
