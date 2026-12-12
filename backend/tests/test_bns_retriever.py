"""Offline unit and corpus tests for the BNS 2023 BM25 retrieval engine."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.retrieval import BNSRetriever, load_bns_chunks
from app.rag.retrieval.bns_retriever import BNSChunkHit, BNSRetrievalResult


@pytest.fixture(scope="module")
def bns_retriever() -> BNSRetriever:
    """Instantiate the offline BNS 2023 BM25 retriever from Phase 9.2 artifacts."""
    return BNSRetriever()


def test_corpus_isolation_and_exact_chunk_count(bns_retriever: BNSRetriever) -> None:
    """Retriever loads only the 450 BNS 2023 chunks without touching Constitution chunks."""
    assert len(bns_retriever.chunks) == 450
    assert all(c["document_id"] == "bns_2023" for c in bns_retriever.chunks)
    assert all(str(c["chunk_id"]).startswith("bns_2023_") for c in bns_retriever.chunks)
    assert bns_retriever.commencement_registry.verified is True


def test_exact_section_and_sequential_multi_chunk_retrieval(bns_retriever: BNSRetriever) -> None:
    """Exact section queries return the target section in statutory order."""
    res_103 = bns_retriever.retrieve("Explain Section 103.", top_k=5)
    assert isinstance(res_103, BNSRetrievalResult)
    assert res_103.has_sufficient_context is True
    assert res_103.primary_section == "103"
    assert res_103.related_sections == []
    assert res_103.commencement_status == "in_force"
    assert res_103.results[0].section_title == "Punishment for murder."
    assert res_103.results[0].match_reason == "exact_section"

    res_sec2 = bns_retriever.retrieve("What does Section 2 define?", top_k=5)
    assert res_sec2.has_sufficient_context is True
    assert res_sec2.primary_section == "2"
    assert [hit.chunk_index for hit in res_sec2.results] == [0, 1, 2, 3, 4]
    assert all(hit.section_number == "2" for hit in res_sec2.results)

    direct = bns_retriever.get_section(61)
    assert direct.primary_section == "61"
    assert direct.results[0].section_title == "Criminal conspiracy."


def test_exact_title_and_subsection_retrieval(bns_retriever: BNSRetriever) -> None:
    """Exact title matches and explicit subsection references resolve cleanly."""
    conspiracy = bns_retriever.retrieve("Explain criminal conspiracy.", top_k=5)
    assert conspiracy.has_sufficient_context is True
    assert conspiracy.primary_section == "61"
    assert conspiracy.results[0].section_title == "Criminal conspiracy."

    theft_sub = bns_retriever.retrieve("Explain Section 303(2).", top_k=3)
    assert theft_sub.has_sufficient_context is True
    assert theft_sub.primary_section == "303"
    assert theft_sub.results[0].subsection_number == "2"
    assert theft_sub.results[0].match_reason == "exact_section_subsection"

    def_28 = bns_retriever.retrieve("What does Section 2(28) define?", top_k=3)
    assert def_28.has_sufficient_context is True
    assert def_28.primary_section == "2"
    assert def_28.results[0].subsection_number == "28"
    assert "public servant" in def_28.results[0].content.lower()

    def_1 = bns_retriever.retrieve("What does Section 2(1) define?", top_k=3)
    assert def_1.has_sufficient_context is True
    assert def_1.primary_section == "2"
    assert def_1.results[0].chunk_index == 0


def test_murder_theft_robbery_dacoity_and_culpable_homicide_rankings(
    bns_retriever: BNSRetriever,
) -> None:
    """Substantive criminal-law queries rank authoritative primary and related sections cleanly."""
    murder = bns_retriever.retrieve("What is the punishment for murder under BNS?", top_k=5)
    assert murder.has_sufficient_context is True
    assert murder.primary_section == "103"
    assert murder.results[0].section_title == "Punishment for murder."
    assert "101" in murder.related_sections
    assert "173" not in [h.section_number for h in murder.results]

    theft = bns_retriever.retrieve("What is the punishment for theft?", top_k=5)
    assert theft.has_sufficient_context is True
    assert theft.primary_section == "303"
    assert theft.results[0].subsection_number == "2"
    assert "punished with imprisonment" in theft.results[0].content.lower()
    assert "173" not in [h.section_number for h in theft.results]

    comp = bns_retriever.retrieve("Explain the difference between robbery and dacoity.", top_k=5)
    assert comp.has_sufficient_context is True
    top_two_sections = {comp.results[0].section_number, comp.results[1].section_number}
    assert top_two_sections == {"309", "310"}
    assert "309" in [comp.primary_section, *comp.related_sections]
    assert "310" in [comp.primary_section, *comp.related_sections]

    ch = bns_retriever.retrieve("Which BNS section concerns culpable homicide?", top_k=5)
    assert ch.has_sufficient_context is True
    assert ch.primary_section == "100"
    assert ch.results[0].section_title == "Culpable homicide."
    assert "105" in ch.related_sections or "102" in ch.related_sections

    hit_and_run = bns_retriever.retrieve("hit and run driving without reporting", top_k=5)
    assert hit_and_run.has_sufficient_context is True
    assert hit_and_run.primary_section == "106"
    assert hit_and_run.commencement_status == "not_in_force"


def test_section_106_2_commencement_warning_and_status_safety(bns_retriever: BNSRetriever) -> None:
    """Section 106(2) is never marked in_force and always carries S.O. 850(E) warning."""
    res = bns_retriever.retrieve("Explain Section 106(2) and its commencement status.", top_k=3)
    assert res.has_sufficient_context is True
    assert res.primary_section == "106"
    assert res.commencement_status == "not_in_force"
    assert res.results[0].commencement_status == "not_in_force"
    assert res.results[0].commencement_status != "in_force"
    assert "106(2)" in res.results[0].excluded_subsections
    joined_warnings = " ".join(res.warnings)
    assert "NOT IN FORCE" in joined_warnings
    assert "S.O. 850(E)" in joined_warnings

    # Even when querying Section 106(1) explicitly, the co-located 106(2) warning is emitted.
    res_106_1 = bns_retriever.retrieve("Explain Section 106(1).", top_k=2)
    assert res_106_1.has_sufficient_context is True
    assert res_106_1.primary_section == "106"
    assert res_106_1.commencement_status == "in_force"
    assert any("106(2)" in w and "NOT IN FORCE" in w for w in res_106_1.warnings)


def test_unverified_manifest_or_hash_mismatch_marks_status_unverified(tmp_path: Path) -> None:
    """Retriever refuses to guess commencement status without a verified manifest match."""
    chunks = load_bns_chunks()[:3]

    # Missing manifest -> status_unverified
    no_manifest_retriever = BNSRetriever(
        chunks=chunks,
        source_manifest_path=tmp_path / "missing_manifest.json",
    )
    res_missing = no_manifest_retriever.retrieve("Explain Section 1.", top_k=2)
    assert res_missing.has_sufficient_context is True
    assert res_missing.commencement_status == "status_unverified"
    assert all(h.commencement_status == "status_unverified" for h in res_missing.results)

    # Hash mismatch against real manifest -> status_unverified
    tampered_chunks = [{**chunks[0], "source_sha256": "0" * 64}]
    mismatch_retriever = BNSRetriever(chunks=tampered_chunks)
    res_mismatch = mismatch_retriever.retrieve("Explain Section 1.", top_k=1)
    assert res_mismatch.commencement_status == "status_unverified"
    assert any("source_sha256" in w for w in res_mismatch.warnings)


def test_unrelated_query_and_invalid_section_abstention(bns_retriever: BNSRetriever) -> None:
    """Non-BNS, off-topic, and invalid section queries abstain honestly with zero fabrication."""
    for bad_query in (
        "How to bake chocolate chip cookies?",
        "Explain Article 21 of the Constitution",
        "Income Tax Act Section 80C deduction",
    ):
        res = bns_retriever.retrieve(bad_query, top_k=5)
        assert res.has_sufficient_context is False
        assert res.results == []
        assert res.primary_section is None
        assert res.related_sections == []
        assert res.relevance_score == 0.0
        assert res.retrieval_method == "bns_offline_bm25_abstained"

    for invalid_sec in ("Explain Section 999.", "What is Section 24A?", "Explain Section 0"):
        res = bns_retriever.retrieve(invalid_sec, top_k=5)
        assert res.has_sufficient_context is False
        assert res.results == []
        assert res.primary_section is None
        assert res.abstention_reason == "requested_section_not_found"
        assert any("not found" in w.lower() for w in res.warnings)


def test_source_metadata_preservation_and_reproducibility() -> None:
    """All statutory provenance fields survive intact and repeated runs are identical."""
    r1 = BNSRetriever()
    r2 = BNSRetriever()

    q = "What is the punishment for murder under BNS?"
    out1 = r1.retrieve(q, top_k=5).to_dict()
    out2 = r2.retrieve(q, top_k=5).to_dict()
    assert json.dumps(out1, sort_keys=True) == json.dumps(out2, sort_keys=True)

    hit: BNSChunkHit = r1.retrieve("Explain Section 103.", top_k=1).results[0]
    assert hit.act_name == "THE BHARATIYA NYAYA SANHITA, 2023"
    assert hit.act_number == "No. 45 of 2023"
    assert hit.chapter_number == "VI"
    assert hit.chapter_title == "OF OFFENCES AFFECTING THE HUMAN BODY"
    assert hit.section_number == "103"
    assert hit.section_title == "Punishment for murder."
    assert hit.source_page == 34
    assert hit.source_page_start == 34
    assert hit.chunk_id.startswith("bns_2023_s103_c00_")
    assert hit.source_sha256 == "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
    assert hit.gazette_identifier == "CG-DL-E-25122023-250883"
    assert hit.commencement_status == "in_force"


def test_empty_malformed_corpus_and_invalid_input_handling(
    bns_retriever: BNSRetriever,
    tmp_path: Path,
) -> None:
    """Missing, empty, malformed, and invalid-argument calls raise clear explicit errors."""
    with pytest.raises(FileNotFoundError, match="not found"):
        BNSRetriever(chunks_jsonl_path=tmp_path / "does_not_exist.jsonl")

    empty_file = tmp_path / "empty.jsonl"
    empty_file.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="empty"):
        BNSRetriever(chunks_jsonl_path=empty_file)

    malformed_json = tmp_path / "bad_json.jsonl"
    malformed_json.write_text("{not valid json\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed JSON"):
        BNSRetriever(chunks_jsonl_path=malformed_json)

    missing_fields = tmp_path / "missing_fields.jsonl"
    missing_fields.write_text(json.dumps({"chunk_id": "x1", "content": "text"}) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing required field"):
        BNSRetriever(chunks_jsonl_path=missing_fields)

    with pytest.raises(ValueError, match="at least one chunk"):
        BNSRetriever(chunks=[])

    with pytest.raises(ValueError, match="non-empty"):
        bns_retriever.retrieve("   ")

    for bad_k in (0, -1, True):
        with pytest.raises(ValueError, match="top_k"):
            bns_retriever.retrieve("Section 103", top_k=bad_k)


def test_phase_9_6_3_section_aware_assembly_and_token_hygiene(
    bns_retriever: BNSRetriever,
) -> None:
    """Section-aware assembly preserves 324(1)+324(2)-(6), drops entity/homonym noise, and avoids explicit backfill."""
    # Combined ingredients + punishment + exact text query for boundary-wall mischief
    combined = bns_retriever.retrieve(
        "Someone deliberately breaks another person's boundary wall, causing financial damage. "
        "What is the applicable BNS provision for mischief? Explain its essential ingredients and punishment. "
        "Retrieve the exact statutory text and cite the relevant section.",
        top_k=5,
    )
    assert combined.primary_section == "324"
    assert combined.related_sections == []
    assert [h.chunk_id for h in combined.results] == [
        "bns_2023_s324_c00_48b43ebc966d27cd",
        "bns_2023_s324_c01_9c598041af0f8c50",
        "bns_2023_s324_c02_c3492d9562281f55",
    ]
    assert "324. (1) Whoever with intent to cause" in combined.results[0].content
    assert "(2) Whoever commits mischief shall be punished" in combined.results[2].content

    # Ingredients-only query prioritizes 324(1) + Explanations without unrelated Section 3 / 354 / 143
    ing = bns_retriever.retrieve(
        "What are the essential ingredients and Explanations of mischief under BNS?",
        top_k=5,
    )
    assert ing.primary_section == "324"
    assert ing.results[0].chunk_id == "bns_2023_s324_c00_48b43ebc966d27cd"
    assert ing.related_sections == []

    # General explanation without exact-text/illustration keywords omits unnecessary illustration_block
    general = bns_retriever.retrieve(
        "Explain mischief under BNS, its essential ingredients and punishment.",
        top_k=5,
    )
    assert general.primary_section == "324"
    assert [h.chunk_id for h in general.results] == [
        "bns_2023_s324_c00_48b43ebc966d27cd",
        "bns_2023_s324_c02_c3492d9562281f55",
    ]

    # Single explicit section lookup does not backfill unrelated sections just to fill top_k=5
    sec_106 = bns_retriever.retrieve(
        "Explain Section 106(2) and liability for rash driving causing death when driver escapes without reporting.",
        top_k=5,
    )
    assert sec_106.primary_section == "106"
    assert sec_106.related_sections == []
    assert [h.section_number for h in sec_106.results] == ["106"]
    assert sec_106.commencement_status == "not_in_force"
