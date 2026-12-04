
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

    def add_documents(self, chunks: list[dict]):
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

            documents.append(
                Document(
                    page_content=chunk["content"],
                    metadata=metadata
                )
            )

            ids.append(chunk["id"])

        self.vector_store.add_documents(
            documents=documents,
            ids=ids
        )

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
