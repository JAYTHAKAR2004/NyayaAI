"""Read-only dual-corpus retriever preserving per-channel ranks and scores."""

from __future__ import annotations

from typing import Any, Callable

from app.rag.retrieval.bm25_retriever import BM25Retriever


VectorSearchFn = Callable[[list[float], int], list[dict[str, Any]]]


def _extract_chunk_id(doc: dict[str, Any]) -> str:
    meta = doc.get("metadata") or {}
    return str(doc.get("id") or meta.get("chunk_id") or "")


def _is_synthetic_doc(doc: dict[str, Any]) -> bool:
    return bool((doc.get("metadata") or {}).get("is_synthetic", False))


class IsolatedCorpusRetriever:
    """Isolated BM25 / Vector / RRF retriever for a single corpus snapshot.

    Uses the existing `BM25Retriever` (`BM25Okapi` over `\\w+` tokens on `content`)
    for exact lexical parity between v1 and v2 without touching ChromaDB or v1 code.
    """

    def __init__(
        self,
        name: str,
        chunks: list[dict[str, Any]],
        vector_search_fn: VectorSearchFn | None = None,
    ) -> None:
        if not chunks:
            raise ValueError(f"Corpus '{name}' cannot be empty.")

        self.name = name
        self.chunks = [
            {
                "id": _extract_chunk_id(ch),
                "content": str(ch.get("content", "")),
                "metadata": dict(ch.get("metadata") or {}),
            }
            for ch in chunks
        ]
        self.vector_search_fn = vector_search_fn

        self._bm25_all = BM25Retriever()
        self._bm25_all.index_documents(self.chunks)

        self._source_only_chunks = [c for c in self.chunks if not _is_synthetic_doc(c)]
        self._bm25_source_only: BM25Retriever | None = None
        if self._source_only_chunks and len(self._source_only_chunks) < len(self.chunks):
            self._bm25_source_only = BM25Retriever()
            self._bm25_source_only.index_documents(self._source_only_chunks)

    def _select_bm25(self, exclude_synthetic: bool) -> BM25Retriever:
        if exclude_synthetic and self._bm25_source_only is not None:
            return self._bm25_source_only
        return self._bm25_all

    def search_bm25(
        self,
        query: str,
        k: int = 10,
        *,
        exclude_synthetic: bool = False,
    ) -> list[dict[str, Any]]:
        """Run BM25 and preserve independent BM25 rank and score fields."""
        retriever = self._select_bm25(exclude_synthetic)
        raw_hits = retriever.search(query, k=k)
        formatted: list[dict[str, Any]] = []
        for rank, hit in enumerate(raw_hits, start=1):
            chunk_id = _extract_chunk_id(hit)
            formatted.append(
                {
                    "id": chunk_id,
                    "content": hit["content"],
                    "metadata": dict(hit.get("metadata") or {}),
                    "is_synthetic": _is_synthetic_doc(hit),
                    "source_system": self.name,
                    "rank": rank,
                    "bm25_rank": rank,
                    "bm25_score": float(hit["score"]),
                    "vector_rank": None,
                    "vector_score": None,
                    "rrf_score": None,
                }
            )
        return formatted

    def search_vector(
        self,
        query_vector: list[float],
        k: int = 10,
        *,
        exclude_synthetic: bool = False,
    ) -> list[dict[str, Any]]:
        """Run vector search via injected callable and preserve vector rank/score."""
        if self.vector_search_fn is None:
            raise RuntimeError(
                f"Vector search is not configured for '{self.name}' in offline BM25 mode."
            )
        fetch_k = k + 5 if exclude_synthetic else k
        raw_hits = self.vector_search_fn(query_vector, fetch_k)
        formatted: list[dict[str, Any]] = []
        rank = 0
        for hit in raw_hits:
            if exclude_synthetic and _is_synthetic_doc(hit):
                continue
            rank += 1
            chunk_id = _extract_chunk_id(hit)
            formatted.append(
                {
                    "id": chunk_id,
                    "content": hit["content"],
                    "metadata": dict(hit.get("metadata") or {}),
                    "is_synthetic": _is_synthetic_doc(hit),
                    "source_system": self.name,
                    "rank": rank,
                    "bm25_rank": None,
                    "bm25_score": None,
                    "vector_rank": rank,
                    "vector_score": float(hit["score"]),
                    "rrf_score": None,
                }
            )
            if len(formatted) >= k:
                break
        return formatted

    @staticmethod
    def fuse_rrf(
        bm25_hits: list[dict[str, Any]],
        vector_hits: list[dict[str, Any]],
        *,
        k: int = 10,
        rrf_constant: int = 60,
        source_system: str = "",
    ) -> list[dict[str, Any]]:
        """Fuse independent BM25 and Vector results via RRF while keeping all channel metrics."""
        fused: dict[str, dict[str, Any]] = {}

        for hit in bm25_hits:
            chunk_id = _extract_chunk_id(hit)
            if not chunk_id:
                continue
            b_rank = int(hit["bm25_rank"] if hit.get("bm25_rank") is not None else hit["rank"])
            b_score = float(hit["bm25_score"] if hit.get("bm25_score") is not None else hit["score"])
            fused[chunk_id] = {
                "id": chunk_id,
                "content": hit["content"],
                "metadata": dict(hit.get("metadata") or {}),
                "is_synthetic": _is_synthetic_doc(hit),
                "source_system": source_system or hit.get("source_system", ""),
                "bm25_rank": b_rank,
                "bm25_score": b_score,
                "vector_rank": None,
                "vector_score": None,
                "rrf_score": 1.0 / (rrf_constant + b_rank),
            }

        for hit in vector_hits:
            chunk_id = _extract_chunk_id(hit)
            if not chunk_id:
                continue
            v_rank = int(hit["vector_rank"] if hit.get("vector_rank") is not None else hit["rank"])
            v_score = float(hit["vector_score"] if hit.get("vector_score") is not None else hit["score"])
            if chunk_id not in fused:
                fused[chunk_id] = {
                    "id": chunk_id,
                    "content": hit["content"],
                    "metadata": dict(hit.get("metadata") or {}),
                    "is_synthetic": _is_synthetic_doc(hit),
                    "source_system": source_system or hit.get("source_system", ""),
                    "bm25_rank": None,
                    "bm25_score": None,
                    "vector_rank": v_rank,
                    "vector_score": v_score,
                    "rrf_score": 1.0 / (rrf_constant + v_rank),
                }
            else:
                fused[chunk_id]["vector_rank"] = v_rank
                fused[chunk_id]["vector_score"] = v_score
                fused[chunk_id]["rrf_score"] += 1.0 / (rrf_constant + v_rank)

        def sort_key(item: dict[str, Any]) -> tuple[float, int, str]:
            ranks = [r for r in (item["bm25_rank"], item["vector_rank"]) if r is not None]
            best_rank = min(ranks) if ranks else 10**6
            return (-float(item["rrf_score"]), best_rank, str(item["id"]))

        ranked = sorted(fused.values(), key=sort_key)[:k]
        for final_rank, item in enumerate(ranked, start=1):
            item["rank"] = final_rank
        return ranked

    def search_hybrid(
        self,
        query: str,
        query_vector: list[float],
        *,
        k: int = 10,
        candidate_k: int = 20,
        rrf_constant: int = 60,
        exclude_synthetic: bool = False,
    ) -> dict[str, list[dict[str, Any]]]:
        """Run BM25, Vector, and RRF fusion with identical candidate pools."""
        bm25_cands = self.search_bm25(query, k=candidate_k, exclude_synthetic=exclude_synthetic)
        vec_cands = self.search_vector(
            query_vector, k=candidate_k, exclude_synthetic=exclude_synthetic
        )
        rrf_hits = self.fuse_rrf(
            bm25_cands,
            vec_cands,
            k=k,
            rrf_constant=rrf_constant,
            source_system=self.name,
        )
        return {
            "bm25": bm25_cands[:k],
            "vector": vec_cands[:k],
            "hybrid_rrf": rrf_hits,
        }

