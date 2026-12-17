
from functools import lru_cache
import ipaddress
import math
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_ENVIRONMENTS = frozenset({"development", "test", "staging", "production"})
VALID_RATE_LIMIT_BACKENDS = frozenset({"memory", "redis"})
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
    JWT_SECRET_KEY: str = Field(repr=False)
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    APP_NAME: str = "NyayaAI"

    APP_VERSION: str = "1.0.0"
    DATABASE_URL: str = Field(repr=False)
    ENVIRONMENT: str = "development"

    API_V1_PREFIX: str = "/api/v1"

    BACKEND_HOST: str = "127.0.0.1"
    BACKEND_PORT: int = 8000

    BACKEND_CORS_ORIGINS: list[str] = [
        "http://localhost:3000"
    ]

    GOOGLE_API_KEY: str | None = Field(default=None, repr=False)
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

    # Distributed rate limiting (WEB_CONCURRENCY must match actual process manager workers)
    RATE_LIMIT_BACKEND: Literal["memory", "redis"] = "memory"
    WEB_CONCURRENCY: int = 1
    REDIS_URL: SecretStr | None = Field(default=None, repr=False)
    REDIS_TIMEOUT_SECONDS: float = 0.5
    REDIS_KEY_PREFIX: str = "nyayaai:{rl}:v1"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    def __init__(self, *args, **kwargs) -> None:
        try:
            super().__init__(*args, **kwargs)
        except ValidationError as exc:
            sanitized_errors: list[dict[str, object]] = []
            for err in exc.errors():
                clean_err: dict[str, object] = {
                    "type": err["type"],
                    "loc": err["loc"],
                    "input": "[REDACTED]",
                }
                if "ctx" in err:
                    clean_err["ctx"] = err["ctx"]
                sanitized_errors.append(clean_err)
            try:
                rebuilt = ValidationError.from_exception_data(
                    exc.title,
                    sanitized_errors,
                    hide_input=True,
                )
            except Exception:
                rebuilt = ValidationError.from_exception_data(
                    exc.title,
                    [
                        {
                            "type": "value_error",
                            "loc": (),
                            "input": "[REDACTED]",
                            "ctx": {"error": ValueError("Invalid application configuration.")},
                        }
                    ],
                    hide_input=True,
                )
            raise rebuilt from None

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

    @field_validator("RATE_LIMIT_BACKEND", mode="before")
    @classmethod
    def _validate_rate_limit_backend(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("RATE_LIMIT_BACKEND must be a string.")
        normalized = value.strip().lower()
        if normalized not in VALID_RATE_LIMIT_BACKENDS:
            raise ValueError(
                f"Invalid RATE_LIMIT_BACKEND {value!r}; expected one of: {sorted(VALID_RATE_LIMIT_BACKENDS)}."
            )
        return normalized

    @field_validator("WEB_CONCURRENCY", mode="before")
    @classmethod
    def _validate_web_concurrency(cls, value: object) -> int:
        if isinstance(value, bool):
            raise ValueError("WEB_CONCURRENCY must be a positive integer.")
        try:
            workers = int(value) if isinstance(value, (int, str)) else -1
        except ValueError as exc:
            raise ValueError("WEB_CONCURRENCY must be a positive integer.") from exc
        if workers <= 0:
            raise ValueError("WEB_CONCURRENCY must be a positive integer.")
        return workers

    @field_validator("REDIS_URL", mode="before")
    @classmethod
    def _normalize_redis_url(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("REDIS_URL must be a string.")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("REDIS_TIMEOUT_SECONDS", mode="before")
    @classmethod
    def _validate_redis_timeout(cls, value: object) -> float:
        if isinstance(value, bool):
            raise ValueError("REDIS_TIMEOUT_SECONDS must be a positive finite number.")
        try:
            timeout = float(value) if isinstance(value, (int, float, str)) else -1.0
        except ValueError as exc:
            raise ValueError("REDIS_TIMEOUT_SECONDS must be a positive finite number.") from exc
        if not math.isfinite(timeout) or timeout <= 0.0:
            raise ValueError("REDIS_TIMEOUT_SECONDS must be a positive finite number.")
        return timeout

    @field_validator("REDIS_KEY_PREFIX", mode="before")
    @classmethod
    def _validate_redis_key_prefix(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("REDIS_KEY_PREFIX must be a string.")
        cleaned = value.strip()
        if not cleaned or any(ch.isspace() for ch in cleaned):
            raise ValueError("REDIS_KEY_PREFIX must be a non-empty string without whitespace.")
        tag_start = cleaned.find("{")
        tag_end = cleaned.find("}", tag_start + 1) if tag_start != -1 else -1
        if tag_start == -1 or tag_end <= tag_start + 1:
            raise ValueError(
                "REDIS_KEY_PREFIX must include a non-empty Redis Cluster hash tag (e.g. 'nyayaai:{rl}:v1')."
            )
        return cleaned

    @model_validator(mode="after")
    def _validate_rate_limit_configuration(self) -> "Settings":
        if self.ENVIRONMENT == "production" and self.WEB_CONCURRENCY > 1 and self.RATE_LIMIT_BACKEND != "redis":
            raise ValueError(
                "Multi-worker production deployments (WEB_CONCURRENCY > 1) require RATE_LIMIT_BACKEND='redis'."
            )

        if self.RATE_LIMIT_BACKEND != "redis":
            return self

        raw_redis_url = self.REDIS_URL.get_secret_value() if self.REDIS_URL is not None else ""
        if not raw_redis_url:
            raise ValueError("REDIS_URL is required when RATE_LIMIT_BACKEND='redis'.")

        try:
            parsed = urlparse(raw_redis_url)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("REDIS_URL is malformed or contains an invalid port.") from exc

        scheme = (parsed.scheme or "").lower()
        if scheme not in ("redis", "rediss") or not parsed.hostname:
            raise ValueError(
                "REDIS_URL must be a valid redis:// or rediss:// URL with a hostname."
            )
        if port is not None and (port < 1 or port > 65535):
            raise ValueError("REDIS_URL port must be between 1 and 65535.")

        if self.ENVIRONMENT == "production" and scheme != "rediss":
            raise ValueError(
                "Production Redis rate limiting requires a TLS-encrypted rediss:// REDIS_URL."
            )

        return self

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
