"""Offline unit and integration tests for Phase 9.4 BNSRAGService (zero live LLM calls)."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.rag.generation.llm_provider import LLMGenerationError, LLMResponse
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.schemas.bns import BNSCitation, BNSRAGResponse
from app.services import BNS_LEGAL_DISCLAIMER, BNSRAGService, BNSRAGServiceError


class MockBNSLLMProvider:
    """Offline deterministic mock implementing LLMProvider with call recording."""

    def __init__(
        self,
        *,
        content: Any = "Grounded BNS statutory explanation.",
        provider: str = "mock-gemini",
        model_name: str = "mock-gemini-3.8-flash",
        error: Exception | None = None,
    ) -> None:
        self.provider = provider
        self.model_name = model_name
        self._content = content
        self._error = error
        self.calls: list[dict[str, Any]] = []

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
    ) -> LLMResponse:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "temperature": temperature,
            }
        )
        if self._error is not None:
            raise self._error
        return LLMResponse(
            content=self._content,
            provider=self.provider,
            model_name=self.model_name,
        )


@pytest.fixture(scope="module")
def shared_bns_retriever() -> BNSRetriever:
    """Offline BNSRetriever loaded once per test module from Phase 9.2 corpus."""
    return BNSRetriever()


def test_1_murder_explanation_uses_section_103_and_preserves_safeguards(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Murder query grounds Section 103 context, preserves safeguards, and cites accurately."""
    mock_llm = MockBNSLLMProvider(
        content=(
            "Statutory Provision Text:\n"
            "Section 103(1) prescribes death or imprisonment for life, and fine.\n\n"
            "Plain-Language Explanation:\n"
            "Under Section 103 BNS, 2023 (PDF p. 34), murder is punishable by death or life imprisonment."
        )
    )
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    res = service.answer_question("What is the punishment for murder under BNS?")
    assert isinstance(res, BNSRAGResponse)
    assert res.has_sufficient_context is True
    assert res.primary_section == "103"
    assert res.commencement_status == "in_force"
    assert res.legal_disclaimer == BNS_LEGAL_DISCLAIMER
    assert len(mock_llm.calls) == 1

    sys_prompt = mock_llm.calls[0]["system_prompt"]
    user_prompt = mock_llm.calls[0]["user_prompt"]
    assert "NEVER silently substitute historical Indian Penal Code" in sys_prompt
    assert "NEVER treat pending Bills" in sys_prompt
    assert "guaranteed legal outcome" in sys_prompt
    assert "Punishment for murder." in user_prompt
    assert "Section 103" in user_prompt


