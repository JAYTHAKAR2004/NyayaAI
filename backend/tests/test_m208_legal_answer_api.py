"""M2-08 API tests for POST /api/v1/retrieval/answer (auth, RBAC, rate limit, safety, schema)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.jwt import create_access_token
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import RateLimitMiddleware, create_app
import app.models  # noqa: F401
from app.models.conversation import Conversation
from app.models.user import User
from app.rag.generation import (
    GroundedLegalAnswerOrchestrator,
    LEGAL_DISCLAIMER,
    LLMResponse,
)
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine


class _FakeLLM:
    provider = "fake"
    model_name = "fake-api-v1"

    def __init__(self, content: str = "", *, raise_exc: Exception | None = None):
        self._content = content
        self._raise_exc = raise_exc
        self.calls: list[dict[str, str]] = []

    def generate(self, *, system_prompt: str, user_prompt: str, temperature: float | None = None) -> LLMResponse:
        self.calls.append({"system_prompt": system_prompt, "user_prompt": user_prompt})
        if self._raise_exc is not None:
            raise self._raise_exc
        return LLMResponse(content=self._content, provider=self.provider, model_name=self.model_name)


def _setup_app(tmp_path: Path, *, rate_limit_per_min: int = 30, enable_rate_limit: bool = False, llm: _FakeLLM | None = None, engine: UnifiedHybridRAGEngine | None = None):
    db_path = tmp_path / f"m208_{uuid.uuid4().hex[:8]}.db"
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
            JWT_SECRET_KEY="test-m208-api-secret",
            DATABASE_URL="sqlite:///:memory:",
            RATE_LIMIT_BACKEND="memory",
        )
    )
    # Enable middleware explicitly only when testing 429 behavior in ENVIRONMENT="test".
    if enable_rate_limit:
        for mw in app.user_middleware:
            if mw.cls is RateLimitMiddleware:
                mw.kwargs["requests_per_minute"] = rate_limit_per_min
                mw.kwargs["enabled"] = True
        app.middleware_stack = app.build_middleware_stack()

    rag_engine = engine or UnifiedHybridRAGEngine(
        constitution_retriever=ConstitutionV2Retriever(),
        bns_retriever=BNSRetriever(),
    )
    active_llm = llm or _FakeLLM("{}")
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
            full_name="User One",
            email=f"u1-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=hash_password("StrongPass123!"),
            role="user",
            is_active=True,
        )
        u2 = User(
            full_name="User Two",
            email=f"u2-{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=hash_password("StrongPass123!"),
            role="user",
            is_active=True,
        )
        db.add_all([u1, u2])
        db.commit()
        db.refresh(u1)
        db.refresh(u2)
        conv_u1 = Conversation(user_id=u1.id, module="constitution", title="U1 Chat", language="en")
        conv_u2 = Conversation(user_id=u2.id, module="constitution", title="U2 Chat", language="en")
        db.add_all([conv_u1, conv_u2])
        db.commit()
        db.refresh(conv_u1)
        db.refresh(conv_u2)
        tok1 = create_access_token(str(u1.id), token_version=u1.token_version)
        tok2 = create_access_token(str(u2.id), token_version=u2.token_version)
        ids = {"u1": str(u1.id), "u2": str(u2.id), "conv_u1": str(conv_u1.id), "conv_u2": str(conv_u2.id), "tok1": tok1, "tok2": tok2}

    return app, db_engine, active_llm, ids


def test_constitution_and_bns_grounded_answers_schema_and_logging(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    const_art21_id = "const_v2_e3062f6f1011bdc6ea1a8db5"
    bns_103_id = "bns_2023_s103_c00_4be2cdee723d88ba"

    # 1. Constitution grounded question
    const_llm = _FakeLLM(json.dumps({
        "explanation": "Article 21 protects life and personal liberty.",
        "claims": [{
            "statement": "No person may be deprived of life or personal liberty except by procedure established by law (Article 21).",
            "cited_chunk_ids": [const_art21_id],
            "cited_articles": ["21"],
            "cited_sections": [],
        }],
        "insufficient_evidence": False,
    }))
    app, db_engine, _, ids = _setup_app(tmp_path, llm=const_llm)
    try:
        headers = {"Authorization": f"Bearer {ids['tok1']}", "X-Correlation-ID": "corr-m208-const"}
        # Earlier Alembic migration tests invoke fileConfig(), which may set logger.disabled=True.
        retrieval_logger = logging.getLogger("app.api.v1.endpoints.retrieval")
        was_disabled = retrieval_logger.disabled
        retrieval_logger.disabled = False
        try:
            with caplog.at_level(logging.INFO, logger="app.api.v1.endpoints.retrieval"):
                with TestClient(app) as client:
                    r = client.post(
                        "/api/v1/retrieval/answer",
                        headers=headers,
                        json={
                            "question": "What does Article 21 protect?",
                            "filters": {"document_type": "constitution"},
                            "conversation_id": ids["conv_u1"],
                        },
                    )
        finally:
            retrieval_logger.disabled = was_disabled
        assert r.status_code == 200
        assert r.headers.get("X-Correlation-ID") == "corr-m208-const"
        body = r.json()
        assert body["query_id"] == "corr-m208-const"
        assert body["status"] == "grounded"
        assert body["abstained"] is False
        assert body["disclaimer"] == LEGAL_DISCLAIMER
        assert body["citation_validation"]["is_valid"] is True
        assert body["verified_citations"][0]["chunk_id"] == const_art21_id
        assert body["verbatim_sources"][0]["source_reference"] == "constitution.pdf"
        assert len(const_llm.calls) == 1

        # Observability log contains required safe fields and NEVER leaks tokens/question text.
        logs = [rec for rec in caplog.records if rec.getMessage() == "Unified legal answer completed"]
        assert len(logs) == 1
        rec = logs[0]
        assert rec.query_id == "corr-m208-const"
        assert rec.user_id == ids["u1"]
        assert rec.retrieval_ms >= 0.0 and rec.generation_ms >= 0.0 and rec.total_ms >= 0.0
        assert rec.citation_valid is True
        assert ids["tok1"] not in rec.getMessage()
        assert "What does Article 21 protect?" not in rec.getMessage()

        # 2. BNS grounded question
        bns_llm = _FakeLLM(json.dumps({
            "explanation": "Section 103 specifies punishment for murder under BNS 2023.",
            "claims": [{
                "statement": "Murder carries death or life imprisonment under Section 103.",
                "cited_chunk_ids": [bns_103_id],
                "cited_articles": [],
                "cited_sections": ["103"],
            }],
            "insufficient_evidence": False,
        }))
        app.state.grounded_answer_orchestrator = GroundedLegalAnswerOrchestrator(
            retrieval_engine=app.state.hybrid_rag_engine,
            llm_provider=bns_llm,
        )
        with TestClient(app) as client:
            rb = client.post(
                "/api/v1/retrieval/answer",
                headers={"Authorization": f"Bearer {ids['tok1']}"},
                json={"question": "Section 103 BNS punishment for murder", "filters": {"document_type": "bns"}},
            )
        assert rb.status_code == 200
        bb = rb.json()
        assert bb["status"] == "grounded"
        assert bb["verified_citations"][0]["chunk_id"] == bns_103_id
        assert bb["verified_citations"][0]["corpus"] == "bns"
        assert bb["query_id"]  # auto-generated request ID
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def test_auth_ownership_validation_and_ipc_abstention(tmp_path: Path):
    llm = _FakeLLM(raise_exc=AssertionError("LLM must NOT be invoked on invalid/auth/IPC requests"))
    app, db_engine, _, ids = _setup_app(tmp_path, llm=llm)
    try:
        with TestClient(app) as client:
            # 3. Unauthenticated -> 401
            assert client.post("/api/v1/retrieval/answer", json={"question": "Article 21"}).status_code == 401

            headers = {"Authorization": f"Bearer {ids['tok1']}"}

            # 4. Invalid questions -> 422
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": ""}).status_code == 422
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "   "}).status_code == 422
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "x" * 1001}).status_code == 422

            # 5. Invalid filters / client-supplied citations -> 422
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "Art 21", "filters": {"unknown": "x"}}).status_code == 422
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "Art 21", "verified_citations": []}).status_code == 422
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "Art 21", "conversation_id": "not-a-uuid"}).status_code == 422

            # 14. Conversation ownership -> 404 missing, 403 cross-user
            assert client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "Article 21", "conversation_id": str(uuid.uuid4())},
            ).status_code == 404
            assert client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "Article 21", "conversation_id": ids["conv_u2"]},
            ).status_code == 403

            # 6 & 7. IPC missing-source abstention with ZERO LLM calls
            ripc = client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "Section 302 IPC punishment"},
            )
            assert ripc.status_code == 200
            bipc = ripc.json()
            assert bipc["status"] == "abstained"
            assert bipc["abstained"] is True
            assert bipc["abstention_reason"] == "ipc_source_unavailable"
            assert any("SOURCE NOT AVAILABLE" in w for w in bipc["missing_source_warnings"])
            assert bipc["temporal_warnings"]

            ripc_f = client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "murder punishment", "filters": {"document_type": "ipc"}},
            )
            assert ripc_f.status_code == 200
            assert ripc_f.json()["abstention_reason"] == "ipc_source_unavailable"
            assert llm.calls == []
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def test_citation_validation_provider_failure_and_unavailable_retrieval(tmp_path: Path):
    # 8. Fabricated citation rejected by API layer
    bad_cite_llm = _FakeLLM(json.dumps({
        "explanation": "Article 999 governs this.",
        "claims": [{
            "statement": "Under Article 999.",
            "cited_chunk_ids": ["FAKE_ID"],
            "cited_articles": ["999"],
            "cited_sections": [],
        }],
        "insufficient_evidence": False,
    }))
    app, db_engine, _, ids = _setup_app(tmp_path, llm=bad_cite_llm)
    try:
        headers = {"Authorization": f"Bearer {ids['tok1']}"}
        with TestClient(app) as client:
            r_val = client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "What does Article 21 protect?", "filters": {"document_type": "constitution"}},
            )
            assert r_val.status_code == 200
            bv = r_val.json()
            assert bv["status"] == "validation_failed"
            assert bv["citation_validation"]["is_valid"] is False
            assert bv["verbatim_sources"]

            # 10. Provider failure sanitized (no API key leaked)
            app.state.grounded_answer_orchestrator = GroundedLegalAnswerOrchestrator(
                retrieval_engine=app.state.hybrid_rag_engine,
                llm_provider=_FakeLLM(raise_exc=RuntimeError("boom key=AIzaSecretLeak999999999")),
            )
            r_err = client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "What does Article 21 protect?", "filters": {"document_type": "constitution"}},
            )
            assert r_err.status_code == 200
            assert r_err.json()["status"] == "provider_error"
            assert "AIzaSecretLeak999999999" not in r_err.text

            # 11. Unavailable retrieval engine -> 503
            empty_engine = UnifiedHybridRAGEngine()
            app.state.hybrid_rag_engine = empty_engine
            app.state.grounded_answer_orchestrator = GroundedLegalAnswerOrchestrator(
                retrieval_engine=empty_engine,
                llm_provider=_FakeLLM("{}"),
            )
            r_down = client.post(
                "/api/v1/retrieval/answer",
                headers=headers,
                json={"question": "Article 21"},
            )
            assert r_down.status_code == 503
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()


def test_rate_limit_enforced_with_429(tmp_path: Path):
    app, db_engine, _, ids = _setup_app(tmp_path, rate_limit_per_min=2, enable_rate_limit=True)
    try:
        headers = {"Authorization": f"Bearer {ids['tok1']}"}
        with TestClient(app) as client:
            # First 2 IPC abstention requests pass (0 LLM calls, rate limit still enforced).
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "Section 302 IPC"}).status_code == 200
            assert client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "Section 302 IPC"}).status_code == 200
            # 3rd request hits 429!
            r3 = client.post("/api/v1/retrieval/answer", headers=headers, json={"question": "Section 302 IPC"})
            assert r3.status_code == 429
            assert "redis" not in r3.text.lower()
    finally:
        app.dependency_overrides.clear()
        db_engine.dispose()
