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
import re
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import enforce_retrieval_answer_user_rate_limit, get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.conversation import Conversation, Message
from app.models.user import User
from app.services.conversation_service import ConversationService
from app.rag.contextual_followup import ContextualFollowUpResolver, compute_evidence_quality_label
from app.rag.corpus.source_registry import build_default_source_registry
from app.rag.generation.grounded_orchestrator import (
    CitationValidationResult,
    GroundedAnswerResponse,
    GroundedLegalAnswerOrchestrator,
)
from app.rag.multilingual import analyze_multilingual_query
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
            source_manifest_path=settings.BNS_SOURCE_MANIFEST_PATH,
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
            headers={"X-Correlation-ID": corr_id},
        )

    # Enforce database-level ownership whenever conversation_id is supplied (zero schema changes).
    existing_conv: Conversation | None = None
    conversation_context: list[dict[str, str]] | None = None
    if payload.conversation_id is not None:
        existing_conv = db.scalar(
            select(Conversation).where(Conversation.id == payload.conversation_id)
        )
        if existing_conv is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Conversation not found.",
                headers={"X-Correlation-ID": corr_id},
            )
        if existing_conv.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied.",
                headers={"X-Correlation-ID": corr_id},
            )
        # Load recent turns strictly from the authenticated user's own conversation for follow-up context.
        prior_msgs = db.scalars(
            select(Message)
            .where(
                Message.conversation_id == existing_conv.id,
                Message.user_id == current_user.id,
            )
            .order_by(Message.created_at.desc())
            .limit(6)
        ).all()
        if prior_msgs:
            conversation_context = [
                {"role": m.role, "content": m.content}
                for m in reversed(prior_msgs)
                if m.role in ("user", "assistant")
            ]

    filters_dict = payload.filters.model_dump(exclude_none=True) if payload.filters else None

    # M2-13: Deterministic multilingual detection & contextual follow-up resolution.
    ml_info = analyze_multilingual_query(payload.question, requested_language=payload.language)
    followup = ContextualFollowUpResolver.resolve(ml_info.retrieval_query, conversation_context)
    if followup.needs_clarification:
        return GroundedAnswerResponse(
            query_id=corr_id,
            conversation_id=str(existing_conv.id) if existing_conv is not None else None,
            question=payload.question,
            resolved_query=None,
            detected_language=ml_info.detected_language,
            evidence_quality="Insufficient evidence",
            status="abstained",
            abstained=True,
            abstention_reason="ambiguous_followup",
            law_framework="unknown",
            retrieval_mode="clarification_required",
            verbatim_sources=[],
            explanation=followup.clarification_prompt or "Please clarify which legal provision you are asking about.",
            claims=[],
            verified_citations=[],
            citation_validation=CitationValidationResult(
                is_valid=True,
                accepted_chunk_ids=[],
                rejected_citations=[],
                warnings=[],
            ),
            legal_status_warnings=[],
            temporal_warnings=[ml_info.translation_note] if ml_info.translation_note else [],
            missing_source_warnings=[],
            prompt_injection_warnings=[],
        )

    effective_question = (
        followup.resolved_query
        if followup.resolution_status == "resolved"
        else ml_info.retrieval_query
        if ml_info.detected_language in ("hi", "gu", "mixed") and not ml_info.translation_uncertainty
        else payload.question
    )
    if followup.document_type_hint and not (filters_dict and filters_dict.get("document_type")):
        filters_dict = {**(filters_dict or {}), "document_type": followup.document_type_hint}

    try:
        result, timings = orchestrator.answer_with_timings(
            effective_question,
            language=payload.language,
            top_k=payload.top_k,
            filters=filters_dict,
            include_related_frameworks=payload.include_related_frameworks,
            query_id=corr_id,
            conversation_id=str(existing_conv.id) if existing_conv is not None else None,
            conversation_context=conversation_context,
        )
        # Always preserve verbatim user question & surface M2-13 explainability fields.
        eq_label = compute_evidence_quality_label(
            status=result.status,
            verified_citation_count=len(result.verified_citations),
            has_exact_identifier_match=bool(ml_info.article_numbers or ml_info.section_numbers or followup.referenced_provisions),
            abstained=result.abstained,
        )
        extra_temporal = list(result.temporal_warnings)
        if ml_info.translation_note and ml_info.translation_note not in extra_temporal:
            extra_temporal.append(ml_info.translation_note)
        result = result.model_copy(
            update={
                "question": payload.question,
                "resolved_query": followup.resolved_query if followup.resolution_status == "resolved" else None,
                "detected_language": ml_info.detected_language,
                "evidence_quality": eq_label,
                "temporal_warnings": extra_temporal,
            }
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
            headers={"X-Correlation-ID": corr_id},
        ) from exc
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
            headers={"X-Correlation-ID": corr_id},
        ) from exc

    # Persist grounded or safely abstained turns atomically; never persist provider_error / validation_failed.
    if (
        result.status in ("grounded", "abstained")
        and result.abstention_reason not in ("corpus_unavailable", "retrieval_error")
        and (existing_conv is not None or payload.create_conversation)
    ):
        already_persisted = bool(
            existing_conv is not None
            and payload.client_message_id
            and ConversationService.has_assistant_turn_for_client_message_id(
                db,
                conversation_id=existing_conv.id,
                user_id=current_user.id,
                client_message_id=payload.client_message_id,
            )
        )
        if already_persisted and existing_conv is not None:
            result = result.model_copy(update={"conversation_id": str(existing_conv.id)})
        else:
            norm_lang = payload.language if payload.language in ("en", "hi", "gu") else "en"
            persisted_citations = [
                {
                    "source_id": src.chunk_id,
                    "source": src.source_reference or src.document_id,
                    "unit_type": src.provision_type,
                    "article_number": src.provision_number if src.corpus == "constitution" else None,
                    "article_title": src.citation_label,
                    "part_number": src.part,
                    "provision_status": src.commencement_status,
                    "is_synthetic": False,
                    "excerpt": src.verbatim_text,
                    "authority": src.source_authority,
                    "section_or_article": src.provision_number,
                }
                for src in result.verified_citations
            ]
            answer_snapshot = result.model_dump(mode="json")
            meta_json: dict[str, object] = {
                "grounded_answer": answer_snapshot,
                "status": result.status,
                "abstained": result.abstained,
                "retrieval_mode": result.retrieval_mode,
                "law_framework": result.law_framework,
            }
            if payload.client_message_id:
                meta_json["client_message_id"] = payload.client_message_id
            try:
                saved_conv, _u_msg, _a_msg = ConversationService.persist_turn_atomically(
                    db,
                    user_id=current_user.id,
                    module=existing_conv.module if existing_conv is not None else "assistant",
                    conversation_id=existing_conv.id if existing_conv is not None else None,
                    new_conversation_title=payload.question[:90],
                    language=existing_conv.language if existing_conv is not None else norm_lang,
                    user_content=payload.question,
                    assistant_content=result.explanation,
                    assistant_stage=result.status,
                    metadata_json=meta_json,
                    citations=persisted_citations,
                )
                result = result.model_copy(update={"conversation_id": str(saved_conv.id)})
            except Exception as exc:  # noqa: BLE01
                logger.error(
                    "Failed to persist legal assistant turn",
                    extra={
                        "query_id": result.query_id,
                        "user_id": str(current_user.id),
                        "error_type": type(exc).__name__,
                    },
                )
    elif existing_conv is not None:
        result = result.model_copy(update={"conversation_id": str(existing_conv.id)})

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
            headers={"X-Correlation-ID": corr_id},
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


