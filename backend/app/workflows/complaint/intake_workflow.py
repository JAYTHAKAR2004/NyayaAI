"""Complaint AI Assistant workflow: rule-based emergency check, fact extraction, RAG, DB consultation, and persistence."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.conversation import Conversation, Message, MessageCitation
from app.models.legal_provision import LegalProvision
from app.rag.retrieval.bns_retriever import BNSRetriever, BNSRetrievalResult
from app.schemas.bns import BNSCitation
from app.schemas.complaints import (
    CaseInformationOut,
    ComplaintChatResponse,
    ComplaintConversationDetailOut,
    ComplaintMessageOut,
    ComplaintProvisionOut,
    LegalAssessmentOut,
)
from app.schemas.constitution import CitationOut
from app.schemas.constitution import ConversationSummaryOut
# Lazy import to avoid loading LLM provider at module import time
def _get_bns_rag_service(retriever: BNSRetriever) -> "BNSRAGService":
    from app.services.bns_rag_service import BNSRAGService
    return BNSRAGService(retriever=retriever)
from app.services.conversation_service import (
    ConversationService,
    ConversationValidationError,
)
from app.services.rag_service import (
    DEFAULT_DISCLAIMER,
    LegalRAGService,
    RAGServiceError,
)
from app.workflows.complaint.emergency import detect_emergency

BNS_EFFECTIVE_DATE = date(2024, 7, 1)

_UNINDEXED_STATUTES_LIMITATION = (
    "The indexed retrieval corpus currently covers only the Constitution of India (v2). "
    "BNS (2023), BNSS (2023), BSA (2023), IPC (1860), and CrPC (1973) datasets are NOT "
    "indexed in the vector/BM25 corpus; statutory section numbers are not inferred or fabricated."
)
_ATTACHMENT_OCR_LIMITATION = (
    "Attachment OCR and document text extraction are not yet implemented; attached file IDs "
    "were recorded for reference only and their contents were not analyzed."
)

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Cyber & Financial Fraud", ("upi", "cyber", "phishing", "online fraud", "scam", "otp", "bank account", "hacked")),
    ("Employment & Labour", ("salary", "wages", "employer", "termination", "workplace", "pf", "gratuity", "harassment at work")),
    ("Property & Tenancy", ("landlord", "tenant", "rent", "eviction", "property", "land", "encroachment", "lease")),
    ("Consumer Dispute", ("defective", "refund", "warranty", "consumer", "e-commerce", "seller", "service deficiency")),
    ("Family & Domestic", ("domestic", "dowry", "maintenance", "custody", "matrimonial", "cruelty")),
    ("Criminal / Personal Safety", ("theft", "robbery", "assault", "threat", "extortion", "cheating", "fir", "police", "stalking", "attack")),
)

_DATE_RE = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2},?\s+\d{4})\b",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(19\d{2}|20[0-3]\d)\b")
_LOCATION_RE = re.compile(
    r"\b(?:in|at|near)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?(?:,\s*[A-Z][a-z]+)?)\b"
)


def _infer_category(text: str, prior: str | None = None) -> str:
    lowered = text.lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return category
    return prior or "General Legal Inquiry"


def _infer_temporal_guidance(text: str, extracted_date: str | None) -> str:
    lowered = text.lower()
    mentions_ipc = "ipc" in lowered or "indian penal code" in lowered
    mentions_bns = "bns" in lowered or "bharatiya nyaya sanhita" in lowered

    year: int | None = None
    if extracted_date:
        ym = _YEAR_RE.search(extracted_date)
        if ym:
            year = int(ym.group(1))
    if year is None:
        ym = _YEAR_RE.search(text)
        if ym:
            year = int(ym.group(1))

    if year is not None and year < 2024:
        return (
            f"Incident reference indicates pre-1 July 2024 ({year}): historical IPC (1860) / CrPC / "
            "Indian Evidence Act provisions generally apply to offences committed before 1 July 2024, "
            "whereas BNS (2023) applies prospectively from 1 July 2024."
        )
    if year is not None and year >= 2025:
        return (
            f"Incident reference indicates on/after 1 July 2024 ({year}): Bharatiya Nyaya Sanhita "
            "(BNS, 2023) / BNSS / BSA apply prospectively from 1 July 2024 rather than historical IPC (1860)."
        )
    if mentions_ipc or mentions_bns:
        return (
            "Temporal statutory boundary: IPC (1860) applies to offences committed before 1 July 2024, "
            "while Bharatiya Nyaya Sanhita (BNS, 2023) applies to offences committed on or after 1 July 2024. "
            "They are not interchangeable; confirm the exact incident date with an advocate."
        )
    return (
        "Incident date not established for statutory cutover: IPC (1860) applies before 1 July 2024, "
        "and Bharatiya Nyaya Sanhita (BNS, 2023) applies from 1 July 2024 onward."
    )


def extract_case_information(
    message: str,
    *,
    existing_case_info: dict[str, Any] | None = None,
    attachment_ids: list[str] | None = None,
    is_emergency: bool = False,
) -> CaseInformationOut:
    """Conservatively extract and merge structured complaint facts without fabrication."""
    prior = dict(existing_case_info or {})
    date_match = _DATE_RE.search(message)
    incident_date = date_match.group(1) if date_match else prior.get("incident_date")

    loc_match = _LOCATION_RE.search(message)
    location = loc_match.group(1) if loc_match else prior.get("location")

    category = _infer_category(message, prior.get("case_category"))

    facts = list(prior.get("extracted_facts") or [])
    fact_summary = " ".join(message.strip().split())
    if len(fact_summary) > 220:
        fact_summary = fact_summary[:217].rstrip() + "..."
    if fact_summary and fact_summary not in facts:
        facts.append(fact_summary)

    parties = list(prior.get("parties_involved") or [])
    for party_kw, label in (
        ("employer", "Employer"),
        ("landlord", "Landlord"),
        ("police", "Police"),
        ("bank", "Bank / Financial Institution"),
        ("husband", "Spouse"),
        ("wife", "Spouse"),
    ):
        if party_kw in message.lower() and label not in parties:
            parties.append(label)

    evidence = list(prior.get("evidence_uploaded") or [])
    if attachment_ids:
        for att_id in attachment_ids:
            note = f"Attachment {att_id} (OCR not performed)"
            if note not in evidence:
                evidence.append(note)

    missing: list[str] = []
    if not incident_date:
        missing.append("Exact date and time of the incident (required for IPC vs BNS applicability)")
    if not location:
        missing.append("City/State/jurisdiction where the incident occurred")
    if not parties:
        missing.append("Details of opposing parties or witnesses involved")

    temporal_note = _infer_temporal_guidance(message, incident_date)
    stage = "preliminary_assessment" if len(facts) >= 1 else "initial_complaint"
    status_label = "Emergency Flagged" if is_emergency else (
        "Information Required" if missing else "Analysis Pending"
    )

    return CaseInformationOut(
        case_category=category,
        incident_date=incident_date,
        location=location,
        parties_involved=parties,
        extracted_facts=facts,
        missing_information=missing,
        evidence_uploaded=evidence,
        analysis_status=status_label,
        stage=stage,
        temporal_statute_guidance=temporal_note,
    )


def _consult_legal_provisions(
    db: Session,
    *,
    category: str,
    message: str,
    limit: int = 5,
) -> list[LegalProvision]:
    """Query PostgreSQL legal_provisions read-only for verified statutory rows when populated."""
    rows = list(
        db.scalars(
            select(LegalProvision).order_by(
                LegalProvision.law_name.asc(),
                LegalProvision.provision_number.asc(),
            )
        ).all()
    )
    if not rows:
        return []

    tokens = {
        tok
        for tok in re.findall(r"[a-zA-Z]{3,}", f"{category} {message}".lower())
        if tok not in {"the", "and", "for", "with", "that", "this", "from", "have"}
    }
    scored: list[tuple[int, LegalProvision]] = []
    for row in rows:
        haystack = f"{row.law_name} {row.provision_number} {row.title} {row.legal_text}".lower()
        overlap = sum(1 for tok in tokens if tok in haystack)
        if overlap > 0:
            scored.append((overlap, row))
    scored.sort(key=lambda item: (-item[0], item[1].law_name, item[1].provision_number))
    return [row for _, row in scored[:limit]]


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


def _message_to_schema(msg: Message) -> ComplaintMessageOut:
    return ComplaintMessageOut(
        id=msg.id,
        role=msg.role,
        content=msg.content,
        stage=msg.stage,
        is_emergency=msg.is_emergency,
        created_at=msg.created_at,
        citations=[_citation_model_to_schema(c) for c in (msg.citations or [])],
    )


# Criminal law categories that should use BNS retrieval
_CRIMINAL_CATEGORIES = frozenset({
    "Criminal / Personal Safety",
    "Cyber & Financial Fraud",  # Often involves criminal provisions
})

# Categories that should use Constitution retrieval
_CONSTITUTIONAL_CATEGORIES = frozenset({
    "Family & Domestic",  # May involve constitutional rights
    "Property & Tenancy",  # May involve constitutional property rights
    "Consumer Dispute",
    "Employment & Labour",
    "General Legal Inquiry",
})


class ComplaintIntakeWorkflow:
    """Orchestrates Complaint AI intake, rule-based 112 screening, RAG, DB consultation, and persistence."""

    def __init__(
        self,
        *,
        constitution_rag: LegalRAGService,
        bns_retriever: BNSRetriever,
        bns_rag: BNSRAGService | None = None,
    ) -> None:
        self.constitution_rag = constitution_rag
        self.bns_retriever = bns_retriever
        self._bns_rag_service = bns_rag

    @property
    def _bns_rag(self) -> "BNSRAGService":
        if self._bns_rag_service is None:
            self._bns_rag_service = _get_bns_rag_service(self.bns_retriever)
        return self._bns_rag_service

    def _select_retriever_for_category(self, category: str) -> str:
        """Determine which retriever to use based on case category."""
        if category in _CRIMINAL_CATEGORIES:
            return "bns"
        return "constitution"

    def chat(
        self,
        db: Session,
        *,
        user_id: UUID,
        message: str,
        conversation_id: UUID | None = None,
        language: str = "en",
        attachment_ids: list[str] | None = None,
    ) -> ComplaintChatResponse:
        clean_message = (message or "").strip()
        if not clean_message:
            raise ConversationValidationError("Complaint message must not be empty.")

        # 1. Rule-based emergency detection (strictly independent of LLM)
        emergency = detect_emergency(clean_message)

        # 2. Create or retrieve user-owned complaint conversation
        if conversation_id is None:
            title = clean_message[:90] + ("..." if len(clean_message) > 90 else "")
            conversation = ConversationService.create_conversation(
                db,
                user_id=user_id,
                module="complaint",
                title=title,
                language=language,
            )
        else:
            conversation = ConversationService.get_user_conversation(
                db,
                conversation_id=conversation_id,
                user_id=user_id,
            )
            if conversation.module != "complaint":
                raise ConversationValidationError(
                    "The specified conversation belongs to a different module."
                )

        # 3. Persist incoming user turn
        ConversationService.add_user_message(
            db,
            conversation_id=conversation.id,
            user_id=user_id,
            content=clean_message,
            stage="emergency_triage" if emergency.is_emergency else "complaint_intake",
            is_emergency=emergency.is_emergency,
            metadata_json={"attachment_ids": list(attachment_ids or [])} if attachment_ids else None,
        )

        # 4. Extract conservative structured facts
        case_info = extract_case_information(
            clean_message,
            existing_case_info=conversation.case_information,
            attachment_ids=attachment_ids,
            is_emergency=emergency.is_emergency,
        )

        # 5. Consult PostgreSQL legal_provisions if any verified rows exist
        db_provisions = _consult_legal_provisions(
            db,
            category=case_info.case_category,
            message=clean_message,
        )
        db_context_lines = [
            f"- {p.law_name} {p.provision_number} ({p.title}): {p.legal_text[:300]}"
            for p in db_provisions
        ]
        extra_context = (
            "VERIFIED LEGAL_PROVISIONS DATABASE RECORDS:\n" + "\n".join(db_context_lines)
            if db_context_lines
            else None
        )

        # 6. Retrieve legal context based on case category & generate preliminary legal info
        limitations: list[str] = [_UNINDEXED_STATUTES_LIMITATION]
        if attachment_ids:
            limitations.append(_ATTACHMENT_OCR_LIMITATION)

        citations: list[CitationOut] = []
        raw_citations: list[Any] = []
        provisions_out: list[ComplaintProvisionOut] = [
            ComplaintProvisionOut(
                law_name=p.law_name,
                provision_number=p.provision_number,
                title=p.title,
                source="legal_provisions_db",
                applicability_note="Consulted from verified PostgreSQL legal_provisions table; confirm applicability with a qualified advocate.",
                temporal_note=case_info.temporal_statute_guidance,
            )
            for p in db_provisions
        ]

        rag_failed = False
        has_sufficient_context = False
        rag_answer_text = ""
        retriever_used = "none"

        try:
            retriever_type = self._select_retriever_for_category(case_info.case_category)

            if retriever_type == "bns":
                # Use BNS retrieval for criminal law queries
                bns_result = self._bns_rag.answer_question(
                    clean_message,
                    language=language,
                )
                has_sufficient_context = bns_result.has_sufficient_context
                rag_answer_text = bns_result.answer
                retriever_used = "bns"

                # Convert BNS citations to CitationOut format
                for cit in bns_result.citations:
                    citations.append(CitationOut(
                        source_id=cit.chunk_id,
                        source=cit.source_file,
                        unit_type=cit.chunk_type,
                        article_number=cit.section_number,
                        article_title=cit.section_title,
                        provision_status=cit.commencement_status,
                        is_synthetic=False,
                        retrieval_channels=["bns_bm25"],
                        bm25_rank=cit.rank,
                        bm25_score=cit.score,
                        excerpt=cit.excerpt or "",
                    ))
                    # Add BNS provisions to provisions_out
                    if cit.section_number:
                        provisions_out.append(
                            ComplaintProvisionOut(
                                law_name=cit.act_name,
                                provision_number=f"Section {cit.section_number}"
                                    + (f"({cit.subsection_number})" if cit.subsection_number else ""),
                                title=cit.section_title or f"BNS Section {cit.section_number}",
                                source=cit.source_file,
                                applicability_note=(
                                    f"BNS 2023 provision (commencement: {cit.commencement_status}). "
                                    "Confirm applicability with a qualified advocate."
                                ),
                                temporal_note=case_info.temporal_statute_guidance,
                            )
                        )

                # Add BNS-specific limitations
                for w in bns_result.warnings:
                    if w not in limitations:
                        limitations.append(w)
                if bns_result.commencement_status != "in_force":
                    limitations.append(
                        f"BNS commencement status: {bns_result.commencement_status}. "
                        "Provisions may not be in force; verify with advocate."
                    )

            else:
                # Use Constitution retrieval for non-criminal queries
                rag_result = self.constitution_rag.answer_question(
                    clean_message,
                    language=language,
                    extra_context=extra_context,
                )
                has_sufficient_context = rag_result.has_sufficient_context
                rag_answer_text = rag_result.answer
                raw_citations = list(rag_result.citations)
                retriever_used = "constitution"
                citations = [CitationOut(**c.to_dict()) for c in rag_result.citations]
                for lim in rag_result.limitations:
                    if lim not in limitations:
                        limitations.append(lim)
                for cit in rag_result.citations:
                    if cit.article_number or cit.schedule_number or cit.appendix_number:
                        label = (
                            f"Article {cit.article_number}"
                            if cit.article_number
                            else (
                                f"Schedule {cit.schedule_number}"
                                if cit.schedule_number
                                else f"Appendix {cit.appendix_number}"
                            )
                        )
                        provisions_out.append(
                            ComplaintProvisionOut(
                                law_name="Constitution of India",
                                provision_number=label,
                                title=cit.article_title or cit.unit_type or label,
                                source=cit.source,
                                applicability_note="Retrieved from Constitution v2 corpus as preliminary constitutional context; does not establish an offence.",
                                temporal_note=None,
                            )
                        )

        except RAGServiceError:
            rag_failed = True
            if not emergency.is_emergency:
                raise
            limitations.append(
                "LLM answer generation was unavailable during emergency triage; rule-based 112 safety guidance was returned."
            )
        except Exception as e:
            # Catch BNSRAGServiceError and other exceptions
            rag_failed = True
            if not emergency.is_emergency:
                raise
            limitations.append(
                f"Legal retrieval service unavailable ({type(e).__name__}); rule-based guidance returned."
            )

        # Compose safe response text (always leading with 112 guidance on emergency)
        if emergency.is_emergency:
            if rag_failed or not rag_answer_text:
                final_text = emergency.guidance_message
            else:
                final_text = f"{emergency.guidance_message}\n\n---\n\n{rag_answer_text}"
        else:
            final_text = rag_answer_text

        next_steps = [
            "If you face any immediate threat to life or safety, call 112 immediately.",
            "Preserve dated documentary evidence (messages, receipts, notices, medical/bank records).",
            "Consult a qualified advocate to confirm exact applicable BNS/IPC/statutory provisions and formal filing strategy.",
        ]

        assessment_out = LegalAssessmentOut(
            complaint_summary=(
                f"Preliminary intake for {case_info.case_category}. "
                "This summary provides general legal information only and does not determine that an offence occurred or predict legal outcomes."
            ),
            has_sufficient_context=has_sufficient_context or bool(db_provisions),
            provisions=provisions_out,
            applicability_explanation=final_text,
            missing_information=case_info.missing_information,
            recommended_next_steps=next_steps,
            ipc_bns_temporal_note=case_info.temporal_statute_guidance,
            limitations=limitations,
            disclaimer=DEFAULT_DISCLAIMER,
        )

        # 7. Persist assistant response, citations, assessment, and updated case_information atomically
        assistant_msg = ConversationService.add_assistant_turn(
            db,
            conversation_id=conversation.id,
            user_id=user_id,
            content=final_text,
            stage=case_info.stage,
            is_emergency=emergency.is_emergency,
            metadata_json={
                "emergency_triggers": emergency.matched_triggers,
                "has_sufficient_context": assessment_out.has_sufficient_context,
                "attachment_ids": list(attachment_ids or []),
                "retriever_used": retriever_used,
            },
            citations=raw_citations,
            assessment={
                "assessment_type": "complaint",
                "summary": assessment_out.complaint_summary,
                "is_emergency": emergency.is_emergency,
                "case_information": case_info.model_dump(),
                "provisions": [p.model_dump() for p in provisions_out],
                "recommended_next_steps": next_steps,
                "limitations": limitations,
                "structured_payload": assessment_out.model_dump(),
            },
            updated_case_information=case_info.model_dump(),
        )

        return ComplaintChatResponse(
            conversation_id=conversation.id,
            message=_message_to_schema(assistant_msg),
            case_information=case_info,
            legal_assessment=assessment_out,
            citations=citations,
            limitations=limitations,
            is_emergency=emergency.is_emergency,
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
            module="complaint",
            limit=limit,
            offset=offset,
        )
        return [ConversationSummaryOut.model_validate(r) for r in rows]

    @staticmethod
    def get_conversation_detail(
        db: Session,
        *,
        conversation_id: UUID,
        user_id: UUID,
    ) -> ComplaintConversationDetailOut:
        conversation = ConversationService.get_user_conversation(
            db,
            conversation_id=conversation_id,
            user_id=user_id,
            load_messages=True,
        )
        if conversation.module != "complaint":
            raise ConversationValidationError(
                "The specified conversation belongs to a different module."
            )
        return ComplaintConversationDetailOut(
            id=conversation.id,
            title=conversation.title,
            module=conversation.module,
            language=conversation.language,
            linked_complaint_id=conversation.linked_complaint_id,
            case_information=conversation.case_information,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            messages=[_message_to_schema(m) for m in (conversation.messages or [])],
        )
