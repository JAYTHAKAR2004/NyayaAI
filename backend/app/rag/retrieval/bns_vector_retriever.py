"""Read-only dense vector retrieval adapter for BNS 2023 (`nyayaai_bns_2023_v1`, M2-05.6).

Design guarantees:
1. Completely isolated from `nyayaai_constitution_v2` and protected v1
   `nyayaai_legal_documents` via `BnsChromaV2ClientAdapter`.
2. Reuses `VectorCoverageInfo` and `_validate_query_embedding` from
   `v2_vector_retriever` (zero duplication).
3. Maps ChromaDB vector IDs (`bns_v1_<sha256[:24]>`) back to logical BM25 source
   identity (`metadata["source_chunk_id"]` -> `chunk_id`) so `reciprocal_rank_fuse()`
   deduplicates BNS BM25 and dense vector hits cleanly.
4. Enforces strict 3072-dim finite vectors, provenance validation, verbatim BNS
   content preservation, Section 106(2) `NOT_IN_FORCE` metadata honesty, and zero
   IPC/Constitution cross-corpus leakage.
5. Zero network, Gemini, or ChromaDB I/O at import time or when disabled.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol

from app.rag.indexing.bns_v2_adapter import (
    DEFAULT_BNS_DOCUMENT_ID,
    DEFAULT_BNS_V2_COLLECTION,
    BnsChromaV2ClientAdapter,
    build_bns_v2_provenance,
    validate_bns_target_collection,
)
from app.rag.indexing.chroma_v2_adapter import (
    DEFAULT_CHROMA_HOST,
    DEFAULT_CHROMA_PORT,
    ChromaCollectionNotFoundError,
    ChromaConnectionError,
)
from app.rag.indexing.v2_vector_indexer import (
    DEFAULT_V2_DIMENSION,
    ProvenanceValidationError,
    UnsafeTargetCollectionError,
    V2EmbeddingProvenance,
)
from app.rag.retrieval.v2_vector_retriever import (
    VectorCoverageInfo,
    _validate_query_embedding,
)

DEFAULT_BNS_CORPUS_CHUNKS = 450
_BNS_SOURCE_AUTHORITY = (
    "Ministry of Law and Justice (Legislative Department), Government of India"
)
_FORBIDDEN_DOC_TYPES = frozenset({"ipc", "constitution"})


class BnsVectorRetrievalError(RuntimeError):
    """Raised when read-only BNS dense retrieval fails or violates isolation/provenance."""


class QueryEmbedderProtocol(Protocol):
    """Minimal provider-independent query embedding interface."""

    def embed_query(self, query: str) -> Sequence[float]:
        ...


class BnsDenseVectorRetrieverAdapter:
    """Optional read-only dense retriever locked strictly to `nyayaai_bns_2023_v1`."""

    def __init__(
        self,
        *,
        chroma_adapter: BnsChromaV2ClientAdapter | None = None,
        query_embedder: QueryEmbedderProtocol | None = None,
        host: str = DEFAULT_CHROMA_HOST,
        port: int = DEFAULT_CHROMA_PORT,
        expected_provenance: V2EmbeddingProvenance | None = None,
        collection_name: str = DEFAULT_BNS_V2_COLLECTION,
        enabled: bool = False,
        total_corpus_chunks: int = DEFAULT_BNS_CORPUS_CHUNKS,
    ) -> None:
        if isinstance(total_corpus_chunks, bool) or not isinstance(total_corpus_chunks, int) or total_corpus_chunks <= 0:
            raise ValueError("total_corpus_chunks must be a positive integer.")

        validated_collection = validate_bns_target_collection(collection_name)
        self._expected_provenance = expected_provenance or build_bns_v2_provenance()
        self._adapter = chroma_adapter or BnsChromaV2ClientAdapter(
            host=host,
            port=port,
            expected_provenance=self._expected_provenance,
        )
        self._query_embedder = query_embedder
        self.enabled = bool(enabled)
        self.collection_name = validated_collection
        self.total_corpus_chunks = int(total_corpus_chunks)

    def disabled_coverage(self, *, reason: str | None = None) -> VectorCoverageInfo:
        """Return explicit VectorCoverageInfo when BNS dense search did not execute."""
        note = reason or (
            "Dense BNS vector retrieval is disabled; "
            f"offline BM25 covers all {self.total_corpus_chunks} BNS 2023 chunks."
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
        """Summarize live BNS collection vector coverage truthfully."""
        count = max(0, int(indexed_chunks))
        ratio = round(min(1.0, count / float(self.total_corpus_chunks)), 4)
        is_partial = count < self.total_corpus_chunks
        if count == 0:
            note = (
                f"Dense BNS collection '{self.collection_name}' is empty "
                f"(0/{self.total_corpus_chunks} chunks indexed); retrieval relies on BM25."
            )
        elif is_partial:
            note = (
                f"Partial dense BNS vector coverage: only {count}/{self.total_corpus_chunks} chunks "
                f"({ratio:.1%}) are indexed in '{self.collection_name}'; full-corpus recall relies on BM25."
            )
        else:
            note = (
                f"Full dense BNS vector coverage: {count}/{self.total_corpus_chunks} chunks indexed "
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

    @staticmethod
    def _is_blocked_framework(
        *,
        law_framework: str | None = None,
        where: dict[str, Any] | None = None,
    ) -> bool:
        fw = (law_framework or "").strip().lower()
        if fw in _FORBIDDEN_DOC_TYPES:
            return True
        if where:
            dt = str(where.get("document_type") or "").strip().lower()
            did = str(where.get("document_id") or "").strip().lower()
            if dt in _FORBIDDEN_DOC_TYPES or did in ("ipc_1860", "constitution_of_india_v2"):
                return True
        return False

    def search_by_embedding(
        self,
        query_embedding: Sequence[float],
        *,
        k: int = 5,
        exclude_synthetic: bool = False,
        where: dict[str, Any] | None = None,
        law_framework: str | None = None,
    ) -> tuple[list[dict[str, Any]], VectorCoverageInfo]:
        """Query `nyayaai_bns_2023_v1` using a precomputed 3072-dim vector."""
        if isinstance(k, bool) or not isinstance(k, int) or k <= 0:
            raise ValueError("k must be a positive integer.")

        if not self.enabled:
            return [], self.disabled_coverage()

        if self._is_blocked_framework(law_framework=law_framework, where=where):
            return [], self.disabled_coverage(
                reason="BNS dense retriever refused non-BNS (IPC/Constitution) query without substitution."
            )

        expected_dim = self._expected_provenance.embedding_dimension or DEFAULT_V2_DIMENSION
        try:
            clean_vector = _validate_query_embedding(query_embedding, expected_dim)
        except ValueError as exc:
            raise BnsVectorRetrievalError(str(exc)) from exc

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
            raise BnsVectorRetrievalError(
                f"Failed to access validated BNS collection '{self.collection_name}': {exc}"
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
            raise BnsVectorRetrievalError(
                f"ChromaDB BNS query failed on '{self.collection_name}': {exc}"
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
        for idx, vector_id in enumerate(row_ids):
            meta = dict(row_metas[idx] or {}) if idx < len(row_metas) and row_metas[idx] else {}
            is_synth = meta.get("is_synthetic") is True
            if exclude_synthetic and is_synth:
                continue

            doc_id = str(meta.get("document_id") or "").strip()
            doc_type_raw = str(meta.get("document_type") or "").strip().lower()
            if doc_id != DEFAULT_BNS_DOCUMENT_ID or doc_type_raw in _FORBIDDEN_DOC_TYPES:
                raise BnsVectorRetrievalError(
                    f"Cross-corpus record rejected inside '{self.collection_name}': "
                    f"document_id={doc_id!r}, document_type={doc_type_raw!r}."
                )

            source_chunk_id = str(meta.get("source_chunk_id") or "").strip()
            if not source_chunk_id:
                raise BnsVectorRetrievalError(
                    f"BNS vector record '{vector_id}' is missing required metadata['source_chunk_id'] "
                    "for RRF deduplication."
                )

            doc_text = str(row_docs[idx] or "") if idx < len(row_docs) else ""
            dist = float(row_dists[idx]) if idx < len(row_dists) else 0.0

            # Normalize metadata for CitationResolver & RRF consistency without altering stored source values.
            normalized_meta = dict(meta)
            normalized_meta["document_type"] = "bns"
            normalized_meta["chunk_id"] = source_chunk_id
            normalized_meta["vector_id"] = str(vector_id)
            normalized_meta.setdefault("provision_type", "section")
            normalized_meta.setdefault("provision_number", str(meta.get("section_number") or ""))
            normalized_meta.setdefault("language", "en")
            normalized_meta.setdefault("version", meta.get("source_version") or "")
            normalized_meta.setdefault("source_authority", _BNS_SOURCE_AUTHORITY)
            normalized_meta.setdefault("source_reference", meta.get("source_file") or "")
            normalized_meta.setdefault("source_checksum", meta.get("source_sha256") or "")
            if str(meta.get("section_number") or "").strip() == "106":
                normalized_meta.setdefault("commencement_status", "not_in_force")

            rank += 1
            hits.append(
                {
                    "chunk_id": source_chunk_id,
                    "id": source_chunk_id,
                    "vector_id": str(vector_id),
                    "content": doc_text,
                    "metadata": normalized_meta,
                    "is_synthetic": is_synth,
                    "vector_rank": rank,
                    "vector_score": dist,
                    "retrieval_channel": "bns_vector_v1",
                }
            )
            if len(hits) >= k:
                break

        return hits, coverage

    def search(
        self,
        query: str,
        *,
        k: int = 5,
        exclude_synthetic: bool = False,
        where: dict[str, Any] | None = None,
        law_framework: str | None = None,
        query_embedding: Sequence[float] | None = None,
    ) -> tuple[list[dict[str, Any]], VectorCoverageInfo]:
        """Embed ``query`` via injected ``query_embedder`` (if needed) and search BNS v1."""
        if not self.enabled:
            return [], self.disabled_coverage()

        if self._is_blocked_framework(law_framework=law_framework, where=where):
            return [], self.disabled_coverage(
                reason="BNS dense retriever refused non-BNS (IPC/Constitution) query without substitution."
            )

        cleaned_query = (query or "").strip()
        if not cleaned_query and query_embedding is None:
            return [], self.disabled_coverage(reason="Empty query; zero dense search executed.")

        emb = query_embedding
        if emb is None:
            if self._query_embedder is None:
                raise BnsVectorRetrievalError(
                    "No query_embedder configured and no precomputed query_embedding supplied."
                )
            try:
                emb = self._query_embedder.embed_query(cleaned_query)
            except Exception as exc:  # noqa: BLE001
                raise BnsVectorRetrievalError(
                    f"Query embedding failed ({type(exc).__name__})."
                ) from exc

        return self.search_by_embedding(
            emb,
            k=k,
            exclude_synthetic=exclude_synthetic,
            where=where,
            law_framework=law_framework,
        )
