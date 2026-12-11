"""Dedicated offline BM25 retrieval engine for the Bharatiya Nyaya Sanhita (BNS), 2023.

Key invariants:
1. Completely isolated from Constitution retrieval and chunks (`constitution_chunks_v2`).
2. Strictly offline: loads deterministic chunks from `bns_chunks.jsonl` with zero network,
   embedding, Gemini/LLM, ChromaDB, or PostgreSQL calls.
3. Commencement status (`in_force`, `not_in_force`, `status_unverified`) is grounded
   exclusively in the verified Phase 9.1 source/commencement audit manifest
   (`bns_source_manifest.json`) and matched against chunk `source_sha256` — never
   guessed or inferred solely from section numbers.
4. Enforces Section 106(2) `NOT_IN_FORCE` safeguards (`S.O. 850(E)`, 2024-02-23) and
   honest abstention when requested sections or criminal-law concepts are absent.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from rank_bm25 import BM25Okapi

BACKEND_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_BNS_CHUNKS_PATH = Path("data/legal_corpus/bns/bns_chunks.jsonl")
DEFAULT_BNS_SOURCE_MANIFEST_PATH = Path("data/legal_sources/bns/bns_source_manifest.json")

CommencementStatus = Literal["in_force", "not_in_force", "status_unverified"]

_REQUIRED_CHUNK_FIELDS = (
    "chunk_id",
    "section_number",
    "content",
    "act_name",
    "act_number",
    "chapter_number",
    "chapter_title",
    "source_file",
    "source_page_start",
    "source_sha256",
)

_ENGLISH_STOPWORDS = frozenset(
    {
        "a", "an", "and", "another", "any", "are", "as", "at", "be", "been", "being",
        "but", "by", "can", "could", "did", "do", "does", "doing", "every", "for",
        "from", "had", "has", "have", "he", "her", "him", "his", "how", "i", "if",
        "in", "into", "is", "it", "its", "may", "me", "might", "more", "most", "my",
        "no", "not", "of", "on", "only", "or", "other", "our", "out", "please",
        "regarding", "shall", "she", "should", "so", "some", "someone", "something",
        "such", "tell", "than", "that", "the", "their", "them", "these", "they",
        "this", "those", "through", "to", "under", "upon", "us", "was", "we", "were",
        "what", "when", "where", "which", "who", "whom", "why", "will", "with",
        "within", "without", "would", "you", "your",
    }
)

_GENERIC_BNS_QUERY_BOILERPLATE = frozenset(
    {
        "act", "applicable", "apply", "between", "bharatiya", "bns", "chapter",
        "clause", "commencement", "compare", "concern", "concerning", "concerns",
        "difference", "different", "distinguish", "enacted", "explain", "india",
        "indian", "law", "laws", "legal", "meaning", "nyaya", "offence", "offences",
        "provision", "provisions", "provisioned", "read", "related", "sanhita",
        "section", "sections", "sec", "secs", "state", "status", "subsection",
        "summary", "versus", "vs",
    }
)

_OUT_OF_CORPUS_MARKERS = frozenset(
    {
        "constitution", "constitutional", "article", "articles", "schedule",
        "bnss", "crpc", "bsa", "cpc", "gst", "income", "company", "companies",
        "arbitration", "contract", "limitation", "evidence",
    }
)

# Deterministic, statute-grounded legal vocabulary normalization & synonym expansion.
_LEGAL_TERM_SYNONYMS: dict[str, tuple[str, ...]] = {
    "homicide": ("culpable", "homicide", "death"),
    "kill": ("death", "murder", "culpable"),
    "killing": ("death", "murder", "culpable"),
    "murder": ("murder",),
    "murdered": ("murder",),
    "punish": ("punishment", "punished", "imprisonment"),
    "punishment": ("punishment", "punished", "imprisonment"),
    "punishments": ("punishment", "punished", "imprisonment"),
    "penalty": ("punishment", "punished", "imprisonment", "fine"),
    "sentence": ("punishment", "punished", "imprisonment"),
    "define": ("definitions", "defined", "means"),
    "defines": ("definitions", "defined", "means"),
    "definition": ("definitions", "defined", "means"),
    "definitions": ("definitions", "defined", "means"),
    "theft": ("theft", "stolen", "dishonestly"),
    "steal": ("theft", "dishonestly"),
    "stealing": ("theft", "dishonestly"),
    "stolen": ("theft", "stolen"),
    "robbery": ("robbery",),
    "rob": ("robbery",),
    "dacoity": ("dacoity",),
    "dacoit": ("dacoity",),
    "conspiracy": ("conspiracy", "agreement", "common", "object"),
    "conspire": ("conspiracy", "agreement"),
    "negligence": ("negligence", "rash", "negligent"),
    "negligent": ("negligent", "rash", "negligence"),
    "rash": ("rash", "negligent", "negligence"),
    "driving": ("driving", "vehicle", "rash", "negligent"),
    "accident": ("negligent", "rash", "driving"),
    "hit": ("driving", "vehicle", "escapes", "reporting"),
    "run": ("driving", "vehicle", "escapes", "reporting"),
    "escape": ("escapes", "reporting", "vehicle"),
    "escapes": ("escapes", "reporting", "vehicle"),
    "cheating": ("cheating", "deceives"),
    "cheat": ("cheating", "deceives"),
    "fraud": ("fraudulently", "cheating", "deceives"),
    "extortion": ("extortion",),
    "extort": ("extortion",),
    "defamation": ("defamation", "imputation", "reputation"),
    "defame": ("defamation", "reputation"),
    "organized": ("organised",),
    "lynching": ("group", "race", "caste", "community", "concert"),
    "mob": ("group", "concert", "unlawful", "assembly"),
    "self": ("private", "defence"),
    "defense": ("defence",),
    "defence": ("defence", "private"),
    "bribe": ("bribery", "gratification"),
    "bribery": ("bribery", "gratification"),
    "rape": ("rape",),
    "dowry": ("dowry",),
    "cruelty": ("cruelty",),
    "kidnapping": ("kidnapping",),
    "abduction": ("abducting", "abduction"),
    "abduct": ("abducting", "abduction"),
    "attempt": ("attempt",),
    "abetment": ("abetment", "abet"),
    "abet": ("abetment", "abet"),
    "assault": ("assault",),
    "hurt": ("hurt",),
    "grievous": ("grievous", "hurt"),
    "forgery": ("forgery", "forged"),
    "trespass": ("trespass",),
    "mischief": ("mischief",),
    "terrorism": ("terrorist",),
    "terrorist": ("terrorist",),
    "snatching": ("snatching",),
}

_SECTION_CLAUSE_REF_RE = re.compile(
    r"\b(?:sections?|secs?\.?|u/s|§)\s*"
    r"(\d{1,4}[A-Za-z]?)"
    r"(?:\s*\(\s*(\d{1,2})\s*\))?"
    r"(?:\s*\(\s*([a-z]{1,3}|[ivxlc]+)\s*\))?",
    re.IGNORECASE,
)
_SECTION_LIST_RE = re.compile(
    r"\b(?:sections?|secs?\.?)\s+(\d{1,4}[A-Za-z]?(?:\s*(?:,|and|&)\s*\d{1,4}[A-Za-z]?)+)",
    re.IGNORECASE,
)
_BARE_SUBSECTION_REF_RE = re.compile(
    r"\b(\d{1,3})\s*\(\s*(\d{1,2})\s*\)(?:\s*\(\s*([a-z]{1,3}|[ivxlc]+)\s*\))?",
    re.IGNORECASE,
)
_BARE_SINGLE_SECTION_RE = re.compile(r"^\s*(\d{1,4}[A-Za-z]?)\s*$")
_BNS_MENTION_RE = re.compile(r"\b(bns|bharatiya\s+nyaya\s+sanhita)\b", re.IGNORECASE)
_NON_BNS_STATUTE_ONLY_RE = re.compile(
    r"\b(ipc|indian\s+penal\s+code|crpc|code\s+of\s+criminal\s+procedure|bnss|"
    r"bharatiya\s+nagarik\s+suraksha\s+sanhita|bsa|bharatiya\s+sakshya|"
    r"evidence\s+act|income\s+tax|gst|constitution|article\s+\d+)\b",
    re.IGNORECASE,
)
_NON_BNS_ADJACENT_SEC_RE = re.compile(
    r"(?is)(?:"
    r"\b(?:ipc|indian\s+penal\s+code|crpc|code\s+of\s+criminal\s+procedure|bnss|bsa|evidence\s+act)\s*(?:sections?|secs?\.?|u/s|s\.?)?\s*\d{1,4}[a-z]?(?:\s*\([^)]+\))*"
    r"|"
    r"\b(?:sections?|secs?\.?|u/s)\s*\d{1,4}[a-z]?(?:\s*\([^)]+\))*\s*(?:of\s+(?:the\s+)?)?(?:ipc|indian\s+penal\s+code|crpc|bnss|bsa|evidence\s+act)\b"
    r")"
)
_PUNISHMENT_INTENT_WORDS = frozenset({"punishment", "punishments", "punish", "penalty", "sentence", "imprisonment"})
_DEFINITION_INTENT_WORDS = frozenset({"define", "defines", "definition", "definitions", "meaning"})
_SUBSTANTIVE_MODIFIER_WORDS = frozenset(
    {
        "punishment", "punishments", "punish", "punished", "penalty", "sentence",
        "imprisonment", "fine", "criminal", "define", "defines", "definition",
        "definitions", "meaning", "attempt", "causing",
    }
)


@dataclass(frozen=True)
class BNSExcludedProvision:
    """Verified excluded/non-commenced statutory provision from Phase 9.1 audit."""

    section_number: str
    subsection_number: str | None
    label: str
    effective_status: str
    notification_number: str
    notification_date: str | None
    last_verified_date: str | None
    operational_note: str


@dataclass(frozen=True)
class BNSCommencementRegistry:
    """Verified commencement status map backed by Phase 9.1 manifest."""

    verified: bool
    expected_source_sha256: str | None
    notification_number: str | None
    notification_date: str | None
    general_commencement_date: str | None
    excluded_by_section: dict[str, tuple[BNSExcludedProvision, ...]] = field(default_factory=dict)
    verification_warning: str | None = None


@dataclass(frozen=True)
class BNSChunkHit:
    """Single retrieved BNS chunk carrying complete statutory provenance and commencement status."""

    chunk_id: str
    chunk_index: int
    chunk_type: str
    content: str
    document_id: str
    document_type: str
    act_name: str
    act_number: str
    year: int
    chapter_number: str
    chapter_title: str
    section_number: str
    section_title: str | None
    subsection_number: str | None
    clause_number: str | None
    source_file: str
    source_page: int
    source_page_start: int
    source_page_end: int
    gazette_identifier: str
    source_sha256: str
    source_version: str
    extraction_method: str
    commencement_status: CommencementStatus
    commencement_note: str | None
    excluded_subsections: list[str]
    score: float
    bm25_score: float
    rank: int
    match_reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class BNSRetrievalResult:
    """Typed independent retrieval response for BNS 2023 queries."""

    query: str
    results: list[BNSChunkHit]
    has_sufficient_context: bool
    primary_section: str | None
    related_sections: list[str]
    retrieval_method: str
    relevance_score: float
    commencement_status: CommencementStatus
    warnings: list[str] = field(default_factory=list)
    abstention_reason: str | None = None
    corpus_chunk_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "query": self.query,
            "results": [item.to_dict() for item in self.results],
            "has_sufficient_context": self.has_sufficient_context,
            "primary_section": self.primary_section,
            "related_sections": list(self.related_sections),
            "retrieval_method": self.retrieval_method,
            "relevance_score": self.relevance_score,
            "commencement_status": self.commencement_status,
            "warnings": list(self.warnings),
            "abstention_reason": self.abstention_reason,
            "corpus_chunk_count": self.corpus_chunk_count,
        }


@dataclass(frozen=True)
class _SectionQueryRef:
    section_number: str
    subsection_number: str | None = None
    clause_number: str | None = None


@dataclass(frozen=True)
class _AnalyzedBNSQuery:
    cleaned_query: str
    query_lower: str
    explicit_refs: tuple[_SectionQueryRef, ...]
    explicit_section_numbers: tuple[str, ...]
    raw_tokens: tuple[str, ...]
    specific_tokens: tuple[str, ...]
    expanded_query: str
    wants_punishment: bool
    wants_definition: bool
    mentions_section_106_2_topic: bool
    out_of_corpus_markers: tuple[str, ...]


def resolve_bns_path(path: Path | str) -> Path:
    """Resolve a path relative to cwd first, then backend root."""
    candidate = Path(path)
    if candidate.is_absolute() or candidate.exists():
        return candidate
    return BACKEND_ROOT / candidate


def tokenize_bns_text(text: str, *, drop_generic_boilerplate: bool = False) -> list[str]:
    """Deterministically tokenize statutory text or queries for BM25 indexing and matching."""
    tokens: list[str] = []
    for raw in re.findall(r"[a-z0-9]+", (text or "").lower()):
        if raw in _ENGLISH_STOPWORDS:
            continue
        if drop_generic_boilerplate and raw in _GENERIC_BNS_QUERY_BOILERPLATE:
            continue
        tokens.append(raw)
    return tokens


def load_bns_chunks(chunks_jsonl_path: Path | str | None = None) -> list[dict[str, Any]]:
    """Load and validate BNS chunks read-only from `bns_chunks.jsonl`."""
    resolved = resolve_bns_path(chunks_jsonl_path or DEFAULT_BNS_CHUNKS_PATH)
    if not resolved.exists():
        raise FileNotFoundError(f"BNS chunks JSONL not found: {resolved}")

    chunks: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    with resolved.open("r", encoding="utf-8") as handle:
        for line_no, raw_line in enumerate(handle, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                record = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Malformed JSON at line {line_no} in {resolved}: {exc.msg}"
                ) from exc

            if not isinstance(record, dict):
                raise ValueError(
                    f"Malformed chunk record at line {line_no} in {resolved}: expected JSON object."
                )

            missing = [
                field_name
                for field_name in _REQUIRED_CHUNK_FIELDS
                if record.get(field_name) in (None, "")
            ]
            if missing:
                raise ValueError(
                    f"Invalid BNS chunk record at line {line_no} in {resolved}: missing required field(s) {missing}."
                )

            chunk_id = str(record["chunk_id"])
            if chunk_id in seen_ids:
                raise ValueError(
                    f"Duplicate BNS chunk_id '{chunk_id}' at line {line_no} in {resolved}."
                )
            seen_ids.add(chunk_id)

            chunks.append(dict(record))

    if not chunks:
        raise ValueError(f"BNS chunks corpus is empty: {resolved}")
    return chunks


def load_bns_commencement_registry(
    source_manifest_path: Path | str | None = DEFAULT_BNS_SOURCE_MANIFEST_PATH,
    *,
    commencement_audit: dict[str, Any] | None = None,
) -> BNSCommencementRegistry:
    """Load verified commencement audit data from the Phase 9.1 manifest."""
    if commencement_audit is not None:
        manifest_data: Any = commencement_audit
        manifest_label = "injected commencement audit"
    else:
        if source_manifest_path is None:
            return BNSCommencementRegistry(
                verified=False,
                expected_source_sha256=None,
                notification_number=None,
                notification_date=None,
                general_commencement_date=None,
                verification_warning=(
                    "No verified BNS commencement manifest was supplied; commencement status marked status_unverified."
                ),
            )
        resolved = resolve_bns_path(source_manifest_path)
        if not resolved.exists():
            return BNSCommencementRegistry(
                verified=False,
                expected_source_sha256=None,
                notification_number=None,
                notification_date=None,
                general_commencement_date=None,
                verification_warning=(
                    f"Verified BNS source manifest not found at {resolved}; commencement status marked status_unverified."
                ),
            )
        try:
            manifest_data = json.loads(resolved.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return BNSCommencementRegistry(
                verified=False,
                expected_source_sha256=None,
                notification_number=None,
                notification_date=None,
                general_commencement_date=None,
                verification_warning=(
                    f"Unable to parse BNS source manifest {resolved} ({exc}); commencement status marked status_unverified."
                ),
            )
        manifest_label = str(resolved)

    if not isinstance(manifest_data, dict):
        return BNSCommencementRegistry(
            verified=False,
            expected_source_sha256=None,
            notification_number=None,
            notification_date=None,
            general_commencement_date=None,
            verification_warning=(
                f"Invalid commencement manifest format in {manifest_label}; commencement status marked status_unverified."
            ),
        )

    doc_info = manifest_data.get("document") or {}
    artifacts = manifest_data.get("artifacts") or {}
    orig_bin = artifacts.get("original_official_binary") or {}
    expected_sha = str(orig_bin.get("sha256") or "").strip().lower() or None
    commencement = manifest_data.get("commencement")

    if not isinstance(commencement, dict) or doc_info.get("short_name") != "BNS_2023":
        return BNSCommencementRegistry(
            verified=False,
            expected_source_sha256=expected_sha,
            notification_number=None,
            notification_date=None,
            general_commencement_date=None,
            verification_warning=(
                f"Commencement audit metadata missing or incomplete in {manifest_label}; status marked status_unverified."
            ),
        )

    general_date = str(commencement.get("general_commencement_date") or "").strip() or None
    notif_num = str(commencement.get("notification_number") or "").strip() or None
    notif_date = str(commencement.get("notification_date") or "").strip() or None
    excluded_raw = commencement.get("excluded_provisions")
    if not general_date or not notif_num or not isinstance(excluded_raw, list):
        return BNSCommencementRegistry(
            verified=False,
            expected_source_sha256=expected_sha,
            notification_number=notif_num,
            notification_date=notif_date,
            general_commencement_date=general_date,
            verification_warning=(
                f"Commencement notification fields incomplete in {manifest_label}; status marked status_unverified."
            ),
        )

    grouped: dict[str, list[BNSExcludedProvision]] = defaultdict(list)
    for item in excluded_raw:
        if not isinstance(item, dict):
            return BNSCommencementRegistry(
                verified=False,
                expected_source_sha256=expected_sha,
                notification_number=notif_num,
                notification_date=notif_date,
                general_commencement_date=general_date,
                verification_warning=(
                    f"Malformed excluded_provisions entry in {manifest_label}; status marked status_unverified."
                ),
            )
        label = str(item.get("section") or "").strip()
        m = re.match(r"^(\d{1,3})(?:\((\d{1,2})\))?$", label)
        if not m:
            continue
        sec_num = str(int(m.group(1)))
        sub_num = m.group(2)
        grouped[sec_num].append(
            BNSExcludedProvision(
                section_number=sec_num,
                subsection_number=sub_num,
                label=label,
                effective_status=str(item.get("effective_status") or "NOT_IN_FORCE").strip(),
                notification_number=notif_num,
                notification_date=notif_date,
                last_verified_date=str(item.get("last_verified_date") or "").strip() or None,
                operational_note=str(item.get("operational_note") or "").strip(),
            )
        )

    return BNSCommencementRegistry(
        verified=True,
        expected_source_sha256=expected_sha,
        notification_number=notif_num,
        notification_date=notif_date,
        general_commencement_date=general_date,
        excluded_by_section={k: tuple(v) for k, v in grouped.items()},
    )


def _normalize_sec_token(raw_sec: str) -> str:
    stripped = raw_sec.strip()
    if stripped.isdigit():
        return str(int(stripped))
    return stripped.upper()


def _parse_section_references(query: str) -> tuple[_SectionQueryRef, ...]:
    """Extract explicit BNS section, subsection, and clause references deterministically."""
    cleaned = (query or "").strip()
    if not cleaned:
        return ()

    # Strip explicit references tagged to other statutes (e.g., "CrPC Section 154", "Section 420 IPC")
    sanitized_for_bns_secs = _NON_BNS_ADJACENT_SEC_RE.sub(" ", cleaned)

    refs: list[_SectionQueryRef] = []
    seen: set[tuple[str, str | None, str | None]] = set()

    def add_ref(sec: str, sub: str | None = None, cls: str | None = None) -> None:
        norm_sec = _normalize_sec_token(sec)
        norm_sub = str(int(sub)) if sub and sub.isdigit() else (sub or None)
        norm_cls = cls.lower() if cls else None
        key = (norm_sec, norm_sub, norm_cls)
        if key not in seen:
            seen.add(key)
            refs.append(
                _SectionQueryRef(
                    section_number=norm_sec,
                    subsection_number=norm_sub,
                    clause_number=norm_cls,
                )
            )

    for m in _SECTION_CLAUSE_REF_RE.finditer(sanitized_for_bns_secs):
        add_ref(m.group(1), m.group(2), m.group(3))

    for m in _SECTION_LIST_RE.finditer(sanitized_for_bns_secs):
        for item in re.findall(r"\d{1,4}[A-Za-z]?", m.group(1)):
            add_ref(item)

    for m in _BARE_SUBSECTION_REF_RE.finditer(sanitized_for_bns_secs):
        add_ref(m.group(1), m.group(2), m.group(3))

    if not refs:
        bare = _BARE_SINGLE_SECTION_RE.match(sanitized_for_bns_secs)
        if bare:
            add_ref(bare.group(1))

    return tuple(refs)


def _analyze_bns_query(query: str) -> _AnalyzedBNSQuery:
    """Analyze legal query structure, section targets, intent, and synonym expansion."""
    cleaned = " ".join((query or "").strip().split())
    lower = cleaned.lower()

    explicit_refs = _parse_section_references(cleaned)
    explicit_sec_nums = tuple(dict.fromkeys(r.section_number for r in explicit_refs))

    raw_tokens = tuple(tokenize_bns_text(lower, drop_generic_boilerplate=False))
    # Strip explicit section numbers from lexical boilerplate calculation unless text lacks terms.
    explicit_num_tokens = set(explicit_sec_nums) | {
        r.subsection_number for r in explicit_refs if r.subsection_number
    }
    specific_tokens_list = [
        tok
        for tok in raw_tokens
        if tok not in _GENERIC_BNS_QUERY_BOILERPLATE and tok not in explicit_num_tokens
    ]
    specific_tokens = tuple(dict.fromkeys(specific_tokens_list))

    # Build synonym-enriched query tokens deterministically.
    expanded_terms: list[str] = []
    for tok in specific_tokens:
        expanded_terms.append(tok)
        for syn in _LEGAL_TERM_SYNONYMS.get(tok, ()):
            if syn not in expanded_terms:
                expanded_terms.append(syn)

    # Bigram / phrase preservation for key BNS criminal law phrases
    if "hit and run" in lower or "hit-and-run" in lower:
        for term in ("rash", "negligent", "driving", "vehicle", "escapes", "reporting"):
            if term not in expanded_terms:
                expanded_terms.append(term)
    if "culpable homicide" in lower:
        for term in ("culpable", "homicide"):
            if term not in expanded_terms:
                expanded_terms.append(term)
    if "criminal conspiracy" in lower:
        for term in ("criminal", "conspiracy"):
            if term not in expanded_terms:
                expanded_terms.append(term)

    wants_punishment = bool(set(raw_tokens) & _PUNISHMENT_INTENT_WORDS)
    wants_definition = bool(set(raw_tokens) & _DEFINITION_INTENT_WORDS)
    mentions_106_2_topic = any(
        ref.section_number == "106" and ref.subsection_number == "2" for ref in explicit_refs
    ) or any(
        phrase in lower
        for phrase in (
            "106(2)",
            "hit and run",
            "hit-and-run",
            "escapes without reporting",
            "rash and negligent driving",
        )
    )
    out_markers = tuple(sorted({tok for tok in raw_tokens if tok in _OUT_OF_CORPUS_MARKERS}))

    expanded_query = " ".join(expanded_terms).strip() or cleaned
    return _AnalyzedBNSQuery(
        cleaned_query=cleaned,
        query_lower=lower,
        explicit_refs=explicit_refs,
        explicit_section_numbers=explicit_sec_nums,
        raw_tokens=raw_tokens,
        specific_tokens=specific_tokens,
        expanded_query=expanded_query,
        wants_punishment=wants_punishment,
        wants_definition=wants_definition,
        mentions_section_106_2_topic=mentions_106_2_topic,
        out_of_corpus_markers=out_markers,
    )


def _chunk_contains_subsection(chunk: dict[str, Any], subsection_number: str) -> bool:
    """Check whether chunk metadata or body text cleanly contains the requested subsection."""
    if str(chunk.get("subsection_number") or "").strip() == subsection_number:
        return True
    content = str(chunk.get("content") or "")
    sec = str(chunk.get("section_number") or "").strip()
    pattern = re.compile(
        rf"(?:^|\n)\s*(?:{re.escape(sec)}\.\s*)?\({re.escape(subsection_number)}\)"
    )
    return bool(pattern.search(content))


def _chunk_contains_clause(chunk: dict[str, Any], clause_number: str) -> bool:
    """Check whether chunk metadata or body text cleanly contains the requested clause."""
    if str(chunk.get("clause_number") or "").strip().lower() == clause_number.lower():
        return True
    content = str(chunk.get("content") or "")
    pattern = re.compile(rf"(?:^|\n)\s*\({re.escape(clause_number)}\)", re.IGNORECASE)
    return bool(pattern.search(content))


class BNSRetriever:
    """Offline, commencement-aware BM25 retrieval engine for BNS 2023."""

    def __init__(
        self,
        *,
        chunks: list[dict[str, Any]] | None = None,
        chunks_jsonl_path: Path | str | None = None,
        source_manifest_path: Path | str | None = DEFAULT_BNS_SOURCE_MANIFEST_PATH,
        commencement_audit: dict[str, Any] | None = None,
        default_top_k: int = 5,
        min_relevance_score: float = 4.0,
    ) -> None:
        if isinstance(default_top_k, bool) or not isinstance(default_top_k, int) or default_top_k <= 0:
            raise ValueError("default_top_k must be a positive integer.")
        if isinstance(min_relevance_score, bool) or not isinstance(min_relevance_score, (int, float)) or min_relevance_score < 0:
            raise ValueError("min_relevance_score must be a non-negative number.")

        if chunks is not None:
            if not chunks:
                raise ValueError("BNSRetriever requires at least one chunk.")
            loaded: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for idx, item in enumerate(chunks):
                if not isinstance(item, dict):
                    raise ValueError(f"Malformed BNS chunk at index {idx}: expected dict.")
                missing = [f for f in _REQUIRED_CHUNK_FIELDS if item.get(f) in (None, "")]
                if missing:
                    raise ValueError(
                        f"Invalid BNS chunk at index {idx}: missing required field(s) {missing}."
                    )
                cid = str(item["chunk_id"])
                if cid in seen_ids:
                    raise ValueError(f"Duplicate BNS chunk_id '{cid}' in injected chunks.")
                seen_ids.add(cid)
                loaded.append(dict(item))
        else:
            loaded = load_bns_chunks(chunks_jsonl_path)

        # Deterministic canonical ordering before BM25 index construction
        loaded.sort(
            key=lambda c: (
                int(str(c["section_number"])) if str(c["section_number"]).isdigit() else 10**6,
                str(c["section_number"]),
                int(c.get("chunk_index", 0)),
                str(c["chunk_id"]),
            )
        )

        self.chunks = loaded
        self.default_top_k = default_top_k
        self.min_relevance_score = float(min_relevance_score)
        self.commencement_registry = load_bns_commencement_registry(
            source_manifest_path,
            commencement_audit=commencement_audit,
        )

        self._chunks_by_section: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._chunk_tokens: dict[str, set[str]] = {}
        self._chunk_title_tokens: dict[str, set[str]] = {}
        self._chunk_title_lower: dict[str, str] = {}
        self._chunk_content_lower: dict[str, str] = {}

        tokenized_corpus: list[list[str]] = []
        for chunk in self.chunks:
            sec = _normalize_sec_token(str(chunk["section_number"]))
            self._chunks_by_section[sec].append(chunk)

            sec_title = str(chunk.get("section_title") or "")
            chap_title = str(chunk.get("chapter_title") or "")
            content = str(chunk.get("content") or "")
            cid = str(chunk["chunk_id"])

            searchable = f"{sec_title}\n{sec_title}\n{chap_title}\n{content}"
            doc_tokens = tokenize_bns_text(searchable, drop_generic_boilerplate=False)
            if not doc_tokens:
                raise ValueError(f"BNS chunk '{cid}' contains no searchable tokens.")

            tokenized_corpus.append(doc_tokens)
            self._chunk_tokens[cid] = set(doc_tokens)
            self._chunk_title_tokens[cid] = set(
                tokenize_bns_text(sec_title, drop_generic_boilerplate=True)
            )
            self._chunk_title_lower[cid] = re.sub(r"[^a-z0-9\s]", " ", sec_title.lower()).strip()
            self._chunk_content_lower[cid] = content.lower()

        self._bm25 = BM25Okapi(tokenized_corpus)

    def _resolve_chunk_commencement(
        self,
        chunk: dict[str, Any],
        *,
        analyzed: _AnalyzedBNSQuery,
    ) -> tuple[CommencementStatus, str | None, list[str], list[str]]:
        """Resolve verified commencement status and statutory warnings for a chunk."""
        registry = self.commencement_registry
        chunk_sha = str(chunk.get("source_sha256") or "").strip().lower()
        sec_num = _normalize_sec_token(str(chunk["section_number"]))
        sub_num = str(chunk.get("subsection_number") or "").strip() or None

        if not registry.verified:
            return (
                "status_unverified",
                registry.verification_warning
                or "Commencement status unverified against Phase 9.1 audit manifest.",
                [],
                [
                    registry.verification_warning
                    or "Commencement status unverified: Phase 9.1 manifest not available."
                ],
            )

        if registry.expected_source_sha256 and chunk_sha != registry.expected_source_sha256:
            warn = (
                f"Section {sec_num} chunk source_sha256 ({chunk_sha[:12]}...) does not match "
                f"verified Phase 9.1 official Gazette manifest ({registry.expected_source_sha256[:12]}...); "
                "commencement status marked status_unverified."
            )
            return "status_unverified", warn, [], [warn]

        if not sec_num.isdigit() or not (1 <= int(sec_num) <= 358):
            warn = (
                f"Section '{sec_num}' is outside verified BNS Chapters I-XX range (1-358); "
                "commencement status marked status_unverified."
            )
            return "status_unverified", warn, [], [warn]

        excluded_list = registry.excluded_by_section.get(sec_num, ())
        if excluded_list:
            labels = [ex.label for ex in excluded_list]
            ex = excluded_list[0]
            content = str(chunk.get("content") or "")

            # Explicitly scoped 106(1) query (no 106(2) requested)
            asked_106_1_only = any(
                ref.section_number == "106" and ref.subsection_number == "1"
                for ref in analyzed.explicit_refs
            ) and not analyzed.mentions_section_106_2_topic

            if sub_num == "2" or (sub_num is None and "(2)" in content and not asked_106_1_only):
                note = (
                    f"Section 106(2) is enacted Gazette text (page {chunk.get('source_page_start')}) "
                    f"but is NOT IN FORCE as of {ex.last_verified_date or 'audit date'}: "
                    f"expressly excluded by MHA Notification {ex.notification_number} "
                    f"({ex.notification_date}). Section 106(1) commenced on {registry.general_commencement_date}."
                )
                return "not_in_force", note, labels, [note]

            # Chunk is scoped to 106(1) but co-locates 106(2) text inside section_full
            if sub_num is None and "(2)" in content and asked_106_1_only:
                note = (
                    f"Section 106(1) commenced on {registry.general_commencement_date} under "
                    f"MHA Notification {registry.notification_number}; note that Section 106(2) "
                    f"(contained in the same statutory section chunk) remains NOT IN FORCE."
                )
                warn = (
                    f"This chunk contains Section 106(2), which is NOT IN FORCE as of "
                    f"{ex.last_verified_date or 'audit date'} (excluded by {ex.notification_number})."
                )
                return "in_force", note, labels, [warn]

        note = (
            f"In force from {registry.general_commencement_date} under MHA Notification "
            f"{registry.notification_number} ({registry.notification_date}); original enacted Gazette text."
        )
        return "in_force", note, [], []

    def _score_and_rank_chunks(
        self,
        analyzed: _AnalyzedBNSQuery,
    ) -> tuple[list[tuple[float, float, int, str, dict[str, Any]]], list[str]]:
        """Score candidate BNS chunks deterministically across exact, title, concept, and BM25 signals."""
        warnings: list[str] = []

        # Guard: if query targets non-BNS statutes (IPC, CrPC, BNSS, BSA, Constitution, Tax)
        # without asking about BNS, abstain rather than conflating section numbers across Acts.
        statute_match = _NON_BNS_STATUTE_ONLY_RE.search(analyzed.query_lower)
        if statute_match and not _BNS_MENTION_RE.search(analyzed.query_lower):
            warnings.append(
                f"Query asks about '{statute_match.group(0)}', which is outside the indexed BNS 2023 corpus; "
                "external statute section numbers are never silently substituted for BNS sections."
            )
            return [], warnings

        explicit_map: dict[str, list[_SectionQueryRef]] = defaultdict(list)
        for ref in analyzed.explicit_refs:
            explicit_map[ref.section_number].append(ref)

        missing_explicit_secs = [
            sec for sec in analyzed.explicit_section_numbers if sec not in self._chunks_by_section
        ]
        present_explicit_secs = [
            sec for sec in analyzed.explicit_section_numbers if sec in self._chunks_by_section
        ]

        if missing_explicit_secs:
            warnings.append(
                "Requested BNS section(s) not found in the indexed BNS 2023 corpus "
                f"(Sections 1-358): {', '.join(missing_explicit_secs)}."
            )

        # If caller explicitly asked for nonexistent BNS section(s) and no valid section was requested:
        # abstain strictly rather than fabricating a nearby section match.
        if missing_explicit_secs and not present_explicit_secs:
            return [], warnings

        query_bm25_tokens = tokenize_bns_text(analyzed.expanded_query, drop_generic_boilerplate=True)
        if not query_bm25_tokens:
            query_bm25_tokens = tokenize_bns_text(analyzed.expanded_query, drop_generic_boilerplate=False)

        raw_bm25_scores = (
            self._bm25.get_scores(query_bm25_tokens) if query_bm25_tokens else [0.0] * len(self.chunks)
        )

        # Normalize specific query terms and substantive offence subjects separately from modifiers
        specific_set = set(analyzed.specific_tokens)
        expanded_specific_set = set(query_bm25_tokens)
        substantive_query_tokens = {
            tok for tok in specific_set if tok not in _SUBSTANTIVE_MODIFIER_WORDS
        }
        substantive_subject_tokens = set(substantive_query_tokens)
        for tok in substantive_query_tokens:
            substantive_subject_tokens.update(_LEGAL_TERM_SYNONYMS.get(tok, ()))

        scored: list[tuple[float, float, int, str, dict[str, Any]]] = []
        for idx, chunk in enumerate(self.chunks):
            cid = str(chunk["chunk_id"])
            sec = _normalize_sec_token(str(chunk["section_number"]))
            bm25_raw = float(raw_bm25_scores[idx])
            doc_tokens = self._chunk_tokens[cid]
            title_tokens = self._chunk_title_tokens[cid]
            title_norm = self._chunk_title_lower[cid]
            content_lower = self._chunk_content_lower[cid]

            is_explicit_sec = sec in explicit_map
            exact_sub_match = False
            exact_clause_match = False

            if is_explicit_sec:
                for ref in explicit_map[sec]:
                    if ref.subsection_number and _chunk_contains_subsection(chunk, ref.subsection_number):
                        exact_sub_match = True
                    if ref.clause_number and _chunk_contains_clause(chunk, ref.clause_number):
                        exact_clause_match = True

            # Check exact phrase or full title containment inside query
            title_words = [w for w in title_norm.split() if w not in _ENGLISH_STOPWORDS]
            query_norm = re.sub(r"[^a-z0-9\s]", " ", analyzed.query_lower).strip()
            exact_title_phrase = bool(title_norm) and len(title_norm) >= 4 and (
                re.search(rf"\b{re.escape(title_norm)}\b", query_norm) is not None
            )
            title_all_words_present = bool(title_words) and all(w in query_norm.split() for w in title_words)

            specific_overlap = specific_set & doc_tokens
            expanded_overlap = expanded_specific_set & doc_tokens
            substantive_doc_overlap = substantive_query_tokens & doc_tokens
            subject_doc_overlap = substantive_subject_tokens & doc_tokens
            direct_title_overlap = (
                (substantive_query_tokens if substantive_query_tokens else specific_set) & title_tokens
            )
            synonym_title_overlap = substantive_subject_tokens & title_tokens

            # Skip candidates with neither explicit section match nor lexical relevance
            if not is_explicit_sec:
                if not expanded_overlap and not exact_title_phrase:
                    continue

                # If user named substantive offence words (e.g. "murder", "theft", "conspiracy"),
                # reject provisions that only match structural modifiers like "punishment" or "criminal".
                if substantive_query_tokens and not subject_doc_overlap and not exact_title_phrase:
                    continue

                # Honest relevance gate against generic keyword pollution and off-corpus topics
                if analyzed.out_of_corpus_markers and not exact_title_phrase and not direct_title_overlap:
                    if bm25_raw < 10.0 and len(specific_overlap) < 3:
                        continue

                if not exact_title_phrase and not title_all_words_present:
                    if (
                        not direct_title_overlap
                        and not synonym_title_overlap
                        and len(specific_overlap) < 2
                        and len(expanded_overlap) < 2
                    ):
                        continue
                    if not direct_title_overlap and not synonym_title_overlap and bm25_raw < self.min_relevance_score:
                        continue

            # Tiered deterministic scoring hierarchy (Section -> Title -> Subsection/Clause -> Text)
            tier = 1
            reason = "bm25_lexical"
            score = (
                bm25_raw
                + (len(substantive_doc_overlap) * 6.0)
                + (len(specific_overlap) * 1.5)
                + (len(direct_title_overlap) * 12.0)
            )

            if exact_title_phrase or title_all_words_present:
                tier = max(tier, 3)
                reason = "exact_title"
                score += 75.0 + (len(title_words) * 4.0)
            elif direct_title_overlap:
                substantive_title_words = [
                    w for w in title_words if w not in _SUBSTANTIVE_MODIFIER_WORDS
                ] or title_words
                if len(direct_title_overlap) >= max(1, len(substantive_title_words)):
                    tier = max(tier, 2)
                    reason = "title_concept_match"
                    score += 30.0 + (len(direct_title_overlap) * 4.0)
                else:
                    tier = max(tier, 2)
                    reason = "title_partial_match"
                    score += 14.0 + (len(direct_title_overlap) * 3.0)

            # Punishment / definition structural awareness
            if analyzed.wants_punishment:
                if "punishment for" in title_norm:
                    score += 32.0
                elif "shall be punished with" in content_lower or "punished with" in content_lower:
                    score += 18.0
                if chunk.get("chunk_type") == "illustration_block":
                    score -= 12.0

            if analyzed.wants_definition:
                if title_norm == "definitions":
                    score += 25.0
                if chunk.get("chunk_type") in ("section_full", "section_intro"):
                    score += 8.0

            if analyzed.mentions_section_106_2_topic and sec == "106":
                score += 28.0

            if is_explicit_sec:
                tier = 4
                reason = "exact_section"
                has_explicit_sub_ref = any(
                    r.subsection_number or r.clause_number for r in explicit_map[sec]
                )
                if not has_explicit_sub_ref and not substantive_query_tokens:
                    # General whole-section lookup (e.g. "What does Section 2 define?"):
                    # keep exact sequential statutory order across multi-chunk sections.
                    score = 220.0 - float(chunk.get("chunk_index", 0)) * 0.5
                else:
                    score += 200.0
                    if exact_sub_match:
                        score += 60.0
                        reason = "exact_section_subsection"
                    if exact_clause_match:
                        score += 25.0
                    # Prefer natural chunk_index ordering on ties within an explicitly asked section
                    score -= float(chunk.get("chunk_index", 0)) * 0.01

            scored.append((score, bm25_raw, tier, reason, chunk))

        scored.sort(
            key=lambda item: (
                -item[0],
                -item[2],
                -item[1],
                int(item[4].get("chunk_index", 0)),
                str(item[4]["chunk_id"]),
            )
        )

        # Reject sub-threshold weak noise when no explicit section was matched
        if scored and scored[0][2] < 3 and scored[0][0] < self.min_relevance_score:
            return [], warnings

        return scored, warnings

    def _select_top_k_hits(
        self,
        scored: list[tuple[float, float, int, str, dict[str, Any]]],
        *,
        analyzed: _AnalyzedBNSQuery,
        top_k: int,
    ) -> list[tuple[float, float, int, str, dict[str, Any]]]:
        """Select top-k chunks preserving both exact multi-chunk order and multi-section breadth."""
        if not scored:
            return []

        # Single explicit section lookup (e.g. "What does Section 2 define?"): preserve that section's chunks first
        if len(analyzed.explicit_section_numbers) == 1:
            target_sec = analyzed.explicit_section_numbers[0]
            exact_items = [
                item
                for item in scored
                if _normalize_sec_token(str(item[4]["section_number"])) == target_sec
            ]
            other_items = [
                item
                for item in scored
                if _normalize_sec_token(str(item[4]["section_number"])) != target_sec
            ]
            # Sort non-exact matches softly behind exact section chunks if top_k exceeds section chunks
            return (exact_items + other_items)[:top_k]

        # Multi-section or concept query (e.g. "robbery and dacoity", "punishment for murder"):
        # Select highest-scoring chunk per distinct matching section first for clear section coverage,
        # then fill any remaining slots up to top_k with secondary chunks.
        selected: list[tuple[float, float, int, str, dict[str, Any]]] = []
        selected_ids: set[str] = set()
        seen_sections: set[str] = set()

        for item in scored:
            cid = str(item[4]["chunk_id"])
            sec = _normalize_sec_token(str(item[4]["section_number"]))
            if sec in seen_sections:
                continue
            seen_sections.add(sec)
            selected.append(item)
            selected_ids.add(cid)
            if len(selected) >= top_k:
                return selected

        for item in scored:
            cid = str(item[4]["chunk_id"])
            if cid in selected_ids:
                continue
            selected.append(item)
            selected_ids.add(cid)
            if len(selected) >= top_k:
                break

        return selected

    def retrieve(
        self,
        query: str,
        *,
        top_k: int | None = None,
    ) -> BNSRetrievalResult:
        """Retrieve ranked BNS 2023 statutory chunks offline with commencement-status verification."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Retrieval query must be a non-empty string.")

        k = self.default_top_k if top_k is None else top_k
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise ValueError("top_k must be a positive integer.")

        analyzed = _analyze_bns_query(query)
        scored, warnings = self._score_and_rank_chunks(analyzed)

        if not scored:
            reason = (
                "requested_section_not_found"
                if any("not found" in w for w in warnings)
                else "insufficient_bns_relevance"
            )
            if not warnings:
                warnings.append(
                    "No BNS 2023 statutory provision cleared the relevance threshold for this query."
                )
            return BNSRetrievalResult(
                query=analyzed.cleaned_query,
                results=[],
                has_sufficient_context=False,
                primary_section=None,
                related_sections=[],
                retrieval_method="bns_offline_bm25_abstained",
                relevance_score=0.0,
                commencement_status="status_unverified",
                warnings=warnings,
                abstention_reason=reason,
                corpus_chunk_count=len(self.chunks),
            )

        selected = self._select_top_k_hits(scored, analyzed=analyzed, top_k=k)
        hits: list[BNSChunkHit] = []
        seen_warnings: set[str] = set(warnings)

        for rank, (score, bm25_raw, _tier, reason, chunk) in enumerate(selected, start=1):
            c_status, c_note, excluded_subs, chunk_warnings = self._resolve_chunk_commencement(
                chunk,
                analyzed=analyzed,
            )
            for cw in chunk_warnings:
                if cw not in seen_warnings:
                    seen_warnings.add(cw)
                    warnings.append(cw)

            hits.append(
                BNSChunkHit(
                    chunk_id=str(chunk["chunk_id"]),
                    chunk_index=int(chunk.get("chunk_index", 0)),
                    chunk_type=str(chunk.get("chunk_type") or "section_full"),
                    content=str(chunk["content"]),
                    document_id=str(chunk["document_id"]),
                    document_type=str(chunk.get("document_type") or "statute"),
                    act_name=str(chunk["act_name"]),
                    act_number=str(chunk["act_number"]),
                    year=int(chunk.get("year") or 2023),
                    chapter_number=str(chunk["chapter_number"]),
                    chapter_title=str(chunk["chapter_title"]),
                    section_number=_normalize_sec_token(str(chunk["section_number"])),
                    section_title=str(chunk["section_title"]) if chunk.get("section_title") is not None else None,
                    subsection_number=str(chunk["subsection_number"]) if chunk.get("subsection_number") is not None else None,
                    clause_number=str(chunk["clause_number"]) if chunk.get("clause_number") is not None else None,
                    source_file=str(chunk["source_file"]),
                    source_page=int(chunk["source_page_start"]),
                    source_page_start=int(chunk["source_page_start"]),
                    source_page_end=int(chunk.get("source_page_end") or chunk["source_page_start"]),
                    gazette_identifier=str(chunk.get("gazette_identifier") or ""),
                    source_sha256=str(chunk["source_sha256"]),
                    source_version=str(chunk.get("source_version") or ""),
                    extraction_method=str(chunk.get("extraction_method") or ""),
                    commencement_status=c_status,
                    commencement_note=c_note,
                    excluded_subsections=excluded_subs,
                    score=round(float(score), 6),
                    bm25_score=round(float(bm25_raw), 6),
                    rank=rank,
                    match_reason=reason,
                )
            )

        primary_section = hits[0].section_number
        related_sections = list(
            dict.fromkeys(
                h.section_number for h in hits[1:] if h.section_number != primary_section
            )
        )

        # Aggregate top-level commencement status conservatively across hits (fail-safe):
        # not_in_force or status_unverified dominates when present on primary hit or any hit matching 106(2).
        top_status: CommencementStatus = hits[0].commencement_status
        if any(h.commencement_status == "status_unverified" for h in hits):
            top_status = "status_unverified"
        elif hits[0].commencement_status == "not_in_force" or (
            analyzed.mentions_section_106_2_topic
            and any(h.commencement_status == "not_in_force" for h in hits)
        ):
            top_status = "not_in_force"

        retrieval_method = (
            "bns_offline_bm25_exact_section"
            if analyzed.explicit_section_numbers
            else "bns_offline_bm25"
        )

        return BNSRetrievalResult(
            query=analyzed.cleaned_query,
            results=hits,
            has_sufficient_context=True,
            primary_section=primary_section,
            related_sections=related_sections,
            retrieval_method=retrieval_method,
            relevance_score=hits[0].score,
            commencement_status=top_status,
            warnings=warnings,
            abstention_reason=None,
            corpus_chunk_count=len(self.chunks),
        )

    def get_section(self, section_number: int | str) -> BNSRetrievalResult:
        """Direct exact section lookup by BNS section number (1-358)."""
        sec_str = str(section_number).strip()
        if not sec_str:
            raise ValueError("section_number must be non-empty.")
        sec_chunks = self._chunks_by_section.get(_normalize_sec_token(sec_str), [])
        k = max(len(sec_chunks), 1)
        return self.retrieve(f"Section {sec_str}", top_k=k)
