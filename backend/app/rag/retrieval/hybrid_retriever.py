
from app.rag.retrieval.bm25_retriever import BM25Retriever
from app.rag.retrieval.vector_retriever import VectorRetriever


class HybridRetriever:

    def __init__(
        self,
        host: str = "localhost",
        port: int = 8002
    ):
        self.bm25 = BM25Retriever()

        self.vector = VectorRetriever(
            host=host,
            port=port
        )

        self.indexed = False

    def index_documents(self, chunks: list[dict]):
        if not chunks:
            raise ValueError("No chunks provided for indexing.")

        self.bm25.index_documents(chunks)
        self.vector.add_documents(chunks)
        self.indexed = True

    def search(
        self,
        query: str,
        k: int = 5,
        candidate_k: int = 10,
        rrf_constant: int = 60
    ) -> list[dict]:

        if not self.indexed:
            raise RuntimeError(
                "BM25 index is not initialized in this process. "
                "Load or index the corpus before searching."
            )

        bm25_results = self.bm25.search(query, candidate_k)
        vector_results = self.vector.search(query, candidate_k)

        fused_results = {}

        def add_results(results):
            for rank, result in enumerate(results, start=1):
                chunk_id = (
                    result.get("id")
                    or result["metadata"].get("chunk_id")
                )

                if not chunk_id:
                    continue

                if chunk_id not in fused_results:
                    fused_results[chunk_id] = {
                        **result,
                        "rrf_score": 0.0
                    }

                fused_results[chunk_id]["rrf_score"] += (
                    1.0 / (rrf_constant + rank)
                )

        add_results(bm25_results)
        add_results(vector_results)

        ranked_results = sorted(
            fused_results.values(),
            key=lambda item: item["rrf_score"],
            reverse=True
        )

        return ranked_results[:k]
