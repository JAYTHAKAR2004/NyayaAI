"""Offline deterministic 20-scenario Phase 9.6.3 evaluation suite for BNSRetriever & BNSRAGService."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.generation.llm_provider import LLMResponse
from app.rag.retrieval.bns_retriever import BNSRetriever, load_bns_chunks
from app.services.bns_rag_service import BNSRAGService

EVAL_DATASET_PATH = Path(__file__).resolve().parent / "data" / "bns_eval_20_scenarios.json"
EXPECTED_SHA256 = "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"


class _MockEvalLLMProvider:
    def __init__(self) -> None:
        self.provider = "mock-gemini"
        self.model_name = "mock-gemini-3.8-flash"
        self.calls: list[dict[str, str]] = []

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
    ) -> LLMResponse:
        self.calls.append({"system_prompt": system_prompt, "user_prompt": user_prompt})
        return LLMResponse(
            content="Grounded statutory explanation from PRIMARY STATUTORY PROVISION.",
            provider=self.provider,
            model_name=self.model_name,
        )


def _load_scenarios() -> list[dict[str, Any]]:
    payload = json.loads(EVAL_DATASET_PATH.read_text(encoding="utf-8"))
    scenarios = payload["scenarios"]
    assert len(scenarios) == 20
    return scenarios


@pytest.fixture(scope="module")
def bns_retriever() -> BNSRetriever:
    return BNSRetriever()


@pytest.fixture(scope="module")
def corpus_by_chunk_id() -> dict[str, dict[str, Any]]:
    return {str(c["chunk_id"]): c for c in load_bns_chunks()}


@pytest.mark.parametrize("scenario", _load_scenarios(), ids=lambda s: s["id"])
def test_phase_9_6_3_20_scenario_evaluation(
    bns_retriever: BNSRetriever,
    corpus_by_chunk_id: dict[str, dict[str, Any]],
    scenario: dict[str, Any],
) -> None:
    """Measure primary section, required chunks, irrelevant exclusions, abstention, and provenance."""
    res = bns_retriever.retrieve(scenario["query"], top_k=5)
    retrieved_cids = [h.chunk_id for h in res.results]
    retrieved_sections = [h.section_number for h in res.results]

    # 1. Context sufficiency & abstention behavior
    assert res.has_sufficient_context is scenario["expected_sufficient_context"]
    if not scenario["expected_sufficient_context"]:
        assert res.primary_section is None
        assert res.results == []
        assert res.related_sections == []
        assert res.commencement_status == scenario["expected_commencement_status"]
        assert res.abstention_reason == scenario["expected_abstention_reason"]

        mock_llm = _MockEvalLLMProvider()
        svc = BNSRAGService(retriever=bns_retriever, llm_provider=mock_llm)
        rag_res = svc.answer_question(scenario["query"], top_k=5)
        assert rag_res.has_sufficient_context is False
        assert rag_res.primary_citations == []
        assert rag_res.related_citations == []
        assert len(mock_llm.calls) == 0
        if scenario["expected_abstention_reason"] == "insufficient_bns_relevance":
            assert "does not exist" not in rag_res.answer.lower()
        return

    # 2. Expected primary section
    assert res.primary_section in scenario["expected_primary_options"], (
        f"{scenario['id']}: expected primary in {scenario['expected_primary_options']}, got {res.primary_section}"
    )
    assert res.commencement_status == scenario["expected_commencement_status"]

    # 3. Required statutory chunks (no duplicates, exact Gazette text & SHA-256 preserved)
    assert len(retrieved_cids) == len(set(retrieved_cids)), "Duplicate chunk_ids retrieved"
    for req_cid in scenario["required_chunk_ids"]:
        assert req_cid in retrieved_cids, (
            f"{scenario['id']}: missing required chunk {req_cid}; got {retrieved_cids}"
        )

    for hit in res.results:
        source_rec = corpus_by_chunk_id[hit.chunk_id]
        assert hit.content == source_rec["content"]
        assert hit.source_sha256 == EXPECTED_SHA256
        assert hit.gazette_identifier == "CG-DL-E-25122023-250883"
        assert hit.section_number == str(source_rec["section_number"])

    # 4. Expected related / multi-offence sections & forbidden irrelevant sections
    for req_rel in scenario.get("required_related_sections", []):
        assert req_rel in res.related_sections, (
            f"{scenario['id']}: expected {req_rel} in related_sections={res.related_sections}"
        )

    for any_group in scenario.get("required_any_sections", []):
        assert any(sec in retrieved_sections for sec in any_group), (
            f"{scenario['id']}: expected one of {any_group} in retrieved_sections={retrieved_sections}"
        )

    for forbidden in scenario.get("forbidden_sections", []):
        assert forbidden not in retrieved_sections, (
            f"{scenario['id']}: forbidden section {forbidden} leaked into retrieved_sections={retrieved_sections}"
        )
