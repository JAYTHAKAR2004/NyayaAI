
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for the NyayaAI backend."""
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    APP_NAME: str = "NyayaAI"

    APP_VERSION: str = "1.0.0"
    DATABASE_URL: str
    ENVIRONMENT: str = "development"

    API_V1_PREFIX: str = "/api/v1"

    BACKEND_HOST: str = "127.0.0.1"
    BACKEND_PORT: int = 8000

    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:3000"
    ]

    GOOGLE_API_KEY: str | None = None
    LLM_PROVIDER: str = "gemini"
    LLM_MODEL_NAME: str = "gemini-3.8-flash"
    LLM_TEMPERATURE: float = 0.1

    CHROMA_HOST: str = "127.0.0.1"
    CHROMA_PORT: int = 8002
    CHROMA_V2_COLLECTION: str = "nyayaai_constitution_v2"
    CONSTITUTION_V2_CHUNKS_PATH: str = "reports/constitution_chunks_v2/chunks.jsonl"
    RAG_ENABLE_V2_VECTOR_RETRIEVAL: bool = False
    RAG_RRF_CONSTANT: int = 60
    TRUSTED_PROXIES: list[str] = []

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


settings = get_settings()