_XREF_ARTICLE_RE = re.compile(r"\b(?:article|art\.?)\s+(\d{1,3}[A-Z]?)\b", re.IGNORECASE)
_XREF_SECTION_RE = re.compile(r"\bsection\s+(\d{1,3}[A-Z]?)\b", re.IGNORECASE)


@router.get("/related-provisions")
@router.get("/related")
def get_related_provisions(
    chunk_id: str = Query(..., min_length=1, max_length=160),
    top_k: int = Query(default=5, ge=1, le=10),
    _current_user: User = Depends(get_current_user),
    engine: UnifiedHybridRAGEngine = Depends(get_hybrid_rag_engine),
) -> dict[str, object]:
    """Return ONLY verified same-corpus provisions explicitly cross-referenced in the source text."""
    cid = chunk_id.strip()

    # Check Constitution v2 corpus
    const_ret = engine._const
    if const_ret is not None and cid in getattr(const_ret, "_chunks_by_id", {}):
        src_chunk = const_ret._chunks_by_id[cid]
        src_meta = src_chunk.get("metadata") or {}
        src_art = str(src_meta.get("article_number") or "").upper()
        src_text = str(src_chunk.get("content") or "")
        refs: list[str] = []
        for match in _XREF_ARTICLE_RE.findall(src_text):
            norm = match.upper()
            if norm != src_art and norm not in refs:
                refs.append(norm)
        related: list[dict[str, object]] = []
        for ref_art in refs:
            if len(related) >= top_k:
                break
            for candidate in const_ret.chunks:
                cm = candidate.get("metadata") or {}
                if str(cm.get("article_number") or "").upper() == ref_art:
                    related.append({
                        "chunk_id": str(candidate.get("id") or ""),
                        "source_provision": f"Article {src_art}" if src_art else cid,
                        "destination_provision": f"Article {ref_art}",
                        "relationship_type": "REFERENCES",
                        "corpus": "constitution",
                        "provision_type": "article",
                        "provision_number": str(cm.get("article_number") or ref_art),
                        "title": cm.get("article_title") or cm.get("topic_subheading") or f"Article {ref_art}",
                        "part": cm.get("part_number"),
                        "commencement_status": None,
                        "document_version": "constitution_2026_pocket_6th_ed",
                        "effective_from": "1950-01-26",
                        "relationship_basis": "explicit_text_cross_reference",
                    })
                    break
        return {
            "source_chunk_id": cid,
            "corpus": "constitution",
            "related": related,
        }

    # Check BNS 2023 corpus
    bns_ret = engine._bns
    if bns_ret is not None:
        src_bns = next((c for c in bns_ret.chunks if str(c.get("chunk_id") or "") == cid), None)
        if src_bns is not None:
            src_sec = str(src_bns.get("section_number") or "").upper()
            src_text = str(src_bns.get("content") or "")
            refs = []
            for match in _XREF_SECTION_RE.findall(src_text):
                norm = match.upper()
                if norm != src_sec and norm not in refs:
                    refs.append(norm)
            related = []
            for ref_sec in refs:
                if len(related) >= top_k:
                    break
                hits = bns_ret._chunks_by_section.get(ref_sec) or bns_ret._chunks_by_section.get(ref_sec.lower())
                if hits:
                    hc = hits[0]
                    sec_detail = bns_ret.get_section_detail(str(hc.get("section_number") or ref_sec))
                    c_status = sec_detail.commencement_status if sec_detail is not None else "status_unverified"
                    related.append({
                        "chunk_id": str(hc.get("chunk_id") or ""),
                        "source_provision": f"Section {src_sec} BNS" if src_sec else cid,
                        "destination_provision": f"Section {hc.get('section_number') or ref_sec} BNS",
                        "relationship_type": "REFERENCES",
                        "corpus": "bns",
                        "provision_type": "section",
                        "provision_number": str(hc.get("section_number") or ref_sec),
                        "title": hc.get("section_title") or f"Section {ref_sec}",
                        "chapter": hc.get("chapter_number"),
                        "commencement_status": c_status,
                        "document_version": "official_gazette_enacted_2023_12_25",
                        "effective_from": "2024-07-01",
                        "relationship_basis": "explicit_text_cross_reference",
                    })
            return {
                "source_chunk_id": cid,
                "corpus": "bns",
                "related": related,
            }

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Source chunk not found in loaded legal corpora.",
    )
