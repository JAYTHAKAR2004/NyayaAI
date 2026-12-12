"""Offline integration tests for Complaint AI API (zero live Gemini/Chroma calls)."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.v1.endpoints.complaints import (
    get_complaint_constitution_rag_service,
    get_complaint_bns_retriever,
)
from app.main import app
from app.rag.generation import LLMGenerationError, LLMResponse
from app.rag.retrieval import ConstitutionV2Retriever, load_constitution_v2_chunks
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.services.bns_rag_service import BNSRAGService
from app.services.rag_service import LegalRAGService


class MockComplaintLLM:
    """Offline mock LLMProvider for Complaint AI tests."""

    def __init__(
        self,
        *,
        content: str = "Preliminary legal information: you may preserve records and consult a qualified advocate.",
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
def shared_retriever() -> ConstitutionV2Retriever:
    chunks = load_constitution_v2_chunks()
    return ConstitutionV2Retriever(chunks=chunks)


def _register_and_login(client, *, email: str, role: str = "user") -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Complaint User",
            "email": email,
            "password": "Password123!",
        },
    )
    assert reg.status_code == 201
    login = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "Password123!"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_complaint_ai_endpoints_require_authentication(client) -> None:
    assert client.post("/api/v1/complaints/chat", json={"message": "My salary was withheld"}).status_code == 401
    assert client.get("/api/v1/complaints/conversations").status_code == 401
    assert client.get(f"/api/v1/complaints/conversations/{uuid.uuid4()}").status_code == 401


def test_complaint_chat_creates_continues_persists_and_discloses_limitations(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockComplaintLLM()
    # Override both Constitution and BNS dependencies
    # Employment & Labour uses Constitution retriever (not in _CRIMINAL_CATEGORIES)
    app.dependency_overrides[get_complaint_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    # Provide a mock BNS retriever that won't be used for this category
    class MockBNSRetriever:
        def retrieve(self, query: str, top_k: int = 5):
            from app.rag.retrieval.bns_retriever import BNSRetrievalResult, BNSChunkHit
            return BNSRetrievalResult(
                query=query,
                results=[],
                has_sufficient_context=False,
                primary_section=None,
                related_sections=[],
                retrieval_method="bns_offline_bm25_abstained",
                relevance_score=0.0,
                commencement_status="status_unverified",
                warnings=["Mock BNS retriever not used for this category"],
                abstention_reason="insufficient_bns_relevance",
                corpus_chunk_count=0,
            )
    app.dependency_overrides[get_complaint_bns_retriever] = lambda: MockBNSRetriever()
    try:
        headers = _register_and_login(client, email="comp.user1@example.com")

        # Turn 1: pre-2024 incident + attachment IDs (must disclose non-OCR and unindexed BNS/IPC)
        resp1 = client.post(
            "/api/v1/complaints/chat",
            headers=headers,
            json={
                "message": "My employer withheld my salary in Mumbai on 2023-11-10 and violated my right to livelihood under Article 21.",
                "language": "en",
                "attachment_ids": ["att-001"],
            },
        )
        assert resp1.status_code == 200
        d1 = resp1.json()
        conv_id = d1["conversation_id"]
        assert d1["is_emergency"] is False
        assert d1["case_information"]["case_category"] == "Employment & Labour"
        assert d1["case_information"]["incident_date"] == "2023-11-10"
        assert "Employer" in d1["case_information"]["parties_involved"]
        assert any("OCR not performed" in item for item in d1["case_information"]["evidence_uploaded"])
        assert "before 1 July 2024" in d1["legal_assessment"]["ipc_bns_temporal_note"]
        assert any("not indexed" in lim.lower() or "not" in lim.lower() for lim in d1["limitations"])
        assert any("ocr" in lim.lower() for lim in d1["limitations"])
        assert len(d1["citations"]) >= 1
        assert "not a substitute" in d1["legal_assessment"]["disclaimer"].lower()

        # Turn 2: continue same conversation
        resp2 = client.post(
            "/api/v1/complaints/chat",
            headers=headers,
            json={
                "conversation_id": conv_id,
                "message": "What constitutional remedies exist under Article 32?",
                "language": "hi",
            },
        )
        assert resp2.status_code == 200
        d2 = resp2.json()
        assert d2["conversation_id"] == conv_id
        assert len(d2["case_information"]["extracted_facts"]) == 2

        # List & Detail verification
        list_resp = client.get("/api/v1/complaints/conversations", headers=headers)
        assert list_resp.status_code == 200
        convs = list_resp.json()
        assert len(convs) == 1
        assert convs[0]["id"] == conv_id
        assert convs[0]["module"] == "complaint"

        detail_resp = client.get(f"/api/v1/complaints/conversations/{conv_id}", headers=headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["messages"]) == 4
        assert detail["case_information"]["case_category"] == "Employment & Labour"
        assert len(detail["messages"][1]["citations"]) >= 1
    finally:
        app.dependency_overrides.pop(get_complaint_constitution_rag_service, None)
        app.dependency_overrides.pop(get_complaint_bns_retriever, None)


def test_complaint_ownership_and_validation_and_error_handling(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockComplaintLLM()
    # Override both Constitution and BNS dependencies
    # Property & Tenancy uses Constitution retriever (not in _CRIMINAL_CATEGORIES)
    app.dependency_overrides[get_complaint_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    class MockBNSRetriever:
        def retrieve(self, query: str, top_k: int = 5):
            from app.rag.retrieval.bns_retriever import BNSRetrievalResult
            return BNSRetrievalResult(
                query=query,
                results=[],
                has_sufficient_context=False,
                primary_section=None,
                related_sections=[],
                retrieval_method="bns_offline_bm25_abstained",
                relevance_score=0.0,
                commencement_status="status_unverified",
                warnings=["Mock BNS retriever not used for this category"],
                abstention_reason="insufficient_bns_relevance",
                corpus_chunk_count=0,
            )
    app.dependency_overrides[get_complaint_bns_retriever] = lambda: MockBNSRetriever()
    try:
        alice_headers = _register_and_login(client, email="comp.alice@example.com")
        bob_headers = _register_and_login(client, email="comp.bob@example.com")

        c_resp = client.post(
            "/api/v1/complaints/chat",
            headers=alice_headers,
            json={"message": "My landlord locked my room in Pune without notice on 2025-02-01."},
        )
        assert c_resp.status_code == 200
        alice_conv_id = c_resp.json()["conversation_id"]
        assert "on/after 1 July 2024" in c_resp.json()["legal_assessment"]["ipc_bns_temporal_note"]

        # Cross-user isolation
        assert client.get("/api/v1/complaints/conversations", headers=bob_headers).json() == []
        assert client.get(f"/api/v1/complaints/conversations/{alice_conv_id}", headers=bob_headers).status_code == 403
        assert (
            client.post(
                "/api/v1/complaints/chat",
                headers=bob_headers,
                json={"conversation_id": alice_conv_id, "message": "Trying to access"},
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/complaints/conversations/{uuid.uuid4()}", headers=bob_headers).status_code == 404

        # Validation
        assert client.post(
            "/api/v1/complaints/chat",
            headers=alice_headers,
            json={"message": "a"},
        ).status_code == 422
        assert client.post(
            "/api/v1/complaints/chat",
            headers=alice_headers,
            json={"message": "Valid length complaint", "language": "es"},
        ).status_code == 422

        # Empty retrieval -> insufficient context, 0 LLM calls
        empty_resp = client.post(
            "/api/v1/complaints/chat",
            headers=alice_headers,
            json={"message": "xyznonexistentstatute98765"},
        )
        assert empty_resp.status_code == 200
        assert empty_resp.json()["legal_assessment"]["has_sufficient_context"] is False
        assert empty_resp.json()["citations"] == []

        # Non-emergency LLM failure -> 503
        failing_llm = MockComplaintLLM(error=LLMGenerationError("gemini timeout"))
        app.dependency_overrides[get_complaint_constitution_rag_service] = lambda: LegalRAGService(
            retriever=shared_retriever,
            llm_provider=failing_llm,
        )
        err_resp = client.post(
            "/api/v1/complaints/chat",
            headers=alice_headers,
            json={"message": "Article 21 personal liberty question"},
        )
        assert err_resp.status_code == 503
        assert "temporarily unavailable" in err_resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_complaint_constitution_rag_service, None)
        app.dependency_overrides.pop(get_complaint_bns_retriever, None)


def test_complaint_rule_based_emergency_112_independent_of_llm(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    # Even when LLM fails completely, rule-based 112 emergency guidance MUST succeed!
    failing_llm = MockComplaintLLM(error=LLMGenerationError("llm down"))
    app.dependency_overrides[get_complaint_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=failing_llm,
    )
    class MockBNSRetriever:
        def retrieve(self, query: str, top_k: int = 5):
            from app.rag.retrieval.bns_retriever import BNSRetrievalResult
            return BNSRetrievalResult(
                query=query,
                results=[],
                has_sufficient_context=False,
                primary_section=None,
                related_sections=[],
                retrieval_method="bns_offline_bm25_abstained",
                relevance_score=0.0,
                commencement_status="status_unverified",
                warnings=["Mock BNS retriever not used for emergency"],
                abstention_reason="insufficient_bns_relevance",
                corpus_chunk_count=0,
            )
    app.dependency_overrides[get_complaint_bns_retriever] = lambda: MockBNSRetriever()
    try:
        headers = _register_and_login(client, email="comp.emerg@example.com")
        resp = client.post(
            "/api/v1/complaints/chat",
            headers=headers,
            json={"message": "Someone has a knife and is attacking me right now, help me now!"},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["is_emergency"] is True
        assert data["message"]["is_emergency"] is True
        assert "112" in data["message"]["content"]
        assert "100" in data["message"]["content"]
        assert data["case_information"]["analysis_status"] == "Emergency Flagged"
        assert "google.genai" not in sys.modules
    finally:
        app.dependency_overrides.pop(get_complaint_constitution_rag_service, None)
        app.dependency_overrides.pop(get_complaint_bns_retriever, None)
