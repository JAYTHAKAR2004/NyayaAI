"""Read-only optional ChromaDB v2 vector retrieval adapter.

Design guarantees:
1. Completely separate from legacy `VectorRetriever` (`nyayaai_legal_documents`).
2. Wraps `ChromaV2ClientAdapter` strictly on `nyayaai_constitution_v2` with
   `embedding_function=None` and provenance verification.
3. Never imports or calls live `EmbeddingService` / Gemini embedding APIs. Dense
   retrieval only runs when explicitly enabled AND a precomputed `query_embedding`
   vector is supplied by the caller (e.g., offline tests or future pre-embedded query).
4. Transparently reports live indexed vector coverage (e.g., 50 / 801) so callers
   never misrepresent partial canary coverage as full-corpus dense coverage.
"""

from __future__ import annotations

import math
import numbers
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

from app.rag.evaluation.v2_indexer import DEFAULT_V2_COLLECTION
from app.rag.indexing.chroma_v2_adapter import (
    DEFAULT_CHROMA_HOST,
    DEFAULT_CHROMA_PORT,
    ChromaCollectionNotFoundError,
    ChromaConnectionError,
    ChromaV2ClientAdapter,
)
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
    V2EmbeddingProvenance,
)

DEFAULT_V2_CORPUS_CHUNKS = 801


class ChromaV2RetrievalError(RuntimeError):
    """Raised when read-only v2 ChromaDB vector retrieval fails or mismatches provenance."""


