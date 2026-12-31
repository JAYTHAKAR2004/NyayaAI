"""Runtime Constitution v2 retriever over complete 801-chunk BM25 + optional RRF.

Key invariants:
1. Loads all 801 deterministic Constitution v2 chunks offline from JSONL for BM25
   retrieval (covering Articles 1-395, Schedules 1-12, Appendices I-III, and Art. 238).
2. Preserves legacy `vector_retriever.py` and `hybrid_retriever.py` untouched.
3. Supports optional precomputed-vector ChromaDB v2 retrieval fused via deterministic
   Reciprocal Rank Fusion (RRF), without ever triggering Gemini embedding calls.
4. Reports retrieval mode and partial vector coverage transparently.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.rag.retrieval.bm25_retriever import BM25Retriever
from app.rag.retrieval.v2_vector_retriever import (
    ChromaV2RetrievalError,
    ChromaV2VectorRetrieverAdapter,
    VectorCoverageInfo,
)

BACKEND_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONSTITUTION_V2_CHUNKS_PATH = Path("reports/constitution_chunks_v2/chunks.jsonl")
_EXACT_BARE_ARTICLE_RE = re.compile(r"^\s*(\d{1,3}[A-Za-z]?)\s*$")
_EXPLICIT_ARTICLE_REF_RE = re.compile(r"\bart(?:icle)?\.?\s*(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)

_ENGLISH_STOPWORDS = frozenset(
    {
        "a", "an", "and", "another", "any", "are", "as", "at", "be", "been", "being",
        "but", "by", "can", "citizen", "could", "did", "do", "does", "every", "for",
        "from", "had", "has", "have", "he", "her", "his", "how", "i", "if", "in",
        "into", "is", "it", "its", "may", "me", "might", "more", "most", "my", "no",
        "not", "of", "on", "only", "or", "other", "our", "please", "regarding",
        "shall", "she", "should", "simple", "so", "some", "somebody", "someone",
        "something", "such", "tell", "than", "that", "the", "their", "them", "these",
        "they", "this", "those", "through", "to", "under", "upon", "us", "was",
        "we", "were", "what", "when", "where", "which", "who", "whom", "why",
        "will", "with", "within", "without", "would", "you", "your",
    }
)

_GENERIC_LEGAL_BOILERPLATE = frozenset(
    {
        "act", "action", "acts", "approach", "approaching", "authority", "authorities",
        "case", "cases", "constitution", "constitutional", "court", "courts", "escalate",
        "escalation", "explain", "government", "house", "houses", "india", "law",
        "laws", "legal", "member", "members", "notice", "officer", "officers",
        "order", "orders", "people", "person", "persons", "power", "powers",
        "protect", "protected", "protection", "public", "refuse", "refuses",
        "refusal", "remedies", "remedy", "report", "reports", "right", "rights",
        "save", "senior", "service", "services", "state", "states", "union", "well",
    }
)

_OATH_ARTICLE_NUMBERS = frozenset({"60", "69", "99", "124", "148", "159", "188", "219"})
_OATH_SCHEDULE_NUMBERS = frozenset({"III"})
_OATH_QUERY_TERMS = frozenset(
    {"oath", "oaths", "affirm", "affirmation", "affirmations", "swear", "swearing", "solemnly"}
)
_APPENDIX_QUERY_TERMS = frozenset(
    {"appendix", "appendices", "enclave", "enclaves", "bangladesh", "hundredth", "100th"}
)
_SCHEDULE_ADMIN_QUERY_PHRASES = (
    "union list",
    "state list",
    "concurrent list",
    "seventh schedule",
    "sixth schedule",
    "fifth schedule",
    "eighth schedule",
    "ninth schedule",
    "tenth schedule",
    "eleventh schedule",
    "twelfth schedule",
    "anti-defection",
    "defection",
    "disqualification",
    "all-india service",
    "all india service",
    "district judge",
    "scheduled tribe",
    "scheduled area",
    "schedule v",
    "schedule vi",
    "schedule vii",
    "schedule x",
)
_LANGUAGE_QUERY_PHRASES = (
    "official language",
    "hindi language",
    "devanagari",
    "authoritative text",
    "linguistic minority",
    "linguistic minorities",
    "eighteenth",
    "343",
    "346",
    "348",
    "394a",
)

_STATUTORY_OUT_OF_CORPUS_KEYWORDS = frozenset(
    {"fir", "bnss", "bns", "bsa", "crpc", "ipc", "chargesheet", "bail", "cognizable", "theft", "robbery", "burglary"}
)
_STATUTORY_PROCEDURE_PHRASES = (
    "first information report",
    "register an fir",
    "register fir",
    "refuse to register",
    "refusal to register",
    "police refuse",
    "police refusal",
    "senior police",
    "superintendent of police",
    "approaching a magistrate",
    "approach a magistrate",
    "judicial magistrate",
)

_LEGAL_PHRASE_BOOSTS = (
    "equality before the law",
    "equal protection of the laws",
    "procedure established by law",
    "protection of life and personal liberty",
    "personal liberty",
    "authority of law",
    "deprived of his property",
    "fundamental rights",
    "directive principles",
    "fundamental duties",
    "constitutional remedies",
    "oath or affirmation",
    "freedom of speech",
)


def detect_missing_statutory_scope(query: str) -> list[str]:
    """Identify statutory/procedural topics absent from the Constitution-only v2 corpus."""
    lower = (query or "").lower()
    tokens = set(re.findall(r"\w+", lower))
    missing: list[str] = []

    if tokens & {"bnss", "crpc"} or "first information report" in lower or "fir" in tokens:
        missing.append("BNSS / CrPC criminal procedure and FIR registration rules")
    if tokens & {"bns", "ipc", "theft", "robbery", "burglary", "cheating"}:
        missing.append("BNS / IPC substantive criminal offences (e.g., theft)")
    if "bsa" in tokens or "evidence" in tokens:
        if "evidence" in tokens and "bsa" in tokens:
            missing.append("Bharatiya Sakshya Adhiniyam (BSA) rules of evidence")
    if any(
        phrase in lower
        for phrase in (
            "senior police",
            "superintendent of police",
            "police refuse",
            "police refusal",
            "approaching a magistrate",
            "approach a magistrate",
            "judicial magistrate",
            "register an fir",
            "register fir",
        )
    ):
        missing.append("Statutory police complaint escalation and Magistrate direction procedure")

    # Deduplicate cleanly preserving order
    return list(dict.fromkeys(missing))


def _normalize_english_token(tok: str) -> str:
    """Apply conservative symmetric plural-to-singular normalization for lexical matching."""
    if len(tok) >= 5 and tok.endswith("ies") and tok[-4] not in "aeiou":
        return tok[:-3] + "y"
    if len(tok) >= 4 and tok.endswith("s") and not tok.endswith(("ss", "us", "is", "as")):
        return tok[:-1]
    return tok


class _ConstitutionPrecisionBM25(BM25Retriever):
    """Stopword-filtered BM25 index preserving legacy `BM25Retriever` untouched."""

    @staticmethod
    def tokenize(text: str) -> list[str]:
        tokens: list[str] = []
        for raw_tok in re.findall(r"\w+", text.lower()):
            if raw_tok in _ENGLISH_STOPWORDS:
                continue
            norm = _normalize_english_token(raw_tok)
            if norm not in _ENGLISH_STOPWORDS:
                tokens.append(norm)
        return tokens

    def index_documents(self, documents: list[dict[str, Any]]) -> None:
        if not documents:
            raise ValueError("No documents provided for BM25 indexing.")

        self.documents = documents
        from rank_bm25 import BM25Okapi

        tokenized_documents: list[list[str]] = []
        for doc in documents:
            meta = doc.get("metadata") or {}
            title_parts = [
                str(meta.get("article_title") or ""),
                str(meta.get("topic_subheading") or ""),
                str(meta.get("part_title") or ""),
                str(meta.get("schedule_title") or ""),
            ]
            combined = " ".join(p for p in title_parts if p.strip()) + "\n" + str(doc.get("content") or "")
            tokenized_documents.append(self.tokenize(combined))

        if not any(tokenized_documents):
            raise ValueError("Documents contain no searchable text.")

        self.bm25 = BM25Okapi(tokenized_documents)


@dataclass(frozen=True)
class RetrievalResult:
    """Structured output from `ConstitutionV2Retriever.retrieve`."""

    query: str
    retrieval_mode: str  # "bm25_only" | "hybrid_rrf" | "bm25_fallback"
    hits: list[dict[str, Any]]
    bm25_corpus_chunks: int
    bm25_hit_count: int
    vector_coverage: VectorCoverageInfo
    rrf_constant: int
    limitations: list[str]
    low_relevance_candidates: list[dict[str, Any]] = field(default_factory=list)
    relevance_gate_reason: str | None = None
    missing_statutory_domains: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize retrieval metadata and hits cleanly."""
        payload: dict[str, Any] = {
            "query": self.query,
            "retrieval_mode": self.retrieval_mode,
            "hits": list(self.hits),
            "bm25_corpus_chunks": self.bm25_corpus_chunks,
            "bm25_hit_count": self.bm25_hit_count,
            "vector_coverage": self.vector_coverage.to_dict(),
            "rrf_constant": self.rrf_constant,
            "limitations": list(self.limitations),
        }
        if self.low_relevance_candidates:
            payload["low_relevance_candidates"] = list(self.low_relevance_candidates)
        if self.relevance_gate_reason:
            payload["relevance_gate_reason"] = self.relevance_gate_reason
        if self.missing_statutory_domains:
            payload["missing_statutory_domains"] = list(self.missing_statutory_domains)
        return payload


