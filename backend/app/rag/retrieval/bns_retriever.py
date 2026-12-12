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
        "a", "about", "above", "after", "again", "against", "all", "am", "among",
        "an", "and", "another", "any", "are", "around", "as", "at", "be",
        "because", "been", "before", "being", "below", "between", "both", "but",
        "by", "can", "could", "did", "do", "does", "doing", "down", "during",
        "each", "every", "few", "for", "from", "further", "had", "has", "have",
        "having", "he", "her", "here", "hers", "herself", "him", "himself", "his",
        "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just",
        "may", "me", "might", "more", "most", "my", "myself", "no", "nor", "not",
        "now", "of", "off", "on", "once", "only", "onto", "or", "other", "our",
        "ours", "ourselves", "out", "over", "own", "please", "regarding", "same",
        "shall", "she", "should", "so", "some", "someone", "something", "such",
        "tell", "than", "that", "the", "their", "theirs", "them", "themselves",
        "then", "there", "these", "they", "this", "those", "through", "to", "too",
        "under", "until", "up", "upon", "us", "very", "was", "we", "were",
        "what", "when", "where", "which", "while", "who", "whom", "why", "will",
        "with", "within", "without", "would", "you", "your", "yours", "yourself",
    }
)

_GENERIC_BNS_QUERY_BOILERPLATE = frozenset(
    {
        "act", "answer", "applicable", "apply", "bharatiya", "bns", "brief",
        "briefly", "chapter", "citation", "citations", "cite", "clause", "commencement",
        "compare", "comparison", "concern", "concerning", "concerns", "condition",
        "conditions", "constitute", "constitutes", "difference", "different",
        "distinguish", "element", "elements", "enacted", "essential", "essentials",
        "exact", "explain", "explanation", "explanations", "give", "identify",
        "india", "indian", "ingredient", "ingredients", "law", "laws", "legal",
        "meaning", "mention", "nyaya", "offence", "offences", "proviso", "provisos",
        "provision", "provisions", "provisioned", "question", "quote", "read",
        "related", "relevant", "requisite", "requisites", "retrieve", "sanhita",
        "section", "sections", "sec", "secs", "show", "specify", "state",
        "status", "statutory", "subsection", "summary", "text", "verbatim",
        "versus", "vs", "wording",
    }
)