def test_2_criminal_conspiracy_section_61_and_structured_json(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Criminal conspiracy query ground-truth Section 61 works with structured JSON output."""
    json_payload = json.dumps(
        {
            "statutory_text_summary": "Section 61(1) defines criminal conspiracy as an agreement between two or more persons to do an illegal act or legal act by illegal means.",
            "plain_explanation": "Section 61 criminalizes an agreement between two or more persons for an unlawful object, with an overt act required unless the agreement itself is to commit an offence.",
            "commencement_notice": "In force from 1 July 2024 under S.O. 850(E).",
            "key_points": [
                "Requires agreement between two or more persons.",
                "Punishment tiers appear in Section 61(2).",
            ],
            "limitations": "Application depends on case facts proven before a court.",
        }
    )
    mock_llm = MockBNSLLMProvider(content=json_payload)
    service = BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=mock_llm,
        strict_structured_output=True,
    )

    res = service.answer_question("Explain criminal conspiracy.", language="en")
    assert res.has_sufficient_context is True
    assert res.primary_section == "61"
    assert res.structured_explanation is not None
    assert "Section 61(1)" in res.structured_explanation.statutory_text_summary
    assert len(res.structured_explanation.key_points) == 2
    assert "Plain-Language Explanation:" in res.answer


def test_3_theft_query_uses_section_303_and_subsection_metadata(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Theft punishment query cites Section 303(2) cleanly without fabricating fields."""
    mock_llm = MockBNSLLMProvider(content="Section 303(2) sets out the punishment for theft.")
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    res = service.answer_question("What is the punishment for theft?")
    assert res.has_sufficient_context is True
    assert res.primary_section == "303"
    assert res.citations[0].section_number == "303"
    assert res.citations[0].subsection_number == "2"
    assert res.citations[0].section_title == "Theft."


def test_4_robbery_vs_dacoity_uses_sections_309_and_310(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Comparative robbery/dacoity query passes both Sections 309 and 310 to LLM and citations."""
    mock_llm = MockBNSLLMProvider(
        content="Section 309 defines robbery while Section 310 defines dacoity (five or more persons)."
    )
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    res = service.answer_question("Explain the difference between robbery and dacoity.")
    assert res.has_sufficient_context is True
    cited_sections = {c.section_number for c in res.citations}
    assert {"309", "310"}.issubset(cited_sections)
    prompt = mock_llm.calls[0]["user_prompt"]
    assert "Section 309" in prompt
    assert "Section 310" in prompt


def test_5_section_106_2_non_commencement_warning_cannot_be_overridden(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Even if mock LLM wrongly claims 106(2) is active, metadata status stays not_in_force."""
    adversarial_llm = MockBNSLLMProvider(
        content="Section 106(2) is currently in force and punishes hit-and-run driving up to 10 years."
    )
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=adversarial_llm)

    res = service.answer_question("Explain Section 106(2) and its commencement status.")
    assert res.has_sufficient_context is True
    assert res.primary_section == "106"
    assert res.commencement_status == "not_in_force"
    assert res.citations[0].commencement_status == "not_in_force"
    assert "106(2)" in res.citations[0].excluded_subsections
    assert "NOT IN FORCE" in res.answer
    assert "S.O. 850(E)" in res.answer
    assert any("conflicting with verified" in w for w in res.warnings)
    assert any("NOT IN FORCE" in w for w in res.warnings)


def test_6_section_106_1_vs_106_2_distinction(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Section 106(1) preserves in_force for (1) while disclosing 106(2) non-commencement."""
    mock_llm = MockBNSLLMProvider(
        content="Section 106(1) penalizes causing death by rash or negligent act not amounting to culpable homicide."
    )
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    res = service.answer_question("Explain Section 106(1).")
    assert res.has_sufficient_context is True
    assert res.primary_section == "106"
    assert res.commencement_status == "in_force"
    assert "106(2)" in res.citations[0].excluded_subsections
    assert "106(2)" in res.answer
    assert "NOT IN FORCE" in res.answer
    assert any("106(2)" in w and "NOT IN FORCE" in w for w in res.warnings)


def test_7_missing_retrieval_context_or_threshold_abstains_with_zero_llm_calls(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Unrelated, nonexistent section, or below-threshold retrieval abstains without invoking LLM."""
    mock_llm = MockBNSLLMProvider(content="Should never be called.")
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    for q in ("How to bake chocolate chip cookies?", "Explain Section 999.", "What is Section 24A?"):
        res = service.answer_question(q)
        assert res.has_sufficient_context is False
        assert res.primary_section is None
        assert res.related_sections == []
        assert res.citations == []
        assert res.commencement_status == "status_unverified"
        assert res.retrieval_metadata["llm_provider"] is None
        assert "not fabricated" in res.answer.lower() or "insufficient" in res.answer.lower() or "not found" in res.answer.lower()

    # High relevance threshold triggers honest abstention even for a normally matching lexical query
    strict_service = BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=mock_llm,
        relevance_threshold=10_000.0,
    )
    res_thresh = strict_service.answer_question("Explain criminal conspiracy.")
    assert res_thresh.has_sufficient_context is False
    assert res_thresh.citations == []
    assert len(mock_llm.calls) == 0


def test_8_unsupported_ipc_crpc_queries_do_not_invent_bns_sections(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """IPC/CrPC/Constitution-only queries abstain honestly and never silently substitute sections."""
    mock_llm = MockBNSLLMProvider(content="Should not run.")
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    for q in (
        "Explain Section 420 of the IPC.",
        "Explain Section 302 IPC.",
        "What does CrPC Section 154 say about FIR?",
        "Explain Article 21 of the Constitution.",
    ):
        res = service.answer_question(q)
        assert res.has_sufficient_context is False
        assert res.citations == []
        assert res.primary_section is None
        assert "does not silently substitute ipc" in res.answer.lower()
    assert len(mock_llm.calls) == 0

    # Mixed mention: "BNS Section 103 vs IPC Section 302" must NEVER resolve BNS 302!
    comp_llm = MockBNSLLMProvider(content="BNS Section 103 covers punishment for murder.")
    comp_service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=comp_llm)
    res_mixed = comp_service.answer_question("Compare BNS Section 103 with IPC Section 302.")
    assert res_mixed.has_sufficient_context is True
    assert res_mixed.primary_section == "103"
    assert "302" not in [c.section_number for c in res_mixed.citations]


def test_9_citation_provenance_and_constitution_isolation(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Every BNSCitation preserves Act, Chapter, Section, page, chunk ID, and SHA-256."""
    mock_llm = MockBNSLLMProvider(content="Section 103 sets the punishment for murder.")
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    res = service.answer_question("Explain Section 103.")
    assert res.retrieval_metadata["corpus_isolated_from_constitution"] is True
    assert len(res.citations) == 1
    cit: BNSCitation = res.citations[0]
    assert cit.act_name == "THE BHARATIYA NYAYA SANHITA, 2023"
    assert cit.act_number == "No. 45 of 2023"
    assert cit.chapter_number == "VI"
    assert cit.chapter_title == "OF OFFENCES AFFECTING THE HUMAN BODY"
    assert cit.section_number == "103"
    assert cit.section_title == "Punishment for murder."
    assert cit.subsection_number is None
    assert cit.source_page == 34
    assert cit.chunk_id.startswith("bns_2023_s103_c00_")
    assert cit.source_sha256 == "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"


@pytest.mark.parametrize(
    ("raw_content", "strict_flag"),
    [
        ("", False),
        ("   ", False),
        ('{"statutory_text_summary": "103", "plain_explanation": ', False),
        ('{"statutory_text_summary": "103"}', False),
        ('{"plain_explanation": "ok", "key_points": "not-a-list"}', True),
        ("Plain prose when strict JSON was demanded", True),
    ],
)
def test_10_invalid_llm_output_handled_safely(
    shared_bns_retriever: BNSRetriever,
    raw_content: Any,
    strict_flag: bool,
) -> None:
    """Empty, malformed JSON, incomplete schema, or non-JSON strict outputs raise BNSRAGServiceError."""
    bad_llm = MockBNSLLMProvider(content=raw_content)
    service = BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=bad_llm,
        strict_structured_output=strict_flag,
    )

    with pytest.raises(BNSRAGServiceError):
        service.answer_question("Explain Section 103.")


def test_11_provider_failure_timeout_and_retrieval_error_sanitized(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Timeouts, provider outages, and retrieval failures raise safe sanitized errors without leaking secrets."""
    fake_key = "AIzaSyTestFakeSecretKey987654321"

    timeout_service = BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=MockBNSLLMProvider(error=TimeoutError(f"Deadline exceeded key={fake_key}")),
    )
    with pytest.raises(BNSRAGServiceError, match="timed out") as exc_to:
        timeout_service.answer_question("Explain Section 103.")
    assert fake_key not in str(exc_to.value)

    outage_service = BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=MockBNSLLMProvider(
            error=LLMGenerationError(f"503 unavailable Bearer secret_tok {fake_key}")
        ),
    )
    with pytest.raises(BNSRAGServiceError, match="generation failed") as exc_out:
        outage_service.answer_question("Explain Section 103.")
    assert fake_key not in str(exc_out.value)
    assert "secret_tok" not in str(exc_out.value)

    class _FailingRetriever:
        def retrieve(self, query: str, *, top_k: int | None = None) -> Any:
            raise OSError("Simulated corpus I/O read failure")

    ret_fail_service = BNSRAGService(
        retriever=_FailingRetriever(),  # type: ignore[arg-type]
        llm_provider=MockBNSLLMProvider(),
    )
    with pytest.raises(BNSRAGServiceError, match="retrieval failed"):
        ret_fail_service.answer_question("Explain Section 103.")


