import re
from rank_bm25 import BM25Okapi


class BM25Retriever:

    def __init__(self):
        self.documents = []
        self.bm25 = None

    @staticmethod
    def tokenize(text: str) -> list[str]:
        return re.findall(r"\w+", text.lower())

    def index_documents(self, documents: list[dict]):
        if not documents:
            raise ValueError("No documents provided for BM25 indexing.")

        self.documents = documents

        tokenized_documents = [
            self.tokenize(document["content"])
            for document in documents
        ]

        if not any(tokenized_documents):
            raise ValueError("Documents contain no searchable text.")

        self.bm25 = BM25Okapi(tokenized_documents)

    def search(self, query: str, k: int = 5) -> list[dict]:
        if self.bm25 is None:
            raise RuntimeError("BM25 index has not been initialized.")

        tokens = self.tokenize(query)

        if not tokens:
            return []

        scores = self.bm25.get_scores(tokens)

        ranked_indices = sorted(
            range(len(scores)),
            key=lambda index: scores[index],
            reverse=True
        )

        results = []

        for index in ranked_indices:
            if scores[index] <= 0:
                continue

            results.append({
                **self.documents[index],
                "score": float(scores[index])
            })

            if len(results) >= k:
                break

        return results