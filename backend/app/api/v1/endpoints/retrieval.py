"""Authenticated FastAPI endpoints for M2-05 Hybrid RAG Retrieval Engine.

Endpoints (under ``/api/v1/retrieval``):
- ``POST /search`` — JWT-authenticated hybrid search returning ranked passages,
  traceable citations, scores, and retrieval diagnostics (zero admin ingestion!).
- ``GET /sources`` — JWT-authenticated read-only legal source registry metadata
  (explicitly reports IPC 1860 as ``source_missing``).
- ``GET /health`` — read-only index readiness, versions, and anonymous metrics.
"""

from __future__ import annotations

from functools import lru_cache
import logging
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_retrieval_answer_user_rate_limit, get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.conversation import Conversation
from app.models.user import User
from app.rag.corpus.source_registry import build_default_source_registry
from app.rag.generation.grounded_orchestrator import (
    GroundedAnswerResponse,
    GroundedLegalAnswerOrchestrator,
)
from app.rag.query_processor import LegalQueryProcessor
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.rag.retrieval.unified_hybrid_engine import UnifiedHybridRAGEngine
from app.rag.retrieval.v2_vector_retriever import ChromaV2VectorRetrieverAdapter
from app.schemas.retrieval import (
    CitationOut,
    LegalAnswerRequest,
    LegalSourceOut,
    RetrievalCandidateOut,
    RetrievalDiagnosticsOut,
    RetrievalHealthResponse,
    RetrievalSearchRequest,
    RetrievalSearchResponse,
    RetrievalSourcesResponse,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/retrieval", tags=["Hybrid RAG Retrieval"])


@lru_cache(maxsize=1)
def _build_default_engine() -> UnifiedHybridRAGEngine:
    """Lazily initialize the shared read-only public-corpus retrieval engine."""
    const_ret = None
    bns_ret = None
    try:
        vector_adapter = ChromaV2VectorRetrieverAdapter(
            host=settings.CHROMA_HOST,
            port=settings.CHROMA_PORT,
            enabled=settings.RAG_ENABLE_V2_VECTOR_RETRIEVAL,
        )
        const_ret = ConstitutionV2Retriever(
            chunks_jsonl_path=settings.CONSTITUTION_V2_CHUNKS_PATH,
            vector_adapter=vector_adapter,
            rrf_constant=settings.RAG_RRF_CONSTANT,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        logger.warning("Constitution v2 BM25 retriever unavailable", extra={"error_type": type(exc).__name__})
        vector_adapter = ChromaV2VectorRetrieverAdapter(
            host=settings.CHROMA_HOST,
            port=settings.CHROMA_PORT,
            enabled=False,
        )

    try:
        bns_ret = BNSRetriever(
            chunks_jsonl_path=settings.BNS_CHUNKS_PATH,
            manifest_path=settings.BNS_SOURCE_MANIFEST_PATH,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        logger.warning("BNS BM25 retriever unavailable", extra={"error_type": type(exc).__name__})

    return UnifiedHybridRAGEngine(
        constitution_retriever=const_ret,
        bns_retriever=bns_ret,
        vector_adapter=vector_adapter,
        query_processor=LegalQueryProcessor(max_query_length=settings.RAG_MAX_QUERY_LENGTH),
        source_registry=build_default_source_registry(),
        rrf_constant=settings.RAG_RRF_CONSTANT,
        bm25_timeout_seconds=settings.RAG_BM25_TIMEOUT_SECONDS,
        vector_timeout_seconds=settings.RAG_VECTOR_TIMEOUT_SECONDS,
        candidate_k=settings.RAG_CANDIDATE_K,
    )


def get_hybrid_rag_engine(request: Request) -> UnifiedHybridRAGEngine:
    override = getattr(request.app.state, "hybrid_rag_engine", None)
    if override is not None:
        return override
    return _build_default_engine()


def get_grounded_answer_orchestrator(
    request: Request,
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> GroundedLegalAnswerOrchestrator:
    """Reuse injected orchestrator or wrap the shared retrieval engine lazily (no eager Gemini init)."""
    override = getattr(request.app.state, "grounded_answer_orchestrator", None)
    if override is not None:
        return override
    return GroundedLegalAnswerOrchestrator(
        retrieval_engine=engine,
        model_name=settings.LLM_MODEL_NAME,
        temperature=settings.LLM_TEMPERATURE,
        default_top_k=min(5, settings.RAG_MAX_TOP_K),
    )


@router.post("/answer", response_model=GroundedAnswerResponse)
def answer_legal_question(
    payload: LegalAnswerRequest,
    response: Response,
    x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
    current_user: User = Depends(enforce_retrieval_answer_user_rate_limit),
    db: Session = Depends(get_db),
    orchestrator: GroundedLegalAnswerOrchestrator = Depends(get_grounded_answer_orchestrator),
) -> GroundedAnswerResponse:
    """Generate a citation-validated legal answer strictly grounded in retrieved evidence."""
    corr_id = (x_correlation_id or "").strip()[:64] or str(uuid.uuid4())
    response.headers["X-Correlation-ID"] = corr_id

    if len(payload.question) > settings.RAG_MAX_QUERY_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Question exceeds maximum length of {settings.RAG_MAX_QUERY_LENGTH} characters.",
        )

    # Enforce database-level ownership whenever conversation_id is supplied (zero schema changes).
    if payload.conversation_id is not None:
        conv = db.scalar(
            select(Conversation).where(Conversation.id == payload.conversation_id)
        )
        if conv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
            )
        if conv.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied.",
            )

    filters_dict = payload.filters.model_dump(exclude_none=True) if payload.filters else None
    try:
        result, timings = orchestrator.answer_with_timings(
            payload.question,
            language=payload.language,
            top_k=payload.top_k,
            filters=filters_dict,
            include_related_frameworks=payload.include_related_frameworks,
            query_id=corr_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logger.error(
            "Unexpected legal answer error",
            extra={
                "query_id": corr_id,
                "user_id": str(current_user.id),
                "error_type": type(exc).__name__,
            },
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while processing the legal answer request.",
        ) from exc

    logger.info(
        "Unified legal answer completed",
        extra={
            "query_id": result.query_id,
            "user_id": str(current_user.id),
            "status": result.status,
            "abstained": result.abstained,
            "abstention_reason": result.abstention_reason,
            "retrieval_mode": result.retrieval_mode,
            "retrieval_result_count": timings["retrieval_result_count"],
            "retrieval_ms": timings["retrieval_ms"],
            "generation_ms": timings["generation_ms"],
            "total_ms": timings["total_ms"],
            "citation_valid": result.citation_validation.is_valid,
            "accepted_citations": len(result.citation_validation.accepted_chunk_ids),
            "rejected_citations": len(result.citation_validation.rejected_citations),
        },
    )

    if result.abstention_reason in ("corpus_unavailable", "retrieval_error"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Legal retrieval service is temporarily unavailable.",
        )

    return result


@router.post("/search", response_model=RetrievalSearchResponse)
def search_legal_corpus(
    payload: RetrievalSearchRequest,
    response: Response,
    x_correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
    _current_user: User = Depends(get_current_user),
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> RetrievalSearchResponse:
    """Execute authenticated hybrid search over public Indian legal corpora only."""
    corr_id = (x_correlation_id or "").strip()[:64] or str(uuid.uuid4())
    response.headers["X-Correlation-ID"] = corr_id

    if len(payload.query.strip()) > settings.RAG_MAX_QUERY_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Query exceeds maximum length of {settings.RAG_MAX_QUERY_LENGTH} characters.",
        )

    filters_dict = payload.filters.model_dump(exclude_none=True) if payload.filters else None
    try:
        result = engine.search(
            payload.query,
            language=payload.language,
            top_k=payload.top_k,
            filters=filters_dict,
            include_related_frameworks=payload.include_related_frameworks,
            query_id=corr_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        logger.error("Hybrid retrieval request failed", extra={"error_type": type(exc).__name__, "query_id": corr_id})
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Legal retrieval service is temporarily unavailable.",
        ) from exc

    if result.retrieval_mode == "unavailable":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="All configured legal retrieval backends are currently unavailable.",
        )

    return RetrievalSearchResponse(
        query_id=result.query_id,
        original_query=result.original_query,
        normalized_query=result.normalized_query,
        detected_language=result.detected_language,
        law_framework=result.law_framework,
        temporal_warning=result.temporal_warning,
        retrieval_mode=result.retrieval_mode,
        candidates=[
            RetrievalCandidateOut(
                chunk_id=c.chunk_id,
                content=c.content,
                source_metadata=c.metadata,
                citation=CitationOut(**c.citation.to_dict()),
                lexical_score=c.lexical_score,
                vector_score=c.vector_score,
                rrf_score=round(c.rrf_score, 8),
                reranker_score=c.reranker_score,
                final_rank=c.final_rank,
                matched_channels=list(c.matched_channels),
                exact_identifier_match=c.exact_identifier_match,
                reranker_reasons=list(c.reranker_reasons),
            )
            for c in result.candidates
        ],
        retrieval_diagnostics=RetrievalDiagnosticsOut(**result.diagnostics.to_dict()),
        warnings=list(result.warnings),
    )


@router.get("/sources", response_model=RetrievalSourcesResponse)
def list_legal_sources(
    _current_user: User = Depends(get_current_user),
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> RetrievalSourcesResponse:
    """Return read-only metadata for registered public legal corpus sources."""
    return RetrievalSourcesResponse(
        sources=[LegalSourceOut(**rec.to_dict()) for rec in engine.source_registry.list_all()]
    )


@router.get("/health", response_model=RetrievalHealthResponse)
def retrieval_health(
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> RetrievalHealthResponse:
    """Return read-only retrieval index availability, versions, and anonymous metrics."""
    snap = engine.health_snapshot()
    healthy = bool(snap["constitution_bm25_loaded"] or snap["bns_bm25_loaded"] or snap["vector_enabled"])
    return RetrievalHealthResponse(
        status="healthy" if healthy else "degraded",
        constitution_bm25_loaded=snap["constitution_bm25_loaded"],
        bns_bm25_loaded=snap["bns_bm25_loaded"],
        vector_enabled=snap["vector_enabled"],
        vector_collection=snap["vector_collection"],
        constitution_vector_enabled=snap.get("constitution_vector_enabled", False),
        constitution_vector_collection=snap.get("constitution_vector_collection"),
        bns_vector_enabled=snap.get("bns_vector_enabled", False),
        bns_vector_collection=snap.get("bns_vector_collection"),
        vector_coverage=snap.get("vector_coverage") or {},
        rrf_constant=snap["rrf_constant"],
        reranker=snap["reranker"],
        index_versions=snap["index_versions"],
        metrics=snap["metrics"],
    )
