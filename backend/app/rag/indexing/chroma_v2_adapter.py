"""Isolated ChromaDB HTTP adapter for Constitution Chunker v2 indexing.

Design guarantees:
1. Zero top-level `chromadb` import and zero network/connection I/O at import or `__init__` time.
2. Passes `embedding_function=None` consistently on both `create_collection()` and
   `get_collection()` so ChromaDB 1.5.9 never registers `DefaultEmbeddingFunction`.
3. Enforces v1 (`nyayaai_legal_documents`) case-insensitive rejection and target
   validation before touching any client handle.
4. Enforces all 7 provenance fields, `hnsw:space`, `configuration_json` HNSW checks,
   and fresh server verification after creation.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .v2_vector_indexer import (
    DEFAULT_V2_COLLECTION,
    V1_PROTECTED_COLLECTION,
    ChromaCollectionProtocol,
    UnsafeTargetCollectionError,
    V2EmbeddingProvenance,
    validate_collection_provenance,
    validate_target_collection_name,
)

DEFAULT_CHROMA_HOST = "127.0.0.1"
DEFAULT_CHROMA_PORT = 8002


class ChromaConnectionError(RuntimeError):
    """Raised when the isolated ChromaDB v2 adapter cannot reach ChromaDB."""


class ChromaCollectionNotFoundError(LookupError):
    """Raised when a requested ChromaDB v2 collection does not exist."""


def _default_http_client_factory(host: str, port: int) -> Any:
    """Lazily import chromadb and construct an HttpClient only when an operation runs."""
    import chromadb

    return chromadb.HttpClient(host=host, port=port)


def _is_already_exists_error(exc: Exception) -> bool:
    err_text = f"{type(exc).__name__} {exc}".lower()
    return "already exists" in err_text or "unique" in err_text


def _is_not_found_error(exc: Exception) -> bool:
    if isinstance(exc, KeyError):
        return True
    if type(exc).__name__ == "NotFoundError":
        return True
    err_text = f"{type(exc).__name__} {exc}".lower()
    return "does not exist" in err_text or "not found" in err_text


def _validate_adapter_target_collection(name: Any) -> str:
    """Validate syntax/v1 safety and enforce exact `nyayaai_constitution_v2` target."""
    cleaned = validate_target_collection_name(name)
    if name != DEFAULT_V2_COLLECTION or cleaned != DEFAULT_V2_COLLECTION:
        raise UnsafeTargetCollectionError(
            f"ChromaV2ClientAdapter only permits exact target collection '{DEFAULT_V2_COLLECTION}', got '{name}'."
        )
    return cleaned


def _is_connection_error(exc: Exception) -> bool:
    if isinstance(exc, (TypeError, AttributeError, KeyError, NameError, IndexError, SyntaxError)):
        return False
    if isinstance(exc, (ConnectionError, TimeoutError, OSError)):
        return True
    exc_type_lower = type(exc).__name__.lower()
    if any(
        token in exc_type_lower
        for token in (
            "connecterror",
            "connecttimeout",
            "readtimeout",
            "networkerror",
            "transporterror",
            "remoteprotocolerror",
        )
    ):
        return True
    err_text = f"{exc_type_lower} {exc}".lower()
    return any(
        token in err_text
        for token in (
            "could not connect",
            "connection refused",
            "connecterror",
            "connecttimeout",
            "readtimeout",
            "networkerror",
            "transporterror",
            "remoteprotocolerror",
            "timed out",
            "failed to establish",
            "max retries exceeded",
            "unreachable",
            "are you sure it is running",
            "name or service not known",
        )
    )


class ChromaV2ClientAdapter:
    """ChromaDB HttpClient wrapper enforcing `embedding_function=None` and v2 provenance."""

    def __init__(
        self,
        *,
        host: str = DEFAULT_CHROMA_HOST,
        port: int = DEFAULT_CHROMA_PORT,
        expected_provenance: V2EmbeddingProvenance | None = None,
        client: Any | None = None,
        client_factory: Callable[[str, int], Any] | None = None,
    ) -> None:
        if not isinstance(host, str) or not host.strip():
            raise ValueError("ChromaV2ClientAdapter host must be a non-empty string.")
        if isinstance(port, bool) or not isinstance(port, int) or not (1 <= port <= 65535):
            raise ValueError("ChromaV2ClientAdapter port must be an integer between 1 and 65535.")
        if expected_provenance is not None and not isinstance(expected_provenance, V2EmbeddingProvenance):
            raise TypeError("expected_provenance must be a V2EmbeddingProvenance instance or None.")

        self._host = host.strip()
        self._port = int(port)
        self._expected_provenance = expected_provenance or V2EmbeddingProvenance()
        self._client = client
        self._client_factory = client_factory or _default_http_client_factory

    @property
    def host(self) -> str:
        """Configured ChromaDB host."""
        return self._host

    @property
    def port(self) -> int:
        """Configured ChromaDB port."""
        return self._port

    @property
    def expected_provenance(self) -> V2EmbeddingProvenance:
        """Immutable expected embedding provenance contract."""
        return self._expected_provenance

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                self._client = self._client_factory(self._host, self._port)
            except Exception as exc:
                if _is_connection_error(exc):
                    raise ChromaConnectionError(
                        f"Failed to connect to ChromaDB at {self._host}:{self._port}: {exc}"
                    ) from exc
                raise
        return self._client

    def heartbeat(self) -> Any:
        """Execute a read-only ChromaDB heartbeat check."""
        raw_client = self._get_client()
        try:
            return raw_client.heartbeat()
        except Exception as exc:
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB heartbeat failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

    def list_collections(self) -> list[Any]:
        """List collections on ChromaDB without creating or modifying any collection."""
        raw_client = self._get_client()
        try:
            return list(raw_client.list_collections())
        except Exception as exc:
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB list_collections failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

    def _validate_returned_handle(
        self,
        collection: Any,
        target: str,
        *,
        validate_provenance: bool,
        check_sample_dimension: bool,
    ) -> ChromaCollectionProtocol:
        actual_name = getattr(collection, "name", None)
        if not isinstance(actual_name, str) or actual_name.strip().lower() == V1_PROTECTED_COLLECTION.lower():
            raise UnsafeTargetCollectionError(
                f"Refusing operation on protected v1 collection '{V1_PROTECTED_COLLECTION}'."
            )
        if actual_name != target or actual_name != DEFAULT_V2_COLLECTION:
            raise UnsafeTargetCollectionError(
                f"Collection handle name mismatch: expected '{DEFAULT_V2_COLLECTION}', got '{actual_name}'."
            )

        if validate_provenance:
            existing_dim: int | None = None
            if check_sample_dimension and collection.count() > 0:
                sample = collection.get(limit=1, include=["embeddings"])
                sample_embs = sample.get("embeddings")
                if sample_embs is not None and len(sample_embs) > 0:
                    existing_dim = len(sample_embs[0])
            validate_collection_provenance(
                getattr(collection, "metadata", None),
                self._expected_provenance,
                existing_vector_dimension=existing_dim,
                collection_configuration=getattr(collection, "configuration_json", None),
            )
        return collection

    def get_collection(
        self,
        name: str,
        *,
        validate_provenance: bool = True,
        check_sample_dimension: bool = False,
    ) -> ChromaCollectionProtocol:
        """Retrieve a v2 collection handle with `embedding_function=None`."""
        target = _validate_adapter_target_collection(name)
        raw_client = self._get_client()
        try:
            collection = raw_client.get_collection(name=target, embedding_function=None)
        except Exception as exc:
            if _is_not_found_error(exc):
                raise ChromaCollectionNotFoundError(
                    f"ChromaDB collection '{target}' was not found at {self._host}:{self._port}."
                ) from exc
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB get_collection('{target}') failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

        return self._validate_returned_handle(
            collection,
            target,
            validate_provenance=validate_provenance,
            check_sample_dimension=check_sample_dimension,
        )

    def create_collection(
        self,
        name: str,
        metadata: dict[str, Any] | None = None,
    ) -> ChromaCollectionProtocol:
        """Create a validated v2 collection with `embedding_function=None` and verify post-create."""
        target = _validate_adapter_target_collection(name)
        validate_collection_provenance(metadata, self._expected_provenance)
        raw_client = self._get_client()
        try:
            raw_client.create_collection(
                name=target,
                metadata=dict(metadata),
                embedding_function=None,
            )
        except Exception as exc:
            if _is_already_exists_error(exc):
                raise
            if _is_connection_error(exc):
                raise ChromaConnectionError(
                    f"ChromaDB create_collection('{target}') failed at {self._host}:{self._port}: {exc}"
                ) from exc
            raise

        return self.get_collection(
            target,
            validate_provenance=True,
            check_sample_dimension=False,
        )