def test_12_validation_errors_and_no_unsupported_outcome_guarantees(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Input validation and grounding rules forbid empty queries, invalid langs, and legal outcome guarantees."""
    mock_llm = MockBNSLLMProvider(
        content="Preliminary statutory explanation grounded only in retrieved Section 103."
    )
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    with pytest.raises(ValueError, match="non-empty"):
        service.answer_question("   ")
    with pytest.raises(ValueError, match="Unsupported language"):
        service.answer_question("Explain Section 103.", language="fr")
    with pytest.raises(ValueError, match="top_k"):
        service.answer_question("Explain Section 103.", top_k=0)

    res = service.answer_question("Did accused commit murder under Section 103?", language="en")
    sys_prompt = mock_llm.calls[0]["system_prompt"]
    assert "Never conclude that an offence definitively occurred on unverified real-world facts" in sys_prompt
    assert "guaranteed legal outcome" in sys_prompt
    assert "does not replace consultation with a qualified advocate" in res.legal_disclaimer


def test_13_section_103_markdown_normalization_and_full_statutory_text(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Escaped Markdown artifacts normalize cleanly while full Section 103 Gazette text is untruncated."""
    # 1. Plain-prose mode with Gemini-style escaped Markdown (\###, \*\*, \-)
    escaped_prose = (
        r"\### Section 103: Punishment for Murder"
        "\n\n"
        r"\*\*Subsection 103(1)\*\*: Punishable with death or imprisonment for life, and fine."
        "\n"
        r"\- \*\*Subsection 103(2)\*\*: Group murder on specified grounds."
    )
    prose_llm = MockBNSLLMProvider(content=escaped_prose)
    prose_service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=prose_llm)
    prose_res = prose_service.answer_question("What is the punishment for murder under BNS?")

    assert r"\###" not in prose_res.answer
    assert r"\**" not in prose_res.answer
    assert "### Section 103: Punishment for Murder" in prose_res.answer
    assert "**Subsection 103(1)**" in prose_res.answer
    assert len(prose_res.citations) >= 1
    assert prose_res.citations[0].statutory_text is not None
    assert "(1) Whoever commits murder" in prose_res.citations[0].statutory_text
    assert "(2) When a group of five or more persons" in prose_res.citations[0].statutory_text
    assert len(prose_res.citations[0].statutory_text) > 360

    # 2. Structured mode with quick_answer, subsection_breakdown, and escaped markdown inside prose
    structured_payload = json.dumps(
        {
            "quick_answer": r"Murder under \*\*BNS Section 103(1)\*\* carries death or life imprisonment, plus fine.",
            "statutory_text_summary": "Section 103 sets punishments for murder under subsections (1) and (2).",
            "plain_explanation": r"\### Key Distinction" + "\n" + r"\*\*Sub-section (1)\*\* covers individual murder.",
            "subsection_breakdown": [
                {
                    "label": "Section 103(1) — Individual Murder",
                    "summary": r"Applies to \*\*any person\*\* committing murder.",
                    "ingredients": ["Death or imprisonment for life", "Mandatory liability to fine"],
                },
                {
                    "label": "Section 103(2) — Mob / Group Murder",
                    "summary": "Applies when five or more persons acting in concert commit murder on listed grounds.",
                    "ingredients": ["Five or more persons acting in concert", "Punishable with death or life imprisonment, plus fine"],
                },
            ],
            "commencement_notice": "BNS Section 103 came into force on 1 July 2024.",
            "key_points": [r"\*\*Section 103(1)\*\* requires death or life imprisonment and fine."],
            "limitations": "Fact determination belongs to competent criminal courts.",
        }
    )
    struct_llm = MockBNSLLMProvider(content=structured_payload)
    struct_service = BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=struct_llm,
        strict_structured_output=True,
    )
    struct_res = struct_service.answer_question("Explain Section 103.")
    assert struct_res.structured_explanation is not None
    assert struct_res.structured_explanation.quick_answer is not None
    assert r"\**" not in struct_res.structured_explanation.quick_answer
    assert "**BNS Section 103(1)**" in struct_res.structured_explanation.quick_answer
    assert r"\###" not in struct_res.structured_explanation.plain_explanation
    assert "### Key Distinction" in struct_res.structured_explanation.plain_explanation
    assert len(struct_res.structured_explanation.subsection_breakdown) == 2
    assert struct_res.structured_explanation.subsection_breakdown[0].label == "Section 103(1) — Individual Murder"
    assert r"\**" not in struct_res.structured_explanation.subsection_breakdown[0].summary


