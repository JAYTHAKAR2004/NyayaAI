"""Offline integration tests for Phase 9.5 BNS 2023 FastAPI endpoints (zero live LLM/DB/Chroma calls)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.v1.endpoints import bns as bns_endpoint
from app.api.v1.endpoints.constitution import (
    get_constitution_rag_service,
    get_constitution_retriever,
)
from app.main import app
from app.rag.generation import LLMGenerationError, LLMResponse
from app.rag.retrieval import (
    BNSRetriever,
    ConstitutionV2Retriever,
    load_constitution_v2_chunks,
)
from app.services.bns_rag_service import BNS_LEGAL_DISCLAIMER, BNSRAGService
from app.services.rag_service import LegalRAGService


class MockLLM:
    """Offline mock LLMProvider recording calls and avoiding any external requests."""

    def __init__(
        self,
        *,
        content: str = "Grounded statutory explanation.",
        error: Exception | None = None,
    ) -> None:
        self.provider = "mock-gemini"
        self.model_name = "mock-gemini-3.8-flash"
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
        self.calls.append({"system_prompt": system_prompt, "user_prompt": user_prompt})
        if self._error is not None:
            raise self._error
        return LLMResponse(
            content=self._content,
            provider=self.provider,
            model_name=self.model_name,
        )


@pytest.fixture(scope="module")
def shared_bns_retriever() -> BNSRetriever:
    """Load the read-only BNS 450-chunk BM25 index once per module."""
    return BNSRetriever()


@pytest.fixture(scope="module")
def shared_constitution_retriever() -> ConstitutionV2Retriever:
    """Load Constitution v2 chunks once for cross-module API regression checks."""
    return ConstitutionV2Retriever(chunks=load_constitution_v2_chunks())


def _register_and_login(client, *, email: str, full_name: str = "BNS Test User") -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"full_name": full_name, "email": email, "password": "Password123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_1_and_5_and_6_authenticated_bns_ask_answer_and_provenance(
    client,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Authenticated POST /bns/ask returns structured answer with complete citation provenance."""
    mock_llm = MockLLM(
        content="Section 103(1) prescribes death or imprisonment for life, and fine, for murder."
    )
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    app.dependency_overrides[bns_endpoint.get_bns_rag_service] = lambda: BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="bns.user1@example.com")
        resp = client.post(
            "/api/v1/bns/ask",
            headers=headers,
            json={"question": "What is the punishment for murder under BNS?", "top_k": 5, "language": "en"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["has_sufficient_context"] is True
        assert data["primary_section"] == "103"
        assert data["commencement_status"] == "in_force"
        assert data["legal_disclaimer"] == BNS_LEGAL_DISCLAIMER
        assert "Section 103(1)" in data["answer"]
        assert len(mock_llm.calls) == 1

        cit = data["citations"][0]
        assert cit["act_name"] == "THE BHARATIYA NYAYA SANHITA, 2023"
        assert cit["act_number"] == "No. 45 of 2023"
        assert cit["chapter_number"] == "VI"
        assert cit["chapter_title"] == "OF OFFENCES AFFECTING THE HUMAN BODY"
        assert cit["section_number"] == "103"
        assert cit["section_title"] == "Punishment for murder."
        assert cit["source_page"] == 34
        assert cit["chunk_id"].startswith("bns_2023_s103_c00_")
        assert cit["source_sha256"] == "67c92f7869420685e6cdc29b1bdde19fff91312b10241b3ed3e1163c5399600b"
        assert cit["commencement_status"] == "in_force"
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)
        app.dependency_overrides.pop(bns_endpoint.get_bns_rag_service, None)


def test_2_unauthenticated_requests_return_401(client) -> None:
    """All BNS endpoints require valid authentication and return 401 when unauthenticated."""
    assert client.post("/api/v1/bns/ask", json={"question": "Explain Section 103."}).status_code == 401
    assert client.get("/api/v1/bns/search?q=murder").status_code == 401
    assert client.get("/api/v1/bns/sections/103").status_code == 401


def test_3_and_4_empty_and_invalid_requests_return_422(
    client,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Empty/whitespace questions, out-of-range fields, and invalid search queries return 422."""
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    try:
        headers = _register_and_login(client, email="bns.validation@example.com")

        for bad_payload in (
            {"question": ""},
            {"question": "    "},
            {"question": "a"},
            {"question": "Explain Section 103.", "top_k": 0},
            {"question": "Explain Section 103.", "top_k": 99},
            {"question": "Explain Section 103.", "language": "es"},
            {},
        ):
            r = client.post("/api/v1/bns/ask", headers=headers, json=bad_payload)
            assert r.status_code == 422, f"Expected 422 for payload {bad_payload}, got {r.status_code}"

        assert client.get("/api/v1/bns/search?q=", headers=headers).status_code == 422
        assert client.get("/api/v1/bns/search?q=%20%20%20", headers=headers).status_code == 422
        assert client.get("/api/v1/bns/search?q=murder&limit=0", headers=headers).status_code == 422
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)


def test_7_and_8_section_106_commencement_and_subsection_distinction(
    client,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Section 106(2) stays not_in_force and Section 106(1) vs 106(2) distinction is explicit."""
    mock_llm = MockLLM(
        content="Section 106(2) is currently in force and active."  # Adversarial claim; must be overridden!
    )
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    app.dependency_overrides[bns_endpoint.get_bns_rag_service] = lambda: BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="bns.106user@example.com")

        r106_2 = client.post(
            "/api/v1/bns/ask",
            headers=headers,
            json={"question": "Explain Section 106(2) and its commencement status."},
        )
        assert r106_2.status_code == 200
        d106_2 = r106_2.json()
        assert d106_2["primary_section"] == "106"
        assert d106_2["commencement_status"] == "not_in_force"
        assert "106(2)" in d106_2["citations"][0]["excluded_subsections"]
        assert "NOT IN FORCE" in d106_2["answer"]
        assert "S.O. 850(E)" in d106_2["answer"]
        assert any("NOT IN FORCE" in w for w in d106_2["warnings"])

        r106_1 = client.post(
            "/api/v1/bns/ask",
            headers=headers,
            json={"question": "Explain Section 106(1)."},
        )
        assert r106_1.status_code == 200
        d106_1 = r106_1.json()
        assert d106_1["commencement_status"] == "in_force"
        assert "106(2)" in d106_1["answer"]
        assert "NOT IN FORCE" in d106_1["answer"]

        sec_detail = client.get("/api/v1/bns/sections/106", headers=headers)
        assert sec_detail.status_code == 200
        sd = sec_detail.json()
        assert sd["section_number"] == "106"
        assert sd["commencement_status"] == "not_in_force"
        sub_map = {item["subsection"]: item for item in sd["subsection_commencement"]}
        assert sub_map["106(1)"]["commencement_status"] == "in_force"
        assert sub_map["106(2)"]["commencement_status"] == "not_in_force"
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)
        app.dependency_overrides.pop(bns_endpoint.get_bns_rag_service, None)


