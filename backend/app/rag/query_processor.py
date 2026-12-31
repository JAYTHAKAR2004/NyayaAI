"""Language-aware legal query preprocessing for M2-05 Hybrid RAG (en / hi / gu).

Guarantees:
- Always preserves ``original_query`` verbatim alongside ``normalized_query``.
- Never strips, translates, or rewrites statutory Article/Section identifiers.
- Explicitly distinguishes historical IPC (1860) from BNS (2023, effective 1 July 2024)
  so callers never silently substitute one statute for the other.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Literal

SupportedLanguage = Literal["en", "hi", "gu", "auto", "mixed"]
LawFramework = Literal["constitution", "bns", "ipc", "bnss", "mixed", "unknown"]

_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s+")

_DEVANAGARI_DIGIT_MAP = str.maketrans("०१२३४५६७८९", "0123456789")
_GUJARATI_DIGIT_MAP = str.maketrans("૦૧૨૩૪૫૬૭૮૯", "0123456789")

_ARTICLE_RE = re.compile(
    r"(?:\barticle|\bart\.?|अनुच्छेद|અનુચ્છેદ)\s*(\d{1,3}[A-Za-z]?(?:\([0-9A-Za-z]+\))*)",
    re.IGNORECASE,
)
_SECTION_RE = re.compile(
    r"(?:\bsection|\bsec\.?|\bs\.?|धारा|કલમ)\s*(\d{1,3}[A-Za-z]?(?:\([0-9A-Za-z]+\))*)",
    re.IGNORECASE,
)

_IPC_RE = re.compile(r"\b(?:ipc|indian penal code|1860)\b", re.IGNORECASE)
_BNS_RE = re.compile(r"\b(?:bns|bharatiya nyaya sanhita|nyaya sanhita)\b", re.IGNORECASE)
_BNSS_RE = re.compile(r"\b(?:bnss|bharatiya nagarik suraksha sanhita|crpc|criminal procedure)\b", re.IGNORECASE)
_CONST_RE = re.compile(
    r"\b(?:constitution|constitutional|fundamental rights?|fundamental dut(?:y|ies)|directive principles?|"
    r"preamble|schedules?|amendments?|articles?|art\.)\b|संविधान|अनुच्छेद|બંધારણ|અનુચ્છેદ",
    re.IGNORECASE,
)

IPC_BNS_TEMPORAL_NOTICE = (
    "IPC (1860) and BNS (2023) are legally distinct and never interchangeable. "
    "BNS generally commenced on 1 July 2024 (S.O. 850(E), 23 February 2024), excluding Section 106(2). "
    "Pre-commencement offences remain governed by IPC (1860) under savings provisions."
)


def _normalize_digits(text: str) -> str:
    return text.translate(_DEVANAGARI_DIGIT_MAP).translate(_GUJARATI_DIGIT_MAP)


def detect_query_script(text: str) -> Literal["en", "hi", "gu", "mixed"]:
    """Detect dominant script across Latin (en), Devanagari (hi), and Gujarati (gu)."""
    has_lat = False
    has_dev = False
    has_guj = False
    for ch in text:
        code = ord(ch)
        if 0x0900 <= code <= 0x097F:
            has_dev = True
        elif 0x0A80 <= code <= 0x0AFF:
            has_guj = True
        elif ("A" <= ch <= "Z") or ("a" <= ch <= "z"):
            has_lat = True
    scripts = sum((has_lat, has_dev, has_guj))
    if scripts > 1:
        return "mixed"
    if has_dev:
        return "hi"
    if has_guj:
        return "gu"
    return "en"


def _unique_preserve_order(items: list[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        key = item.upper()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return tuple(out)


@dataclass(frozen=True, slots=True)
class ProcessedLegalQuery:
    """Immutable preprocessed representation preserving verbatim original text and legal IDs."""

    original_query: str
    normalized_query: str
    requested_language: str
    detected_language: Literal["en", "hi", "gu", "mixed"]
    article_numbers: tuple[str, ...]
    section_numbers: tuple[str, ...]
    law_framework: LawFramework
    mentions_ipc: bool
    mentions_bns: bool
    mentions_bnss: bool
    mentions_constitution: bool
    temporal_warning: str | None


class LegalQueryProcessor:
    """Deterministic multilingual legal query normalizer & identifier extractor."""

    def __init__(self, *, max_query_length: int = 1000) -> None:
        if type(max_query_length) is not int or max_query_length <= 0:
            raise ValueError("max_query_length must be a positive integer.")
        self._max_query_length = max_query_length

    def process(
        self,
        query: str,
        *,
        language: str = "auto",
    ) -> ProcessedLegalQuery:
        if not isinstance(query, str):
            raise ValueError("query must be a string.")
        cleaned_raw = _CONTROL_CHAR_RE.sub("", query).strip()
        if not cleaned_raw:
            raise ValueError("query must not be empty.")
        if len(cleaned_raw) > self._max_query_length:
            raise ValueError(f"query exceeds maximum length of {self._max_query_length} characters.")

        requested_lang = (language or "auto").strip().lower()
        if requested_lang not in ("en", "hi", "gu", "auto"):
            raise ValueError("language must be one of: 'en', 'hi', 'gu', 'auto'.")

        nfc = unicodedata.normalize("NFC", cleaned_raw)
        normalized = _WHITESPACE_RE.sub(" ", nfc).strip()
        id_scan_text = _normalize_digits(normalized)

        articles = _unique_preserve_order([m.group(1) for m in _ARTICLE_RE.finditer(id_scan_text)])
        sections = _unique_preserve_order([m.group(1) for m in _SECTION_RE.finditer(id_scan_text)])

        mentions_ipc = bool(_IPC_RE.search(id_scan_text))
        mentions_bns = bool(_BNS_RE.search(id_scan_text))
        mentions_bnss = bool(_BNSS_RE.search(id_scan_text))
        mentions_const = bool(_CONST_RE.search(id_scan_text)) or bool(articles)

        active_frameworks = sum((mentions_const, mentions_bns, mentions_ipc, mentions_bnss))
        if active_frameworks > 1:
            framework: LawFramework = "mixed"
        elif mentions_ipc:
            framework = "ipc"
        elif mentions_bns:
            framework = "bns"
        elif mentions_bnss:
            framework = "bnss"
        elif mentions_const:
            framework = "constitution"
        else:
            framework = "unknown"

        temporal_warning: str | None = IPC_BNS_TEMPORAL_NOTICE if mentions_ipc else None
        detected = detect_query_script(normalized)

        return ProcessedLegalQuery(
            original_query=cleaned_raw,
            normalized_query=normalized,
            requested_language=requested_lang,
            detected_language=detected,
            article_numbers=articles,
            section_numbers=sections,
            law_framework=framework,
            mentions_ipc=mentions_ipc,
            mentions_bns=mentions_bns,
            mentions_bnss=mentions_bnss,
            mentions_constitution=mentions_const,
            temporal_warning=temporal_warning,
        )
