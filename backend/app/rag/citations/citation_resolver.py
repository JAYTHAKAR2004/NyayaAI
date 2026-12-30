"""Mandatory citation resolution & prompt-injection boundary for M2-05 Hybrid RAG.

Guarantees:
- Never invents provision numbers or cites documents that were not retrieved.
- Marks citations lacking verifiable source metadata (act/document, checksum, reference)
  as ``verification_status="unverified"`` rather than asserting authority.
- Treats all retrieved legal passage text as untrusted data (flags prompt-injection
  patterns and provides explicit delimiter framing for downstream M2-06 LLM prompts).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Any, Literal

VerificationStatus = Literal["verified", "unverified"]

_PROMPT_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(?:your\s+)?(?:system|developer)\s+(?:prompt|instructions)", re.IGNORECASE),
    re.compile(r"\b(?:system|developer)\s*:\s*you\s+are\b", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
)


def detect_prompt_injection_patterns(text: str) -> tuple[str, ...]:
    """Detect suspicious instruction-override markers inside retrieved text."""
    if not text:
        return ()
    hits: list[str] = []
    for pat in _PROMPT_INJECTION_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern[:48])
    return tuple(hits)


def frame_untrusted_passage(text: str, *, citation_label: str) -> str:
    """Wrap retrieved passage text as explicitly delimited untrusted source data."""
    safe_label = " ".join((citation_label or "unverified_source").split())[:120]
    cleaned = (text or "").replace("</retrieved_source>", "[/retrieved_source]")
    return (
        f'<retrieved_source label="{safe_label}" trust="untrusted_data">\n'
        f"{cleaned}\n"
        "</retrieved_source>"
    )


@dataclass(frozen=True, slots=True)
class ResolvedCitation:
    """Traceable legal source citation bound to a single retrieved chunk."""

    chunk_id: str
    document_id: str
    act_name: str
    document_type: str
    provision_type: str
    provision_number: str
    clause_or_subsection: str | None
    part: str | None
    chapter: str | None
    version: str | None
    effective_from: str | None
    effective_to: str | None
    commencement_status: str | None
    source_authority: str | None
    source_reference: str | None
    source_sha256: str | None
    exact_passage: str
    verified: bool
    verification_status: VerificationStatus
    unverified_reason: str | None
    injection_warning: bool

    def to_label(self) -> str:
        prov = f"{self.provision_type.title()} {self.provision_number}".strip()
        if self.clause_or_subsection:
            prov = f"{prov}({self.clause_or_subsection})"
        base = f"{self.act_name} — {prov}".strip(" —")
        if self.commencement_status == "not_in_force":
            base = f"{base} [NOT IN FORCE]"
        return base or self.chunk_id

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["label"] = self.to_label()
        return data


class CitationResolver:
    """Resolves retrieved candidate metadata strictly without fabricating legal citations."""

    def resolve(self, candidate: dict[str, Any]) -> ResolvedCitation:
        meta = candidate.get("metadata") or {}
        chunk_id = str(candidate.get("chunk_id") or candidate.get("id") or meta.get("chunk_id") or "").strip()
        content = str(candidate.get("content") or candidate.get("text") or "").strip()

        act_name = str(meta.get("act_name") or meta.get("document_title") or "").strip()
        doc_type = str(meta.get("document_type") or "").strip()
        doc_id = str(meta.get("document_id") or doc_type or "").strip()
        provision_type = str(meta.get("provision_type") or "").strip()
        provision_number = str(
            meta.get("provision_number")
            or meta.get("article_number")
            or meta.get("section_number")
            or ""
        ).strip()
        if not provision_type:
            if meta.get("article_number"):
                provision_type = "article"
            elif meta.get("section_number"):
                provision_type = "section"
            else:
                provision_type = str(meta.get("unit_type") or "passage").strip()

        clause = meta.get("clause_number") or meta.get("subsection_number") or None
        part = str(meta.get("part_number") or meta.get("part") or "").strip() or None
        chapter = str(meta.get("chapter_number") or meta.get("chapter") or "").strip() or None
        version = str(meta.get("version") or meta.get("corpus_version") or meta.get("source_version") or "").strip() or None
        effective_from = str(meta.get("effective_from") or "").strip() or None
        effective_to = str(meta.get("effective_to") or meta.get("effective_until") or "").strip() or None
        commencement_status = str(meta.get("commencement_status") or "").strip() or None
        source_authority = str(meta.get("source_authority") or meta.get("publisher") or "").strip() or None
        source_ref = str(
            meta.get("source_reference")
            or meta.get("source_url")
            or meta.get("source_file")
            or meta.get("source")
            or ""
        ).strip() or None
        source_sha = str(
            meta.get("source_sha256")
            or meta.get("source_checksum")
            or meta.get("source_text_hash")
            or ""
        ).strip() or None

        is_synthetic = meta.get("is_synthetic") is True
        missing: list[str] = []
        if not chunk_id:
            missing.append("chunk_id")
        if not act_name:
            missing.append("act_name")
        if not source_ref:
            missing.append("source_reference")
        if not source_sha:
            missing.append("source_checksum")
        if not content:
            missing.append("passage_text")
        if is_synthetic:
            missing.append("synthetic_record")

        verified = len(missing) == 0
        unverified_reason = None if verified else f"Unverified: {', '.join(missing)}"
        injection_hits = detect_prompt_injection_patterns(content)

        return ResolvedCitation(
            chunk_id=chunk_id,
            document_id=doc_id,
            act_name=act_name or "Unknown Legal Source",
            document_type=doc_type or "unknown",
            provision_type=provision_type,
            provision_number=provision_number,
            clause_or_subsection=str(clause) if clause is not None else None,
            part=part,
            chapter=chapter,
            version=version,
            effective_from=effective_from,
            effective_to=effective_to,
            commencement_status=commencement_status,
            source_authority=source_authority,
            source_reference=source_ref,
            source_sha256=source_sha,
            exact_passage=content,
            verified=verified,
            verification_status="verified" if verified else "unverified",
            unverified_reason=unverified_reason,
            injection_warning=bool(injection_hits),
        )
