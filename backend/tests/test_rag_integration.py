"""Offline tests for Phase 2 Legal RAG integration (zero live Gemini or Chroma calls)."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import Settings
from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION
from app.rag.generation import (
    LLMGenerationError,
    LLMProvider,
    LLMResponse,
    LegalAnswerGenerator,
    create_llm_provider,
    format_document_context,
)
from app.rag.indexing.chroma_v2_adapter import ChromaV2ClientAdapter
from app.rag.indexing.v2_vector_indexer import PHASE_2B_LIVE_EXECUTION_ENABLED, V2EmbeddingProvenance
from app.rag.retrieval import (
    ChromaV2RetrievalError,
    ChromaV2VectorRetrieverAdapter,
    ConstitutionV2Retriever,
    fuse_rrf,
    load_constitution_v2_chunks,
)
from app.services import LegalRAGService, RAGServiceError
from scripts.index_constitution_v2 import CLI_LIVE_CLIENT_WIRING_ENABLED


class FakeRawCollection:
    """In-memory fake Chroma collection enforcing embedding_function=None contract."""

    def __init__(
        self,
        name: str,
        *,
        metadata: dict[str, Any],
        records: list[dict[str, Any]],
        configuration_json: dict[str, Any] | None = None,
    ) -> None:
        self.name = name
        self.metadata = dict(metadata)
        self.configuration_json = configuration_json or {"hnsw": {"space": "l2"}, "embedding_function": None}
        self._records = list(records)
        self.query_calls: list[dict[str, Any]] = []

    def count(self) -> int:
        return len(self._records)

    def get(
        self,
        ids: list[str] | None = None,
        limit: int | None = None,
        include: list[str] | None = None,
    ) -> dict[str, Any]:
        selected = self._records[: limit or len(self._records)]
        return {
            "ids": [r["id"] for r in selected],
            "documents": [r["content"] for r in selected],
            "metadatas": [r["metadata"] for r in selected],
        }

    def query(
        self,
        *,
        query_embeddings: list[list[float]],
        n_results: int,
        include: list[str],
        where: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.query_calls.append(
            {
                "n_results": n_results,
                "include": list(include),
                "where": where,
                "dim": len(query_embeddings[0]),
            }
        )
        pool = list(self._records)
        if where and where.get("is_synthetic") is False:
            pool = [r for r in pool if (r.get("metadata") or {}).get("is_synthetic") is not True]
        chosen = pool[:n_results]
        return {
            "ids": [[r["id"] for r in chosen]],
            "documents": [[r["content"] for r in chosen]],
            "metadatas": [[r["metadata"] for r in chosen]],
            "distances": [[0.05 * (idx + 1) for idx in range(len(chosen))]],
        }


class FakeRawChromaClient:
    """Offline Chroma client recording get_collection calls."""

    def __init__(self, collections: dict[str, FakeRawCollection]) -> None:
        self._collections = collections
        self.get_collection_calls: list[tuple[str, Any]] = []

    def get_collection(self, *, name: str, embedding_function: Any = "UNSET") -> FakeRawCollection:
        self.get_collection_calls.append((name, embedding_function))
        if name not in self._collections:
            raise KeyError(f"Collection {name} does not exist")
        return self._collections[name]


class MockLLMProvider:
    """Offline mock implementing LLMProvider without network I/O."""

    def __init__(
        self,
        *,
        content: str = "Article 21 protects life and personal liberty (Constitution v2).",
        provider: str = "mock-llm",
        model_name: str = "mock-legal-1",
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


def _sample_unit_vector(dim: int = 3072) -> list[float]:
    return [1.0 if i == 0 else 0.0 for i in range(dim)]


# ---------------------------------------------------------------------------
# 1. Offline 801-Chunk BM25 Corpus & Article Search Tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def offline_chunks() -> list[dict[str, Any]]:
    return load_constitution_v2_chunks()


@pytest.fixture(scope="module")
def offline_retriever(offline_chunks: list[dict[str, Any]]) -> ConstitutionV2Retriever:
    return ConstitutionV2Retriever(chunks=offline_chunks)


def test_bm25_loads_all_801_chunks_with_zero_live_calls(
    offline_chunks: list[dict[str, Any]],
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    assert len(offline_chunks) == 801
    assert len(offline_retriever.source_chunks) == 800
    synth = [c for c in offline_chunks if (c.get("metadata") or {}).get("is_synthetic") is True]
    assert len(synth) == 1
    assert synth[0]["metadata"]["article_number"] == "238"


def test_bm25_retrieves_article_21_from_full_801_corpus(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    res = offline_retriever.retrieve("Protection of life and personal liberty Article 21", k=5)
    assert res.retrieval_mode == "bm25_only"
    assert res.bm25_corpus_chunks == 801
    assert res.vector_coverage.enabled is False
    assert res.vector_coverage.total_corpus_chunks == 801
    assert len(res.hits) == 5
    article_nums = [h["metadata"].get("article_number") for h in res.hits]
    assert "21" in article_nums
    assert any("disabled" in lim.lower() for lim in res.limitations)


def test_bm25_retrieves_post_page224_schedule_and_late_articles(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    # Articles >333 & Schedules were completely missing from legacy v1 pp. 1-224
    res = offline_retriever.retrieve("Article 368 procedure for amendment of the Constitution", k=5)
    assert any(h["metadata"].get("article_number") == "368" for h in res.hits)

    sched_res = offline_retriever.retrieve("Anti-defection Tenth Schedule disqualification", k=8)
    assert any(
        h["metadata"].get("unit_type") == "schedule_section"
        for h in sched_res.hits
    )


def test_bm25_exclude_synthetic_filter_and_empty_query(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    with_synth = offline_retriever.retrieve("Article 238 Part VII omitted", k=5, exclude_synthetic=False)
    without_synth = offline_retriever.retrieve("Article 238 Part VII omitted", k=5, exclude_synthetic=True)
    assert with_synth.bm25_corpus_chunks == 801
    assert without_synth.bm25_corpus_chunks == 800
    assert all(not h["is_synthetic"] for h in without_synth.hits)

    punct = offline_retriever.retrieve("???", k=5)
    assert punct.hits == []
    assert punct.bm25_hit_count == 0


def test_search_articles_exact_match_returns_article_21_and_metadata(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    hits = offline_retriever.search_articles("Article 21", k=5)
    assert len(hits) >= 1
    first = hits[0]
    assert first["match_type"] == "exact_article"
    assert first["metadata"]["article_number"] == "21"
    assert first["metadata"]["pdf_start_page"] > 0
    assert first["metadata"]["source"] == "constitution.pdf"


# ---------------------------------------------------------------------------
# 2. Separate Optional Chroma v2 Vector Adapter Tests (Mocked)
# ---------------------------------------------------------------------------


def test_vector_adapter_disabled_makes_zero_chroma_calls() -> None:
    class ExplodingClient:
        def get_collection(self, **kwargs: Any) -> Any:
            raise AssertionError("Should not call Chroma when vector adapter is disabled")

    adapter = ChromaV2ClientAdapter(client=ExplodingClient())
    vec_retriever = ChromaV2VectorRetrieverAdapter(chroma_adapter=adapter, enabled=False)
    hits, coverage = vec_retriever.search_by_embedding(_sample_unit_vector(), k=5)
    assert hits == []
    assert coverage.enabled is False
    assert coverage.indexed_chunks is None
    assert coverage.is_partial is False
    assert coverage.total_corpus_chunks == 801


def test_vector_adapter_reports_partial_50_of_801_coverage_truthfully(
    offline_chunks: list[dict[str, Any]],
) -> None:
    prov = V2EmbeddingProvenance()
    canary_50 = [
        {
            "id": c["id"],
            "content": c["content"],
            "metadata": {**c["metadata"], "chunk_id": c["id"]},
        }
        for c in offline_chunks[:50]
    ]
    raw_col = FakeRawCollection(
        DEFAULT_V2_COLLECTION,
        metadata=prov.to_collection_metadata(),
        records=canary_50,
    )
    raw_client = FakeRawChromaClient({DEFAULT_V2_COLLECTION: raw_col})
    chroma_adapter = ChromaV2ClientAdapter(client=raw_client, expected_provenance=prov)
    vec_retriever = ChromaV2VectorRetrieverAdapter(
        chroma_adapter=chroma_adapter,
        enabled=True,
        total_corpus_chunks=801,
    )

    hits, coverage = vec_retriever.search_by_embedding(_sample_unit_vector(), k=3)
    assert len(hits) == 3
    assert raw_client.get_collection_calls == [(DEFAULT_V2_COLLECTION, None)]
    assert coverage.enabled is True
    assert coverage.indexed_chunks == 50
    assert coverage.total_corpus_chunks == 801
    assert coverage.is_partial is True
    assert coverage.coverage_ratio == pytest.approx(50 / 801, abs=1e-4)
    assert "50/801" in coverage.note
    assert hits[0]["vector_rank"] == 1
    assert hits[0]["retrieval_channel"] == "vector_v2"


def test_vector_adapter_validates_embedding_and_handles_connection_errors() -> None:
    prov = V2EmbeddingProvenance()
    raw_client = FakeRawChromaClient({})
    chroma_adapter = ChromaV2ClientAdapter(client=raw_client, expected_provenance=prov)
    vec_retriever = ChromaV2VectorRetrieverAdapter(chroma_adapter=chroma_adapter, enabled=True)

    with pytest.raises(ValueError, match="dimension mismatch"):
        vec_retriever.search_by_embedding([0.1, 0.2], k=3)

    nan_vec = _sample_unit_vector()
    nan_vec[0] = math.nan
    with pytest.raises(ValueError, match="finite"):
        vec_retriever.search_by_embedding(nan_vec, k=3)

    with pytest.raises(ChromaV2RetrievalError):
        vec_retriever.search_by_embedding(_sample_unit_vector(), k=3)


# ---------------------------------------------------------------------------
# 3. Deterministic RRF & Partial Coverage Transparency Tests
# ---------------------------------------------------------------------------


def test_fuse_rrf_deterministic_scoring_and_tie_breaking() -> None:
    bm25_hits = [
        {"id": "chunk_b", "content": "B", "metadata": {}, "bm25_rank": 1, "bm25_score": 10.0},
        {"id": "chunk_a", "content": "A", "metadata": {}, "bm25_rank": 2, "bm25_score": 8.0},
        {"id": "chunk_c", "content": "C", "metadata": {}, "bm25_rank": 3, "bm25_score": 5.0},
    ]
    vector_hits = [
        {"id": "chunk_a", "content": "A", "metadata": {}, "vector_rank": 1, "vector_score": 0.1},
        {"id": "chunk_d", "content": "D", "metadata": {}, "vector_rank": 2, "vector_score": 0.2},
    ]
    fused = fuse_rrf(bm25_hits, vector_hits, k=4, rrf_constant=60)
    # chunk_a appears in both (1/62 + 1/61), chunk_b and chunk_d tie on single-channel rank 1 vs 2 -> chunk_b > chunk_d
    assert [h["id"] for h in fused] == ["chunk_a", "chunk_b", "chunk_d", "chunk_c"]
    assert fused[0]["matched_channels"] == ["bm25", "vector_v2"]
    assert fused[0]["rrf_score"] == pytest.approx((1.0 / 62) + (1.0 / 61), rel=1e-9)
    assert fused[0]["bm25_rank"] == 2 and fused[0]["vector_rank"] == 1
    assert fused[0]["bm25_score"] == 8.0 and fused[0]["vector_score"] == 0.1

    # Tie-breaking on equal RRF score and equal best_rank falls back deterministically to lexicographical id
    tie_bm25 = [{"id": "z_id", "content": "Z", "metadata": {}, "bm25_rank": 1, "bm25_score": 1.0}]
    tie_vec = [{"id": "a_id", "content": "A", "metadata": {}, "vector_rank": 1, "vector_score": 0.1}]
    tie_fused = fuse_rrf(tie_bm25, tie_vec, k=2, rrf_constant=60)
    assert [h["id"] for h in tie_fused] == ["a_id", "z_id"]


def test_hybrid_retrieval_uses_rrf_and_flags_partial_vector_coverage(
    offline_chunks: list[dict[str, Any]],
) -> None:
    prov = V2EmbeddingProvenance()
    canary_50 = [
        {
            "id": c["id"],
            "content": c["content"],
            "metadata": {**c["metadata"], "chunk_id": c["id"]},
        }
        for c in offline_chunks[:50]
    ]
    raw_col = FakeRawCollection(
        DEFAULT_V2_COLLECTION,
        metadata=prov.to_collection_metadata(),
        records=canary_50,
    )
    chroma_adapter = ChromaV2ClientAdapter(
        client=FakeRawChromaClient({DEFAULT_V2_COLLECTION: raw_col}),
        expected_provenance=prov,
    )
    vec_retriever = ChromaV2VectorRetrieverAdapter(
        chroma_adapter=chroma_adapter,
        enabled=True,
        total_corpus_chunks=801,
    )
    retriever = ConstitutionV2Retriever(chunks=offline_chunks, vector_adapter=vec_retriever)

    result = retriever.retrieve(
        "Preamble sovereign socialist secular democratic republic",
        k=5,
        query_embedding=_sample_unit_vector(),
    )
    assert result.retrieval_mode == "hybrid_rrf"
    assert result.vector_coverage.is_partial is True
    assert result.vector_coverage.indexed_chunks == 50
    assert any("50/801" in lim for lim in result.limitations)
    assert len(result.hits) == 5
    assert result.hits[0]["rank"] == 1


def test_hybrid_retrieval_falls_back_to_bm25_when_chroma_unavailable(
    offline_chunks: list[dict[str, Any]],
) -> None:
    prov = V2EmbeddingProvenance()
    chroma_adapter = ChromaV2ClientAdapter(
        client=FakeRawChromaClient({}),
        expected_provenance=prov,
    )
    vec_retriever = ChromaV2VectorRetrieverAdapter(
        chroma_adapter=chroma_adapter,
        enabled=True,
        total_corpus_chunks=801,
    )
    retriever = ConstitutionV2Retriever(chunks=offline_chunks, vector_adapter=vec_retriever)

    result = retriever.retrieve("Article 21 life and personal liberty", k=3, query_embedding=_sample_unit_vector())
    assert result.retrieval_mode == "bm25_fallback"
    assert len(result.hits) == 3
    assert any("fell back to offline bm25" in lim.lower() for lim in result.limitations)


# ---------------------------------------------------------------------------
# 4. Citation Preservation, Provider-Independent LLM & RAG Service Tests
# ---------------------------------------------------------------------------


def test_rag_service_preserves_structured_citations_and_verbatim_excerpts(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockLLMProvider(
        content="Article 21 guarantees that no person shall be deprived of life or personal liberty except according to procedure established by law."
    )
    service = LegalRAGService(retriever=offline_retriever, llm_provider=mock_llm, default_k=4)
    response = service.answer_question("What does Article 21 guarantee?", language="en")

    assert response.has_sufficient_context is True
    assert len(mock_llm.calls) == 1
    assert response.retrieval_metadata["retrieval_mode"] == "bm25_only"
    assert response.retrieval_metadata["bm25_corpus_chunks"] == 801
    assert response.retrieval_metadata["llm_provider"] == "mock-llm"
    assert len(response.citations) == 4
    assert len(response.verbatim_excerpts) == 4

    art21_citations = [c for c in response.citations if c.article_number == "21"]
    assert len(art21_citations) >= 1
    cit = art21_citations[0]
    assert cit.source_id.startswith("const_v2_")
    assert cit.source == "constitution.pdf"
    assert cit.unit_type == "article"
    assert isinstance(cit.pdf_start_page, int) and cit.pdf_start_page > 0
    assert cit.printed_page_range
    assert cit.retrieval_channels == ["bm25"]
    assert cit.bm25_rank == 1 and cit.bm25_score is not None
    assert "procedure established by law" in " ".join(cit.excerpt.split()).lower()
    assert any(a["article_number"] == "21" for a in response.relevant_articles)
    assert "not a substitute" in response.disclaimer.lower()


def test_rag_service_short_circuits_llm_on_empty_retrieval(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockLLMProvider()
    service = LegalRAGService(retriever=offline_retriever, llm_provider=mock_llm)
    response = service.answer_question("xyznonexistenttoken12345")

    assert response.has_sufficient_context is False
    assert response.citations == []
    assert response.relevant_articles == []
    assert response.verbatim_excerpts == []
    assert len(mock_llm.calls) == 0
    assert "insufficient" in response.answer.lower()


def test_rag_service_wraps_llm_errors_and_validates_inputs(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    failing_llm = MockLLMProvider(error=LLMGenerationError("mock timeout"))
    service = LegalRAGService(retriever=offline_retriever, llm_provider=failing_llm)

    with pytest.raises(RAGServiceError, match="mock timeout"):
        service.answer_question("Article 21")

    with pytest.raises(ValueError):
        service.answer_question("   ")

    with pytest.raises(ValueError, match="Unsupported language"):
        service.answer_question("Article 21", language="fr")


def test_answer_generator_uses_injected_llm_and_v2_page_metadata(
    offline_chunks: list[dict[str, Any]],
) -> None:
    art21_chunk = next(
        c for c in offline_chunks if (c.get("metadata") or {}).get("article_number") == "21"
    )
    formatted = format_document_context(art21_chunk)
    assert "Page: PDF " in formatted
    assert "Page: Unknown" not in formatted
    assert "Article: 21" in formatted

    mock_llm = MockLLMProvider(content="Grounded answer.")
    assert isinstance(mock_llm, LLMProvider)
    generator = LegalAnswerGenerator(llm_provider=mock_llm)
    answer = generator.generate_answer("Explain Article 21", [art21_chunk])
    assert answer == "Grounded answer."
    assert len(mock_llm.calls) == 1
    assert art21_chunk["id"] in mock_llm.calls[0]["user_prompt"]

    empty_answer = generator.generate_answer("Explain Article 21", [])
    assert "could not find relevant legal information" in empty_answer.lower()
    assert len(mock_llm.calls) == 1  # No extra LLM call on empty context


def test_provider_factory_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError, match="Unsupported LLM provider"):
        create_llm_provider("unknown-vendor")


# ---------------------------------------------------------------------------
# 5. Safety, Lock & Config Invariants
# ---------------------------------------------------------------------------


def test_execution_locks_and_config_defaults_remain_safe() -> None:
    assert PHASE_2B_LIVE_EXECUTION_ENABLED is False
    assert CLI_LIVE_CLIENT_WIRING_ENABLED is False
    assert "google.genai" not in sys.modules
    assert "app.rag.embeddings.embedding_service" not in sys.modules

    settings = Settings(
        JWT_SECRET_KEY="test-secret-only",
        DATABASE_URL="sqlite:///:memory:",
    )
    assert settings.BACKEND_PORT == 8000
    assert settings.CHROMA_PORT == 8002
    assert settings.CHROMA_V2_COLLECTION == DEFAULT_V2_COLLECTION
    assert settings.RAG_ENABLE_V2_VECTOR_RETRIEVAL is False
    assert settings.LLM_PROVIDER == "gemini"
    assert settings.LLM_MODEL_NAME == "gemini-3.8-flash"


def test_gemini_provider_defaults_to_gemini_3_8_flash() -> None:
    from app.rag.generation.llm_provider import GeminiLLMProvider

    provider = create_llm_provider("gemini", api_key="test-dummy-key")
    assert isinstance(provider, GeminiLLMProvider)
    assert provider.provider == "gemini"
    assert provider.model_name == "gemini-3.8-flash"

    direct = GeminiLLMProvider(api_key="test-dummy-key")
    assert direct.model_name == "gemini-3.8-flash"

    custom = create_llm_provider("gemini", model_name="gemini-3.8-flash", api_key="test-dummy-key")
    assert custom.model_name == "gemini-3.8-flash"


def test_search_articles_exact_reference_vs_amendment_numbers(
    offline_chunks: list[dict[str, Any]],
) -> None:
    retriever = ConstitutionV2Retriever(chunks=offline_chunks)

    # Valid explicit and bare article queries MUST match as exact_article #1
    for query, expected_art in (
        ("Article 42", "42"),
        ("article 21", "21"),
        ("Explain Article 14", "14"),
        ("Art. 21A", "21A"),
        ("21", "21"),
    ):
        hits = retriever.search_articles(query, k=5)
        assert hits, f"Expected hits for '{query}'"
        assert hits[0]["match_type"] == "exact_article", f"Expected exact_article for '{query}'"
        assert str(hits[0]["metadata"].get("article_number")).upper() == expected_art.upper()

    # Non-article numeric queries MUST NOT elevate false Articles as exact_article
    for non_article_query in (
        "42nd amendment",
        "42nd Constitutional Amendment",
        "Explain the 44th Amendment",
        "Part 3",
        "Schedule 7",
        "page 50",
    ):
        hits = retriever.search_articles(non_article_query, k=5)
        assert all(
            h.get("match_type") != "exact_article" for h in hits
        ), f"False exact_article returned for '{non_article_query}': {hits[0]}"


def test_gemini_provider_normalizes_string_and_structured_block_responses() -> None:
    from types import SimpleNamespace
    from app.rag.generation.llm_provider import GeminiLLMProvider, normalize_llm_content

    # Direct helper checks
    assert normalize_llm_content("Plain string answer.") == "Plain string answer."
    assert (
        normalize_llm_content(
            [
                {
                    "type": "text",
                    "text": "Article 21 protects life and personal liberty.",
                    "extras": {"signature": "sig_secret_999"},
                }
            ]
        )
        == "Article 21 protects life and personal liberty."
    )
    multi = normalize_llm_content(
        [
            {"type": "thinking", "thinking": "Internal reasoning should not leak"},
            {"type": "text", "text": "Paragraph 1.", "extras": {"signature": "abc"}},
            {"type": "text", "text": "Paragraph 2."},
        ]
    )
    assert multi == "Paragraph 1.\n\nParagraph 2."
    assert "signature" not in multi
    assert "Internal reasoning" not in multi
    assert normalize_llm_content([{"type": "thinking", "thinking": "only thought"}]) == ""

    # End-to-end through GeminiLLMProvider.generate() with fake client
    class _FakeClient:
        def __init__(self, content: Any) -> None:
            self._content = content

        def invoke(self, _messages: Any) -> Any:
            return SimpleNamespace(
                content=self._content,
                response_metadata={"finish_reason": "STOP"},
                usage_metadata={"total_tokens": 42},
            )

    provider = GeminiLLMProvider(api_key="dummy-key-for-unit-test")
    provider._clients_by_temp[0.1] = _FakeClient("Plain Gemini string output.")
    resp_str = provider.generate(system_prompt="Rules", user_prompt="Question")
    assert resp_str.content == "Plain Gemini string output."

    provider._clients_by_temp[0.1] = _FakeClient(
        [
            {
                "type": "text",
                "text": "### Verbatim Text\nNo person shall be deprived...",
                "extras": {"signature": "opaque_sig_xyz"},
            },
            {
                "type": "text",
                "text": "Plain explanation follows cleanly.",
                "extras": {"signature": "opaque_sig_2"},
            },
        ]
    )
    resp_blocks = provider.generate(system_prompt="Rules", user_prompt="Question")
    assert resp_blocks.content == (
        "### Verbatim Text\nNo person shall be deprived...\n\n"
        "Plain explanation follows cleanly."
    )
    assert "opaque_sig" not in resp_blocks.content
    assert "{'type'" not in resp_blocks.content

    provider._clients_by_temp[0.1] = _FakeClient([{"type": "thinking", "thinking": "hidden"}])
    with pytest.raises(LLMGenerationError, match="empty or non-textual"):
        provider.generate(system_prompt="Rules", user_prompt="Question")


def test_relevant_articles_filtering_excludes_unrelated_bm25_noise(
    offline_chunks: list[dict[str, Any]],
) -> None:
    retriever = ConstitutionV2Retriever(chunks=offline_chunks)
    service = LegalRAGService(
        retriever=retriever,
        llm_provider=MockLLMProvider(content="Grounded explanation."),
    )

    # Query contains noise word "language" — Part XVII Official Language articles must NOT pollute relevant_articles
    res21 = service.answer_question("Explain Article 21 in simple language.", k=5)
    assert res21.has_sufficient_context is True
    assert len(res21.citations) >= 1  # Valid citations preserved intact
    rel_nums_21 = {a.get("article_number") for a in res21.relevant_articles}
    assert "21" in rel_nums_21
    assert not (rel_nums_21 & {"343", "346", "348", "394A"}), (
        f"Unrelated language articles leaked into relevant_articles: {rel_nums_21}"
    )

    # Thematic query: FR vs DPSP keeps high-signal FR/DPSP provisions and drops noisy Citizenship tail
    res_fr = service.answer_question(
        "Explain the difference between Fundamental Rights and Directive Principles of State Policy.",
        k=5,
    )
    rel_nums_fr = {a.get("article_number") for a in res_fr.relevant_articles}
    assert rel_nums_fr & {"31C", "37", "39"}
    assert "11" not in rel_nums_fr


def test_structured_constitution_parses_json_and_falls_back_cleanly(
    offline_chunks: list[dict[str, Any]],
) -> None:
    import json

    retriever = ConstitutionV2Retriever(chunks=offline_chunks)
    fenced_json = "```json\n" + json.dumps(
        {
            "heading": "## Understanding Article 21",
            "introduction": "**Article 21** guarantees protection of life and personal liberty.",
            "protections": [
                {
                    "title": "**Right to Life**",
                    "description": "- Protects human life against arbitrary deprivation.",
                },
                {
                    "title": "Personal Liberty",
                    "description": "Protects individual freedom unless restricted by law.",
                },
            ],
            "clarification_heading": "What does procedure established by law mean?",
            "clarification_text": "Deprivation must follow a valid legal procedure.",
            "key_takeaway": "No person can be deprived of life or liberty unlawfully.",
            "legal_context_note": "Judicial precedents are not separately indexed in this corpus.",
            "plain_summary": "Article 21 protects life and personal liberty.",
        }
    ) + "\n```"

    service_json = LegalRAGService(
        retriever=retriever,
        llm_provider=MockLLMProvider(content=fenced_json),
    )
    res_json = service_json.answer_question(
        "Explain Article 21",
        k=4,
        structured_constitution=True,
    )
    assert res_json.educational_sections is not None
    assert res_json.educational_sections["heading"] == "Understanding Article 21"
    assert "**" not in res_json.educational_sections["introduction"]
    assert len(res_json.educational_sections["protections"]) == 2
    assert res_json.educational_sections["protections"][0]["title"] == "Right to Life"
    assert res_json.answer == "Article 21 protects life and personal liberty."
    assert res_json.verbatim_excerpts[0]["part_number"] == "III"
    assert res_json.verbatim_excerpts[0]["part_title"] == "FUNDAMENTAL RIGHTS"
    assert res_json.verbatim_excerpts[0]["source"]

    # Plain prose fallback strips literal Markdown and sets educational_sections=None
    service_prose = LegalRAGService(
        retriever=retriever,
        llm_provider=MockLLMProvider(
            content="### Understanding Article 21\n- **Article 21** protects life and liberty."
        ),
    )
    res_prose = service_prose.answer_question(
        "Explain Article 21",
        k=4,
        structured_constitution=True,
    )
    assert res_prose.educational_sections is None
    assert "###" not in res_prose.answer
    assert "**" not in res_prose.answer
    assert "Article 21 protects life and liberty." in res_prose.answer


def test_phase8_retrieval_precision_gate_and_scenarios_a_to_e(
    offline_retriever: ConstitutionV2Retriever,
) -> None:
    # A. Police refuse to register an FIR + BNSS remedies + Magistrate escalation -> abstain cleanly
    mock_llm_fir = MockLLMProvider(content="Should not be invoked when relevance gate abstains.")
    service_fir = LegalRAGService(retriever=offline_retriever, llm_provider=mock_llm_fir)
    fir_query = (
        "A citizen reports theft to the police, but the police refuse to register an FIR. "
        "What are my constitutional rights, BNSS remedies, escalation to senior police officers, "
        "and approaching a Magistrate?"
    )
    res_a = service_fir.answer_question(fir_query, k=5)
    assert res_a.has_sufficient_context is False
    assert res_a.citations == []
    assert res_a.relevant_articles == []
    assert res_a.verbatim_excerpts == []
    assert len(mock_llm_fir.calls) == 0
    assert res_a.retrieval_metadata["relevance_gate_applied"] is True
    assert res_a.retrieval_metadata["primary_relevant_count"] == 0
    assert res_a.retrieval_metadata["gated_out_candidate_count"] >= 1
    assert any("BNSS" in d for d in res_a.retrieval_metadata["missing_statutory_domains"])
    assert "insufficient" in res_a.answer.lower()
    assert "bnss" in res_a.answer.lower()
    assert "article 60" not in res_a.answer.lower()
    assert "article 159" not in res_a.answer.lower()
    assert any("not indexed" in lim.lower() for lim in res_a.limitations)

    # Also test short oath-bait variant containing 'protect', 'law', 'officer', 'police'
    res_a_short = offline_retriever.retrieve(
        "police officer refuse register FIR protect defend law",
        k=5,
    )
    assert res_a_short.hits == []
    rejected_arts = {c.get("article_number") for c in res_a_short.low_relevance_candidates}
    assert "60" in rejected_arts or "159" in rejected_arts

    # B. Municipal authorities demolish a house -> property (300A) & equality (14) + life (21)
    mock_llm_demo = MockLLMProvider(content="Grounded demolition constitutional guidance.")
    service_demo = LegalRAGService(retriever=offline_retriever, llm_provider=mock_llm_demo)
    res_b = service_demo.answer_question(
        "Municipal authorities demolish a house without notice or compensation.",
        k=5,
    )
    assert res_b.has_sufficient_context is True
    rel_b = {a.get("article_number") for a in res_b.relevant_articles}
    assert "300A" in rel_b
    assert "14" in rel_b
    assert not (rel_b & {"60", "159"})
    assert all(a.get("schedule_number") != "III" for a in res_b.relevant_articles)

    # C. Explicit Article 21 -> preserves 21 cleanly without language/oath pollution
    res_c = service_demo.answer_question("Explain Article 21 in simple language.", k=5)
    rel_c = {a.get("article_number") for a in res_c.relevant_articles}
    assert "21" in rel_c
    assert not (rel_c & {"60", "159", "343", "344", "345", "346", "347", "348", "349", "394A"})

    # D. Explicit Article 300A -> preserves 300A right to property
    res_d = service_demo.answer_question("Explain Article 300A right to property.", k=5)
    assert res_d.has_sufficient_context is True
    assert res_d.relevant_articles[0].get("article_number") == "300A"

    # E. Presidential oath under Article 60 -> intentionally retrieves Article 60 when asked
    res_e = service_demo.answer_question("Explain the presidential oath under Article 60.", k=5)
    assert res_e.has_sufficient_context is True
    assert res_e.relevant_articles[0].get("article_number") == "60"

