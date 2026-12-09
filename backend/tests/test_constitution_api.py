"""Offline integration tests for Constitution AI Tutor API (zero live Gemini/Chroma calls)."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.v1.endpoints.constitution import (
    get_constitution_rag_service,
    get_constitution_retriever,
)
from app.main import app
from app.rag.generation import LLMGenerationError, LLMResponse
from app.rag.retrieval import ConstitutionV2Retriever, load_constitution_v2_chunks
from app.services.rag_service import LegalRAGService


class MockConstitutionLLM:
    """Offline mock LLMProvider for Constitution API tests."""

    def __init__(
        self,
        *,
        content: str = "Article 21 protects life and personal liberty according to procedure established by law.",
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


def _register_and_login(client, *, email: str, full_name: str = "Citizen User") -> dict[str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": full_name,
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
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_constitution_endpoints_require_authentication(client) -> None:
    assert client.post("/api/v1/constitution/ask", json={"question": "What is Article 21?"}).status_code == 401
    assert client.get("/api/v1/constitution/search?q=Article+21").status_code == 401
    assert client.get("/api/v1/constitution/conversations").status_code == 401
    assert client.get(f"/api/v1/constitution/conversations/{uuid.uuid4()}").status_code == 401


def test_constitution_ask_creates_and_continues_persisted_conversation(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM()
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.user1@example.com")

        # Turn 1: create new conversation
        resp1 = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "What does Article 21 guarantee?", "language": "en"},
        )
        assert resp1.status_code == 200
        data1 = resp1.json()
        conv_id = data1["conversation_id"]
        assert conv_id
        assert data1["message"]["role"] == "assistant"
        assert data1["answer"]["has_sufficient_context"] is True
        assert len(data1["answer"]["verbatim_excerpts"]) >= 1
        assert len(data1["citations"]) >= 1
        assert any(a["article_number"] == "21" for a in data1["relevant_articles"])
        assert data1["source_metadata"]["bm25_corpus_chunks"] == 801
        assert len(data1["limitations"]) >= 1
        assert len(mock_llm.calls) == 1

        # Turn 2: continue existing conversation in Hindi
        resp2 = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={
                "conversation_id": conv_id,
                "question": "Explain Article 14 equality before law",
                "language": "hi",
            },
        )
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert data2["conversation_id"] == conv_id
        assert len(mock_llm.calls) == 2

        # List conversations
        list_resp = client.get("/api/v1/constitution/conversations", headers=headers)
        assert list_resp.status_code == 200
        convs = list_resp.json()
        assert len(convs) == 1
        assert convs[0]["id"] == conv_id
        assert convs[0]["module"] == "constitution"

        # Fetch full conversation detail -> 4 messages (2 user + 2 assistant) with persisted citations
        detail_resp = client.get(f"/api/v1/constitution/conversations/{conv_id}", headers=headers)
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["messages"]) == 4
        assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
        assert len(detail["messages"][1]["citations"]) >= 1
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_ownership_and_not_found_enforcement(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM()
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        alice_headers = _register_and_login(client, email="const.alice@example.com")
        bob_headers = _register_and_login(client, email="const.bob@example.com")

        create_resp = client.post(
            "/api/v1/constitution/ask",
            headers=alice_headers,
            json={"question": "Explain Article 32"},
        )
        assert create_resp.status_code == 200
        alice_conv_id = create_resp.json()["conversation_id"]

        # Bob cannot list, read, or continue Alice's conversation
        assert client.get("/api/v1/constitution/conversations", headers=bob_headers).json() == []
        assert client.get(f"/api/v1/constitution/conversations/{alice_conv_id}", headers=bob_headers).status_code == 403
        assert (
            client.post(
                "/api/v1/constitution/ask",
                headers=bob_headers,
                json={"conversation_id": alice_conv_id, "question": "Follow up"},
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/constitution/conversations/{uuid.uuid4()}", headers=bob_headers).status_code == 404
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_search_empty_retrieval_validation_and_error_handling(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM()
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.search@example.com")

        # Search endpoint
        search_resp = client.get("/api/v1/constitution/search?q=Article+21", headers=headers)
        assert search_resp.status_code == 200
        sdata = search_resp.json()
        assert sdata["total_results"] >= 1
        first = sdata["results"][0]
        assert first["article_number"] == "21"
        assert first["source_id"].startswith("const_v2_")
        assert first["page_metadata"]["source"] == "constitution.pdf"
        assert first["page_metadata"]["pdf_start_page"] > 0

        # Validation errors
        assert client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "a", "language": "en"},
        ).status_code == 422
        assert client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "What is Article 21?", "language": "fr"},
        ).status_code == 422

        # Empty retrieval -> sufficient=False, 0 LLM calls, no invented citations
        empty_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "xyznonexistentconstitutionalterm999", "language": "gu"},
        )
        assert empty_resp.status_code == 200
        edata = empty_resp.json()
        assert edata["answer"]["has_sufficient_context"] is False
        assert edata["citations"] == []
        assert edata["relevant_articles"] == []
        assert len(mock_llm.calls) == 0

        # Upstream LLM error -> safe 503 without leaking secrets
        failing_llm = MockConstitutionLLM(error=LLMGenerationError("upstream rate limit"))
        app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
            retriever=shared_retriever,
            llm_provider=failing_llm,
        )
        err_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "What does Article 21 state?"},
        )
        assert err_resp.status_code == 503
        assert "temporarily unavailable" in err_resp.json()["detail"].lower()
        assert "AIza" not in err_resp.json()["detail"]
        assert "google.genai" not in sys.modules
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_representative_questions_and_article_metadata(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM(content="Grounded constitutional explanation with Article citation.")
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.rep6@example.com")
        expected_cases = [
            ("What is Article 14?", {"14"}),
            ("Explain Article 21 in simple language.", {"21"}),
            ("What does Article 19 protect?", {"19"}),
            (
                "Explain the difference between Fundamental Rights and Directive Principles of State Policy.",
                {"31C", "37", "39"},
            ),
            ("What is Article 32?", {"32"}),
            ("Explain Article 368.", {"368"}),
        ]

        conv_id: str | None = None
        for question, expected_articles in expected_cases:
            payload: dict[str, Any] = {"question": question, "language": "en"}
            if conv_id is not None:
                payload["conversation_id"] = conv_id
            resp = client.post("/api/v1/constitution/ask", headers=headers, json=payload)
            assert resp.status_code == 200, f"Failed on {question}: {resp.text}"
            body = resp.json()
            conv_id = conv_id or body["conversation_id"]
            assert body["conversation_id"] == conv_id
            assert body["answer"]["has_sufficient_context"] is True
            assert len(body["answer"]["verbatim_excerpts"]) >= 1
            assert body["answer"]["text"] != body["answer"]["verbatim_excerpts"][0]["text"]
            returned_articles = {a.get("article_number") for a in body["relevant_articles"]}
            assert returned_articles & expected_articles, (
                f"Expected one of {expected_articles} for '{question}', got {returned_articles}"
            )
            assert all(c["source_id"].startswith("const_v2_") for c in body["citations"])
            assert body["source_metadata"]["bm25_corpus_chunks"] == 801
            assert body["source_metadata"]["vector_coverage"]["enabled"] is False
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_synthetic_article_238_distinguished_from_source_chunks(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM()
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.synth238@example.com")
        resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "What does Article 238 state?", "language": "en"},
        )
        assert resp.status_code == 200
        body = resp.json()
        synth_excerpts = [
            e for e in body["answer"]["verbatim_excerpts"] if e["is_synthetic"] is True
        ]
        source_excerpts = [
            e for e in body["answer"]["verbatim_excerpts"] if e["is_synthetic"] is False
        ]
        assert len(synth_excerpts) == 1
        assert synth_excerpts[0]["article_number"] == "238"
        assert len(source_excerpts) >= 1
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_auth_expiration_tampered_token_and_module_isolation(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    from datetime import datetime, timedelta, timezone
    import jwt as pyjwt
    from app.core.config import settings

    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=MockConstitutionLLM(),
    )
    try:
        headers = _register_and_login(client, email="const.sec@example.com")

        # Expired token -> 401
        expired_token = pyjwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
            },
            settings.JWT_SECRET_KEY,
            algorithm=settings.JWT_ALGORITHM,
        )
        exp_resp = client.get(
            "/api/v1/constitution/conversations",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert exp_resp.status_code == 401
        assert "expired" in exp_resp.json()["detail"].lower()

        # Malformed/tampered token -> 401
        bad_resp = client.get(
            "/api/v1/constitution/search?q=Article+21",
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        )
        assert bad_resp.status_code == 401

        # Cross-module isolation: complaint conversation cannot be accessed via Constitution routes
        comp_resp = client.post(
            "/api/v1/complaints/chat",
            headers=headers,
            json={"message": "My employer withheld wages in Mumbai.", "language": "en"},
        )
        assert comp_resp.status_code == 200
        comp_conv_id = comp_resp.json()["conversation_id"]

        cross_detail = client.get(
            f"/api/v1/constitution/conversations/{comp_conv_id}",
            headers=headers,
        )
        assert cross_detail.status_code == 400

        cross_ask = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"conversation_id": comp_conv_id, "question": "Explain Article 21"},
        )
        assert cross_ask.status_code == 400
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_input_bounds_sqli_safety_and_secret_redaction(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    leaky_llm = MockConstitutionLLM(error=LLMGenerationError("upstream key=AIzaSecretLeak999 failed"))
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=leaky_llm,
    )
    try:
        headers = _register_and_login(client, email="const.bounds@example.com")

        # Search query bounds & SQLi payload safety
        assert client.get("/api/v1/constitution/search", headers=headers).status_code == 422
        assert client.get("/api/v1/constitution/search?q=", headers=headers).status_code == 422
        assert client.get(f"/api/v1/constitution/search?q={'x' * 201}", headers=headers).status_code == 422
        assert client.get("/api/v1/constitution/search?q=Article+21&limit=26", headers=headers).status_code == 422

        ws_resp = client.get("/api/v1/constitution/search?q=%20%20%20", headers=headers)
        assert ws_resp.status_code == 422

        tab_resp = client.get("/api/v1/constitution/search?q=%09%0A", headers=headers)
        assert tab_resp.status_code == 422

        trimmed_ok = client.get("/api/v1/constitution/search?q=%20%20Article%2021%20%20", headers=headers)
        assert trimmed_ok.status_code == 200
        assert trimmed_ok.json()["total_results"] >= 1
        assert trimmed_ok.json()["results"][0]["article_number"] == "21"

        sqli_resp = client.get(
            "/api/v1/constitution/search?q=Article+21';+DROP+TABLE+conversations;--",
            headers=headers,
        )
        assert sqli_resp.status_code == 200
        assert isinstance(sqli_resp.json()["results"], list)

        # Conversation ID malformed UUID -> 422
        assert client.get("/api/v1/constitution/conversations/not-a-uuid", headers=headers).status_code == 422

        # Ask bounds (> 4000 chars) & blank trimmed question
        assert client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "x" * 4001},
        ).status_code == 422
        assert client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "   "},
        ).status_code == 400

        # Error message must not leak upstream API keys, paths, or stack traces
        err_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "What does Article 14 state?"},
        )
        assert err_resp.status_code == 503
        detail = err_resp.json()["detail"]
        assert "AIzaSecretLeak999" not in detail
        assert "Traceback" not in detail
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_ask_atomic_rollback_on_rag_failure_and_db_failure(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    from sqlalchemy import func, select
    from app.db.session import get_db
    from app.models.conversation import Conversation, LegalAssessmentRecord, Message, MessageCitation
    from app.services.conversation_service import ConversationService

    failing_llm = MockConstitutionLLM(error=LLMGenerationError("Gemini unavailable"))
    working_llm = MockConstitutionLLM(content="Grounded retry explanation for Article 21.")
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=failing_llm,
    )
    try:
        headers = _register_and_login(client, email="const.atomic@example.com")

        # 1. Failed brand-new ask must leave ZERO conversations/messages/citations/assessments
        fail_new = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain Article 21", "language": "en"},
        )
        assert fail_new.status_code == 503
        assert client.get("/api/v1/constitution/conversations", headers=headers).json() == []

        db_gen = app.dependency_overrides[get_db]()
        db_check = next(db_gen)
        try:
            assert db_check.scalar(select(func.count(Conversation.id))) == 0
            assert db_check.scalar(select(func.count(Message.id))) == 0
            assert db_check.scalar(select(func.count(MessageCitation.id))) == 0
            assert db_check.scalar(select(func.count(LegalAssessmentRecord.id))) == 0
        finally:
            db_gen.close()

        # 2. Succeed on first turn -> 1 conversation, 2 messages
        app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
            retriever=shared_retriever,
            llm_provider=working_llm,
        )
        ok_turn = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain Article 21", "language": "en"},
        )
        assert ok_turn.status_code == 200
        conv_id = ok_turn.json()["conversation_id"]

        # 3. Failed follow-up on existing conversation must NOT leave an orphaned user message
        app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
            retriever=shared_retriever,
            llm_provider=failing_llm,
        )
        fail_followup = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"conversation_id": conv_id, "question": "What about Article 14?"},
        )
        assert fail_followup.status_code == 503

        detail_after_fail = client.get(
            f"/api/v1/constitution/conversations/{conv_id}",
            headers=headers,
        )
        assert detail_after_fail.status_code == 200
        msgs = detail_after_fail.json()["messages"]
        assert [m["role"] for m in msgs] == ["user", "assistant"]
        assert len(msgs) == 2

        # 4. Simulated DB persistence error inside persist_turn_atomically rolls back completely
        orig_commit = None
        db_gen2 = app.dependency_overrides[get_db]()
        db_err = next(db_gen2)
        try:
            orig_commit = db_err.commit

            def _boom_commit() -> None:
                raise RuntimeError("Simulated commit failure")

            db_err.commit = _boom_commit  # type: ignore[method-assign]
            user_id = uuid.UUID(msgs[0]["id"]) if False else None
            _ = user_id
            from app.models.user import User

            owner = db_err.scalar(select(User).where(User.email == "const.atomic@example.com"))
            assert owner is not None
            with pytest.raises(RuntimeError, match="Simulated commit failure"):
                ConversationService.persist_turn_atomically(
                    db_err,
                    user_id=owner.id,
                    module="constitution",
                    conversation_id=conv_id,
                    user_content="Should roll back completely",
                    assistant_content="Should also roll back completely",
                    language="en",
                )
            db_err.commit = orig_commit  # type: ignore[method-assign]
            assert db_err.scalar(select(func.count(Message.id))) == 2
        finally:
            db_gen2.close()
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_history_replay_restores_excerpts_citations_and_limitations(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM(content="Persisted Article 21 explanation.")
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.replay@example.com")
        ask_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain Article 21", "language": "en"},
        )
        assert ask_resp.status_code == 200
        ask_body = ask_resp.json()
        conv_id = ask_body["conversation_id"]

        detail_resp = client.get(
            f"/api/v1/constitution/conversations/{conv_id}",
            headers=headers,
        )
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert len(detail["messages"]) == 2
        user_msg, assistant_msg = detail["messages"]
        assert user_msg["role"] == "user"
        assert user_msg["answer"] is None

        assert assistant_msg["role"] == "assistant"
        assert assistant_msg["answer"] is not None
        assert assistant_msg["answer"]["text"] == "Persisted Article 21 explanation."
        assert assistant_msg["answer"]["has_sufficient_context"] is True
        assert len(assistant_msg["answer"]["verbatim_excerpts"]) == len(
            ask_body["answer"]["verbatim_excerpts"]
        )
        assert (
            assistant_msg["answer"]["verbatim_excerpts"][0]["text"]
            == ask_body["answer"]["verbatim_excerpts"][0]["text"]
        )
        assert len(assistant_msg["citations"]) == len(ask_body["citations"])
        assert len(assistant_msg["relevant_articles"]) == len(ask_body["relevant_articles"])
        assert assistant_msg["limitations"] == ask_body["limitations"]
        assert assistant_msg["source_metadata"]["bm25_corpus_chunks"] == 801
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_ask_logs_sanitized_diagnostic_on_503_without_leaking_to_client(
    client,
    shared_retriever: ConstitutionV2Retriever,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging

    class _ProviderRateLimitError(RuntimeError):
        pass

    class _ChainedFailingLLM(MockConstitutionLLM):
        def generate(self, *, system_prompt: str, user_prompt: str, temperature: float | None = None) -> LLMResponse:
            _ = (system_prompt, user_prompt, temperature)
            try:
                raise _ProviderRateLimitError(
                    "429 RESOURCE_EXHAUSTED on ?key=AIzaSuperSecretDummyKey123456 "
                    "Authorization: Bearer header.payload.sig "
                    "USER QUESTION: sensitive citizen prompt"
                )
            except _ProviderRateLimitError as root:
                raise LLMGenerationError(f"Gemini generation failed: {root}") from root

    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=_ChainedFailingLLM(),
    )
    try:
        headers = _register_and_login(client, email="const.diag503@example.com")
        with caplog.at_level(logging.ERROR, logger="app.api.v1.endpoints.constitution"):
            resp = client.post(
                "/api/v1/constitution/ask",
                headers=headers,
                json={"question": "Explain Article 21", "language": "en"},
            )

        # Client still receives strictly generic 503 with zero internal error detail
        assert resp.status_code == 503
        body = resp.json()
        assert body["detail"] == "Constitutional answer generation is temporarily unavailable."
        assert "RESOURCE_EXHAUSTED" not in body["detail"]
        assert "AIzaSuperSecretDummyKey123456" not in resp.text

        # Server logs emit root exception class + sanitized error detail without secrets/prompts
        diag_records = [
            rec for rec in caplog.records
            if rec.name == "app.api.v1.endpoints.constitution" and rec.levelno == logging.ERROR
        ]
        assert len(diag_records) == 1
        logged = diag_records[0].getMessage()
        assert "RAGServiceError <- LLMGenerationError <- _ProviderRateLimitError" in logged
        assert "root=_ProviderRateLimitError" in logged
        assert "429 RESOURCE_EXHAUSTED" in logged
        assert "AIzaSuperSecretDummyKey123456" not in logged
        assert "header.payload.sig" not in logged
        assert "sensitive citizen prompt" not in logged
        assert "[PROMPT_OMITTED]" in logged
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_ask_and_history_replay_never_include_block_repr_or_signatures(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    from types import SimpleNamespace
    from app.rag.generation.llm_provider import GeminiLLMProvider

    class _StructuredFakeClient:
        def invoke(self, _messages: Any) -> Any:
            return SimpleNamespace(
                content=[
                    {
                        "type": "text",
                        "text": "Article 21 guarantees life and personal liberty.",
                        "extras": {"signature": "secret_provider_sig_789"},
                    },
                    {
                        "type": "text",
                        "text": "Only procedure established by law may limit this right.",
                        "extras": {"signature": "secret_provider_sig_790"},
                    },
                ],
                response_metadata={"finish_reason": "STOP"},
                usage_metadata={"total_tokens": 55},
            )

    provider = GeminiLLMProvider(api_key="dummy-key-for-api-test")
    provider._clients_by_temp[0.1] = _StructuredFakeClient()

    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=provider,
    )
    try:
        headers = _register_and_login(client, email="const.blocks@example.com")
        ask_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain Article 21 in simple language.", "language": "en"},
        )
        assert ask_resp.status_code == 200
        ask_body = ask_resp.json()
        expected_text = (
            "Article 21 guarantees life and personal liberty.\n\n"
            "Only procedure established by law may limit this right."
        )
        assert ask_body["answer"]["text"] == expected_text
        assert ask_body["message"]["content"] == expected_text
        assert "secret_provider_sig" not in ask_resp.text
        assert "extras" not in ask_resp.text
        assert "[{'type'" not in ask_resp.text
        # Related articles must exclude BM25 noise ("language" -> 343/346/348/394A)
        rel_nums = {a.get("article_number") for a in ask_body["relevant_articles"]}
        assert rel_nums == {"21"}

        # History replay also remains normalized cleanly without signatures or serialized lists
        conv_id = ask_body["conversation_id"]
        detail_resp = client.get(
            f"/api/v1/constitution/conversations/{conv_id}",
            headers=headers,
        )
        assert detail_resp.status_code == 200
        assert "secret_provider_sig" not in detail_resp.text
        assert detail_resp.json()["messages"][1]["answer"]["text"] == expected_text
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_ask_persists_and_replays_structured_educational_payload(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    import json

    structured_payload = json.dumps(
        {
            "heading": "Understanding Article 21",
            "introduction": "Article 21 protects life and personal liberty for every person.",
            "protections": [
                {
                    "title": "Right to Life",
                    "description": "Applies to citizens and non-citizens equally.",
                }
            ],
            "clarification_heading": "What does procedure established by law mean?",
            "clarification_text": "Restrictions must rest on enacted law.",
            "key_takeaway": "Deprivation of life or liberty requires lawful procedure.",
            "legal_context_note": "Court judgments are not indexed in this text corpus.",
            "plain_summary": "Article 21 safeguards life and personal liberty.",
        }
    )
    mock_llm = MockConstitutionLLM(content=structured_payload)
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.edu@example.com")
        ask_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain Article 21", "language": "en"},
        )
        assert ask_resp.status_code == 200
        ask_body = ask_resp.json()
        edu = ask_body["answer"]["educational"]
        assert edu is not None
        assert edu["heading"] == "Understanding Article 21"
        assert edu["protections"][0]["title"] == "Right to Life"
        assert edu["key_takeaway"] == "Deprivation of life or liberty requires lawful procedure."
        assert ask_body["answer"]["verbatim_excerpts"][0]["part_number"] == "III"
        assert ask_body["answer"]["verbatim_excerpts"][0]["part_title"] == "FUNDAMENTAL RIGHTS"

        conv_id = ask_body["conversation_id"]
        detail_resp = client.get(
            f"/api/v1/constitution/conversations/{conv_id}",
            headers=headers,
        )
        assert detail_resp.status_code == 200
        replayed_edu = detail_resp.json()["messages"][1]["answer"]["educational"]
        assert replayed_edu == edu
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)


def test_constitution_api_fir_abstention_and_demolition_and_article60_precision(
    client,
    shared_retriever: ConstitutionV2Retriever,
) -> None:
    mock_llm = MockConstitutionLLM(content="Grounded constitutional analysis.")
    app.dependency_overrides[get_constitution_retriever] = lambda: shared_retriever
    app.dependency_overrides[get_constitution_rag_service] = lambda: LegalRAGService(
        retriever=shared_retriever,
        llm_provider=mock_llm,
    )
    try:
        headers = _register_and_login(client, email="const.phase8@example.com")

        # Scenario A via API: FIR refusal must abstain honestly without Art 60/159/Third Schedule
        fir_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={
                "question": (
                    "A citizen reports theft to the police, but the police refuse to register an FIR. "
                    "What are my constitutional rights, BNSS remedies, escalation to senior police officers, "
                    "and approaching a Magistrate?"
                ),
                "language": "en",
            },
        )
        assert fir_resp.status_code == 200
        fir_body = fir_resp.json()
        assert fir_body["answer"]["has_sufficient_context"] is False
        assert fir_body["citations"] == []
        assert fir_body["relevant_articles"] == []
        assert fir_body["answer"]["verbatim_excerpts"] == []
        assert fir_body["source_metadata"]["primary_relevant_count"] == 0
        assert fir_body["source_metadata"]["gated_out_candidate_count"] >= 1
        assert len(mock_llm.calls) == 0

        # Scenario B via API: Demolition retrieves property & equality provisions
        demo_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={
                "question": "Municipal authorities demolish a house without notice or compensation.",
                "language": "en",
            },
        )
        assert demo_resp.status_code == 200
        demo_body = demo_resp.json()
        assert demo_body["answer"]["has_sufficient_context"] is True
        demo_arts = {a.get("article_number") for a in demo_body["relevant_articles"]}
        assert "300A" in demo_arts
        assert "14" in demo_arts

        # Scenario E via API: Article 60 oath query retrieves Article 60 cleanly
        oath_resp = client.post(
            "/api/v1/constitution/ask",
            headers=headers,
            json={"question": "Explain the presidential oath under Article 60.", "language": "en"},
        )
        assert oath_resp.status_code == 200
        oath_body = oath_resp.json()
        assert oath_body["answer"]["has_sufficient_context"] is True
        assert oath_body["relevant_articles"][0]["article_number"] == "60"
    finally:
        app.dependency_overrides.pop(get_constitution_retriever, None)
        app.dependency_overrides.pop(get_constitution_rag_service, None)
