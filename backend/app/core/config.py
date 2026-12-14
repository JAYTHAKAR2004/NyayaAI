
from functools import lru_cache
import ipaddress
from urllib.parse import urlparse

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_ENVIRONMENTS = frozenset({"development", "test", "staging", "production"})
ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512", "RS256", "ES256"})
MIN_PRODUCTION_JWT_SECRET_LENGTH = 32

_WEAK_SECRET_EXACT = frozenset({
    "secret",
    "changeme",
    "password",
    "default",
    "dev-secret",
    "test-secret",
    "test-secret-only",
    "nyayaai-secret",
    "supersecret",
    "your-secret-key",
    "replace-me",
})
_WEAK_SECRET_MARKERS = (
    "changeme",
    "change-in-production",
    "change_in_production",
    "replace-with",
    "replace_with",
    "placeholder",
    "test-secret",
    "dev-secret",
    "your-secret",
    "example-secret",
    "insecure",
)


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

    @field_validator("ENVIRONMENT", mode="before")
    @classmethod
    def _validate_environment(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("ENVIRONMENT must be a string.")
        normalized = value.strip().lower()
        if normalized not in VALID_ENVIRONMENTS:
            raise ValueError(
                f"Invalid ENVIRONMENT {value!r}; expected one of: {sorted(VALID_ENVIRONMENTS)}."
            )
        return normalized

    @field_validator("JWT_ALGORITHM", mode="before")
    @classmethod
    def _validate_jwt_algorithm(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("JWT_ALGORITHM must be a string.")
        normalized = value.strip()
        if normalized not in ALLOWED_JWT_ALGORITHMS:
            raise ValueError(
                f"Unsupported JWT_ALGORITHM {value!r}; expected one of: {sorted(ALLOWED_JWT_ALGORITHMS)}."
            )
        return normalized

    @field_validator("JWT_SECRET_KEY", mode="before")
    @classmethod
    def _validate_non_blank_jwt_secret(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("JWT_SECRET_KEY must not be blank.")
        return value

    @model_validator(mode="after")
    def _validate_production_security(self) -> "Settings":
        if self.ENVIRONMENT != "production":
            return self

        secret = self.JWT_SECRET_KEY.strip()
        if len(secret) < MIN_PRODUCTION_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET_KEY must be at least {MIN_PRODUCTION_JWT_SECRET_LENGTH} characters in production."
            )

        lowered_secret = secret.lower()
        if (
            lowered_secret in _WEAK_SECRET_EXACT
            or any(marker in lowered_secret for marker in _WEAK_SECRET_MARKERS)
            or len(set(lowered_secret)) < 6
        ):
            raise ValueError(
                "JWT_SECRET_KEY uses a weak or placeholder value and is rejected in production."
            )

        if not self.BACKEND_CORS_ORIGINS:
            raise ValueError(
                "BACKEND_CORS_ORIGINS must not be empty in production."
            )

        validated_origins: list[str] = []
        for origin in self.BACKEND_CORS_ORIGINS:
            cleaned_origin = (origin or "").strip()
            if not cleaned_origin:
                raise ValueError("BACKEND_CORS_ORIGINS must not contain blank entries in production.")
            if cleaned_origin == "*" or "*" in cleaned_origin:
                raise ValueError(
                    "Wildcard CORS origins are prohibited when credentials are enabled in production."
                )

            parsed = urlparse(cleaned_origin)
            if (
                parsed.scheme.lower() != "https"
                or not parsed.netloc
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.path not in ("", "/")
                or parsed.params
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    f"Production CORS origin {cleaned_origin!r} must use HTTPS without credentials, paths, or query parameters."
                )

            host = parsed.hostname.strip().lower()
            if host == "localhost" or host.endswith(".localhost"):
                raise ValueError(
                    f"Loopback CORS origin {cleaned_origin!r} is prohibited in production."
                )
            try:
                addr = ipaddress.ip_address(host)
            except ValueError:
                addr = None
            if addr is not None and (
                addr.is_loopback
                or (
                    isinstance(addr, ipaddress.IPv6Address)
                    and addr.ipv4_mapped is not None
                    and addr.ipv4_mapped.is_loopback
                )
            ):
                raise ValueError(
                    f"Loopback CORS origin {cleaned_origin!r} is prohibited in production."
                )

            validated_origins.append(cleaned_origin.rstrip("/"))

        self.BACKEND_CORS_ORIGINS = validated_origins
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


settings = get_settings()