def test_14_section_324_primary_assembly_and_primary_related_separation(
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Boundary-wall mischief query retrieves 324(1) + 324(2)-(6), separates primary vs related, and excludes noise."""
    mock_llm = MockBNSLLMProvider(
        content="Section 324(1) defines mischief and Section 324(2)-(6) sets graded punishments."
    )
    service = BNSRAGService(retriever=shared_bns_retriever, llm_provider=mock_llm)

    res = service.answer_question(
        "Someone deliberately breaks another person's boundary wall, causing financial damage. "
        "What is the applicable BNS provision for mischief? Explain its essential ingredients and punishment. "
        "Retrieve the exact statutory text and cite the relevant section."
    )
    assert res.has_sufficient_context is True
    assert res.primary_section == "324"
    assert res.related_sections == []
    assert [c.chunk_id for c in res.primary_citations] == [
        "bns_2023_s324_c00_48b43ebc966d27cd",
        "bns_2023_s324_c01_9c598041af0f8c50",
        "bns_2023_s324_c02_c3492d9562281f55",
    ]
    assert res.related_citations == []
    assert res.citations == res.primary_citations
    for forbidden in ("354", "143", "353", "326"):
        assert forbidden not in [c.section_number for c in res.citations]

    user_prompt = mock_llm.calls[0]["user_prompt"]
    assert "=== PRIMARY STATUTORY PROVISION ===" in user_prompt
    assert "324. (1) Whoever with intent to cause" in user_prompt
    assert "(2) Whoever commits mischief shall be punished" in user_prompt

    # Comparative / multi-section query clearly separates primary_citations from related_citations
    comp_llm = MockBNSLLMProvider(content="Robbery (309) and dacoity (310) differ by five-person threshold.")
    comp_svc = BNSRAGService(retriever=shared_bns_retriever, llm_provider=comp_llm)
    comp_res = comp_svc.answer_question("Explain the difference between robbery and dacoity under BNS.")
    assert comp_res.primary_citations
    assert comp_res.related_citations
    assert all(c.section_number == comp_res.primary_section for c in comp_res.primary_citations)
    assert all(c.section_number != comp_res.primary_section for c in comp_res.related_citations)
    comp_prompt = comp_llm.calls[0]["user_prompt"]
    assert "=== PRIMARY STATUTORY PROVISION ===" in comp_prompt
    assert "=== SECONDARY / RELATED PROVISIONS" in comp_prompt

    # Low-signal ambiguous abstention states insufficient relevance rather than claiming non-existence
    abstain_res = service.answer_question("What happens if someone causes trouble to a person?")
    assert abstain_res.has_sufficient_context is False
    assert "does not exist" not in abstain_res.answer.lower()
    assert "low retrieval relevance" in abstain_res.answer.lower()
