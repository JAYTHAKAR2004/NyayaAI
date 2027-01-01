"""Conversation-aware follow-up query resolution for M2-13.

Security & Legal Grounding Guarantees:
- Never treats prior assistant-generated prose as authoritative legal evidence.
- Prior turns are used strictly to resolve legal provision referents (e.g., "its",
  "this provision", "that section") so FRESH retrieval is always executed.
- Preserves verbatim `original_query` separately from `resolved_query`.
- If multiple distinct provisions were discussed and the follow-up referent is
  ambiguous, returns `needs_clarification=True` instead of guessing.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Literal

from app.rag.query_processor import _normalize_digits

ResolutionStatus = Literal["explicit", "resolved", "needs_clarification", "no_prior_context", "standalone"]

_EXPLICIT_ART_RE = re.compile(r"\b(?:article|art\.?)\s*(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)
_EXPLICIT_SEC_RE = re.compile(r"\b(?:section|sec\.?)\s*(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)
_FOLLOWUP_PRONOUN_RE = re.compile(
    r"\b(?:it|its|this provision|that provision|this article|that article|this section|that section|"
    r"same provision|above provision|these provisions|those provisions|simpler language|"
    r"simple language|what about exceptions?|punishment mentioned|applicability|key conditions?|"
    r"related article|important exceptions?)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FollowUpResolution:
    """Immutable result of contextual follow-up resolution."""

    original_query: str
    resolved_query: str
    intent: Literal["standalone", "followup", "clarification_required"]
    resolution_status: ResolutionStatus
    referenced_provisions: tuple[str, ...]
    needs_clarification: bool
    clarification_prompt: str | None
    document_type_hint: Literal["constitution", "bns", "ipc"] | None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _extract_provisions_from_text(text: str) -> list[tuple[str, str]]:
    """Return ordered list of `(label, doc_type)` pairs found in text."""
    norm = _normalize_digits(text or "")
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for m in _EXPLICIT_ART_RE.finditer(norm):
        label = f"Article {m.group(1).upper()}"
        if label not in seen:
            seen.add(label)
            found.append((label, "constitution"))
    for m in _EXPLICIT_SEC_RE.finditer(norm):
        label = f"Section {m.group(1).upper()}"
        dtype = "ipc" if re.search(r"\bipc\b", norm, re.IGNORECASE) else "bns"
        key = f"{label} ({dtype.upper()})"
        if key not in seen:
            seen.add(key)
            found.append((key if dtype == "ipc" else f"{label} BNS", dtype))
    return found


class ContextualFollowUpResolver:
    """Deterministic resolver mapping ambiguous follow-up pronouns to prior legal provisions."""

    @staticmethod
    def resolve(
        question: str,
        history: list[dict[str, str]] | None = None,
    ) -> FollowUpResolution:
        cleaned = (question or "").strip()
        explicit = _extract_provisions_from_text(cleaned)
        if explicit:
            labels = tuple(label for label, _dt in explicit)
            dtypes = {dt for _label, dt in explicit}
            dt_hint = next(iter(dtypes)) if len(dtypes) == 1 else None
            return FollowUpResolution(
                original_query=cleaned,
                resolved_query=cleaned,
                intent="standalone",
                resolution_status="explicit",
                referenced_provisions=labels,
                needs_clarification=False,
                clarification_prompt=None,
                document_type_hint=dt_hint,  # type: ignore[arg-type]
            )

        if not _FOLLOWUP_PRONOUN_RE.search(cleaned):
            return FollowUpResolution(
                original_query=cleaned,
                resolved_query=cleaned,
                intent="standalone",
                resolution_status="standalone",
                referenced_provisions=(),
                needs_clarification=False,
                clarification_prompt=None,
                document_type_hint=None,
            )

        if not history:
            return FollowUpResolution(
                original_query=cleaned,
                resolved_query=cleaned,
                intent="clarification_required",
                resolution_status="no_prior_context",
                referenced_provisions=(),
                needs_clarification=True,
                clarification_prompt=(
                    "Please specify which Constitutional Article or BNS Section your question refers to."
                ),
                document_type_hint=None,
            )

        # Prefer recent USER turns first so assistant commentary never drives referent guessing.
        user_turns = [t for t in reversed(history[-6:]) if t.get("role") == "user"]
        provisions: list[tuple[str, str]] = []
        seen_labels: set[str] = set()
        for turn in user_turns:
            for label, dt in _extract_provisions_from_text(turn.get("content") or ""):
                if label not in seen_labels:
                    seen_labels.add(label)
                    provisions.append((label, dt))

        if len(provisions) == 0:
            return FollowUpResolution(
                original_query=cleaned,
                resolved_query=cleaned,
                intent="clarification_required",
                resolution_status="no_prior_context",
                referenced_provisions=(),
                needs_clarification=True,
                clarification_prompt=(
                    "I could not identify a specific Article or Section from your previous messages. "
                    "Please name the provision you would like explained."
                ),
                document_type_hint=None,
            )

        if len(provisions) > 1:
            options = ", ".join(label for label, _dt in provisions[:4])
            return FollowUpResolution(
                original_query=cleaned,
                resolved_query=cleaned,
                intent="clarification_required",
                resolution_status="needs_clarification",
                referenced_provisions=tuple(label for label, _dt in provisions),
                needs_clarification=True,
                clarification_prompt=(
                    f"Multiple provisions were discussed earlier ({options}). "
                    "Which specific provision would you like me to explain?"
                ),
                document_type_hint=None,
            )

        target_label, target_dtype = provisions[0]
        resolved = f"{target_label} — {cleaned}"
        return FollowUpResolution(
            original_query=cleaned,
            resolved_query=resolved,
            intent="followup",
            resolution_status="resolved",
            referenced_provisions=(target_label,),
            needs_clarification=False,
            clarification_prompt=None,
            document_type_hint=target_dtype,  # type: ignore[arg-type]
        )


def compute_evidence_quality_label(
    *,
    status: str,
    verified_citation_count: int,
    has_exact_identifier_match: bool = False,
    abstained: bool = False,
) -> Literal[
    "Strong source match",
    "Supporting source match",
    "Limited source evidence",
    "Insufficient evidence",
]:
    """Return honest qualitative evidence-quality label (never a fake probability)."""
    if abstained or status != "grounded" or verified_citation_count <= 0:
        return "Insufficient evidence"
    if has_exact_identifier_match and verified_citation_count >= 1:
        return "Strong source match"
    if verified_citation_count >= 2:
        return "Supporting source match"
    return "Limited source evidence"
