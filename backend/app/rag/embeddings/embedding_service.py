import os
from langchain_google_genai import GoogleGenerativeAIEmbeddings


class EmbeddingService:
    """Embedding service supporting local BGE multilingual embeddings or Gemini fallback."""

    def __init__(self, model_name: str | None = None):
        provider = os.getenv("EMBEDDING_PROVIDER", "auto").lower()
        self.model_name = model_name or os.getenv(
            "EMBEDDING_MODEL_NAME",
            "BAAI/bge-m3",
        )

        if provider in ("bge", "huggingface", "local", "auto"):
            try:
                from langchain_huggingface import HuggingFaceEmbeddings

                self.provider = "bge"
                self.embeddings = HuggingFaceEmbeddings(
                    model_name=self.model_name,
                    encode_kwargs={"normalize_embeddings": True},
                )
                return
            except ImportError:
                if provider in ("bge", "huggingface", "local"):
                    raise ImportError(
                        "Local BGE embeddings require 'langchain-huggingface' and "
                        "'sentence-transformers'. Free disk space and run: "
                        "pip install langchain-huggingface sentence-transformers"
                    )

        api_key = os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GOOGLE_API_KEY is not configured.")

        self.provider = "gemini"
        self.model_name = "gemini-embedding-001"
        self.embeddings = GoogleGenerativeAIEmbeddings(
            model=self.model_name,
            google_api_key=api_key,
        )

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.embeddings.embed_documents(texts)

    def embed_query(self, query: str) -> list[float]:
        return self.embeddings.embed_query(query)
