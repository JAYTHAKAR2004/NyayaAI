"""Constitution AI Tutor workflow connecting ConversationService, LegalRAGService, and ConstitutionV2Retriever."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message, MessageCitation
from app.rag.retrieval.constitution_v2_retriever import ConstitutionV2Retriever
from app.schemas.constitution import (
    CitationOut,
    ConstitutionAnswerOut,
    ConstitutionAskResponse,
    ConstitutionConversationDetailOut,
    ConstitutionEducationalOut,
    ConstitutionMessageOut,
    ConstitutionSearchHitOut,
    ConstitutionSearchResponse,
    ConversationSummaryOut,
    RelevantArticleOut,
    VerbatimExcerptOut,
)
from app.services.conversation_service import (
    ConversationService,
    ConversationValidationError,
)
from app.services.rag_service import LegalRAGService


def _citation_model_to_schema(cit: MessageCitation) -> CitationOut:
    meta = dict(cit.citation_metadata or {})
    return CitationOut(
        source_id=cit.source_id,
        source=cit.source,
        unit_type=cit.unit_type,
        article_number=cit.article_number,
        article_title=cit.article_title,
        part_number=cit.part_number,
        part_title=meta.get("part_title"),
        schedule_number=cit.schedule_number,
        appendix_number=cit.appendix_number,
        clause_paths=list(meta.get("clause_paths") or []),
        pdf_start_page=cit.pdf_start_page,
        pdf_end_page=cit.pdf_end_page,
        printed_page_range=cit.printed_page_range,
        provision_status=cit.provision_status,
        is_synthetic=cit.is_synthetic,
        retrieval_channels=list(meta.get("retrieval_channels") or []),
        bm25_rank=meta.get("bm25_rank"),
        bm25_score=meta.get("bm25_score"),
        vector_rank=meta.get("vector_rank"),
        vector_score=meta.get("vector_score"),
        rrf_score=cit.rrf_score,
        excerpt=cit.excerpt or "",
    )


def _message_to_schema(
    msg: Message,
    *,
    include_assessment: bool = False,
) -> ConstitutionMessageOut:
    citations = [_citation_model_to_schema(c) for c in (msg.citations or [])]
    answer_out: ConstitutionAnswerOut | None = None
    relevant_articles: list[RelevantArticleOut] = []
    source_metadata: dict[str, Any] = {}
    limitations: list[str] = []

    if include_assessment and msg.role == "assistant" and msg.assessment is not None:
        record = msg.assessment
        payload = dict(record.structured_payload or {})
        raw_excerpts = list(payload.get("verbatim_excerpts") or [])
        excerpt_outs: list[VerbatimExcerptOut] = []
        for ex in raw_excerpts:
            if isinstance(ex, dict) and ex.get("source_id") and ex.get("text") is not None:
                excerpt_outs.append(VerbatimExcerptOut(**ex))

        has_sufficient = payload.get("has_sufficient_context")
        if has_sufficient is None:
            has_sufficient = bool(citations or excerpt_outs)

        disclaimer = str(
            payload.get("disclaimer")
            or "NyayaAI provides preliminary legal information based on retrieved legal texts for informational purposes only and is not a substitute for advice from a qualified advocate."
        )
        raw_edu = payload.get("educational")
        educational_out = (
            ConstitutionEducationalOut(**raw_edu)
            if isinstance(raw_edu, dict) and raw_edu.get("heading")
            else None
        )
        answer_out = ConstitutionAnswerOut(
            text=record.summary or msg.content,
            has_sufficient_context=bool(has_sufficient),
            verbatim_excerpts=excerpt_outs,
            educational=educational_out,
            disclaimer=disclaimer,
        )

        for art in list(record.provisions or []):
            if isinstance(art, dict):
                relevant_articles.append(RelevantArticleOut(**art))

        source_metadata = dict(payload.get("source_metadata") or dict(msg.metadata_json or {}))
        limitations = list(record.limitations or [])

    return ConstitutionMessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        stage=msg.stage,
        is_emergency=msg.is_emergency,
        created_at=msg.created_at,
        citations=citations,
        answer=answer_out,
        relevant_articles=relevant_articles,
        source_metadata=source_metadata,
        limitations=limitations,
    )


class ConstitutionTutorWorkflow:
    """Orchestrates Constitution Q&A, article search, and persisted study sessions."""

    def __init__(
        self,
        *,
        rag_service: LegalRAGService,
        retriever: ConstitutionV2Retriever | None = None,
    ) -> None:
        self.rag_service = rag_service
        self._retriever = retriever

    def _get_retriever(self) -> ConstitutionV2Retriever:
        if self._retriever is not None:
            return self._retriever
        return self.rag_service._get_retriever()

    def ask(
        self,
        db: Session,
        *,
        user_id: UUID,
        question: str,
        conversation_id: UUID | None = None,
        language: str = "en",
    ) -> ConstitutionAskResponse:
        clean_question = (question or "").strip()
        if not clean_question:
            raise ConversationValidationError("Question must not be empty.")

        if conversation_id is not None:
            # Verify existence, ownership, and module BEFORE invoking RAG/LLM.
            existing = ConversationService.get_user_conversation(
                db,
                conversation_id=conversation_id,
                user_id=user_id,
            )
            if existing.module != "constitution":
                raise ConversationValidationError(
                    "The specified conversation belongs to a different module."
                )

        rag_result = self.rag_service.answer_question(
            clean_question,
            language=language,
            structured_constitution=True,
        )

        source_metadata: dict[str, Any] = {
            **rag_result.retrieval_metadata,
            "has_sufficient_context": rag_result.has_sufficient_context,
            "corpus": "Constitution of India (v2)",
        }

        assessment_payload: dict[str, Any] = {
            "assessment_type": "constitution",
            "summary": rag_result.answer,
            "is_emergency": False,
            "provisions": list(rag_result.relevant_articles),
            "limitations": list(rag_result.limitations),
            "structured_payload": {
                "has_sufficient_context": rag_result.has_sufficient_context,
                "verbatim_excerpts": list(rag_result.verbatim_excerpts),
                "educational": rag_result.educational_sections,
                "source_metadata": source_metadata,
                "disclaimer": rag_result.disclaimer,
            },
        }

        title = clean_question[:90] + ("..." if len(clean_question) > 90 else "")
        conversation, _user_msg, assistant_msg = ConversationService.persist_turn_atomically(
            db,
            user_id=user_id,
            module="constitution",
            user_content=clean_question,
            assistant_content=rag_result.answer,
            conversation_id=conversation_id,
            new_conversation_title=title if conversation_id is None else None,
            language=language,
            user_stage="constitution_question",
            assistant_stage="constitution_answer",
            user_is_emergency=False,
            assistant_is_emergency=False,
            metadata_json=source_metadata,
            citations=rag_result.citations,
            assessment=assessment_payload,
        )

        citation_outs = [CitationOut(**c.to_dict()) for c in rag_result.citations]
        article_outs = [RelevantArticleOut(**a) for a in rag_result.relevant_articles]
        excerpt_outs = [VerbatimExcerptOut(**e) for e in rag_result.verbatim_excerpts]
        educational_out = (
            ConstitutionEducationalOut(**rag_result.educational_sections)
            if isinstance(rag_result.educational_sections, dict)
            else None
        )

        return ConstitutionAskResponse(
            conversation_id=conversation.id,
            message=_message_to_schema(assistant_msg),
            answer=ConstitutionAnswerOut(
                text=rag_result.answer,
                has_sufficient_context=rag_result.has_sufficient_context,
                verbatim_excerpts=excerpt_outs,
                educational=educational_out,
                disclaimer=rag_result.disclaimer,
            ),
            citations=citation_outs,
            relevant_articles=article_outs,
            source_metadata=source_metadata,
            limitations=list(rag_result.limitations),
        )

    def search(
        self,
        *,
        query: str,
        limit: int = 10,
        exclude_synthetic: bool = False,
    ) -> ConstitutionSearchResponse:
        clean_query = (query or "").strip()
        if not clean_query:
            return ConstitutionSearchResponse(query="", total_results=0, results=[])

        retriever = self._get_retriever()
        raw_hits = retriever.search_articles(
            clean_query,
            k=limit,
            exclude_synthetic=exclude_synthetic,
        )
        results: list[ConstitutionSearchHitOut] = []
        for hit in raw_hits:
            meta = dict(hit.get("metadata") or {})
            content = str(hit.get("content") or "").strip()
            excerpt = content if len(content) <= 360 else content[:357].rstrip() + "..."
            raw_score = hit.get("bm25_score")
            if raw_score is None:
                raw_score = hit.get("score")
            results.append(
                ConstitutionSearchHitOut(
                    source_id=str(hit.get("id") or ""),
                    article_number=meta.get("article_number"),
                    article_title=meta.get("article_title"),
                    unit_type=meta.get("unit_type"),
                    part_number=meta.get("part_number"),
                    schedule_number=meta.get("schedule_number"),
                    appendix_number=meta.get("appendix_number"),
                    excerpt=excerpt,
                    page_metadata={
                        "source": meta.get("source") or "constitution.pdf",
                        "pdf_start_page": meta.get("pdf_start_page"),
                        "pdf_end_page": meta.get("pdf_end_page"),
                        "printed_page_range": meta.get("printed_page_range"),
                    },
                    retrieval_score=float(raw_score) if raw_score is not None else None,
                    match_type=str(hit.get("match_type") or "bm25"),
                    is_synthetic=bool(hit.get("is_synthetic") is True or meta.get("is_synthetic") is True),
                )
            )
        return ConstitutionSearchResponse(
            query=clean_query,
            total_results=len(results),
            results=results,
        )

    @staticmethod
    def list_conversations(
        db: Session,
        *,
        user_id: UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ConversationSummaryOut]:
        rows: list[Conversation] = ConversationService.list_user_conversations(
            db,
            user_id=user_id,
            module="constitution",
            limit=limit,
            offset=offset,
        )
        return [ConversationSummaryOut.model_validate(row) for row in rows]

    @staticmethod
    def get_conversation_detail(
        db: Session,
        *,
        conversation_id: UUID,
        user_id: UUID,
    ) -> ConstitutionConversationDetailOut:
        conversation = ConversationService.get_user_conversation(
            db,
            conversation_id=conversation_id,
            user_id=user_id,
            load_messages=True,
        )
        if conversation.module != "constitution":
            raise ConversationValidationError(
                "The specified conversation belongs to a different module."
            )
        return ConstitutionConversationDetailOut(
            id=conversation.id,
            title=conversation.title,
            module=conversation.module,
            language=conversation.language,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            messages=[
                _message_to_schema(m, include_assessment=True)
                for m in (conversation.messages or [])
            ],
        )
