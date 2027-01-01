"""M2-12 tests: legal corpus governance, source registry, quality audit, review tracking, dry-run safety."""

from __future__ import annotations

import pytest

from app.rag.corpus.source_registry import build_default_source_registry
from app.rag.indexing import v2_vector_indexer
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine
from scripts import validate_corpus_governance as vcg
from scripts import index_bns_v2, index_constitution_v2


def test_source_registry_provenance_dates_and_checksums():
    registry = vcg.build_governance_source_registry()
    by_id = {r["source_id"]: r for r in registry}
    assert {"constitution_of_india_v2", "bns_2023", "bnss_2023", "ipc_1860", "bsa_2023"} <= set(by_id)

    for rec in registry:
        assert rec["legal_status"] in vcg.VALID_LEGAL_STATUSES
        assert rec["legal_review_status"] in vcg.VALID_REVIEW_STATUSES
        assert rec["legal_review_status"] != "APPROVED"
        for date_field in ("publication_date", "commencement_date", "effective_date"):
            assert vcg.is_valid_iso_date(rec.get(date_field))

    assert by_id["bns_2023"]["legal_status"] == "partially_in_force"
    assert by_id["bns_2023"]["sha256_checksum"] == "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
    assert by_id["ipc_1860"]["local_filename"] is None
    assert by_id["ipc_1860"]["legal_status"] == "repealed"
    assert by_id["ipc_1860"]["official_source_url"] == vcg.UNVERIFIED_SOURCE_LABEL


def test_full_corpus_governance_audit_passes_with_zero_errors():
    report = vcg.validate_all()
    assert report["valid"] is True
    assert report["errors"] == []

    const_rep = report["corpora"]["constitution_of_india_v2"]
    assert const_rep["chunk_count"] == 801
    assert const_rep["duplicate_or_blank_ids"] == []
    assert const_rep["empty_content_count"] == 0
    assert const_rep["cross_corpus_id_leaks"] == 0

    bns_rep = report["corpora"]["bns_2023"]
    assert bns_rep["chunk_count"] == 450
    assert bns_rep["distinct_sections"] == 358
    assert bns_rep["missing_sections_1_to_358"] == []
    assert bns_rep["manifest_sha256_mismatches"] == 0
    assert bns_rep["excluded_not_in_force_provisions"] == ["106(2)"]
    assert bns_rep["cross_corpus_id_leaks"] == 0


def test_cross_corpus_contamination_detector_catches_mislabeled_chunks():
    bad_const = [{"id": "bns_2023_s103_c00_fake", "metadata": {"document_type": "constitution"}}]
    bad_bns = [{"chunk_id": "const_v2_deadbeef", "document_type": "bns"}]
    bad_ipc = [{"chunk_id": "bns_2023_s103_c00_fake", "document_type": "ipc"}]
    assert len(vcg.detect_cross_corpus_contamination(bad_const, "constitution")) == 1
    assert len(vcg.detect_cross_corpus_contamination(bad_bns, "bns")) == 1
    assert len(vcg.detect_cross_corpus_contamination(bad_ipc, "ipc")) == 1


def test_legal_review_matrix_tracks_all_required_pending_items():
    matrix = vcg.build_legal_review_matrix()
    ids = {item["review_id"] for item in matrix}
    expected = {f"M205-Q0{i}" for i in range(1, 10)} | {f"GEN-Q0{i}" for i in range(1, 4)}
    assert expected == ids
    assert all(item["review_status"] != "APPROVED" for item in matrix)
    assert all(item["reviewer"] is None for item in matrix)
    by_id = {item["review_id"]: item for item in matrix}
    assert by_id["M205-Q09"]["review_status"] == "NEEDS_SOURCE_VERIFICATION"


def test_dry_run_preflight_guarantees_no_mutation_and_refuses_live_mode():
    report = vcg.validate_all()
    preflight = report["indexing_plan_dry_run"]
    assert preflight["dry_run"] is True
    assert preflight["mutated_chromadb"] is False
    assert preflight["mutated_postgres"] is False
    assert preflight["gemini_api_calls_made"] == 0
    assert preflight["authorized"] is False
    assert preflight["total_remaining_chunks"] == 1151
    assert preflight["constitution_batches"] == 16
    assert preflight["bns_batches"] == 8
    assert preflight["total_batches"] == 24

    with pytest.raises(RuntimeError, match="prohibited"):
        vcg.run_dry_run_preflight(
            report["corpora"]["constitution_of_india_v2"],
            report["corpora"]["bns_2023"],
            dry_run=False,
        )


def test_ipc_missing_source_abstains_and_indexing_flags_remain_disabled():
    assert v2_vector_indexer.PHASE_2B_LIVE_EXECUTION_ENABLED is False
    assert index_constitution_v2.CLI_LIVE_CLIENT_WIRING_ENABLED is False
    assert index_bns_v2.BNS_CLI_LIVE_CLIENT_WIRING_ENABLED is False

    reg = build_default_source_registry()
    assert reg.get("ipc_1860").ingestion_status == "source_missing"

    engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    res = engine.search("What is the punishment under Section 302 IPC?", filters={"document_type": "ipc"}, top_k=5)
    assert len(res.candidates) == 0
    assert any("IPC" in w for w in res.warnings)
