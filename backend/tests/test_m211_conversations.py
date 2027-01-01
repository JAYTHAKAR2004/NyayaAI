"""M2-11 tests: unified persistent conversations API, retrieval integration, ownership & retry safety."""

from __future__ import annotations

import json
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from app.api.v1.endpoints.retrieval import _build_default_engine
from app.core.config import Settings
from app.core.jwt import create_access_token
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
import app.models  # noqa: F401
from app.models.conversation import Conversation, Message, MessageCitation
from app.models.user import User
from app.rag.generation import GroundedLegalAnswerOrchestrator, LLMResponse
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine


class _RecordingFakeLLM:
    provider = "fake"
    model_name = "fake-m211-v1"

    def __init__(self, content: str = "", *, raise_exc: Exception | None = None):
        self.content = content
        self.raise_exc = raise_exc
        self.prompts: list[str] = []

    def generate(self, *, system_prompt: str, user_prompt: str, temperature: float | None = None) -> LLMResponse:
        self.prompts.append(user_prompt)
        if self.raise_exc is not None:
            raise self.raise_exc
        return LLMResponse(content=self.content, provider=self.provider, model_name=self.model_name)


def _setup(tmp_path: Path, llm: _RecordingFakeLLM | None = None):
    db_path = tmp_path / f"m211_{uuid.uuid4().hex[:8]}.db"
    db_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

    @event.listens_for(db_engine, "connect")
    def _fk(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=db_engine)
    SessionLocal = sessionmaker(bind=db_engine, autocommit=False, autoflush=False)

    app = create_app(
        Settings(
            ENVIRONMENT="test",
            JWT_SECRET_KEY="test-m211-secret-key",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="memory",
        )
    )
    rag_engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    active_llm = llm or _RecordingFakeLLM("{}")
    app.state.hybrid_rag_engine = rag_engine
    app.state.grounded_answer_orchestrator = GroundedLegalAnswerOrchestrator(
        retrieval_engine=rag_engine,
        llm_provider=active_llm,
    )

    def _override_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db

    with SessionLocal() as db:
        u1 = User(
            full_name="Alice",
            email=f"alice-{uuid.uuid4().hex[:6]}@example.com",
            hashed_password=hash_password("StrongPass123!"),
            is_active=True,
            role="user",
            token_version=0,
        )
        u2 = User(
            full_name="Bob",
            email=f"bob-{uuid.uuid4().hex[:6]}@example.com",
            hashed_password=hash_password("StrongPass123!"),
            is_active=True,
            role="user",
            token_version=0,
        )
        db.add_all([u1, u2])
        db.commit()
        db.refresh(u1)
        db.refresh(u2)
        h1 = {"Authorization": f"Bearer {create_access_token(str(u1.id), token_version=u1.token_version)}"}
        h2 = {"Authorization": f"Bearer {create_access_token(str(u2.id), token_version=u2.token_version)}"}
        return TestClient(app), SessionLocal, u1.id, u2.id, h1, h2, rag_engine


def test_default_engine_builder_initializes_real_corpora():
    """Regression guard for M2-10 live 500 bug (manifest_path vs source_manifest_path)."""
    _build_default_engine.cache_clear()
    engine = _build_default_engine()
    snap = engine.health_snapshot()
    assert snap["constitution_bm25_loaded"] is True
    assert snap["bns_bm25_loaded"] is True


