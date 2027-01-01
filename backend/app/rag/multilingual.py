"""Provider-independent multilingual legal query support for M2-13 (en / hi / gu / mixed).

Guarantees:
- Reuses `LegalQueryProcessor` and `detect_query_script` (zero duplication).
- Preserves exact statutory Article/Section numbers and Devanagari/Gujarati numeral
  equivalents without translating citation identifiers incorrectly.
- Deterministic offline fallback never calls Gemini or invents statutory translations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import re
from typing import Protocol

from app.rag.query_processor import LegalQueryProcessor, _normalize_digits, detect_query_script

# Deterministic offline legal keyword bridges (strictly lexical lookup hints for retrieval,
# NEVER presented as authoritative statutory translations).
_OFFLINE_LEGAL_TERM_MAP: dict[str, str] = {
    "अनुच्छेद": "Article",
    "धारा": "Section",
    "संविधान": "Constitution",
    "मौलिक अधिकार": "fundamental rights",
    "जीवन और व्यक्तिगत स्वतंत्रता": "life and personal liberty",
    "समानता": "equality",
    "उपचार": "remedies",
    "हत्या": "murder",
    "चोरी": "theft",
    "दंड": "punishment",
    "सजा": "punishment",
    "અનુચ્છેદ": "Article",
    "કલમ": "Section",
    "બંધારણ": "Constitution",
    "મૂળભૂત અધિકારો": "fundamental rights",
    "જીવન અને વ્યક્તિગત સ્વતંત્રતા": "life and personal liberty",
    "સમાનતા": "equality",
    "ઉપચાર": "remedies",
    "ખૂન": "murder",
    "ચોરી": "theft",
    "સજા": "punishment",
}

_PROTECTED_ID_RE = re.compile(
    r"\b(?:article|art\.?|section|sec\.?|s\.?)\s*\d{1,3}[A-Za-z]?(?:\([0-9A-Za-z]+\))*",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class MultilingualQueryResult:
    """Structured result preserving verbatim user input and original citation IDs."""

    original_query: str
    retrieval_query: str
    detected_language: str
    requested_language: str
    effective_response_language: str
    article_numbers: tuple[str, ...]
    section_numbers: tuple[str, ...]
    protected_identifiers: tuple[str, ...]
    translation_provider: str
    translation_mode: str
    translation_uncertainty: bool
    translation_note: str | None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class TranslationProvider(Protocol):
    """Provider-independent interface for optional query translation."""

    name: str

    def bridge_to_english_retrieval_query(self, text: str, detected_language: str) -> tuple[str, bool, str | None]:
        """Return `(retrieval_query, has_uncertainty, limitation_note)`."""


class OfflineFallbackTranslationProvider:
    """Deterministic offline lexical term bridge (zero external API calls)."""

    name = "offline_lexical_bridge_v1"

    def bridge_to_english_retrieval_query(self, text: str, detected_language: str) -> tuple[str, bool, str | None]:
        digit_norm = _normalize_digits(text)
        if detected_language == "en":
            return digit_norm, False, None

        bridged = digit_norm
        matched_any = False
        for src_term, eng_term in sorted(_OFFLINE_LEGAL_TERM_MAP.items(), key=lambda kv: -len(kv[0])):
            if src_term in bridged:
                bridged = bridged.replace(src_term, f" {eng_term} ")
                matched_any = True
        bridged = re.sub(r"\s+", " ", bridged).strip()

        note = (
            "Offline lexical term bridging used for retrieval only; official English statutory text "
            "and original Article/Section identifiers remain authoritative."
        )
        # If no known legal term matched in non-English text, flag translation uncertainty honestly.
        uncertainty = not matched_any
        if uncertainty:
            note = (
                "Non-English query contains terminology outside the offline legal glossary; "
                "translation uncertainty flagged."
            )
        return bridged, uncertainty, note


def analyze_multilingual_query(
    query: str,
    *,
    requested_language: str = "auto",
    processor: LegalQueryProcessor | None = None,
    translator: TranslationProvider | None = None,
) -> MultilingualQueryResult:
    """Analyze language, normalize numerals, preserve legal IDs, and bridge offline retrieval terms."""
    qp = processor or LegalQueryProcessor()
    tx = translator or OfflineFallbackTranslationProvider()

    processed = qp.process(query, language=requested_language)
    detected = detect_query_script(processed.original_query)
    req_lang = (requested_language or "auto").strip().lower()

    if req_lang in ("en", "hi", "gu"):
        eff_resp_lang = req_lang
    elif detected in ("hi", "gu"):
        eff_resp_lang = detected
    else:
        eff_resp_lang = "en"

    retrieval_query, uncertainty, note = tx.bridge_to_english_retrieval_query(
        processed.normalized_query,
        detected,
    )
    protected_ids = tuple(m.group(0) for m in _PROTECTED_ID_RE.finditer(retrieval_query))

    return MultilingualQueryResult(
        original_query=processed.original_query,
        retrieval_query=retrieval_query,
        detected_language=detected,
        requested_language=req_lang,
        effective_response_language=eff_resp_lang,
        article_numbers=processed.article_numbers,
        section_numbers=processed.section_numbers,
        protected_identifiers=protected_ids,
        translation_provider=tx.name,
        translation_mode="offline_deterministic" if detected != "en" else "passthrough_en",
        translation_uncertainty=uncertainty,
        translation_note=note,
    )