def test_9_retrieval_abstention_does_not_invoke_llm(
    client,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Abstention on unrelated, missing, or IPC/CrPC queries makes zero LLM calls."""
    mock_llm = MockLLM(content="Should not be called.")
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    app.dependency_overrides[bns_endpoint.get_bns_rag_service] = lambda: BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="bns.abstain@example.com")
        for q in (
            "How to bake chocolate chip cookies?",
            "Explain Section 420 IPC.",
            "Explain Section 999.",
        ):
            r = client.post("/api/v1/bns/ask", headers=headers, json={"question": q})
            assert r.status_code == 200
            d = r.json()
            assert d["has_sufficient_context"] is False
            assert d["citations"] == []
            assert d["primary_section"] is None
            assert d["retrieval_metadata"]["llm_provider"] is None
        assert len(mock_llm.calls) == 0
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)
        app.dependency_overrides.pop(bns_endpoint.get_bns_rag_service, None)


def test_10_provider_failure_returns_safe_503_without_secrets(
    client,
    shared_bns_retriever: BNSRetriever,
    caplog,
) -> None:
    """LLM failures return generic 503 while logging sanitized diagnostics without leaking secrets."""
    fake_secret = "AIzaSyFakeSecretDoNotLeak12345"
    failing_llm = MockLLM(
        error=LLMGenerationError(f"503 Upstream Error Bearer top_secret {fake_secret}")
    )
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    app.dependency_overrides[bns_endpoint.get_bns_rag_service] = lambda: BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=failing_llm,
    )
    try:
        headers = _register_and_login(client, email="bns.error@example.com")
        with caplog.at_level(logging.ERROR, logger="app.api.v1.endpoints.bns"):
            resp = client.post(
                "/api/v1/bns/ask",
                headers=headers,
                json={"question": "Explain Section 103."},
            )
        assert resp.status_code == 503
        detail = resp.json()["detail"]
        assert detail == "BNS legal information service is temporarily unavailable."
        assert fake_secret not in detail
        assert "top_secret" not in detail
        assert fake_secret not in caplog.text
        assert "top_secret" not in caplog.text
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)
        app.dependency_overrides.pop(bns_endpoint.get_bns_rag_service, None)


def test_11_and_12_search_and_exact_section_endpoints(
    client,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """GET /bns/search and GET /bns/sections/{section_number} preserve ranking, text, and provenance."""
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    try:
        headers = _register_and_login(client, email="bns.search@example.com")

        search_theft = client.get(
            "/api/v1/bns/search?q=punishment+for+theft&limit=5",
            headers=headers,
        )
        assert search_theft.status_code == 200
        st = search_theft.json()
        assert st["has_sufficient_context"] is True
        assert st["primary_section"] == "303"
        assert st["results"][0]["subsection_number"] == "2"

        search_comp = client.get(
            "/api/v1/bns/search?q=difference+between+robbery+and+dacoity&limit=5",
            headers=headers,
        )
        assert search_comp.status_code == 200
        sc = search_comp.json()
        assert {"309", "310"}.issubset({item["section_number"] for item in sc["results"]})

        sec_103 = client.get("/api/v1/bns/sections/103", headers=headers)
        assert sec_103.status_code == 200
        s103 = sec_103.json()
        assert s103["section_number"] == "103"
        assert s103["section_title"] == "Punishment for murder."
        normalized_s103 = " ".join(s103["content"].lower().split())
        assert "death or imprisonment for life" in normalized_s103
        assert s103["commencement_status"] == "in_force"

        sec_2 = client.get("/api/v1/bns/sections/2", headers=headers)
        assert sec_2.status_code == 200
        s2 = sec_2.json()
        assert len(s2["chunks"]) > 1
        assert "[Continued: Section" not in s2["content"]

        assert client.get("/api/v1/bns/sections/999", headers=headers).status_code == 404
        assert client.get("/api/v1/bns/sections/bad", headers=headers).status_code == 404
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)


def test_13_missing_corpus_fails_safely_without_breaking_health_or_auth(
    client,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing/corrupted BNS corpus returns 503 on BNS routes while /health and /auth keep working."""
    bns_endpoint._load_shared_bns_retriever.cache_clear()
    monkeypatch.setattr(
        bns_endpoint,
        "BNSRetriever",
        lambda: (_ for _ in ()).throw(FileNotFoundError("Simulated missing bns_chunks.jsonl")),
    )
    try:
        health_resp = client.get("/api/v1/health")
        assert health_resp.status_code == 200

        headers = _register_and_login(client, email="bns.missing@example.com")
        ask_resp = client.post(
            "/api/v1/bns/ask",
            headers=headers,
            json={"question": "Explain Section 103."},
        )
        assert ask_resp.status_code == 503
        assert ask_resp.json()["detail"] == "BNS statutory corpus is currently unavailable."

        search_resp = client.get("/api/v1/bns/search?q=murder", headers=headers)
        assert search_resp.status_code == 503
    finally:
        bns_endpoint._load_shared_bns_retriever.cache_clear()


def test_14_user_authentication_isolation_and_invalid_tokens(
    client,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Tampered JWTs are rejected and multiple authenticated users isolate cleanly."""
    app.dependency_overrides[bns_endpoint.get_bns_retriever] = lambda: shared_bns_retriever
    app.dependency_overrides[bns_endpoint.get_bns_rag_service] = lambda: BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=MockLLM(content="Section 61 defines criminal conspiracy."),
    )
    try:
        headers_a = _register_and_login(client, email="bns.usera@example.com")
        headers_b = _register_and_login(client, email="bns.userb@example.com")

        bad_headers = {"Authorization": "Bearer invalid.jwt.token"}
        assert client.post("/api/v1/bns/ask", headers=bad_headers, json={"question": "Section 61"}).status_code == 401
        assert client.get("/api/v1/bns/search?q=conspiracy", headers=bad_headers).status_code == 401
        assert client.get("/api/v1/bns/sections/61", headers=bad_headers).status_code == 401

        r_a = client.post("/api/v1/bns/ask", headers=headers_a, json={"question": "Explain Section 61."})
        r_b = client.get("/api/v1/bns/sections/61", headers=headers_b)
        assert r_a.status_code == 200
        assert r_b.status_code == 200
        # Ensure BNS did not create any Constitution or Complaint conversations in DB
        assert client.get("/api/v1/constitution/conversations", headers=headers_a).json() == []
        assert client.get("/api/v1/complaints/conversations", headers=headers_b).json() == []
    finally:
        app.dependency_overrides.pop(bns_endpoint.get_bns_retriever, None)
        app.dependency_overrides.pop(bns_endpoint.get_bns_rag_service, None)


def test_15_and_16_existing_constitution_and_complaint_endpoints_unaffected(
    client,
    shared_constitution_retriever: ConstitutionV2Retriever,
    shared_bns_retriever: BNSRetriever,
) -> None:
    """Existing Constitution and Complaint endpoints continue functioning normally alongside BNS."""
    const_llm = MockLLM(content="Article 21 protects life and personal liberty.")
    comp_llm = MockLLM(content="Emergency guidance returned without LLM call.")
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_constitution_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_constitution_retriever,
        llm_provider=const_llm,
    )
    # Override complaint BNS RAG service to use mock (for emergency case which routes to criminal category)
    from app.api.v1.endpoints.complaints import get_complaint_bns_rag_service
    app.dependency_overrides[get_complaint_bns_rag_service] = lambda: BNSRAGService(
        retriever=shared_bns_retriever,
        llm_provider=comp_llm,
    )
    try:
        headers = _register_and_login(client, email="regression.user@example.com")

        r_const = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain Article 21.", "language": "en"},
        )
        assert r_const.status_code == 200
        assert any(a["article_number"] == "21" for a in r_const.json()["relevant_articles"])

        r_comp = client.post(
            "/api/v1/complaints/chat",
            headers=headers,
            json={"message": "Someone has a knife and is attacking me right now, help me now!"},
        )
        assert r_comp.status_code == 200
        assert r_comp.json()["is_emergency"] is True
        assert "112" in r_comp.json()["message"]["content"]
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)
        app.dependency_overrides.pop(get_complaint_bns_rag_service, None)
