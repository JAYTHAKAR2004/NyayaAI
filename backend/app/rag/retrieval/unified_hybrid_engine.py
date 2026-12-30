"""Unified M2-05 Hybrid RAG Retrieval Engine (BM25 + ChromaDB v2 + RRF + Rerank + Citations).

Design guarantees:
- Reuses existing verified offline ``ConstitutionV2Retriever`` and ``BNSRetriever``
  and optional read-only ``ChromaV2VectorRetrieverAdapter`` (zero duplication).
- Completely decoupled from Gemini/LLM answer generation (clean M2-06 boundary).
- Runs BM25 and vector retrieval independently in parallel with bounded timeouts.
- Explicitly reports per-channel failures, version mismatches, and degraded modes —
  never claims hybrid success when one retriever failed or timed out.
- Enforces strict IPC (1860) vs BNS (2023, effective 1 July 2024) non-interchangeability.
- Never logs API keys, private documents, or full sensitive query text.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass, field
import logging
import threading
import time
from typing import Any, Protocol, runtime_checkable
import uuid

from app.rag.citations.citation_resolver import CitationResolver, ResolvedCitation
from app.rag.corpus.source_registry import (
    LegalCorpusRegistry,
    build_default_source_registry,
)
from app.rag.query_processor import LegalQueryProcessor, ProcessedLegalQuery
from app.rag.retrieval.rrf_fusion import (
    ChannelStatus,
    LegalIdentifierReranker,
    RerankingServiceProtocol,
    RetrievalDiagnostics,
    RetrievalMode,
    reciprocal_rank_fuse,
)

logger = logging.getLogger(__name__)


@runtime_checkable
class QueryEmbedderProtocol(Protocol):
    """Minimal provider-independent embedding interface for query vectors."""

    model_name: str
    provider: str

    def embed_query(self, query: str) -> list[float]:
        ...


@dataclass(frozen=True, slots=True)
class RetrievalCandidate:
    """Single ranked legal passage with traceable citation and transparent scores."""

    chunk_id: str
    content: str
    metadata: dict[str, Any]
    citation: ResolvedCitation
    lexical_score: float | None
    vector_score: float | None
    rrf_score: float
    reranker_score: float | None
    final_rank: int
    matched_channels: tuple[str, ...]
    exact_identifier_match: bool
    reranker_reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "content": self.content,
            "metadata": self.metadata,
            "citation": self.citation.to_dict(),
            "lexical_score": self.lexical_score,
            "vector_score": self.vector_score,
            "rrf_score": round(self.rrf_score, 8),
            "reranker_score": self.reranker_score,
            "final_rank": self.final_rank,
            "matched_channels": list(self.matched_channels),
            "exact_identifier_match": self.exact_identifier_match,
            "reranker_reasons": list(self.reranker_reasons),
        }


@dataclass(frozen=True, slots=True)
class HybridRetrievalResult:
    """Full structured retrieval result handed off to API or M2-06 answer generation."""

    query_id: str
    original_query: str
    normalized_query: str
    detected_language: str
    law_framework: str
    temporal_warning: str | None
    retrieval_mode: RetrievalMode
    candidates: tuple[RetrievalCandidate, ...]
    diagnostics: RetrievalDiagnostics
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "query_id": self.query_id,
            "original_query": self.original_query,
            "normalized_query": self.normalized_query,
            "detected_language": self.detected_language,
            "law_framework": self.law_framework,
            "temporal_warning": self.temporal_warning,
            "retrieval_mode": self.retrieval_mode,
            "candidates": [c.to_dict() for c in self.candidates],
            "diagnostics": self.diagnostics.to_dict(),
            "warnings": list(self.warnings),
        }


class HybridRetrievalMetrics:
    """Thread-safe anonymous latency & failure counters (zero query text or secrets)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._total_requests = 0
        self._bm25_failures = 0
        self._vector_failures = 0
        self._degraded_requests = 0
        self._last_total_ms = 0.0

    def record(self, diag: RetrievalDiagnostics) -> None:
        with self._lock:
            self._total_requests += 1
            if diag.bm25_status in ("timeout", "error"):
                self._bm25_failures += 1
            if diag.vector_status in ("timeout", "error", "version_mismatch"):
                self._vector_failures += 1
            if diag.degraded_mode:
                self._degraded_requests += 1
            self._last_total_ms = diag.total_latency_ms

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "total_requests": self._total_requests,
                "bm25_failures": self._bm25_failures,
                "vector_failures": self._vector_failures,
                "degraded_requests": self._degraded_requests,
                "last_total_latency_ms": round(self._last_total_ms, 2),
            }