def test_conversations_crud_ownership_and_validation(tmp_path: Path):
    client, SessionLocal, _u1, _u2, h1, h2, _eng = _setup(tmp_path)

    # Unauthenticated
    assert client.get("/api/v1/conversations").status_code == 401
    # Spoofed user_id rejected (extra="forbid")
    assert client.post(
        "/api/v1/conversations",
        json={"title": "Test", "user_id": str(uuid.uuid4())},
        headers=h1,
    ).status_code == 422
    # Blank title rejected
    assert client.post("/api/v1/conversations", json={"title": "   "}, headers=h1).status_code == 422

    # Create
    r = client.post(
        "/api/v1/conversations",
        json={"title": "Article 21 Study", "module": "assistant", "language": "en"},
        headers=h1,
    )
    assert r.status_code == 201
    cid = r.json()["id"]
    assert r.json()["message_count"] == 0

    # List isolation
    l1 = client.get("/api/v1/conversations?module=assistant", headers=h1)
    assert l1.status_code == 200
    assert l1.json()["total"] == 1
    assert l1.json()["items"][0]["id"] == cid

    l2 = client.get("/api/v1/conversations", headers=h2)
    assert l2.status_code == 200
    assert l2.json()["total"] == 0

    # Cross-user get / patch / delete -> 403
    assert client.get(f"/api/v1/conversations/{cid}", headers=h2).status_code == 403
    assert client.patch(f"/api/v1/conversations/{cid}", json={"title": "Hijacked"}, headers=h2).status_code == 403
    assert client.delete(f"/api/v1/conversations/{cid}", headers=h2).status_code == 403

    # Invalid UUID -> 422; missing UUID -> 404
    assert client.get("/api/v1/conversations/not-a-uuid", headers=h1).status_code == 422
    assert client.get(f"/api/v1/conversations/{uuid.uuid4()}", headers=h1).status_code == 404

    # Rename
    rp = client.patch(f"/api/v1/conversations/{cid}", json={"title": "Fundamental Rights Notes"}, headers=h1)
    assert rp.status_code == 200
    assert rp.json()["title"] == "Fundamental Rights Notes"

    # Delete cascades messages & citations
    assert client.delete(f"/api/v1/conversations/{cid}", headers=h1).status_code == 204
    assert client.get(f"/api/v1/conversations/{cid}", headers=h1).status_code == 404
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Conversation.id))) == 0


def test_retrieval_answer_persistence_idempotency_and_followup_context(tmp_path: Path):
    # Find real Article 21 chunk ID from BM25 engine
    probe_engine = UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    art21 = probe_engine.search("Explain Article 21", filters={"document_type": "constitution"}, top_k=3)
    chunk_id = art21.candidates[0].chunk_id

    llm = _RecordingFakeLLM(
        json.dumps({
            "explanation": "Article 21 protects life and personal liberty.",
            "claims": [
                {
                    "statement": "Deprivation requires procedure established by law.",
                    "cited_chunk_ids": [chunk_id],
                    "cited_articles": ["21"],
                    "cited_sections": [],
                }
            ],
            "insufficient_evidence": False,
        })
    )
    client, SessionLocal, _u1, _u2, h1, h2, _eng = _setup(tmp_path, llm=llm)

    # 1. Auto-create conversation + persist first turn
    r1 = client.post(
        "/api/v1/retrieval/answer",
        json={
            "question": "Explain Article 21",
            "filters": {"document_type": "constitution"},
            "create_conversation": True,
            "client_message_id": "turn-1",
        },
        headers={**h1, "X-Correlation-ID": "m211-t1"},
    )
    assert r1.status_code == 200
    assert r1.headers.get("X-Correlation-ID") == "m211-t1"
    cid = r1.json()["conversation_id"]
    assert cid is not None
    assert r1.json()["status"] == "grounded"

    # 2. Retry same client_message_id -> NO duplicate messages!
    r_dup = client.post(
        "/api/v1/retrieval/answer",
        json={
            "question": "Explain Article 21",
            "filters": {"document_type": "constitution"},
            "conversation_id": cid,
            "client_message_id": "turn-1",
        },
        headers=h1,
    )
    assert r_dup.status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Message.id))) == 2
        assert db.scalar(select(func.count(MessageCitation.id))) == 1

    # 3. Cross-user attempt on that conversation -> 403 WITH X-Correlation-ID
    r_cross = client.post(
        "/api/v1/retrieval/answer",
        json={"question": "Summarize", "conversation_id": cid},
        headers={**h2, "X-Correlation-ID": "m211-cross"},
    )
    assert r_cross.status_code == 403
    assert r_cross.headers.get("X-Correlation-ID") == "m211-cross"

    # 4. Follow-up turn receives owner's prior conversation_history block
    r2 = client.post(
        "/api/v1/retrieval/answer",
        json={
            "question": "What are its key protections under Article 21?",
            "filters": {"document_type": "constitution"},
            "conversation_id": cid,
            "client_message_id": "turn-2",
        },
        headers=h1,
    )
    assert r2.status_code == 200
    assert "<conversation_history trust=\"untrusted_context\">" in llm.prompts[-1]
    assert "Explain Article 21" in llm.prompts[-1]

    # Verify ordering & persisted citations on GET /api/v1/conversations/{id}
    detail = client.get(f"/api/v1/conversations/{cid}", headers=h1)
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert msgs[1]["metadata_json"]["grounded_answer"]["status"] == "grounded"
    assert len(msgs[1]["citations"]) == 1
    assert msgs[1]["citations"][0]["source_id"] == chunk_id


