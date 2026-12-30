"""Deterministic Reciprocal Rank Fusion (RRF), diagnostics, and reranking (M2-05).

Design guarantees:
- ``RRF(d) = sum(1 / (k + rank_i(d)))`` with stable chunk-ID deduplication.
- Never merges by fuzzy text similarity alone.
- Reports explicit per-retriever status and degraded mode — never claims hybrid
  success when one retriever failed or timed out.
- ``LegalIdentifierReranker`` is a transparent deterministic fallback that preserves
  exact Article/Section/Act matches and language compatibility without inventing
  neural cross-encoder scores.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from app.rag.query_processor import ProcessedLegalQuery

ChannelStatus = Literal["ok", "disabled", "timeout", "error", "version_mismatch"]
RetrievalMode = Literal[
    "hybrid",
    "bm25_only",
    "bm25_only_degraded",
    "vector_only_degraded",
    "unavailable",
]


@dataclass(frozen=True, slots=True)
class RetrievalDiagnostics:
    """Structured telemetry emitted on every hybrid retrieval request."""

    bm25_status: ChannelStatus
    vector_status: ChannelStatus
    retrieval_mode: RetrievalMode
    rrf_constant: int
    bm25_candidates: int
    vector_candidates: int
    fused_candidates: int
    bm25_latency_ms: float
    vector_latency_ms: float
    rrf_latency_ms: float
    rerank_latency_ms: float
    total_latency_ms: float
    reranker_used: str
    index_versions: dict[str, str | None]
    degraded_mode: bool
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["notes"] = list(self.notes)
        return data


def _extract_chunk_id(item: dict[str, Any]) -> str:
    meta = item.get("metadata") or {}
    return str(item.get("chunk_id") or item.get("id") or meta.get("chunk_id") or "").strip()


def reciprocal_rank_fuse(
    *,
    bm25_results: list[dict[str, Any]],
    vector_results: list[dict[str, Any]],
    rrf_constant: int = 60,
) -> list[dict[str, Any]]:
    """Fuse BM25 and vector ranked lists deterministically via RRF with chunk-ID dedup."""
    if isinstance(rrf_constant, bool) or not isinstance(rrf_constant, int) or rrf_constant <= 0:
        raise ValueError("rrf_constant must be a positive integer.")

    fused: dict[str, dict[str, Any]] = {}

    bm25_seen: set[str] = set()
    bm25_rank = 0
    for item in bm25_results:
        cid = _extract_chunk_id(item)
        if not cid or cid in bm25_seen:
            continue
        bm25_seen.add(cid)
        bm25_rank += 1
        score = 1.0 / float(rrf_constant + bm25_rank)
        lex_score = item.get("lexical_score", item.get("score"))
        entry = fused.get(cid)
        if entry is None:
            meta = dict(item.get("metadata") or {})
            entry = {
                "chunk_id": cid,
                "content": str(item.get("content") or ""),
                "metadata": meta,
                "lexical_score": float(lex_score) if lex_score is not None else None,
                "lexical_rank": bm25_rank,
                "vector_score": None,
                "vector_rank": None,
                "rrf_score": 0.0,
                "matched_channels": [],
            }
            fused[cid] = entry
        else:
            entry["lexical_score"] = float(lex_score) if lex_score is not None else None
            entry["lexical_rank"] = bm25_rank

        entry["rrf_score"] += score
        if "bm25" not in entry["matched_channels"]:
            entry["matched_channels"].append("bm25")

    vec_seen: set[str] = set()
    vec_rank = 0
    for item in vector_results:
        cid = _extract_chunk_id(item)
        if not cid or cid in vec_seen:
            continue
        vec_seen.add(cid)
        vec_rank += 1
        score = 1.0 / float(rrf_constant + vec_rank)
        vec_score = item.get("vector_score", item.get("score"))
        entry = fused.get(cid)
        if entry is None:
            meta = dict(item.get("metadata") or {})
            entry = {
                "chunk_id": cid,
                "content": str(item.get("content") or ""),
                "metadata": meta,
                "lexical_score": None,
                "lexical_rank": None,
                "vector_score": float(vec_score) if vec_score is not None else None,
                "vector_rank": vec_rank,
                "rrf_score": 0.0,
                "matched_channels": [],
            }
            fused[cid] = entry
        else:
            entry["vector_score"] = float(vec_score) if vec_score is not None else None
            entry["vector_rank"] = vec_rank

        entry["rrf_score"] += score
        if "vector" not in entry["matched_channels"]:
            entry["matched_channels"].append("vector")

    return sorted(
        fused.values(),
        key=lambda row: (-float(row["rrf_score"]), row["chunk_id"]),
    )


@runtime_checkable
class RerankingServiceProtocol(Protocol):
    """Pluggable reranker boundary (cross-encoder, API reranker, or deterministic fallback)."""

    name: str

    def rerank(
        self,
        *,
        processed_query: ProcessedLegalQuery,
        candidates: list[dict[str, Any]],
        top_k: int,
    ) -> list[dict[str, Any]]:
        ...


class LegalIdentifierReranker:
    """Deterministic legal-identifier-preserving fallback reranker.

    Does NOT invent neural/LLM similarity scores. Computes an auditable boost on top
    of ``rrf_score`` strictly from exact provision ID matches, statutory framework
    alignment, and language match.
    """

    name = "deterministic_identifier_reranker_v1"

    def rerank(
        self,
        *,
        processed_query: ProcessedLegalQuery,
        candidates: list[dict[str, Any]],
        top_k: int,
    ) -> list[dict[str, Any]]:
        if top_k <= 0:
            raise ValueError("top_k must be positive.")

        target_articles = {a.upper().split("(", 1)[0] for a in processed_query.article_numbers}
        target_sections = {s.upper().split("(", 1)[0] for s in processed_query.section_numbers}
        preferred_lang = (
            processed_query.detected_language
            if processed_query.requested_language == "auto"
            else processed_query.requested_language
        )

        scored: list[dict[str, Any]] = []
        for row in candidates:
            meta = row.get("metadata") or {}
            doc_type = str(meta.get("document_type") or "").lower()
            art = str(meta.get("article_number") or "").upper().split("(", 1)[0]
            sec = str(meta.get("section_number") or "").upper().split("(", 1)[0]
            doc_lang = str(meta.get("language") or "en").lower()

            exact_match = False
            boost = 0.0
            reasons: list[str] = []

            if target_articles and doc_type == "constitution" and art in target_articles:
                exact_match = True
                boost += 1.0
                reasons.append(f"exact_article:{art}")
            if target_sections and doc_type in ("statute", "bns", "ipc") and sec in target_sections:
                exact_match = True
                boost += 1.0
                reasons.append(f"exact_section:{sec}")

            if processed_query.law_framework == "constitution" and doc_type == "constitution":
                boost += 0.10
                reasons.append("framework_match:constitution")
            elif processed_query.law_framework == "bns" and (
                doc_type == "bns" or str(meta.get("document_id") or "").lower() == "bns_2023"
            ):
                boost += 0.10
                reasons.append("framework_match:bns")
            elif processed_query.law_framework == "ipc" and str(meta.get("document_id") or "").lower().startswith("ipc"):
                boost += 0.10
                reasons.append("framework_match:ipc")

            if preferred_lang in ("en", "hi", "gu") and doc_lang.startswith(preferred_lang):
                boost += 0.02
                reasons.append(f"lang_match:{preferred_lang}")

            enriched = dict(row)
            enriched["exact_identifier_match"] = exact_match
            enriched["reranker_score"] = round(float(row.get("rrf_score", 0.0)) + boost, 8)
            enriched["reranker_reasons"] = reasons
            scored.append(enriched)

        ranked = sorted(
            scored,
            key=lambda r: (
                not bool(r["exact_identifier_match"]),
                -float(r["reranker_score"]),
                -float(r.get("rrf_score", 0.0)),
                str(r["chunk_id"]),
            ),
        )
        final: list[dict[str, Any]] = []
        for idx, item in enumerate(ranked[:top_k], start=1):
            item["final_rank"] = idx
            final.append(item)
        return final