def _normalize_constitution_hit(hit: Any, *, corpus_version: str = "constitution_2026_pocket_6th_ed") -> dict[str, Any]:
    meta = dict(getattr(hit, "metadata", None) or (hit.get("metadata") if isinstance(hit, dict) else {}) or {})
    meta.setdefault("document_id", "constitution_of_india_v2")
    meta.setdefault("document_type", "constitution")
    meta.setdefault("act_name", "Constitution of India")
    meta.setdefault("language", "en")
    meta.setdefault("version", meta.get("corpus_version") or corpus_version)
    meta.setdefault("source_authority", "Legislative Department, Ministry of Law and Justice, Government of India")
    meta.setdefault("source_reference", meta.get("source") or "constitution.pdf")
    meta.setdefault("source_checksum", meta.get("source_text_hash"))
    meta.setdefault("effective_from", "1950-01-26")

    cid = str(
        getattr(hit, "chunk_id", None)
        or (hit.get("chunk_id") or hit.get("id") if isinstance(hit, dict) else "")
        or meta.get("chunk_id")
        or ""
    ).strip()
    content = str(getattr(hit, "content", None) or (hit.get("content") if isinstance(hit, dict) else "") or "")
    score = getattr(hit, "score", None)
    if score is None and isinstance(hit, dict):
        score = hit.get("bm25_score", hit.get("score"))
    return {"chunk_id": cid, "content": content, "metadata": meta, "score": float(score) if score is not None else 0.0}


def _normalize_bns_hit(hit: Any) -> dict[str, Any]:
    raw = hit if isinstance(hit, dict) else {}
    cid = str(getattr(hit, "chunk_id", None) or raw.get("chunk_id") or "").strip()
    content = str(getattr(hit, "content", None) or raw.get("content") or "")
    score = getattr(hit, "score", None)
    if score is None:
        score = raw.get("score", 0.0)
    meta = dict(raw.get("metadata") or {})
    for field_name in (
        "document_id", "document_type", "act_name", "act_number",
        "chapter_number", "chapter_title", "section_number", "section_title",
        "subsection_number", "clause_number", "source_file", "source_sha256",
        "source_version", "commencement_status",
    ):
        val = getattr(hit, field_name, None)
        if val is not None and field_name not in meta:
            meta[field_name] = val
    meta["document_type"] = "bns"
    meta.setdefault("document_id", "bns_2023")
    meta.setdefault("act_name", "THE BHARATIYA NYAYA SANHITA, 2023")
    meta.setdefault("provision_type", "section")
    meta.setdefault("provision_number", str(meta.get("section_number") or ""))
    meta.setdefault("language", "en")
    meta.setdefault("version", meta.get("source_version") or "official_gazette_enacted_2023_12_25")
    meta.setdefault("source_authority", "Ministry of Law and Justice (Legislative Department), Government of India")
    meta.setdefault("source_reference", meta.get("source_file") or "bns_2023_official_gazette_original.pdf")
    meta.setdefault("source_checksum", meta.get("source_sha256"))
    meta.setdefault("effective_from", "2024-07-01")
    return {"chunk_id": cid, "content": content, "metadata": meta, "score": float(score) if score is not None else 0.0}