def resolve_chunks_jsonl_path(chunks_jsonl_path: Path | str | None = None) -> Path:
    """Resolve the Constitution v2 JSONL corpus path relative to backend root if needed."""
    candidate = (
        Path(chunks_jsonl_path)
        if chunks_jsonl_path is not None
        else DEFAULT_CONSTITUTION_V2_CHUNKS_PATH
    )
    if candidate.is_absolute() or candidate.exists():
        return candidate
    backend_relative = BACKEND_ROOT / candidate
    return backend_relative


def load_constitution_v2_chunks(
    chunks_jsonl_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """Load and validate Constitution Chunker v2 records read-only from JSONL."""
    resolved = resolve_chunks_jsonl_path(chunks_jsonl_path)
    if not resolved.exists():
        raise FileNotFoundError(f"Constitution v2 chunks JSONL not found: {resolved}")

    chunks: list[dict[str, Any]] = []
    with resolved.open("r", encoding="utf-8") as fh:
        for line_no, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            record = json.loads(stripped)
            if not isinstance(record, dict) or not record.get("id") or not record.get("content"):
                raise ValueError(
                    f"Invalid chunk record at line {line_no} in {resolved}: 'id' and 'content' required."
                )
            metadata = dict(record.get("metadata") or {})
            chunks.append(
                {
                    "id": str(record["id"]),
                    "content": str(record["content"]),
                    "metadata": metadata,
                    "clause_paths": list(record.get("clause_paths") or []),
                    "source_spans": list(record.get("source_spans") or []),
                    "amendments": list(record.get("amendments") or []),
                }
            )

    if not chunks:
        raise ValueError(f"No chunks loaded from {resolved}.")
    return chunks


def _extract_id(hit: dict[str, Any]) -> str:
    meta = hit.get("metadata") or {}
    return str(hit.get("id") or meta.get("chunk_id") or "")


def _is_synthetic(hit: dict[str, Any]) -> bool:
    if hit.get("is_synthetic") is True:
        return True
    meta = hit.get("metadata") or {}
    return meta.get("is_synthetic") is True


def fuse_rrf(
    bm25_hits: list[dict[str, Any]],
    vector_hits: list[dict[str, Any]],
    *,
    k: int = 5,
    rrf_constant: int = 60,
    chunk_lookup: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Deterministically fuse BM25 and dense v2 hits using Reciprocal Rank Fusion."""
    if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
        raise ValueError("k must be a positive integer.")
    if isinstance(rrf_constant, bool) or not isinstance(rrf_constant, int) or rrf_constant <= 0:
        raise ValueError("rrf_constant must be a positive integer.")

    fused: dict[str, dict[str, Any]] = {}

    for idx, hit in enumerate(bm25_hits, start=1):
        chunk_id = _extract_id(hit)
        if not chunk_id:
            continue
        b_rank = int(hit["bm25_rank"] if hit.get("bm25_rank") is not None else idx)
        b_score = float(hit["bm25_score"] if hit.get("bm25_score") is not None else hit.get("score", 0.0))
        if chunk_id not in fused:
            base = chunk_lookup.get(chunk_id, {}) if chunk_lookup else {}
            fused[chunk_id] = {
                "id": chunk_id,
                "content": str(hit.get("content") or base.get("content") or ""),
                "metadata": dict(hit.get("metadata") or base.get("metadata") or {}),
                "clause_paths": list(hit.get("clause_paths") or base.get("clause_paths") or []),
                "is_synthetic": _is_synthetic(hit),
                "bm25_rank": b_rank,
                "bm25_score": b_score,
                "vector_rank": None,
                "vector_score": None,
                "rrf_score": 1.0 / (rrf_constant + b_rank),
                "matched_channels": ["bm25"],
            }
        else:
            existing = fused[chunk_id]
            if existing["bm25_rank"] is None:
                existing["bm25_rank"] = b_rank
                existing["bm25_score"] = b_score
                existing["rrf_score"] += 1.0 / (rrf_constant + b_rank)
                existing["matched_channels"].append("bm25")

    for idx, hit in enumerate(vector_hits, start=1):
        chunk_id = _extract_id(hit)
        if not chunk_id:
            continue
        v_rank = int(hit["vector_rank"] if hit.get("vector_rank") is not None else idx)
        v_score = float(hit["vector_score"] if hit.get("vector_score") is not None else hit.get("score", 0.0))
        if chunk_id not in fused:
            base = chunk_lookup.get(chunk_id, {}) if chunk_lookup else {}
            fused[chunk_id] = {
                "id": chunk_id,
                "content": str(hit.get("content") or base.get("content") or ""),
                "metadata": dict(hit.get("metadata") or base.get("metadata") or {}),
                "clause_paths": list(hit.get("clause_paths") or base.get("clause_paths") or []),
                "is_synthetic": _is_synthetic(hit),
                "bm25_rank": None,
                "bm25_score": None,
                "vector_rank": v_rank,
                "vector_score": v_score,
                "rrf_score": 1.0 / (rrf_constant + v_rank),
                "matched_channels": ["vector_v2"],
            }
        else:
            existing = fused[chunk_id]
            if existing["vector_rank"] is None:
                existing["vector_rank"] = v_rank
                existing["vector_score"] = v_score
                existing["rrf_score"] += 1.0 / (rrf_constant + v_rank)
                existing["matched_channels"].append("vector_v2")
                if not existing["clause_paths"] and chunk_lookup and chunk_id in chunk_lookup:
                    existing["clause_paths"] = list(chunk_lookup[chunk_id].get("clause_paths") or [])

    def _sort_key(item: dict[str, Any]) -> tuple[float, int, str]:
        ranks = [r for r in (item["bm25_rank"], item["vector_rank"]) if r is not None]
        best_rank = min(ranks) if ranks else 10**9
        return (-float(item["rrf_score"]), best_rank, str(item["id"]))

    ranked = sorted(fused.values(), key=_sort_key)[:k]
    for pos, item in enumerate(ranked, start=1):
        item["rank"] = pos
    return ranked


class ConstitutionV2Retriever:
    """Offline-complete Constitution v2 BM25 retriever with optional RRF dense fusion."""

    def __init__(
        self,
        *,
        chunks: list[dict[str, Any]] | None = None,
        chunks_jsonl_path: Path | str | None = None,
        vector_adapter: ChromaV2VectorRetrieverAdapter | None = None,
        rrf_constant: int = 60,
    ) -> None:
        if isinstance(rrf_constant, bool) or not isinstance(rrf_constant, int) or rrf_constant <= 0:
            raise ValueError("rrf_constant must be a positive integer.")

        loaded = list(chunks) if chunks is not None else load_constitution_v2_chunks(chunks_jsonl_path)
        if not loaded:
            raise ValueError("ConstitutionV2Retriever requires at least one chunk.")

        self.chunks = loaded
        self.source_chunks = [c for c in loaded if not _is_synthetic(c)]
        self._chunks_by_id: dict[str, dict[str, Any]] = {str(c["id"]): c for c in loaded}
        self.rrf_constant = int(rrf_constant)
        self.vector_adapter = vector_adapter or ChromaV2VectorRetrieverAdapter(
            enabled=False,
            total_corpus_chunks=len(loaded),
        )

        self._bm25_all = _ConstitutionPrecisionBM25()
        self._bm25_all.index_documents(self.chunks)

        self._bm25_source_only = _ConstitutionPrecisionBM25()
        if self.source_chunks:
            self._bm25_source_only.index_documents(self.source_chunks)
        else:
            self._bm25_source_only = self._bm25_all

    @staticmethod
    def _build_precision_query(query: str) -> tuple[str, set[str], set[str], set[str], bool]:
        """Extract content tokens, concept-aligned terms, and statutory flags from a query."""
        lower = (query or "").lower()
        raw_tokens = set(_ConstitutionPrecisionBM25.tokenize(lower))
        generic_norm = {_normalize_english_token(t) for t in _GENERIC_LEGAL_BOILERPLATE}
        phrase_tokens: set[str] = set()
        for phrase in _LEGAL_PHRASE_BOOSTS:
            if phrase in lower:
                phrase_tokens.update(_ConstitutionPrecisionBM25.tokenize(phrase))
        specific_tokens = (raw_tokens - generic_norm) | phrase_tokens

        is_statutory_out_of_corpus = bool(
            raw_tokens & _STATUTORY_OUT_OF_CORPUS_KEYWORDS
            or any(p in lower for p in _STATUTORY_PROCEDURE_PHRASES)
        )

        # Conservative domain-grounded constitutional concept alignment (never alters criminal-only queries)
        concept_target_articles: set[str] = set()
        expansion_terms: list[str] = []

        demolition_triggers = {
            "demolish", "demolished", "demolition", "bulldoze", "bulldozed",
            "evict", "evicted", "eviction", "dispossess", "dispossession",
        }
        property_context_triggers = {
            "house", "home", "building", "land", "property", "compensation", "municipal", "municipality",
        }
        if (raw_tokens & demolition_triggers) or (
            bool(raw_tokens & {"house", "home", "building", "property"})
            and bool(raw_tokens & {"demolish", "demolition", "notice", "compensation", "eviction", "municipal", "seize"})
        ) or bool(raw_tokens & property_context_triggers and ("demolish" in lower or "without notice" in lower)):
            concept_target_articles.update({"300A", "14", "21"})
            expansion_terms.extend(
                [
                    "property", "deprived", "authority", "law",
                    "equality", "equal", "protection",
                    "life", "personal", "liberty", "procedure",
                ]
            )

        weighted_tokens = _ConstitutionPrecisionBM25.tokenize(lower)
        if specific_tokens:
            # Downweight generic boilerplate when specific content terms exist
            query_tokens_clean = [tok for tok in weighted_tokens if tok in specific_tokens]
        else:
            query_tokens_clean = weighted_tokens

        bm25_query = " ".join(query_tokens_clean + expansion_terms).strip() or query.strip()
        return bm25_query, raw_tokens, specific_tokens, concept_target_articles, is_statutory_out_of_corpus

    @staticmethod
    def _evaluate_candidate_relevance(
        *,
        hit: dict[str, Any],
        query_lower: str,
        raw_tokens: set[str],
        specific_tokens: set[str],
        explicit_nums: set[str],
        concept_target_articles: set[str],
        is_statutory_out_of_corpus: bool,
    ) -> tuple[bool, float, str | None]:
        """Determine if a candidate hit is substantively relevant to the legal query."""
        meta = hit.get("metadata") or {}
        art_upper = str(meta.get("article_number") or "").strip().upper()
        sched_upper = str(meta.get("schedule_number") or "").strip().upper()
        unit_type = str(meta.get("unit_type") or "").strip().lower()
        title_text = " ".join(
            str(meta.get(k) or "") for k in ("article_title", "topic_subheading", "part_title", "schedule_title")
        )
        content_lower = f"{title_text} {hit.get('content') or ''}".lower()
        chunk_tokens = set(_ConstitutionPrecisionBM25.tokenize(content_lower))

        mentions_oath = bool(raw_tokens & _OATH_QUERY_TERMS) or ("schedule iii" in query_lower) or ("third schedule" in query_lower)
        mentions_appendix = bool(raw_tokens & _APPENDIX_QUERY_TERMS)
        mentions_language = any(p in query_lower for p in _LANGUAGE_QUERY_PHRASES)
        mentions_schedule_admin = any(p in query_lower for p in _SCHEDULE_ADMIN_QUERY_PHRASES) or (
            "schedule" in raw_tokens and bool(sched_upper)
        )

        # 1. Exact article requests are always authoritative
        if explicit_nums and art_upper in explicit_nums:
            return True, float(hit.get("score", 0.0)) + 50.0, None

        # 2. Oath & Schedule III false-positive guard
        is_oath_chunk = (art_upper in _OATH_ARTICLE_NUMBERS) or (sched_upper in _OATH_SCHEDULE_NUMBERS)
        if is_oath_chunk and not (mentions_oath or (art_upper and art_upper in explicit_nums)):
            return False, 0.0, "unrelated_oath_provision"

        # 3. Appendix / Enclaves guard
        if (unit_type == "appendix_section" or meta.get("appendix_number")) and not mentions_appendix:
            return False, 0.0, "unrelated_appendix_provision"

        # 4. Administrative / Official Language / Service provision noise guard
        if (
            art_upper in {"343", "344", "345", "346", "347", "348", "349", "350", "350A", "350B", "351", "394A"}
            and not mentions_language
            and art_upper not in explicit_nums
        ):
            return False, 0.0, "unrelated_official_language_provision"

        if (
            sched_upper in {"V", "VI", "VII", "VIII"}
            or art_upper in {"312", "236"}
        ) and not mentions_schedule_admin and art_upper not in explicit_nums:
            return False, 0.0, "unrelated_schedule_or_service_provision"

        # 5. Concept alignment boost (e.g. Demolition/Property -> Art 300A, 14, 21)
        if concept_target_articles and art_upper in concept_target_articles:
            concept_priority = {"300A": 55.0, "14": 50.0, "21": 45.0, "31A": 25.0}.get(art_upper, 20.0)
            return True, concept_priority + min(float(hit.get("score", 0.0)), 15.0), "concept_match"

        # 6. Phrase & domain token specificity checks
        phrase_matches = sum(
            1 for phrase in _LEGAL_PHRASE_BOOSTS if phrase in query_lower and phrase in content_lower
        )
        specific_overlap = specific_tokens & chunk_tokens
        raw_score = float(hit.get("score", 0.0))

        # On primarily statutory criminal procedure queries (FIR/BNSS/theft) without explicit Articles:
        # prevent single ambiguous word matches (like 'magistrate' -> Art 22 arrest) from posing as remedies
        if is_statutory_out_of_corpus and not explicit_nums and not concept_target_articles:
            if phrase_matches == 0 and len(specific_overlap) < 3:
                return False, 0.0, "insufficient_constitutional_specificity_for_statutory_query"

        # Reject generic-boilerplate-only matches on general thematic queries
        if len(specific_overlap) == 0 and phrase_matches == 0:
            if specific_tokens:
                return False, 0.0, "generic_boilerplate_match_only"

        if len(specific_overlap) == 1 and phrase_matches == 0 and raw_score < 6.0 and not explicit_nums:
            return False, 0.0, "weak_single_term_overlap"

        adjusted = raw_score + (phrase_matches * 8.0) + (len(specific_overlap) * 1.5)
        return True, adjusted, None

    def _run_bm25(
        self,
        query: str,
        *,
        k: int,
        exclude_synthetic: bool,
    ) -> tuple[list[dict[str, Any]], int, list[dict[str, Any]]]:
        retriever = self._bm25_source_only if exclude_synthetic else self._bm25_all
        pool = self.source_chunks if exclude_synthetic and self.source_chunks else self.chunks
        corpus_count = len(pool)

        query_lower = (query or "").strip().lower()
        bm25_query, raw_tokens, specific_tokens, concept_target_articles, is_statutory_out_of_corpus = (
            self._build_precision_query(query)
        )
        candidate_k = max(k * 6, 30)
        raw_hits = retriever.search(bm25_query, k=candidate_k)
        raw_scores_by_id = {
            _extract_id(hit): float(hit.get("score", 0.0))
            for hit in raw_hits
            if _extract_id(hit)
        }

        ordered_hits: list[dict[str, Any]] = []
        rejected_candidates: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Align explicit "Article <num>" references with v2 article_number metadata
        explicit_nums = [m.upper() for m in _EXPLICIT_ARTICLE_REF_RE.findall(query)]
        explicit_set = set(explicit_nums)
        if explicit_nums:
            exact_chunks = [
                c
                for c in pool
                if str((c.get("metadata") or {}).get("article_number") or "").strip().upper() in explicit_set
            ]
            exact_chunks.sort(
                key=lambda c: (
                    int((c.get("metadata") or {}).get("chunk_index") or 0),
                    str(c["id"]),
                )
            )
            for chunk in exact_chunks:
                cid = str(chunk["id"])
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                ordered_hits.append(
                    {
                        **chunk,
                        "score": max(raw_scores_by_id.get(cid, 0.0), 1.0),
                        "is_relevant_primary": True,
                        "relevance_tier": "exact_article",
                    }
                )
                if len(ordered_hits) >= k:
                    break

        # Evaluate precision relevance over retrieved BM25 candidates (+ concept-targeted chunks if missed)
        candidate_pool: list[dict[str, Any]] = list(raw_hits)
        if concept_target_articles:
            present_ids = {_extract_id(h) for h in candidate_pool}
            for c in pool:
                art_u = str((c.get("metadata") or {}).get("article_number") or "").strip().upper()
                if art_u in concept_target_articles and str(c["id"]) not in present_ids:
                    candidate_pool.append({**c, "score": 5.0})
                    present_ids.add(str(c["id"]))

        accepted_scored: list[tuple[float, dict[str, Any]]] = []
        supplemental_candidates: list[dict[str, Any]] = []
        for hit in candidate_pool:
            cid = _extract_id(hit)
            if not cid or cid in seen_ids:
                continue

            passed, adj_score, rejection_reason = self._evaluate_candidate_relevance(
                hit=hit,
                query_lower=query_lower,
                raw_tokens=raw_tokens,
                specific_tokens=specific_tokens,
                explicit_nums=explicit_set,
                concept_target_articles=concept_target_articles,
                is_statutory_out_of_corpus=is_statutory_out_of_corpus,
            )
            if passed:
                accepted_scored.append((adj_score, rejection_reason or "primary_relevant", hit))
            else:
                meta = hit.get("metadata") or {}
                rejected_candidates.append(
                    {
                        "id": cid,
                        "article_number": meta.get("article_number"),
                        "schedule_number": meta.get("schedule_number"),
                        "unit_type": meta.get("unit_type"),
                        "bm25_score": float(hit.get("score", 0.0)),
                        "rejection_reason": rejection_reason or "low_relevance",
                    }
                )
                if explicit_set and rejection_reason not in {"unrelated_oath_provision", "unrelated_appendix_provision"}:
                    supplemental_candidates.append(hit)

        accepted_scored.sort(key=lambda item: (-item[0], _extract_id(item[2])))
        for adj_score, tier, hit in accepted_scored:
            if len(ordered_hits) >= k:
                break
            cid = _extract_id(hit)
            if cid in seen_ids:
                continue
            seen_ids.add(cid)
            ordered_hits.append(
                {
                    **hit,
                    "score": float(adj_score) if tier == "concept_match" else (
                        float(hit.get("score", 0.0)) if float(hit.get("score", 0.0)) > 0 else float(adj_score)
                    ),
                    "is_relevant_primary": True,
                    "relevance_tier": tier,
                }
            )

        # When explicit Article(s) were already resolved, allow clean supplemental context up to k
        # marked explicitly as non-primary so full k-hit citation traceability is preserved.
        if explicit_set and len(ordered_hits) < k:
            for hit in supplemental_candidates:
                if len(ordered_hits) >= k:
                    break
                cid = _extract_id(hit)
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                ordered_hits.append(
                    {
                        **hit,
                        "is_relevant_primary": False,
                        "relevance_tier": "low_relevance_candidate",
                    }
                )

        formatted: list[dict[str, Any]] = []
        for rank, hit in enumerate(ordered_hits, start=1):
            cid = _extract_id(hit)
            formatted.append(
                {
                    "id": cid,
                    "content": str(hit.get("content") or ""),
                    "metadata": dict(hit.get("metadata") or {}),
                    "clause_paths": list(hit.get("clause_paths") or []),
                    "is_synthetic": _is_synthetic(hit),
                    "bm25_rank": rank,
                    "bm25_score": float(hit.get("score", 0.0)),
                    "vector_rank": None,
                    "vector_score": None,
                    "rrf_score": 1.0 / (self.rrf_constant + rank),
                    "matched_channels": ["bm25"],
                    "rank": rank,
                    "is_relevant_primary": bool(hit.get("is_relevant_primary", True)),
                    "relevance_tier": str(hit.get("relevance_tier") or "primary_relevant"),
                }
            )
        return formatted, corpus_count, rejected_candidates

    def retrieve(
        self,
        query: str,
        *,
        k: int = 5,
        candidate_k: int = 10,
        exclude_synthetic: bool = False,
        query_embedding: Sequence[float] | None = None,
    ) -> RetrievalResult:
        """Retrieve ranked Constitution v2 chunks using BM25 and optional precomputed vector RRF."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Retrieval query must be a non-empty string.")
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise ValueError("k must be a positive integer.")
        if isinstance(candidate_k, bool) or not isinstance(candidate_k, int) or candidate_k <= 0:
            raise ValueError("candidate_k must be a positive integer.")

        effective_candidate_k = max(k, candidate_k)
        bm25_hits, corpus_count, rejected_candidates = self._run_bm25(
            query,
            k=effective_candidate_k,
            exclude_synthetic=exclude_synthetic,
        )
        missing_domains = detect_missing_statutory_scope(query)
        gate_reason: str | None = None
        if not bm25_hits and rejected_candidates:
            gate_reason = (
                "All raw lexical matches were excluded by the legal relevance gate as "
                "low-relevance or off-topic boilerplate provisions."
            )

        limitations: list[str] = []
        can_run_vector = bool(
            self.vector_adapter is not None
            and self.vector_adapter.enabled
            and query_embedding is not None
        )

        if not can_run_vector:
            if self.vector_adapter is not None and self.vector_adapter.enabled and query_embedding is None:
                coverage = self.vector_adapter.disabled_coverage(
                    reason=(
                        "Dense v2 vector search skipped because no precomputed query embedding was "
                        "provided (live Gemini embedding generation is disabled); BM25 over all "
                        f"{corpus_count} chunks was used."
                    )
                )
            else:
                coverage = self.vector_adapter.disabled_coverage()
            limitations.append(coverage.note)
            if gate_reason:
                limitations.append(gate_reason)
            return RetrievalResult(
                query=query.strip(),
                retrieval_mode="bm25_only",
                hits=bm25_hits[:k],
                bm25_corpus_chunks=corpus_count,
                bm25_hit_count=len(bm25_hits),
                vector_coverage=coverage,
                rrf_constant=self.rrf_constant,
                limitations=limitations,
                low_relevance_candidates=rejected_candidates,
                relevance_gate_reason=gate_reason,
                missing_statutory_domains=missing_domains,
            )

        assert query_embedding is not None
        try:
            vector_hits, coverage = self.vector_adapter.search_by_embedding(
                query_embedding,
                k=effective_candidate_k,
                exclude_synthetic=exclude_synthetic,
            )
        except ChromaV2RetrievalError as exc:
            coverage = self.vector_adapter.disabled_coverage(
                reason=f"Dense v2 vector channel unavailable ({exc}); fell back to offline BM25."
            )
            limitations.append(coverage.note)
            if gate_reason:
                limitations.append(gate_reason)
            return RetrievalResult(
                query=query.strip(),
                retrieval_mode="bm25_fallback",
                hits=bm25_hits[:k],
                bm25_corpus_chunks=corpus_count,
                bm25_hit_count=len(bm25_hits),
                vector_coverage=coverage,
                rrf_constant=self.rrf_constant,
                limitations=limitations,
                low_relevance_candidates=rejected_candidates,
                relevance_gate_reason=gate_reason,
                missing_statutory_domains=missing_domains,
            )

        if coverage.is_partial:
            limitations.append(coverage.note)

        fused_hits = fuse_rrf(
            bm25_hits,
            vector_hits,
            k=k,
            rrf_constant=self.rrf_constant,
            chunk_lookup=self._chunks_by_id,
        )
        return RetrievalResult(
            query=query.strip(),
            retrieval_mode="hybrid_rrf",
            hits=fused_hits,
            bm25_corpus_chunks=corpus_count,
            bm25_hit_count=len(bm25_hits),
            vector_coverage=coverage,
            rrf_constant=self.rrf_constant,
            limitations=limitations,
            low_relevance_candidates=rejected_candidates,
            relevance_gate_reason=gate_reason,
            missing_statutory_domains=missing_domains,
        )

    def search_articles(
        self,
        query: str,
        *,
        k: int = 10,
        exclude_synthetic: bool = False,
    ) -> list[dict[str, Any]]:
        """Search Constitution articles offline by article identifier and BM25 relevance."""
        cleaned = (query or "").strip()
        if not cleaned:
            return []
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise ValueError("k must be a positive integer.")

        pool = self.source_chunks if exclude_synthetic else self.chunks
        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # 1. Exact article number lookup (explicit "Article <num>" or standalone "<num>" like "21A")
        explicit_nums = [m.upper() for m in _EXPLICIT_ARTICLE_REF_RE.findall(cleaned)]
        if not explicit_nums:
            bare_match = _EXACT_BARE_ARTICLE_RE.match(cleaned)
            if bare_match:
                explicit_nums = [bare_match.group(1).upper()]

        if explicit_nums:
            target_set = set(explicit_nums)
            exact_matches = [
                c
                for c in pool
                if str((c.get("metadata") or {}).get("article_number") or "").strip().upper() in target_set
            ]
            exact_matches.sort(
                key=lambda c: (
                    int((c.get("metadata") or {}).get("chunk_index") or 0),
                    str(c["id"]),
                )
            )
            for c in exact_matches:
                cid = str(c["id"])
                if cid in seen_ids:
                    continue
                seen_ids.add(cid)
                results.append(
                    {
                        "id": cid,
                        "content": str(c["content"]),
                        "metadata": dict(c.get("metadata") or {}),
                        "clause_paths": list(c.get("clause_paths") or []),
                        "is_synthetic": _is_synthetic(c),
                        "match_type": "exact_article",
                    }
                )
                if len(results) >= k:
                    return results

        # 2. BM25 fallback/supplement for title & body keyword matches
        bm25_hits, _, _ = self._run_bm25(cleaned, k=max(k, 10), exclude_synthetic=exclude_synthetic)
        for hit in bm25_hits:
            cid = str(hit["id"])
            if cid in seen_ids:
                continue
            seen_ids.add(cid)
            results.append(
                {
                    **hit,
                    "match_type": "bm25",
                }
            )
            if len(results) >= k:
                break

        return results

