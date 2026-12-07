
import re
import time

from chromadb import HttpClient
from langchain_chroma import Chroma
from langchain_core.documents import Document

from app.rag.embeddings.embedding_service import EmbeddingService


class VectorRetriever:

    def __init__(
        self,
        host: str = "localhost",
        port: int = 8002
    ):
        self.embedding_service = EmbeddingService()

        self.client = HttpClient(
            host=host,
            port=port
        )

        self.vector_store = Chroma(
            client=self.client,
            collection_name="nyayaai_legal_documents",
            embedding_function=self.embedding_service.embeddings
        )

    @staticmethod
    def _extract_retry_delay(error_message: str, default_delay: float = 45.0) -> float:
        match = re.search(r"retry in (\d+(?:\.\d+)?)s", error_message, re.IGNORECASE)
        if match:
            return float(match.group(1)) + 2.0
        return default_delay

    def add_documents(
        self,
        chunks: list[dict],
        batch_size: int = 50,
        max_retries: int = 5,
    ):

        if not chunks:
            return

        documents = []
        ids = []

        for chunk in chunks:

            metadata = {
                key: value
                for key, value in chunk["metadata"].items()
                if isinstance(value, (str, int, float, bool))
            }

            # Preserve chunk ID for hybrid retrieval.
            metadata["chunk_id"] = chunk["id"]

            documents.append(
                Document(
                    page_content=chunk["content"],
                    metadata=metadata
                )
            )

            ids.append(chunk["id"])

        # Skip chunks that are already stored in ChromaDB (enables safe resume).
        existing = self.vector_store.get(ids=ids, include=[])
        existing_ids = set(existing.get("ids", []))
        if existing_ids:
            filtered = [
                (doc, doc_id)
                for doc, doc_id in zip(documents, ids)
                if doc_id not in existing_ids
            ]
            print(
                f"Resuming: skipping {len(existing_ids)} chunks already in ChromaDB "
                f"({len(filtered)} remaining)."
            )
            if not filtered:
                return
            documents, ids = map(list, zip(*filtered))

        total = len(documents)
        total_batches = (total + batch_size - 1) // batch_size
        is_gemini = getattr(self.embedding_service, "provider", "gemini") == "gemini"

        transient_tokens = (
            "remoteprotocolerror",
            "incomplete chunked read",
            "peer closed connection",
            "timed out",
            "timeout",
            "connection",
            "503",
            "500",
            "502",
            "504",
        )

        for batch_num, start in enumerate(range(0, total, batch_size), start=1):
            end = min(start + batch_size, total)
            batch_docs = documents[start:end]
            batch_ids = ids[start:end]

            for attempt in range(1, max_retries + 1):
                try:
                    print(
                        f"Embedding & storing batch {batch_num}/{total_batches} "
                        f"({end}/{total} chunks)..."
                    )
                    self.vector_store.add_documents(
                        documents=batch_docs,
                        ids=batch_ids
                    )
                    break
                except Exception as exc:
                    err_text = str(exc)
                    err_lower = err_text.lower()
                    is_rate_limit = "429" in err_text or "resource_exhausted" in err_lower
                    is_transient = any(tok in err_lower for tok in transient_tokens)

                    if is_rate_limit or is_transient:
                        if attempt == max_retries:
                            raise
                        wait_s = (
                            self._extract_retry_delay(err_text)
                            if is_rate_limit
                            else min(10.0 * attempt, 40.0)
                        )
                        reason = "Rate limit (429)" if is_rate_limit else "Transient network error"
                        print(
                            f"{reason}. Waiting {wait_s:.1f}s before "
                            f"retry {attempt}/{max_retries}..."
                        )
                        time.sleep(wait_s)
                    else:
                        raise

            # Pace Gemini Free Tier requests to stay under 100 req/min
            if is_gemini and batch_num < total_batches:
                time.sleep(32)

    def search(self, query: str, k: int = 5) -> list[dict]:

        results = self.vector_store.similarity_search_with_score(
            query,
            k=k
        )

        return [
            {
                "id": document.metadata.get("chunk_id"),
                "content": document.page_content,
                "metadata": document.metadata,
                "score": float(score)
            }
            for document, score in results
        ]