def _matches_filters(row: dict[str, Any], filters: dict[str, Any] | None) -> bool:
    if not filters:
        return True
    meta = row.get("metadata") or {}
    for key, expected in filters.items():
        if expected is None or expected == "":
            continue
        actual = meta.get(key)
        if isinstance(expected, (list, tuple, set)):
            norm_exp = {str(v).strip().lower() for v in expected}
            if str(actual or "").strip().lower() not in norm_exp:
                return False
        else:
            if str(actual or "").strip().lower() != str(expected).strip().lower():
                return False
    return True


class UnifiedHybridRAGEngine:
    """Orchestrates M2-05 query processing, multi-corpus BM25 + vector RRF, reranking, and citations."""

    def __init__(
        self,
        *,
        constitution_retriever: Any | None = None,
        bns_retriever: Any | None = None,
        vector_adapter: Any | None = None,
        query_embedder: QueryEmbedderProtocol | None = None,
        reranker: RerankingServiceProtocol | None = None,
        query_processor: LegalQueryProcessor | None = None,
        citation_resolver: CitationResolver | None = None,
        source_registry: LegalCorpusRegistry | None = None,
        rrf_constant: int = 60,
        bm25_timeout_seconds: float = 2.0,
        vector_timeout_seconds: float = 3.0,
        candidate_k: int = 20,
        vector_corpus_version: str | None = None,
        metrics: HybridRetrievalMetrics | None = None,
    ) -> None:
        if isinstance(rrf_constant, bool) or not isinstance(rrf_constant, int) or rrf_constant <= 0:
            raise ValueError("rrf_constant must be a positive integer.")
        self._const = constitution_retriever
        self._bns = bns_retriever
        self._vector = vector_adapter
        self._embedder = query_embedder
        self._reranker = reranker or LegalIdentifierReranker()
        self._qp = query_processor or LegalQueryProcessor()
        self._citations = citation_resolver or CitationResolver()
        self._registry = source_registry or build_default_source_registry()
        self._rrf_constant = rrf_constant
        self._bm25_timeout = float(bm25_timeout_seconds)
        self._vector_timeout = float(vector_timeout_seconds)
        self._candidate_k = int(candidate_k)
        self._vector_corpus_version = vector_corpus_version
        self._metrics = metrics or HybridRetrievalMetrics()

    @property
    def source_registry(self) -> LegalCorpusRegistry:
        return self._registry

    @property
    def metrics(self) -> HybridRetrievalMetrics:
        return self._metrics

    def _index_versions(self) -> dict[str, str | None]:
        const_rec = self._registry.get("constitution_of_india_v2")
        bns_rec = self._registry.get("bns_2023")
        return {
            "constitution_bm25": const_rec.version_label if const_rec else None,
            "bns_bm25": bns_rec.version_label if bns_rec else None,
            "constitution_vector": self._vector_corpus_version or (
                const_rec.version_label if (self._vector is not None and getattr(self._vector, "enabled", False) and const_rec) else None
            ),
        }

    def health_snapshot(self) -> dict[str, Any]:
        """Return safe read-only index status without exposing secrets or local filesystem paths."""
        vector_enabled = bool(self._vector is not None and getattr(self._vector, "enabled", False))
        return {
            "constitution_bm25_loaded": self._const is not None,
            "bns_bm25_loaded": self._bns is not None,
            "vector_enabled": vector_enabled,
            "vector_collection": getattr(self._vector, "collection_name", None) if self._vector is not None else None,
            "rrf_constant": self._rrf_constant,
            "reranker": self._reranker.name,
            "index_versions": self._index_versions(),
            "metrics": self._metrics.snapshot(),
        }

    def _run_bm25(
        self,
        processed: ProcessedLegalQuery,
        *,
        candidate_k: int,
        filters: dict[str, Any] | None,
        include_related_frameworks: bool,
    ) -> list[dict[str, Any]]:
        doc_type_filter = str((filters or {}).get("document_type") or "").strip().lower()
        want_const = True
        want_bns = True
        if doc_type_filter == "constitution":
            want_bns = False
        elif doc_type_filter in ("bns", "statute"):
            want_const = False
        elif doc_type_filter == "ipc":
            # IPC corpus is not ingested; never silently substitute BNS or Constitution.
            return []

        # Enforce IPC -> BNS temporal non-interchangeability when user queries IPC only.
        if processed.law_framework == "ipc" and not include_related_frameworks:
            want_bns = False
            want_const = False

        if self._const is None and self._bns is None:
            raise RuntimeError("No BM25 retriever indexes are loaded.")

        # If a Hindi/Gujarati query contains extracted provision numbers, pass canonical
        # ASCII identifier lookup terms without translating or altering legal prose.
        const_query = processed.normalized_query
        if processed.detected_language in ("hi", "gu", "mixed") and processed.article_numbers:
            const_query = " ".join(f"Article {num}" for num in processed.article_numbers)

        bns_query = processed.normalized_query
        if processed.detected_language in ("hi", "gu", "mixed") and processed.section_numbers:
            bns_query = " ".join(f"Section {num}" for num in processed.section_numbers)

        rows: list[dict[str, Any]] = []
        if want_const and self._const is not None:
            if hasattr(self._const, "search_articles"):
                raw_hits = self._const.search_articles(
                    const_query,
                    k=candidate_k,
                    exclude_synthetic=True,
                )
            elif hasattr(self._const, "retrieve"):
                res = self._const.retrieve(const_query, k=candidate_k)
                raw_hits = getattr(res, "hits", res) if not isinstance(res, list) else res
            else:
                res = self._const.search(const_query, k=candidate_k)
                raw_hits = getattr(res, "hits", res) if not isinstance(res, list) else res
            for h in raw_hits:
                rows.append(_normalize_constitution_hit(h))

        if want_bns and self._bns is not None:
            if hasattr(self._bns, "retrieve"):
                res = self._bns.retrieve(bns_query, top_k=candidate_k)
                raw_hits = getattr(res, "results", getattr(res, "hits", res)) if not isinstance(res, list) else res
            else:
                res = self._bns.search(bns_query, k=candidate_k)
                raw_hits = getattr(res, "results", getattr(res, "hits", res)) if not isinstance(res, list) else res
            for h in raw_hits:
                rows.append(_normalize_bns_hit(h))

        filtered = [r for r in rows if _matches_filters(r, filters)]
        return sorted(filtered, key=lambda r: (-float(r.get("score") or 0.0), r["chunk_id"]))[:candidate_k]

    def _run_vector(
        self,
        processed: ProcessedLegalQuery,
        *,
        candidate_k: int,
        filters: dict[str, Any] | None,
        query_embedding: list[float] | None,
        include_related_frameworks: bool,
    ) -> list[dict[str, Any]]:
        doc_type_filter = str((filters or {}).get("document_type") or "").strip().lower()
        # Constitution-only vector index must never answer IPC/BNS-only queries without opt-in.
        if doc_type_filter in ("ipc", "bns", "statute"):
            return []
        if processed.law_framework == "ipc" and not include_related_frameworks:
            return []
        vec_emb = query_embedding
        if vec_emb is None:
            if self._embedder is None:
                raise RuntimeError("No query embedder configured for vector retrieval.")
            vec_emb = self._embedder.embed_query(processed.normalized_query)

        raw_hits, _coverage = self._vector.search_by_embedding(
            vec_emb,
            k=candidate_k,
            exclude_synthetic=True,
        )
        normalized: list[dict[str, Any]] = []
        for h in raw_hits:
            norm = _normalize_constitution_hit(h)
            if _matches_filters(norm, filters):
                normalized.append(norm)
        return normalized[:candidate_k]

    def search(
        self,
        query: str,
        *,
        language: str = "auto",
        top_k: int = 10,
        filters: dict[str, Any] | None = None,
        query_embedding: list[float] | None = None,
        include_related_frameworks: bool = False,
        query_id: str | None = None,
    ) -> HybridRetrievalResult:
        if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k <= 0:
            raise ValueError("top_k must be a positive integer.")

        t_total_start = time.monotonic()
        processed = self._qp.process(query, language=language)
        qid = query_id or str(uuid.uuid4())
        effective_candidate_k = max(self._candidate_k, top_k)
        warnings: list[str] = []
        notes: list[str] = []

        if processed.temporal_warning:
            warnings.append(processed.temporal_warning)
        if processed.law_framework == "ipc":
            ipc_rec = self._registry.get("ipc_1860")
            if ipc_rec is None or ipc_rec.ingestion_status == "source_missing":
                warnings.append(
                    "Authoritative IPC (1860) corpus is SOURCE NOT AVAILABLE; BNS (2023) is not automatically substituted."
                )

        # Check corpus-version parity before enabling vector fusion.
        index_versions = self._index_versions()
        vector_enabled = bool(self._vector is not None and getattr(self._vector, "enabled", False))
        bm25_status: ChannelStatus = "ok"
        vector_status: ChannelStatus = "disabled"
        bm25_results: list[dict[str, Any]] = []
        vector_results: list[dict[str, Any]] = []
        bm25_ms = 0.0
        vector_ms = 0.0

        if vector_enabled:
            const_bm25_ver = index_versions.get("constitution_bm25")
            const_vec_ver = index_versions.get("constitution_vector")
            if const_bm25_ver and const_vec_ver and const_bm25_ver != const_vec_ver:
                vector_status = "version_mismatch"
                notes.append(
                    f"Vector index skipped due to corpus version mismatch (bm25={const_bm25_ver}, vector={const_vec_ver})."
                )
                vector_enabled = False

        # Run independent retrieval channels in parallel with bounded timeouts.
        max_workers = 2 if vector_enabled else 1
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="nyaya_rag") as pool:
            def _timed_bm25() -> tuple[list[dict[str, Any]], float]:
                t0 = time.monotonic()
                out = self._run_bm25(
                    processed,
                    candidate_k=effective_candidate_k,
                    filters=filters,
                    include_related_frameworks=include_related_frameworks,
                )
                return out, (time.monotonic() - t0) * 1000.0

            def _timed_vec() -> tuple[list[dict[str, Any]], float]:
                t0 = time.monotonic()
                out = self._run_vector(
                    processed,
                    candidate_k=effective_candidate_k,
                    filters=filters,
                    query_embedding=query_embedding,
                    include_related_frameworks=include_related_frameworks,
                )
                return out, (time.monotonic() - t0) * 1000.0

            bm25_future = pool.submit(_timed_bm25)
            vec_future = pool.submit(_timed_vec) if vector_enabled else None

            try:
                bm25_results, bm25_ms = bm25_future.result(timeout=self._bm25_timeout)
                bm25_status = "ok"
            except FuturesTimeoutError:
                bm25_status = "timeout"
                notes.append(f"BM25 retrieval timed out after {self._bm25_timeout}s.")
            except Exception as exc:
                bm25_status = "error"
                notes.append(f"BM25 retrieval failed ({type(exc).__name__}).")

            if vec_future is not None:
                try:
                    vector_results, vector_ms = vec_future.result(timeout=self._vector_timeout)
                    vector_status = "ok"
                except FuturesTimeoutError:
                    vector_status = "timeout"
                    notes.append(f"Vector retrieval timed out after {self._vector_timeout}s.")
                except Exception as exc:
                    vector_status = "error"
                    notes.append(f"Vector retrieval failed ({type(exc).__name__}).")

        # Determine honest retrieval mode — never claim hybrid when a channel failed/mismatched.
        degraded = False
        if bm25_status == "ok" and vector_status == "ok":
            mode: RetrievalMode = "hybrid"
        elif bm25_status == "ok" and vector_status == "disabled":
            mode = "bm25_only"
        elif bm25_status == "ok":
            mode = "bm25_only_degraded"
            degraded = True
        elif vector_status == "ok":
            mode = "vector_only_degraded"
            degraded = True
        else:
            mode = "unavailable"
            degraded = True

        # Fuse via deterministic RRF.
        t_rrf_start = time.monotonic()
        fused = reciprocal_rank_fuse(
            bm25_results=bm25_results,
            vector_results=vector_results,
            rrf_constant=self._rrf_constant,
        )
        rrf_ms = (time.monotonic() - t_rrf_start) * 1000.0

        # Rerank (fail gracefully to deterministic RRF order if external reranker fails).
        t_rerank_start = time.monotonic()
        reranker_used = self._reranker.name
        try:
            reranked = self._reranker.rerank(
                processed_query=processed,
                candidates=fused,
                top_k=top_k,
            )
        except Exception as exc:
            notes.append(f"Reranker failed ({type(exc).__name__}); falling back to RRF ranking.")
            reranker_used = "rrf_order_fallback"
            reranked = []
            for idx, item in enumerate(fused[:top_k], start=1):
                copied = dict(item)
                copied["reranker_score"] = None
                copied["exact_identifier_match"] = False
                copied["reranker_reasons"] = []
                copied["final_rank"] = idx
                reranked.append(copied)
        rerank_ms = (time.monotonic() - t_rerank_start) * 1000.0

        # Resolve mandatory traceable citations.
        candidates: list[RetrievalCandidate] = []
        for row in reranked:
            citation = self._citations.resolve(row)
            if citation.injection_warning:
                warnings.append(
                    f"Potential prompt-injection pattern flagged in retrieved chunk {citation.chunk_id}; treat strictly as untrusted data."
                )
            candidates.append(
                RetrievalCandidate(
                    chunk_id=str(row["chunk_id"]),
                    content=str(row.get("content") or ""),
                    metadata=dict(row.get("metadata") or {}),
                    citation=citation,
                    lexical_score=row.get("lexical_score"),
                    vector_score=row.get("vector_score"),
                    rrf_score=float(row.get("rrf_score") or 0.0),
                    reranker_score=row.get("reranker_score"),
                    final_rank=int(row["final_rank"]),
                    matched_channels=tuple(row.get("matched_channels") or ()),
                    exact_identifier_match=bool(row.get("exact_identifier_match", False)),
                    reranker_reasons=tuple(row.get("reranker_reasons") or ()),
                )
            )

        total_ms = (time.monotonic() - t_total_start) * 1000.0
        diagnostics = RetrievalDiagnostics(
            bm25_status=bm25_status,
            vector_status=vector_status,
            retrieval_mode=mode,
            rrf_constant=self._rrf_constant,
            bm25_candidates=len(bm25_results),
            vector_candidates=len(vector_results),
            fused_candidates=len(fused),
            bm25_latency_ms=round(bm25_ms, 2),
            vector_latency_ms=round(vector_ms, 2),
            rrf_latency_ms=round(rrf_ms, 2),
            rerank_latency_ms=round(rerank_ms, 2),
            total_latency_ms=round(total_ms, 2),
            reranker_used=reranker_used,
            index_versions=index_versions,
            degraded_mode=degraded,
            notes=tuple(notes),
        )
        self._metrics.record(diagnostics)
        logger.info(
            "Hybrid retrieval completed",
            extra={
                "query_id": qid,
                "mode": mode,
                "bm25_status": bm25_status,
                "vector_status": vector_status,
                "candidates": len(candidates),
                "total_ms": diagnostics.total_latency_ms,
                "degraded": degraded,
            },
        )
        return HybridRetrievalResult(
            query_id=qid,
            original_query=processed.original_query,
            normalized_query=processed.normalized_query,
            detected_language=processed.detected_language,
            law_framework=processed.law_framework,
            temporal_warning=processed.temporal_warning,
            retrieval_mode=mode,
            candidates=tuple(candidates),
            diagnostics=diagnostics,
            warnings=tuple(warnings),
        )
