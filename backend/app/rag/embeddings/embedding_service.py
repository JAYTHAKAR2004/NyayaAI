
import os

from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings


class EmbeddingService:
    """
    Embedding service for NyayaAI.

    Default provider: Google Gemini.
    Optional provider: Local BGE-M3 (only when explicitly selected).
    """

    def __init__(self, model_name: str | None = None):
        load_dotenv()

        provider = os.getenv(
            "EMBEDDING_PROVIDER",
            "gemini"
        ).strip().lower()

        if provider in ("gemini", "google", "auto"):
            api_key = os.getenv("GOOGLE_API_KEY")

            if not api_key:
                raise ValueError(
                    "GOOGLE_API_KEY is not configured. "
                    "Please add it to your .env file."
                )

            self.provider = "gemini"
            self.model_name = model_name or os.getenv(
                "EMBEDDING_MODEL_NAME",
                "gemini-embedding-001"
            )

            self.embeddings = GoogleGenerativeAIEmbeddings(
                model=self.model_name,
                google_api_key=api_key,
            )

        elif provider in ("bge", "huggingface", "local"):

            try:
                from langchain_huggingface import HuggingFaceEmbeddings

            except ImportError as exc:
                raise ImportError(
                    "Local BGE embeddings require "
                    "langchain-huggingface and sentence-transformers."
                ) from exc

            self.provider = "bge"
            self.model_name = model_name or os.getenv(
                "EMBEDDING_MODEL_NAME",
                "BAAI/bge-m3"
            )

            self.embeddings = HuggingFaceEmbeddings(
                model_name=self.model_name,
                encode_kwargs={
                    "normalize_embeddings": True
                },
            )

        else:
            raise ValueError(
                f"Unsupported EMBEDDING_PROVIDER: {provider}. "
                "Choose 'gemini' or 'bge'."
            )

    def embed_documents(
        self,
        texts: list[str]
    ) -> list[list[float]]:

        return self.embeddings.embed_documents(texts)

    def embed_query(
        self,
        query: str
    ) -> list[float]:

        return self.embeddings.embed_query(query)