def test_provider_error_does_not_create_conversation_or_persist_bad_turn(tmp_path: Path):
    llm = _RecordingFakeLLM(raise_exc=RuntimeError("simulated provider outage"))
    client, SessionLocal, _u1, _u2, h1, _h2, _eng = _setup(tmp_path, llm=llm)

    r = client.post(
        "/api/v1/retrieval/answer",
        json={
            "question": "Explain Article 21",
            "filters": {"document_type": "constitution"},
            "create_conversation": True,
        },
        headers=h1,
    )
    assert r.status_code == 200
    assert r.json()["status"] == "provider_error"
    assert r.json()["conversation_id"] is None
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Conversation.id))) == 0
        assert db.scalar(select(func.count(Message.id))) == 0


def test_conversations_pagination_empty_untrusted_citations_and_rollback(tmp_path: Path):
    from concurrent.futures import ThreadPoolExecutor
    from app.services.conversation_service import ConversationService, ConversationValidationError

    client, SessionLocal, u1_id, _u2_id, h1, _h2, _eng = _setup(tmp_path)

    # Create 3 empty conversations and verify pagination + empty message list
    created_ids = []
    for i in range(3):
        res = client.post(
            "/api/v1/conversations",
            json={"title": f"Thread {i}", "module": "assistant"},
            headers=h1,
        )
        assert res.status_code == 201
        created_ids.append(res.json()["id"])

    page1 = client.get("/api/v1/conversations?module=assistant&limit=2&offset=0", headers=h1)
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert len(page1.json()["items"]) == 2

    page2 = client.get("/api/v1/conversations?module=assistant&limit=2&offset=2", headers=h1)
    assert page2.status_code == 200
    assert page2.json()["total"] == 3
    assert len(page2.json()["items"]) == 1

    # Empty conversation retrieval
    empty_detail = client.get(f"/api/v1/conversations/{created_ids[0]}", headers=h1)
    assert empty_detail.status_code == 200
    assert empty_detail.json()["messages"] == []
    assert empty_detail.json()["message_count"] == 0

    # Client-provided citations / verbatim_sources rejected (extra="forbid")
    spoof = client.post(
        "/api/v1/retrieval/answer",
        json={
            "question": "Explain Article 21",
            "conversation_id": created_ids[0],
            "citations": [{"chunk_id": "fake"}],
        },
        headers=h1,
    )
    assert spoof.status_code == 422

    # Concurrent IPC abstention turns on same conversation preserve consistent message pairs
    def _post_turn(idx: int):
        return client.post(
            "/api/v1/retrieval/answer",
            json={
                "question": f"IPC Section 302 check {idx}",
                "filters": {"document_type": "ipc"},
                "conversation_id": created_ids[0],
                "client_message_id": f"conc-{idx}",
            },
            headers=h1,
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        r_list = list(pool.map(_post_turn, [1, 2]))
    assert all(r.status_code == 200 for r in r_list)

    detail_after = client.get(f"/api/v1/conversations/{created_ids[0]}", headers=h1)
    assert detail_after.status_code == 200
    assert detail_after.json()["message_count"] == 4
    assert sorted(m["role"] for m in detail_after.json()["messages"]) == ["assistant", "assistant", "user", "user"]

    # Transaction failure rollback inside persist_turn_atomically leaves zero partial rows
    with SessionLocal() as db:
        before_msgs = db.scalar(select(func.count(Message.id)))
        try:
            ConversationService.persist_turn_atomically(
                db,
                user_id=u1_id,
                module="assistant",
                conversation_id=created_ids[1],
                user_content="Should roll back",
                assistant_content="Should roll back too",
                citations=[{"source_id": "", "source": "bad"}],  # missing source_id triggers error after flush
            )
            raise AssertionError("Expected ConversationValidationError")
        except ConversationValidationError:
            pass
        after_msgs = db.scalar(select(func.count(Message.id)))
        assert after_msgs == before_msgs
