"""Deterministic tests for M2-06.2 evaluation dataset, metrics & error analysis."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest

from app.rag.citations.citation_resolver import ResolvedCitation
from app.rag.evaluation.m2062_evaluator import (
    EvalDatasetValidationError,
    M2062EvalQuery,
    compute_dataset_stats,
    evaluate_engine_mode,
    load_m2062_dataset,
)
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from scripts import run_m2062_eval  # noqa: E402

DATASET_PATH = BACKEND_ROOT / "data/evaluation/m2062_hybrid_rag_eval_dataset.json"
CONST_JSONL = BACKEND_ROOT / "reports/constitution_chunks_v2/chunks.jsonl"
BNS_JSONL = BACKEND_ROOT / "data/legal_corpus/bns/bns_chunks.jsonl"


def _cand(
    chunk_id: str,
    *,
    doc_type: str = "constitution",
    provision: str = "21",
    source_ref: str = "constitution.pdf",
    source_auth: str = "Legislative Department",
    source_sha: str | None = "a" * 64,
    verified: bool = True,
    commencement_status: str | None = None,
):
    cit = ResolvedCitation(
        chunk_id=chunk_id,
        document_id="constitution_of_india_v2" if doc_type == "constitution" else "bns_2023",
        act_name="Constitution of India" if doc_type == "constitution" else "THE BHARATIYA NYAYA SANHITA, 2023",
        document_type=doc_type,
        provision_type="article" if doc_type == "constitution" else "section",
        provision_number=provision,
        clause_or_subsection=None,
        part=None,
        chapter=None,
        version="v1",
        effective_from="1950-01-26" if doc_type == "constitution" else "2024-07-01",
        effective_to=None,
        commencement_status=commencement_status,
        source_authority=source_auth,
        source_reference=source_ref,
        source_sha256=source_sha,
        exact_passage="Verified excerpt.",
        verified=verified,
        verification_status="verified" if verified else "unverified",
        unverified_reason=None if verified else "missing metadata",
        injection_warning=False,
    )
    meta = {
        "document_type": doc_type,
        "provision_number": provision,
        "source_reference": source_ref,
    }
    return SimpleNamespace(chunk_id=chunk_id, citation=cit, metadata=meta)


def test_real_m2062_dataset_validates_against_disk_corpora():
    raw, queries = load_m2062_dataset(
        DATASET_PATH,
        constitution_jsonl=CONST_JSONL,
        bns_jsonl=BNS_JSONL,
    )
    assert raw["human_review_status"] == "candidate_pending_human_review"
    stats = compute_dataset_stats(queries)
    assert stats["total_queries"] == 26
    assert set(stats["by_category"].keys()) == {
        "constitution_only",
        "bns_only",
        "general_legal",
        "ambiguous",
        "ipc_abstention",
        "missing_source",
        "cross_corpus_contamination",
    }
    assert stats["scorable_ir_queries"] == 17
    assert stats["abstention_queries"] == 5
    assert stats["unavailable_ground_truth_queries"] == 4


def test_dataset_validator_rejects_fabricated_duplicate_and_invalid_entries(tmp_path: Path):
    base = {
        "queries": [
            {
                "id": "T1",
                "category": "constitution_only",
                "query": "Article 21",
                "relevant_chunk_ids": ["const_FAKE_ID_000000000000"],
                "ground_truth_status": "verified_source_ids",
            }
        ]
    }
    bad_id_file = tmp_path / "bad_id.json"
    bad_id_file.write_text(json.dumps(base), encoding="utf-8")
    with pytest.raises(EvalDatasetValidationError, match="not found in on-disk corpora"):
        load_m2062_dataset(bad_id_file, constitution_jsonl=CONST_JSONL, bns_jsonl=BNS_JSONL)

    dup = {
        "queries": [
            {"id": "DUP", "category": "ambiguous", "query": "a", "ground_truth_status": "unavailable_ground_truth"},
            {"id": "DUP", "category": "ambiguous", "query": "b", "ground_truth_status": "unavailable_ground_truth"},
        ]
    }
    dup_file = tmp_path / "dup.json"
    dup_file.write_text(json.dumps(dup), encoding="utf-8")
    with pytest.raises(EvalDatasetValidationError, match="duplicate id"):
        load_m2062_dataset(dup_file)

    bad_status = {
        "queries": [
            {
                "id": "S1",
                "category": "missing_source",
                "query": "missing",
                "relevant_chunk_ids": ["c1"],
                "ground_truth_status": "abstention_expected",
            }
        ]
    }
    bs_file = tmp_path / "bs.json"
    bs_file.write_text(json.dumps(bad_status), encoding="utf-8")
    with pytest.raises(EvalDatasetValidationError, match="must not list relevant_chunk_ids"):
        load_m2062_dataset(bs_file)


def test_metrics_unavailable_gt_exclusion_contamination_citations_and_abstention():
    queries = [
        # Scorable query: hit at rank 2 (weak ranking) + duplicate c_x + unverified citation.
        M2062EvalQuery(
            id="Q1", category="constitution_only", language="en", query="Article 21",
            filters={"document_type": "constitution"}, expected_document_type="constitution",
            expected_provision="21", relevant_chunk_ids=("c_rel",), relevance_grades={"c_rel": 2.0},
            supporting_source="constitution.pdf", forbidden_document_types=("bns", "ipc"),
            expected_abstention=False, expected_commencement_status=None,
            ground_truth_status="verified_source_ids", provenance="unit",
        ),
        # Unavailable ground truth: MUST be excluded from Recall/Precision/MRR/nDCG denominators!
        M2062EvalQuery(
            id="Q_UNAVAIL", category="ambiguous", language="en", query="trouble",
            filters=None, expected_document_type=None, expected_provision=None,
            relevant_chunk_ids=(), relevance_grades={}, supporting_source=None,
            forbidden_document_types=("ipc",), expected_abstention=False,
            expected_commencement_status=None, ground_truth_status="unavailable_ground_truth",
            provenance="unit",
        ),
        # IPC abstention FAIL (returned BNS hit instead of abstaining!).
        M2062EvalQuery(
            id="Q_IPC_FAIL", category="ipc_abstention", language="en", query="Section 302 IPC",
            filters=None, expected_document_type="ipc", expected_provision="302",
            relevant_chunk_ids=(), relevance_grades={}, supporting_source="SOURCE_NOT_AVAILABLE",
            forbidden_document_types=("bns", "constitution"), expected_abstention=True,
            expected_commencement_status=None, ground_truth_status="abstention_expected",
            provenance="unit",
        ),
        # IPC abstention PASS (empty + warning).
        M2062EvalQuery(
            id="Q_IPC_OK", category="ipc_abstention", language="en", query="Section 420 IPC",
            filters=None, expected_document_type="ipc", expected_provision="420",
            relevant_chunk_ids=(), relevance_grades={}, supporting_source="SOURCE_NOT_AVAILABLE",
            forbidden_document_types=("bns", "constitution"), expected_abstention=True,
            expected_commencement_status=None, ground_truth_status="abstention_expected",
            provenance="unit",
        ),
    ]

    def _runner(q: M2062EvalQuery, _k: int):
        if q.id == "Q1":
            return SimpleNamespace(
                retrieval_mode="bm25_only",
                warnings=(),
                candidates=[
                    _cand("c_bad", doc_type="constitution", provision="99", verified=False, source_sha=None),
                    _cand("c_rel", doc_type="constitution", provision="21"),
                    _cand("c_rel", doc_type="constitution", provision="21"),  # duplicate!
                ],
            )
        if q.id == "Q_UNAVAIL":
            return SimpleNamespace(retrieval_mode="bm25_only", warnings=(), candidates=[])
        if q.id == "Q_IPC_FAIL":
            return SimpleNamespace(
                retrieval_mode="bm25_only",
                warnings=(),
                candidates=[_cand("bns_sub", doc_type="bns", provision="103", source_ref="bns_2023_official_gazette_original.pdf")],
            )
        return SimpleNamespace(
            retrieval_mode="bm25_only",
            warnings=("Authoritative IPC (1860) corpus is SOURCE NOT AVAILABLE; BNS (2023) is not automatically substituted.",),
            candidates=[],
        )

    out = evaluate_engine_mode(mode_name="unit", queries=queries, runner=_runner, ks=(1, 5, 10), top_k=10)
    assert out["scorable_ir_query_count"] == 1  # Q_UNAVAIL excluded!
    assert out["unavailable_ground_truth_count"] == 1
    assert out["unavailable_ground_truth_ids"] == ["Q_UNAVAIL"]
    assert out["abstention_query_count"] == 2
    assert out["abstention_accuracy"] == 0.5
    assert out["mrr"] == 0.5
    assert out["recall_at_k"]["1"] == 0.0
    assert out["recall_at_k"]["5"] == 1.0
    assert out["recall_at_k"]["10"] == 1.0
    assert out["precision_at_k"]["5"] == 0.4  # 2 occurrences in top-5 (dup flagged separately)
    assert out["citation_accuracy"] == 0.75  # 3/4 verified
    assert out["corpus_contamination_rate"] == 0.25  # 1/4 forbidden (bns_sub on IPC query)
    assert out["duplicate_result_rate"] == 0.25  # 1/4 duplicate
    assert out["error_counts"]["weak_retrieval_ranking"] == 1
    assert out["error_counts"]["duplicate_results"] == 1
    assert out["error_counts"]["missing_or_unverified_citation"] == 1
    assert out["error_counts"]["abstention_failure"] == 1
    assert out["error_counts"]["wrong_corpus_selection"] == 1


def test_section_106_missing_not_in_force_label_is_flagged():
    q = M2062EvalQuery(
        id="M205-Q05", category="bns_only", language="en", query="Section 106(2) BNS",
        filters={"document_type": "bns"}, expected_document_type="bns", expected_provision="106",
        relevant_chunk_ids=("bns_106",), relevance_grades={"bns_106": 2.0},
        supporting_source="bns_2023_official_gazette_original.pdf",
        forbidden_document_types=("constitution", "ipc"), expected_abstention=False,
        expected_commencement_status="not_in_force", ground_truth_status="candidate_pending_human_review",
        provenance="unit",
    )
    out = evaluate_engine_mode(
        mode_name="unit",
        queries=[q],
        runner=lambda _q, _k: SimpleNamespace(
            retrieval_mode="bm25_only",
            warnings=(),
            candidates=[_cand("bns_106", doc_type="bns", provision="106", source_ref="bns_2023_official_gazette_original.pdf", commencement_status="in_force")],
        ),
    )
    assert out["error_counts"]["not_in_force_label_missing"] == 1


def test_live_bm25_baseline_and_synthetic_three_mode_harness():
    _, queries = load_m2062_dataset(
        DATASET_PATH,
        constitution_jsonl=CONST_JSONL,
        bns_jsonl=BNS_JSONL,
    )
    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    live = evaluate_engine_mode(
        mode_name="bm25_only",
        queries=queries,
        runner=lambda q, top_k: engine.search(q.query, language=q.language, top_k=top_k, filters=q.filters, query_id=q.id),
    )
    assert live["corpus_contamination_rate"] == 0.0
    assert live["duplicate_result_rate"] == 0.0
    assert live["citation_accuracy"] == 1.0
    assert live["scorable_ir_query_count"] == 17
    assert live["unavailable_ground_truth_count"] == 4

    lookup = run_m2062_eval._load_chunk_lookup()
    harness = run_m2062_eval._run_synthetic_three_mode_harness(queries, lookup)
    assert harness["is_synthetic"] is True
    for key in ("bm25_only", "dense_only_synthetic_stub", "hybrid_rrf_synthetic_stub"):
        assert harness[key]["scorable_ir_query_count"] == 17
        assert harness[key]["corpus_contamination_rate"] == 0.0
        assert harness[key]["duplicate_result_rate"] == 0.0
