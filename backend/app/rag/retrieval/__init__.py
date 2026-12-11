"""Legal document retrieval exports for NyayaAI (lazy-loaded to avoid package cycles)."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORT_MAP: dict[str, tuple[str, str]] = {
    "BM25Retriever": ("app.rag.retrieval.bm25_retriever", "BM25Retriever"),
    "ChromaV2RetrievalError": ("app.rag.retrieval.v2_vector_retriever", "ChromaV2RetrievalError"),
    "ChromaV2VectorRetrieverAdapter": ("app.rag.retrieval.v2_vector_retriever", "ChromaV2VectorRetrieverAdapter"),
    "VectorCoverageInfo": ("app.rag.retrieval.v2_vector_retriever", "VectorCoverageInfo"),
    "ConstitutionV2Retriever": ("app.rag.retrieval.constitution_v2_retriever", "ConstitutionV2Retriever"),
    "RetrievalResult": ("app.rag.retrieval.constitution_v2_retriever", "RetrievalResult"),
    "fuse_rrf": ("app.rag.retrieval.constitution_v2_retriever", "fuse_rrf"),
    "load_constitution_v2_chunks": ("app.rag.retrieval.constitution_v2_retriever", "load_constitution_v2_chunks"),
    "BNSRetriever": ("app.rag.retrieval.bns_retriever", "BNSRetriever"),
    "BNSRetrievalResult": ("app.rag.retrieval.bns_retriever", "BNSRetrievalResult"),
    "BNSChunkHit": ("app.rag.retrieval.bns_retriever", "BNSChunkHit"),
    "load_bns_chunks": ("app.rag.retrieval.bns_retriever", "load_bns_chunks"),
}

__all__ = list(_EXPORT_MAP.keys())


def __getattr__(name: str) -> Any:
    target = _EXPORT_MAP.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_path, attr_name = target
    module = import_module(module_path)
    return getattr(module, attr_name)
