"""FastAPI router for the Bharatiya Nyaya Sanhita (BNS), 2023 Legal Assistant."""

from __future__ import annotations

import logging
import re
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_current_user
from app.core.config import settings
from app.models.user import User
from app.rag.generation.llm_provider import sanitize_error_text
from app.rag.retrieval.bns_retriever import BNSRetriever
from app.schemas.bns import (
    BNSCitation,
    BNSQuestionRequest,
    BNSRAGResponse,
    BNSSearchResponse,
    BNSSectionDetailResponse,
    BNSSubsectionCommencementInfo,
    CommencementStatusType,
)
from app.services.bns_rag_service import (
    BNSRAGService,
    BNSRAGServiceError,
    _hit_to_citation,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bns", tags=["BNS 2023 Legal Assistant"])

_CONTINUATION_HEADER_RE = re.compile(r"^\[Continued:\s*Section\s+[^\]]+\]\s*\n?", re.IGNORECASE)


def _exception_class_chain(exc: BaseException) -> str:
    classes: list[str] = []
    cur: BaseException | None = exc
    while cur is not None and len(classes) < 6:
        classes.append(type(cur).__name__)
        cur = cur.__cause__ or cur.__context__
    return " <- ".join(classes)


@lru_cache(maxsize=1)
def _load_shared_bns_retriever() -> BNSRetriever:
    """Lazily initialize and cache the read-only BNS BM25 retriever once."""
    return BNSRetriever()


def get_bns_retriever() -> BNSRetriever:
    """Dependency returning the shared BNSRetriever, failing safely if corpus is unavailable."""
    try:
        return _load_shared_bns_retriever()
    except (FileNotFoundError, ValueError, OSError) as exc:
        logger.error(
            "Failed to initialize BNSRetriever (%s): %s",
            type(exc).__name__,
            sanitize_error_text(str(exc), extra_secret=settings.GOOGLE_API_KEY),
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="BNS statutory corpus is currently unavailable.",
        ) from exc


def get_bns_rag_service(
    retriever: BNSRetriever = Depends(get_bns_retriever),
) -> BNSRAGService:
    """Dependency providing BNSRAGService backed by the shared offline BNS retriever."""
    return BNSRAGService(retriever=retriever)


def _handle_bns_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, BNSRAGServiceError):
        root_exc: BaseException = exc
        while root_exc.__cause__ is not None:
            root_exc = root_exc.__cause__
        logger.error(
            "BNS RAG request failed [chain=%s, root=%s]: %s",
            _exception_class_chain(exc),
            type(root_exc).__name__,
            sanitize_error_text(str(exc), extra_secret=settings.GOOGLE_API_KEY),
        )
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="BNS legal information service is temporarily unavailable.",
        )
    logger.error(
        "Unexpected BNS endpoint failure (%s): %s",
        type(exc).__name__,
        sanitize_error_text(str(exc), extra_secret=settings.GOOGLE_API_KEY),
    )
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An unexpected error occurred while processing the BNS request.",
    )


def _build_subsection_commencement_breakdown(
    *,
    section_number: str,
    retriever: BNSRetriever,
    hits: list[BNSCitation],
    overall_status: CommencementStatusType,
) -> list[BNSSubsectionCommencementInfo]:
    """Expose explicit subsection-level commencement visibility where audited (e.g., Section 106)."""
    if section_number != "106":
        return []

    registry = retriever.commencement_registry
    chunk_sha = hits[0].source_sha256.strip().lower() if hits else ""
    verified_manifest = bool(
        registry.verified
        and (
            not registry.expected_source_sha256
            or chunk_sha == registry.expected_source_sha256
        )
    )
    if not verified_manifest or overall_status == "status_unverified":
        return [
            BNSSubsectionCommencementInfo(
                subsection="106(1)",
                commencement_status="status_unverified",
                effective_date=None,
                notification=None,
                note="Commencement status could not be verified against the Phase 9.1 audit manifest.",
            ),
            BNSSubsectionCommencementInfo(
                subsection="106(2)",
                commencement_status="status_unverified",
                effective_date=None,
                notification=None,
                note="Commencement status could not be verified against the Phase 9.1 audit manifest.",
            ),
        ]

    excluded = registry.excluded_by_section.get("106", ())
    ex_106_2 = next((item for item in excluded if item.subsection_number == "2"), None)
    return [
        BNSSubsectionCommencementInfo(
            subsection="106(1)",
            commencement_status="in_force",
            effective_date=registry.general_commencement_date,
            notification=registry.notification_number,
            note=(
                f"Section 106(1) commenced on {registry.general_commencement_date} under "
                f"MHA Notification {registry.notification_number} ({registry.notification_date})."
            ),
        ),
        BNSSubsectionCommencementInfo(
            subsection="106(2)",
            commencement_status="not_in_force",
            effective_date=None,
            notification=ex_106_2.notification_number if ex_106_2 else registry.notification_number,
            note=(
                ex_106_2.operational_note
                if ex_106_2 and ex_106_2.operational_note
                else (
                    "Section 106(2) is enacted Gazette text explicitly excluded from commencement "
                    "under MHA Notification S.O. 850(E) and is NOT IN FORCE."
                )
            ),
        ),
    ]