# Generic human/narrative entities or high-frequency legal prose words that must never
# qualify an unrelated section via title_partial_match on their own.
_GENERIC_ENTITY_TITLE_WORDS = frozenset(
    {
        "act", "acts", "anyone", "anybody", "case", "cause", "caused", "causes",
        "causing", "child", "commit", "commits", "committed", "committing",
        "complaint", "damage", "deliberately", "fact", "facts", "financial",
        "ground", "human", "individual", "individuals", "injury", "intent",
        "intention", "intentionally", "knowing", "knowledge", "liability", "loss",
        "man", "matter", "neighbour", "others", "owner", "party", "people",
        "permission", "person", "persons", "property", "public", "report",
        "somebody", "trouble", "unlawfully", "woman",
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
    "trespass": ("trespass", "enters"),
    "trespasses": ("trespass", "enters"),
    "trespassed": ("trespass", "enters"),
    "breaking": ("breaking", "house"),
    "mischief": ("mischief",),
    "demolish": ("mischief", "damage"),
    "demolishes": ("mischief", "damage"),
    "demolished": ("mischief", "damage"),
    "intimidation": ("intimidation", "threatens", "injury"),
    "threat": ("intimidation", "threatens", "injury"),
    "threaten": ("intimidation", "threatens", "injury"),
    "threatens": ("intimidation", "threatens", "injury"),
    "threatening": ("intimidation", "threatens", "injury"),
    "anonymous": ("anonymous", "intimidation"),
    "rumour": ("rumour", "false", "statements"),
    "rumours": ("rumour", "false", "statements"),
    "fake": ("false", "rumour", "statements", "public"),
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
_PUNISHMENT_INTENT_WORDS = frozenset({"punishment", "punishments", "punish", "punished", "penalty", "sentence", "imprisonment"})
_DEFINITION_INTENT_WORDS = frozenset({"define", "defines", "definition", "definitions", "meaning"})
_INGREDIENTS_INTENT_WORDS = frozenset(
    {
        "ingredient", "ingredients", "element", "elements", "essential",
        "essentials", "requisite", "requisites", "condition", "conditions",
        "constitute", "constitutes",
    }
)
_EXACT_TEXT_INTENT_WORDS = frozenset(
    {"exact", "verbatim", "wording", "text", "statutory", "bare", "quote", "cite"}
)
_ILLUSTRATION_INTENT_WORDS = frozenset({"illustration", "illustrations", "example", "examples"})
_COMPARATIVE_INTENT_WORDS = frozenset({"difference", "compare", "comparison", "distinguish", "versus", "vs"})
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
    wants_ingredients: bool
    wants_exact_text: bool
    wants_illustrations: bool
    is_comparative: bool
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
    normalized = re.sub(r"['’]s\b", "", (text or "").lower())
    tokens: list[str] = []
    for raw in re.findall(r"[a-z0-9]+", normalized):
        if raw in _ENGLISH_STOPWORDS:
            continue
        if drop_generic_boilerplate:
            if raw in _GENERIC_BNS_QUERY_BOILERPLATE:
                continue
            if len(raw) == 1 and raw.isalpha():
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
    raw_token_set = set(raw_tokens)

    # Strip explicit section numbers, boilerplate directives, and stray 1-char letters.
    explicit_num_tokens = set(explicit_sec_nums) | {
        r.subsection_number for r in explicit_refs if r.subsection_number
    }
    specific_tokens_list = [
        tok
        for tok in raw_tokens
        if tok not in _GENERIC_BNS_QUERY_BOILERPLATE
        and tok not in explicit_num_tokens
        and not (len(tok) == 1 and tok.isalpha())
    ]
    specific_tokens = tuple(dict.fromkeys(specific_tokens_list))

    # Build synonym-enriched query tokens deterministically.
    is_threat_to_kill = bool(re.search(r"\bthreaten(?:s|ing)?\s+to\s+kill\b", lower))
    expanded_terms: list[str] = []
    for tok in specific_tokens:
        expanded_terms.append(tok)
        if tok == "kill" and is_threat_to_kill:
            for syn in ("threatens", "intimidation"):
                if syn not in expanded_terms:
                    expanded_terms.append(syn)
            continue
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
    if "criminal trespass" in lower or "house trespass" in lower or "house-trespass" in lower:
        for term in ("criminal", "trespass", "house"):
            if term not in expanded_terms:
                expanded_terms.append(term)
    elif "trespasses" in raw_token_set or "trespass" in raw_token_set:
        for term in ("criminal", "trespass"):
            if term not in expanded_terms:
                expanded_terms.append(term)
    if "breaks into" in lower or "forcing open" in lower or "house breaking" in lower or "house-breaking" in lower:
        for term in ("house", "breaking", "trespass", "lurking"):
            if term not in expanded_terms:
                expanded_terms.append(term)
    if "criminal intimidation" in lower or is_threat_to_kill:
        for term in ("criminal", "intimidation", "threatens", "injury"):
            if term not in expanded_terms:
                expanded_terms.append(term)

    wants_punishment = bool(raw_token_set & _PUNISHMENT_INTENT_WORDS)
    wants_definition = bool(raw_token_set & _DEFINITION_INTENT_WORDS)
    wants_ingredients = bool(raw_token_set & _INGREDIENTS_INTENT_WORDS)
    wants_exact_text = bool(raw_token_set & _EXACT_TEXT_INTENT_WORDS) or (
        "statutory" in raw_token_set and "text" in raw_token_set
    )
    wants_illustrations = bool(raw_token_set & _ILLUSTRATION_INTENT_WORDS)
    is_comparative = (
        bool(raw_token_set & _COMPARATIVE_INTENT_WORDS)
        or ("between" in raw_token_set and "and" in raw_token_set)
        or len(explicit_sec_nums) >= 2
    )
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
        wants_ingredients=wants_ingredients,
        wants_exact_text=wants_exact_text,
        wants_illustrations=wants_illustrations,
        is_comparative=is_comparative,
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
        # and generic narrative/entity nouns (e.g., "person", "causing", "owner", "loss").
        specific_set = set(analyzed.specific_tokens)
        non_entity_specific = {
            tok for tok in specific_set if tok not in _GENERIC_ENTITY_TITLE_WORDS
        }
        expanded_specific_set = set(query_bm25_tokens)
        substantive_query_tokens = {
            tok
            for tok in non_entity_specific
            if tok not in _SUBSTANTIVE_MODIFIER_WORDS
        }
        substantive_subject_tokens = set(substantive_query_tokens)
        is_threat_to_kill = bool(re.search(r"\bthreaten(?:s|ing)?\s+to\s+kill\b", analyzed.query_lower))
        for tok in substantive_query_tokens:
            if tok == "kill" and is_threat_to_kill:
                for syn in ("threatens", "intimidation"):
                    substantive_subject_tokens.add(syn)
                continue
            for syn in _LEGAL_TERM_SYNONYMS.get(tok, ()):
                if syn not in _GENERIC_ENTITY_TITLE_WORDS:
                    substantive_subject_tokens.add(syn)

        raw_token_set = set(analyzed.raw_tokens)
        public_mischief_context = bool(
            raw_token_set
            & {"public", "statement", "statements", "rumour", "rumours", "news", "fake", "false", "alarming", "electronic", "circulates", "publishes"}
        )
        theft_query_context = bool(raw_token_set & {"theft", "steal", "stealing", "stolen", "robbery", "dacoity"})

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
            title_words = [
                w
                for w in title_norm.split()
                if w not in _ENGLISH_STOPWORDS and w not in _GENERIC_BNS_QUERY_BOILERPLATE
            ]
            query_norm = re.sub(r"[^a-z0-9\s]", " ", analyzed.query_lower).strip()
            exact_title_phrase = bool(title_norm) and len(title_norm) >= 4 and (
                re.search(rf"\b{re.escape(title_norm)}\b", query_norm) is not None
            )
            title_all_words_present = bool(title_words) and all(w in query_norm.split() for w in title_words)

            specific_overlap = specific_set & doc_tokens
            non_entity_doc_overlap = non_entity_specific & doc_tokens
            expanded_overlap = expanded_specific_set & doc_tokens
            substantive_doc_overlap = substantive_query_tokens & doc_tokens
            subject_doc_overlap = substantive_subject_tokens & doc_tokens
            title_subject_pool = substantive_query_tokens if substantive_query_tokens else non_entity_specific
            direct_title_overlap = (title_subject_pool & title_tokens) - _GENERIC_ENTITY_TITLE_WORDS
            synonym_title_overlap = (substantive_subject_tokens & title_tokens) - _GENERIC_ENTITY_TITLE_WORDS

            # Unmentioned primary-offence guard: Sec 305 ("Theft in a dwelling house...")
            # must not falsely lead on pure house-trespass queries that never mention theft.
            if sec == "305" and not is_explicit_sec and not theft_query_context:
                direct_title_overlap = direct_title_overlap - {"house", "dwelling"}
                synonym_title_overlap = synonym_title_overlap - {"house", "dwelling"}

            # Homonym guard: Section 353 ("public mischief" via false rumours/statements)
            # must not falsely match property-mischief queries lacking public/rumour/statement cues.
            suppressed_353_homonym = (
                sec == "353"
                and not is_explicit_sec
                and "mischief" in raw_token_set
                and not public_mischief_context
            )
            if suppressed_353_homonym:
                direct_title_overlap = set()
                synonym_title_overlap = set()

            # Skip candidates with neither explicit section match nor lexical relevance
            if not is_explicit_sec:
                if suppressed_353_homonym:
                    continue
                if not expanded_overlap and not exact_title_phrase:
                    continue

                # If user named substantive offence subjects (e.g. "murder", "mischief", "trespass"),
                # reject provisions that only match structural modifiers or generic entity nouns.
                if substantive_query_tokens and not subject_doc_overlap and not exact_title_phrase:
                    continue

                # Honest relevance gate against generic keyword pollution and off-corpus topics
                if analyzed.out_of_corpus_markers and not exact_title_phrase and not direct_title_overlap:
                    if bm25_raw < 10.0 and len(non_entity_doc_overlap) < 3:
                        continue

                if not exact_title_phrase and not title_all_words_present:
                    if (
                        not direct_title_overlap
                        and not synonym_title_overlap
                        and len(non_entity_doc_overlap) < 2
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
                + (len(non_entity_doc_overlap) * 1.5)
                + (len(direct_title_overlap) * 12.0)
            )

            if exact_title_phrase or title_all_words_present:
                tier = max(tier, 3)
                reason = "exact_title"
                score += 75.0 + (len(title_words) * 4.0)
            elif direct_title_overlap:
                substantive_title_words = [
                    w for w in title_words if w not in _SUBSTANTIVE_MODIFIER_WORDS and w not in _GENERIC_ENTITY_TITLE_WORDS
                ] or title_words
                if len(direct_title_overlap) >= max(1, len(substantive_title_words)):
                    tier = max(tier, 2)
                    reason = "title_concept_match"
                    score += 30.0 + (len(direct_title_overlap) * 4.0)
                else:
                    tier = max(tier, 2)
                    reason = "title_partial_match"
                    score += 14.0 + (len(direct_title_overlap) * 3.0)
            elif synonym_title_overlap and len(subject_doc_overlap) >= 1:
                tier = max(tier, 2)
                reason = "title_synonym_match"
                score += 16.0 + (len(synonym_title_overlap) * 4.0)

            # Punishment / ingredients / definition structural awareness
            chunk_type = str(chunk.get("chunk_type") or "")
            chunk_idx = int(chunk.get("chunk_index", 0))
            if analyzed.wants_punishment:
                if "punishment for" in title_norm:
                    score += 32.0
                elif "shall be punished with" in content_lower or "punished with" in content_lower:
                    score += 18.0
                if chunk_type == "illustration_block" and not (analyzed.wants_exact_text or analyzed.wants_illustrations):
                    score -= 12.0

            if analyzed.wants_definition or analyzed.wants_ingredients or analyzed.wants_exact_text:
                if analyzed.wants_definition and title_norm == "definitions":
                    score += 25.0
                if chunk_idx == 0 and chunk_type in ("section_full", "section_intro", "subsection_block"):
                    score += 16.0
                elif chunk_type == "explanation_block":
                    score += 12.0

            if analyzed.wants_illustrations and chunk_type == "illustration_block":
                score += 18.0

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

    def _passes_secondary_relevance_gate(
        self,
        candidate_item: tuple[float, float, int, str, dict[str, Any]],
        *,
        primary_item: tuple[float, float, int, str, dict[str, Any]],
        analyzed: _AnalyzedBNSQuery,
    ) -> bool:
        """Apply dual-threshold relevance filtering for candidate related sections."""
        cand_score, cand_bm25, cand_tier, _cand_reason, cand_chunk = candidate_item
        primary_score, _p_bm25, _p_tier, _p_reason, primary_chunk = primary_item

        cand_sec = _normalize_sec_token(str(cand_chunk["section_number"]))
        primary_sec = _normalize_sec_token(str(primary_chunk["section_number"]))
        if cand_sec == primary_sec:
            return False

        if cand_sec in analyzed.explicit_section_numbers:
            return True
        # Explicit single-section lookup must never backfill unrelated sections to fill top_k.
        if len(analyzed.explicit_section_numbers) == 1:
            return False

        # Baseline absolute quality checks
        if cand_score < self.min_relevance_score or cand_bm25 < 4.5:
            return False

        # Check whether candidate matches a strong title/concept signal independent of generic words
        title_tokens = self._chunk_title_tokens[str(cand_chunk["chunk_id"])]
        primary_title_tokens = self._chunk_title_tokens[str(primary_chunk["chunk_id"])]
        non_entity_tokens = {
            tok
            for tok in analyzed.specific_tokens
            if tok not in _GENERIC_ENTITY_TITLE_WORDS and tok not in _SUBSTANTIVE_MODIFIER_WORDS
        }
        cand_title_hits = (non_entity_tokens & title_tokens) - _GENERIC_ENTITY_TITLE_WORDS
        primary_title_hits = (non_entity_tokens & primary_title_tokens) - _GENERIC_ENTITY_TITLE_WORDS

        # Distinct multi-offence signal (e.g., Scenario 14 combining Trespass + Mischief + Intimidation)
        if cand_tier >= 2 and cand_title_hits and not cand_title_hits.issubset(primary_title_hits):
            if cand_bm25 >= 11.0 and cand_score >= max(self.min_relevance_score * 3.5, primary_score * 0.45):
                return True

        # Exact title match sibling or comparative peer (e.g. 101 Murder, 309 Robbery, 324 Mischief)
        if cand_tier >= 3 and cand_score >= primary_score * (0.38 if analyzed.is_comparative else 0.50):
            return True

        # Multi-word title concept match sibling (e.g. 102 Culpable homicide, 311/312 Robbery/Dacoity)
        if cand_tier >= 2 and len(cand_title_hits) >= 2 and cand_score >= primary_score * (0.38 if analyzed.is_comparative else 0.52):
            return True

        # Single-word partial-title or high-BM25 sibling requires stronger absolute & relative alignment
        if cand_tier >= 2 and cand_bm25 >= 15.0 and cand_score >= primary_score * 0.65:
            return True

        return False

    def _assemble_primary_section_chunks(
        self,
        primary_item: tuple[float, float, int, str, dict[str, Any]],
        *,
        scored: list[tuple[float, float, int, str, dict[str, Any]]],
        analyzed: _AnalyzedBNSQuery,
        max_chunks: int,
    ) -> list[tuple[float, float, int, str, dict[str, Any]]]:
        """Collect all relevant chunks belonging to the primary section in canonical order."""
        primary_sec = _normalize_sec_token(str(primary_item[4]["section_number"]))
        all_sec_chunks = self._chunks_by_section.get(primary_sec, [])
        if len(all_sec_chunks) <= 1 or max_chunks <= 1:
            return [primary_item]

        scored_by_cid = {str(item[4]["chunk_id"]): item for item in scored}
        # Only pull up to 4 statutory chunks automatically so large sections remain bounded.
        primary_cap = min(max_chunks, 4)

        def _entry_for(ch: dict[str, Any]) -> tuple[float, float, int, str, dict[str, Any]]:
            cid = str(ch["chunk_id"])
            if cid in scored_by_cid:
                return scored_by_cid[cid]
            return (
                round(primary_item[0] * 0.85, 6),
                0.0,
                primary_item[2],
                "primary_section_sibling",
                ch,
            )

        include_illustrations = (
            analyzed.wants_exact_text
            or analyzed.wants_illustrations
            or str(primary_item[4].get("chunk_type")) == "illustration_block"
        )
        statutory_entries: list[tuple[float, float, int, str, dict[str, Any]]] = []
        illustration_entries: list[tuple[float, float, int, str, dict[str, Any]]] = []

        for ch in all_sec_chunks:
            ctype = str(ch.get("chunk_type") or "")
            entry = _entry_for(ch)
            if ctype == "illustration_block":
                if include_illustrations and (len(str(ch.get("content") or "")) <= 2500 or entry[4]["chunk_id"] == primary_item[4]["chunk_id"]):
                    illustration_entries.append(entry)
            else:
                statutory_entries.append(entry)

        # Ensure opening c00 chunk (definition/ingredients) and primary hit are always preserved.
        chosen_by_cid: dict[str, tuple[float, float, int, str, dict[str, Any]]] = {}
        primary_cid = str(primary_item[4]["chunk_id"])
        chosen_by_cid[primary_cid] = primary_item

        if statutory_entries:
            opening = statutory_entries[0]
            chosen_by_cid[str(opening[4]["chunk_id"])] = opening

        # Add remaining non-illustration chunks in statutory order if section fits cleanly
        # or if ingredients / exact text / general explanation requires complete statutory wording.
        if len(statutory_entries) + len(illustration_entries) <= primary_cap or (
            analyzed.wants_ingredients or analyzed.wants_exact_text or analyzed.wants_definition
        ):
            for entry in statutory_entries:
                if len(chosen_by_cid) >= primary_cap:
                    break
                chosen_by_cid.setdefault(str(entry[4]["chunk_id"]), entry)
            if include_illustrations:
                for entry in illustration_entries:
                    if len(chosen_by_cid) >= primary_cap:
                        break
                    chosen_by_cid.setdefault(str(entry[4]["chunk_id"]), entry)

        bundle = list(chosen_by_cid.values())

        # Preserve subsection-first ranking only when user specifically queried punishment/subsection
        # without asking for ingredients, definition, or exact statutory text.
        if (
            analyzed.wants_punishment
            and not analyzed.wants_ingredients
            and not analyzed.wants_definition
            and not analyzed.wants_exact_text
            and not analyzed.wants_illustrations
        ):
            bundle.sort(
                key=lambda item: (
                    0 if str(item[4]["chunk_id"]) == primary_cid else 1,
                    int(item[4].get("chunk_index", 0)),
                    str(item[4]["chunk_id"]),
                )
            )
        else:
            bundle.sort(
                key=lambda item: (
                    int(item[4].get("chunk_index", 0)),
                    str(item[4]["chunk_id"]),
                )
            )
        return bundle[:max_chunks]

    def _select_top_k_hits(
        self,
        scored: list[tuple[float, float, int, str, dict[str, Any]]],
        *,
        analyzed: _AnalyzedBNSQuery,
        top_k: int,
    ) -> list[tuple[float, float, int, str, dict[str, Any]]]:
        """Select primary-section chunks first, then dual-filtered related sections."""
        if not scored:
            return []

        # Single explicit section lookup: return ONLY target section's chunks (no unrelated backfill).
        if len(analyzed.explicit_section_numbers) == 1:
            target_sec = analyzed.explicit_section_numbers[0]
            exact_items = [
                item
                for item in scored
                if _normalize_sec_token(str(item[4]["section_number"])) == target_sec
            ]
            return exact_items[:top_k]

        # Comparative or multi-section explicit queries (e.g. "robbery vs dacoity"):
        # Select highest-scoring chunk per distinct qualifying section first, then expand primary chunks.
        if analyzed.is_comparative:
            selected: list[tuple[float, float, int, str, dict[str, Any]]] = []
            selected_ids: set[str] = set()
            seen_sections: set[str] = set()
            primary_item = scored[0]

            for item in scored:
                cid = str(item[4]["chunk_id"])
                sec = _normalize_sec_token(str(item[4]["section_number"]))
                if sec in seen_sections:
                    continue
                if seen_sections and not self._passes_secondary_relevance_gate(
                    item, primary_item=primary_item, analyzed=analyzed
                ):
                    continue
                seen_sections.add(sec)
                selected.append(item)
                selected_ids.add(cid)
                if len(selected) >= top_k:
                    return selected

            for item in scored:
                cid = str(item[4]["chunk_id"])
                sec = _normalize_sec_token(str(item[4]["section_number"]))
                if cid in selected_ids or sec not in seen_sections:
                    continue
                selected.append(item)
                selected_ids.add(cid)
                if len(selected) >= top_k:
                    break
            return selected

        # Non-comparative natural-language / scenario query:
        # Step A: Assemble all necessary chunks of the primary section.
        primary_item = scored[0]
        primary_sec = _normalize_sec_token(str(primary_item[4]["section_number"]))
        primary_bundle = self._assemble_primary_section_chunks(
            primary_item,
            scored=scored,
            analyzed=analyzed,
            max_chunks=top_k,
        )
        selected = list(primary_bundle)
        selected_ids = {str(item[4]["chunk_id"]) for item in selected}
        seen_sections = {primary_sec}

        # Step B: Add strictly relevant related sections up to top_k without flooding noise.
        for item in scored:
            if len(selected) >= top_k:
                break
            cid = str(item[4]["chunk_id"])
            sec = _normalize_sec_token(str(item[4]["section_number"]))
            if cid in selected_ids or sec in seen_sections:
                continue
            if not self._passes_secondary_relevance_gate(
                item, primary_item=primary_item, analyzed=analyzed
            ):
                continue
            seen_sections.add(sec)
            selected.append(item)
            selected_ids.add(cid)

        return selected[:top_k]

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
