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
from dataclasses import asdict, dataclass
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
_ARTICLE_QUERY_RE = re.compile(r"\b(?:art(?:icle)?\.?\s*)?(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)
_EXPLICIT_ARTICLE_REF_RE = re.compile(r"\bart(?:icle)?\.?\s*(\d{1,3}[A-Za-z]?)\b", re.IGNORECASE)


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

    def to_dict(self) -> dict[str, Any]:
        """Serialize retrieval metadata and hits cleanly."""
        return {
            "query": self.query,
            "retrieval_mode": self.retrieval_mode,
            "hits": list(self.hits),
            "bm25_corpus_chunks": self.bm25_corpus_chunks,
            "bm25_hit_count": self.bm25_hit_count,
            "vector_coverage": self.vector_coverage.to_dict(),
            "rrf_constant": self.rrf_constant,
            "limitations": list(self.limitations),
        }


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

        self._bm25_all = BM25Retriever()
        self._bm25_all.index_documents(self.chunks)

        self._bm25_source_only = BM25Retriever()
        if self.source_chunks:
            self._bm25_source_only.index_documents(self.source_chunks)
        else:
            self._bm25_source_only = self._bm25_all

    def _run_bm25(
        self,
        query: str,
        *,
        k: int,
        exclude_synthetic: bool,
    ) -> tuple[list[dict[str, Any]], int]:
        retriever = self._bm25_source_only if exclude_synthetic else self._bm25_all
        pool = self.source_chunks if exclude_synthetic and self.source_chunks else self.chunks
        corpus_count = len(pool)
        raw_hits = retriever.search(query, k=k)
        raw_scores_by_id = {
            _extract_id(hit): float(hit.get("score", 0.0))
            for hit in raw_hits
            if _extract_id(hit)
        }

        ordered_hits: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Align explicit "Article <num>" references with v2 article_number metadata
        explicit_nums = [m.upper() for m in _EXPLICIT_ARTICLE_REF_RE.findall(query)]
        if explicit_nums:
            target_set = set(explicit_nums)
            exact_chunks = [
                c
                for c in pool
                if str((c.get("metadata") or {}).get("article_number") or "").strip().upper() in target_set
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
                    }
                )
                if len(ordered_hits) >= k:
                    break

        for hit in raw_hits:
            if len(ordered_hits) >= k:
                break
            cid = _extract_id(hit)
            if not cid or cid in seen_ids:
                continue
            seen_ids.add(cid)
            ordered_hits.append(hit)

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
                }
            )
        return formatted, corpus_count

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
        bm25_hits, corpus_count = self._run_bm25(
            query,
            k=effective_candidate_k,
            exclude_synthetic=exclude_synthetic,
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
            return RetrievalResult(
                query=query.strip(),
                retrieval_mode="bm25_only",
                hits=bm25_hits[:k],
                bm25_corpus_chunks=corpus_count,
                bm25_hit_count=len(bm25_hits),
                vector_coverage=coverage,
                rrf_constant=self.rrf_constant,
                limitations=limitations,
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
            return RetrievalResult(
                query=query.strip(),
                retrieval_mode="bm25_fallback",
                hits=bm25_hits[:k],
                bm25_corpus_chunks=corpus_count,
                bm25_hit_count=len(bm25_hits),
                vector_coverage=coverage,
                rrf_constant=self.rrf_constant,
                limitations=limitations,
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

        # 1. Exact article number lookup (e.g., "Article 21", "21A", "370")
        art_match = _ARTICLE_QUERY_RE.search(cleaned)
        if art_match:
            target_num = art_match.group(1).upper()
            exact_matches = [
                c
                for c in pool
                if str((c.get("metadata") or {}).get("article_number") or "").strip().upper() == target_num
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
        bm25_hits, _ = self._run_bm25(cleaned, k=max(k, 10), exclude_synthetic=exclude_synthetic)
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