@router.post("/ask", response_model=BNSRAGResponse)
def ask_bns_question(
    payload: BNSQuestionRequest,
    current_user: User = Depends(get_current_user),
    bns_service: BNSRAGService = Depends(get_bns_rag_service),
) -> BNSRAGResponse:
    """Answer a natural-language BNS 2023 question with citations and commencement status."""
    _ = current_user
    try:
        return bns_service.answer_question(
            payload.question,
            top_k=payload.top_k,
            language=payload.language,
        )
    except (ValueError, BNSRAGServiceError) as exc:
        raise _handle_bns_error(exc) from exc


@router.get("/search", response_model=BNSSearchResponse)
def search_bns_provisions(
    q: str = Query(..., min_length=1, max_length=300),
    limit: int = Query(default=10, ge=1, le=25),
    current_user: User = Depends(get_current_user),
    retriever: BNSRetriever = Depends(get_bns_retriever),
) -> BNSSearchResponse:
    """Search offline BNS 2023 statutory provisions by section number, title, or legal concept."""
    _ = current_user
    clean_query = q.strip()
    if not clean_query:
        raise HTTPException(
            status_code=422,
            detail=[
                {
                    "loc": ["query", "q"],
                    "msg": "Search query must contain at least one non-whitespace character.",
                    "type": "value_error",
                }
            ],
        )

    try:
        retrieval = retriever.retrieve(clean_query, top_k=limit)
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="BNS statutory search is temporarily unavailable.",
        ) from exc

    citations = [_hit_to_citation(hit) for hit in retrieval.results]
    return BNSSearchResponse(
        query=retrieval.query,
        total_results=len(citations),
        has_sufficient_context=retrieval.has_sufficient_context,
        primary_section=retrieval.primary_section,
        related_sections=list(retrieval.related_sections),
        commencement_status=retrieval.commencement_status,
        retrieval_method=retrieval.retrieval_method,
        relevance_score=retrieval.relevance_score,
        results=citations,
        warnings=list(retrieval.warnings),
        abstention_reason=retrieval.abstention_reason,
    )


@router.get("/sections/{section_number}", response_model=BNSSectionDetailResponse)
def get_bns_section_detail(
    section_number: str,
    current_user: User = Depends(get_current_user),
    retriever: BNSRetriever = Depends(get_bns_retriever),
) -> BNSSectionDetailResponse:
    """Fetch exact offline BNS 2023 statutory section text, provenance, and commencement metadata."""
    _ = current_user
    cleaned_sec = section_number.strip()
    if not cleaned_sec or not re.match(r"^\d{1,3}$", cleaned_sec):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"BNS Section '{section_number}' was not found in the indexed BNS 2023 corpus (Sections 1-358).",
        )

    normalized_sec = str(int(cleaned_sec))
    try:
        retrieval = retriever.get_section(normalized_sec)
    except (ValueError, RuntimeError, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="BNS statutory lookup is temporarily unavailable.",
        ) from exc

    if not retrieval.has_sufficient_context or not retrieval.results:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"BNS Section '{normalized_sec}' was not found in the indexed BNS 2023 corpus (Sections 1-358).",
        )

    ordered_hits = sorted(retrieval.results, key=lambda h: (h.chunk_index, h.chunk_id))
    citations = [_hit_to_citation(hit) for hit in ordered_hits]

    text_parts: list[str] = []
    for idx, hit in enumerate(ordered_hits):
        chunk_text = hit.content.strip()
        if idx > 0:
            chunk_text = _CONTINUATION_HEADER_RE.sub("", chunk_text, count=1).strip()
        if chunk_text:
            text_parts.append(chunk_text)

    first = ordered_hits[0]
    subsection_commencement = _build_subsection_commencement_breakdown(
        section_number=first.section_number,
        retriever=retriever,
        hits=citations,
        overall_status=retrieval.commencement_status,
    )

    return BNSSectionDetailResponse(
        act_name=first.act_name,
        act_number=first.act_number,
        chapter_number=first.chapter_number,
        chapter_title=first.chapter_title,
        section_number=first.section_number,
        section_title=first.section_title,
        source_file=first.source_file,
        source_page_start=min(h.source_page_start for h in ordered_hits),
        source_page_end=max(h.source_page_end for h in ordered_hits),
        gazette_identifier=first.gazette_identifier,
        source_sha256=first.source_sha256,
        commencement_status=retrieval.commencement_status,
        subsection_commencement=subsection_commencement,
        content="\n".join(text_parts),
        chunks=citations,
        warnings=list(retrieval.warnings),
    )