@dataclass(frozen=True)
class VectorCoverageInfo:
    """Explicit coverage and status disclosure for the v2 vector channel."""

    enabled: bool
    collection_name: str
    indexed_chunks: int | None
    total_corpus_chunks: int
    is_partial: bool
    coverage_ratio: float
    note: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable coverage dictionary."""
        return asdict(self)


def _validate_query_embedding(
    query_embedding: Any,
    expected_dimension: int,
) -> list[float]:
    if (
        query_embedding is None
        or isinstance(query_embedding, (str, bytes, bytearray, dict, set))
        or not (isinstance(query_embedding, Sequence) or (hasattr(query_embedding, "__len__") and hasattr(query_embedding, "__getitem__")))
    ):
        raise ValueError("query_embedding must be a numeric sequence.")

    vec_len = len(query_embedding)
    if vec_len != expected_dimension:
        raise ValueError(
            f"query_embedding dimension mismatch: got {vec_len}, expected {expected_dimension}."
        )

    cleaned: list[float] = []
    for idx in range(vec_len):
        val = query_embedding[idx]
        if isinstance(val, bool) or not isinstance(val, numbers.Real):
            raise ValueError(f"query_embedding[{idx}] must be a real number, got {type(val).__name__}.")
        fval = float(val)
        if not math.isfinite(fval):
            raise ValueError(f"query_embedding[{idx}] must be finite (got {val}).")
        cleaned.append(fval)
    return cleaned


class ChromaV2VectorRetrieverAdapter:
    """Optional read-only dense retriever over `nyayaai_constitution_v2`."""

    def __init__(
        self,
        *,
        chroma_adapter: ChromaV2ClientAdapter | None = None,
        host: str = DEFAULT_CHROMA_HOST,
        port: int = DEFAULT_CHROMA_PORT,
        expected_provenance: V2EmbeddingProvenance | None = None,
        enabled: bool = False,
        total_corpus_chunks: int = DEFAULT_V2_CORPUS_CHUNKS,
    ) -> None:
        if isinstance(total_corpus_chunks, bool) or not isinstance(total_corpus_chunks, int) or total_corpus_chunks <= 0:
            raise ValueError("total_corpus_chunks must be a positive integer.")

        self._expected_provenance = expected_provenance or V2EmbeddingProvenance()
        self._adapter = chroma_adapter or ChromaV2ClientAdapter(
            host=host,
            port=port,
            expected_provenance=self._expected_provenance,
        )
        self.enabled = bool(enabled)
        self.collection_name = DEFAULT_V2_COLLECTION
        self.total_corpus_chunks = int(total_corpus_chunks)

    def disabled_coverage(self, *, reason: str | None = None) -> VectorCoverageInfo:
        """Return explicit VectorCoverageInfo when dense search did not execute."""
        note = reason or (
            "Dense v2 vector retrieval is disabled (zero live Gemini embedding calls); "
            f"offline BM25 covers all {self.total_corpus_chunks} Constitution v2 chunks."
        )
        return VectorCoverageInfo(
            enabled=False,
            collection_name=self.collection_name,
            indexed_chunks=None,
            total_corpus_chunks=self.total_corpus_chunks,
            is_partial=False,
            coverage_ratio=0.0,
            note=note,
        )

    def build_coverage_info(self, indexed_chunks: int) -> VectorCoverageInfo:
        """Summarize live v2 collection vector coverage truthfully."""
        count = max(0, int(indexed_chunks))
        ratio = round(min(1.0, count / float(self.total_corpus_chunks)), 4)
        is_partial = count < self.total_corpus_chunks
        if count == 0:
            note = (
                f"Dense v2 collection '{self.collection_name}' is empty (0/{self.total_corpus_chunks} chunks indexed); "
                "all retrieval coverage comes from BM25."
            )
        elif is_partial:
            note = (
                f"Partial dense v2 vector coverage: only {count}/{self.total_corpus_chunks} chunks "
                f"({ratio:.1%}) are indexed in '{self.collection_name}'; full-corpus recall relies on BM25."
            )
        else:
            note = (
                f"Full dense v2 vector coverage: {count}/{self.total_corpus_chunks} chunks indexed "
                f"in '{self.collection_name}'."
            )
        return VectorCoverageInfo(
            enabled=self.enabled,
            collection_name=self.collection_name,
            indexed_chunks=count,
            total_corpus_chunks=self.total_corpus_chunks,
            is_partial=is_partial,
            coverage_ratio=ratio,
            note=note,
        )

    def search_by_embedding(
        self,
        query_embedding: Sequence[float],
        *,
        k: int = 5,
        exclude_synthetic: bool = False,
        where: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], VectorCoverageInfo]:
        """Query `nyayaai_constitution_v2` using a precomputed vector without generating embeddings."""
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise ValueError("k must be a positive integer.")

        if not self.enabled:
            return [], self.disabled_coverage()

        expected_dim = self._expected_provenance.embedding_dimension or DEFAULT_V2_DIMENSION
        clean_vector = _validate_query_embedding(query_embedding, expected_dim)

        try:
            collection = self._adapter.get_collection(
                self.collection_name,
                validate_provenance=True,
                check_sample_dimension=False,
            )
            indexed_count = int(collection.count())
        except (
            ChromaConnectionError,
            ChromaCollectionNotFoundError,
            ProvenanceValidationError,
            UnsafeTargetCollectionError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            raise ChromaV2RetrievalError(
                f"Failed to access validated collection '{self.collection_name}': {exc}"
            ) from exc

        coverage = self.build_coverage_info(indexed_count)
        if indexed_count == 0:
            return [], coverage

        effective_where = dict(where) if where else None
        if exclude_synthetic:
            if effective_where is None:
                effective_where = {"is_synthetic": False}
            elif "is_synthetic" not in effective_where:
                effective_where = {"$and": [effective_where, {"is_synthetic": False}]}

        fetch_k = min(indexed_count, k + (5 if exclude_synthetic else 0))
        query_kwargs: dict[str, Any] = {
            "query_embeddings": [clean_vector],
            "n_results": max(1, fetch_k),
            "include": ["documents", "metadatas", "distances"],
        }
        if effective_where is not None:
            query_kwargs["where"] = effective_where

        try:
            raw_res = collection.query(**query_kwargs)
        except Exception as exc:  # noqa: BLE001
            raise ChromaV2RetrievalError(
                f"ChromaDB v2 query failed on '{self.collection_name}': {exc}"
            ) from exc

        raw_ids = raw_res.get("ids")
        raw_docs = raw_res.get("documents")
        raw_metas = raw_res.get("metadatas")
        raw_dists = raw_res.get("distances")

        row_ids = list(raw_ids[0]) if raw_ids is not None and len(raw_ids) > 0 else []
        row_docs = list(raw_docs[0]) if raw_docs is not None and len(raw_docs) > 0 else []
        row_metas = list(raw_metas[0]) if raw_metas is not None and len(raw_metas) > 0 else []
        row_dists = list(raw_dists[0]) if raw_dists is not None and len(raw_dists) > 0 else []

        hits: list[dict[str, Any]] = []
        rank = 0
        for idx, cid in enumerate(row_ids):
            meta = dict(row_metas[idx] or {}) if idx < len(row_metas) and row_metas[idx] else {}
            is_synth = meta.get("is_synthetic") is True
            if exclude_synthetic and is_synth:
                continue
            rank += 1
            resolved_id = str(cid or meta.get("chunk_id") or "")
            if not resolved_id:
                continue
            doc_text = str(row_docs[idx] or "") if idx < len(raw_docs[0]) else ""
            dist = float(row_dists[idx]) if idx < len(row_dists) else 0.0
            hits.append(
                {
                    "id": resolved_id,
                    "content": doc_text,
                    "metadata": meta,
                    "is_synthetic": is_synth,
                    "vector_rank": rank,
                    "vector_score": dist,
                    "retrieval_channel": "vector_v2",
                }
            )
            if len(hits) >= k:
                break

        return hits, coverage

