
import base64
import binascii
from functools import lru_cache
import ipaddress
import json
import math
from pathlib import Path
import re
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_ENVIRONMENTS = frozenset({"development", "test", "staging", "production"})
VALID_RATE_LIMIT_BACKENDS = frozenset({"memory", "redis"})
VALID_PARSER_BACKENDS = frozenset({"auto", "sidecar", "docker_cli", "subprocess"})
VALID_OCR_LANGUAGES = frozenset({"eng", "hin", "guj"})
ALLOWED_JWT_ALGORITHMS = frozenset({"HS256", "HS384", "HS512", "RS256", "ES256"})
MIN_PRODUCTION_JWT_SECRET_LENGTH = 32
MIN_SIDECAR_TOKEN_LENGTH = 16
MIN_PRODUCTION_SIDECAR_TOKEN_LENGTH = 32
AES_GCM_KEY_BYTES = 32
_KEY_VERSION_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_OCR_LANG_TOKEN_RE = re.compile(r"^[a-z]{3}$")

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
    RAG_BM25_TIMEOUT_SECONDS: float = 2.0
    RAG_VECTOR_TIMEOUT_SECONDS: float = 3.0
    RAG_MAX_QUERY_LENGTH: int = 1000
    RAG_DEFAULT_TOP_K: int = 10
    RAG_MAX_TOP_K: int = 25
    RAG_CANDIDATE_K: int = 20
    BNS_CHUNKS_PATH: str = "data/legal_corpus/bns/bns_chunks.jsonl"
    BNS_SOURCE_MANIFEST_PATH: str = "data/legal_sources/bns/bns_source_manifest.json"
    TRUSTED_PROXIES: list[str] = []

    # Distributed rate limiting (WEB_CONCURRENCY must match actual process manager workers)
    RATE_LIMIT_BACKEND: Literal["memory", "redis"] = "memory"
    WEB_CONCURRENCY: int = 1
    REDIS_URL: SecretStr | None = Field(default=None, repr=False)
    REDIS_TIMEOUT_SECONDS: float = 0.5
    REDIS_KEY_PREFIX: str = "nyayaai:{rl}:v1"

    # Private document management, extraction, OCR & AES-256-GCM configuration (M2-04 Phase 1)
    DOCUMENT_STORAGE_DIR: str = "private_storage/documents"
    DOCUMENT_MAX_FILE_SIZE_BYTES: int = 15 * 1024 * 1024
    DOCUMENT_MAX_USER_QUOTA_BYTES: int = 100 * 1024 * 1024
    DOCUMENT_MAX_USER_COUNT: int = 50
    DOCUMENT_MAX_PDF_PAGES: int = 50
    DOCUMENT_MAX_IMAGE_PIXELS: int = 25_000_000
    DOCUMENT_ENABLE_OCR: bool = True
    DOCUMENT_OCR_TIMEOUT_SECONDS: float = 30.0
    TESSERACT_CMD: str | None = None
    DOCUMENT_OCR_LANGUAGES: str = "eng+hin+guj"
    DOCUMENT_MAX_CONCURRENT_JOBS: int = 2
    DOCUMENT_MAX_QUEUED_JOBS: int = 32
    DOCUMENT_STALE_JOB_SECONDS: int = 300
    DOCUMENT_MAX_PROCESSING_ATTEMPTS: int = 3
    DOCUMENT_ENCRYPTION_ENABLED: bool = True
    DOCUMENT_ENCRYPTION_KEY_VERSION: str = "v1"
    DOCUMENT_ENCRYPTION_KEY: SecretStr | None = Field(default=None, repr=False)
    DOCUMENT_LEGACY_ENCRYPTION_KEYS: SecretStr | None = Field(default=None, repr=False)
    # Retention policies (OD-16 approved; policy only — never authorizes deleting active/PURGE/QUARANTINED data)
    DOCUMENT_IDEMPOTENCY_TTL_SECONDS: int = 604800
    DOCUMENT_INTENT_AUDIT_TTL_SECONDS: int = 7776000

    # Isolated document parser backend selection (M2-04 OD-05 / C-24)
    # Supported: "auto" | "sidecar" | "docker_cli" | "subprocess"
    # Production MUST explicitly set PARSER_BACKEND="sidecar" with valid URL and >= 32-char token.
    PARSER_BACKEND: Literal["auto", "sidecar", "docker_cli", "subprocess"] = "auto"
    PARSER_SIDECAR_URL: str | None = None
    PARSER_SIDECAR_TOKEN: SecretStr | None = Field(default=None, repr=False)
    PARSER_SIDECAR_TIMEOUT_SECONDS: float = 30.0
    PARSER_MAX_REQUEST_BYTES: int = 16 * 1024 * 1024
    PARSER_MAX_RESPONSE_BYTES: int = 4 * 1024 * 1024

    # PostgreSQL session timeout & pool settings (P-02; None = unset / pending deployment validation)
    # tcp_user_timeout is a client-side libpq TCP option, NOT a PostgreSQL server-side timeout.
    DB_POOL_SIZE: int | None = None
    DB_MAX_OVERFLOW: int | None = None
    DB_STATEMENT_TIMEOUT_MS: int | None = None
    DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS: int | None = None
    DB_LOCK_TIMEOUT_MS: int | None = None
    DB_TCP_USER_TIMEOUT_MS: int | None = None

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

    @field_validator("DOCUMENT_STORAGE_DIR", mode="before")
    @classmethod
    def _validate_document_storage_dir(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("DOCUMENT_STORAGE_DIR must be a string.")
        cleaned = value.strip()
        if not cleaned or "\x00" in cleaned:
            raise ValueError("DOCUMENT_STORAGE_DIR must be a non-empty valid path.")

        backend_root = Path(__file__).resolve().parents[2]
        repo_root = backend_root.parent
        raw_path = Path(cleaned.replace("\\", "/"))
        raw_parts = [p.lower() for p in raw_path.parts]

        if raw_path.is_absolute():
            candidate_paths = [raw_path.resolve()]
        else:
            candidate_paths = [
                (backend_root / raw_path).resolve(),
                (repo_root / raw_path).resolve(),
            ]

        forbidden_roots = (
            (backend_root / "storage").resolve(),
            (repo_root / "storage").resolve(),
            (backend_root / "data" / "legal_docs").resolve(),
            (backend_root / "reports").resolve(),
            (repo_root / "reports").resolve(),
        )

        for candidate in candidate_paths:
            resolved_parts = [p.lower() for p in candidate.parts]
            if (
                "chroma" in resolved_parts
                or "legal_docs" in resolved_parts
                or "reports" in resolved_parts
                or any(
                    candidate == root or candidate.is_relative_to(root)
                    for root in forbidden_roots
                )
            ):
                raise ValueError(
                    "DOCUMENT_STORAGE_DIR must stay isolated outside public RAG storage and corpus directories."
                )

        if (
            "chroma" in raw_parts
            or "legal_docs" in raw_parts
            or "reports" in raw_parts
            or (len(raw_parts) >= 1 and raw_parts[0] == "storage")
            or (len(raw_parts) >= 2 and raw_parts[:2] == ["backend", "storage"])
        ):
            raise ValueError(
                "DOCUMENT_STORAGE_DIR must stay isolated outside public RAG storage and corpus directories."
            )
        return cleaned

    @field_validator("TESSERACT_CMD", mode="before")
    @classmethod
    def _normalize_tesseract_cmd(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("TESSERACT_CMD must be a string.")
        cleaned = value.strip()
        if "\x00" in cleaned:
            raise ValueError("TESSERACT_CMD must not contain NUL bytes.")
        return cleaned or None

    @field_validator("DOCUMENT_OCR_LANGUAGES", mode="before")
    @classmethod
    def _validate_document_ocr_languages(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("DOCUMENT_OCR_LANGUAGES must be a string.")
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("DOCUMENT_OCR_LANGUAGES must not be empty.")
        tokens = cleaned.split("+")
        if len(set(tokens)) != len(tokens):
            raise ValueError("DOCUMENT_OCR_LANGUAGES must not contain duplicate language codes.")
        for tok in tokens:
            if not _OCR_LANG_TOKEN_RE.match(tok) or tok not in VALID_OCR_LANGUAGES:
                raise ValueError(
                    f"Unsupported OCR language code; allowed values: {sorted(VALID_OCR_LANGUAGES)}."
                )
        return "+".join(tokens)

    @field_validator("DOCUMENT_OCR_TIMEOUT_SECONDS", mode="before")
    @classmethod
    def _validate_document_ocr_timeout(cls, value: object) -> float:
        if isinstance(value, bool):
            raise ValueError("DOCUMENT_OCR_TIMEOUT_SECONDS must be a positive finite number.")
        try:
            timeout = float(value) if isinstance(value, (int, float, str)) else -1.0
        except ValueError as exc:
            raise ValueError("DOCUMENT_OCR_TIMEOUT_SECONDS must be a positive finite number.") from exc
        if not math.isfinite(timeout) or timeout <= 0.0:
            raise ValueError("DOCUMENT_OCR_TIMEOUT_SECONDS must be a positive finite number.")
        return timeout

    @field_validator(
        "DOCUMENT_MAX_FILE_SIZE_BYTES",
        "DOCUMENT_MAX_USER_QUOTA_BYTES",
        "DOCUMENT_MAX_USER_COUNT",
        "DOCUMENT_MAX_PDF_PAGES",
        "DOCUMENT_MAX_IMAGE_PIXELS",
        "DOCUMENT_MAX_CONCURRENT_JOBS",
        "DOCUMENT_MAX_QUEUED_JOBS",
        "DOCUMENT_STALE_JOB_SECONDS",
        "DOCUMENT_MAX_PROCESSING_ATTEMPTS",
        "DOCUMENT_IDEMPOTENCY_TTL_SECONDS",
        "DOCUMENT_INTENT_AUDIT_TTL_SECONDS",
        mode="before",
    )
    @classmethod
    def _validate_document_positive_ints(cls, value: object, info) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be a positive integer.")
        try:
            parsed = int(value) if isinstance(value, (int, str)) else -1
        except ValueError as exc:
            raise ValueError(f"{info.field_name} must be a positive integer.") from exc
        if parsed <= 0:
            raise ValueError(f"{info.field_name} must be a positive integer.")
        return parsed

    @field_validator(
        "DB_POOL_SIZE",
        "DB_STATEMENT_TIMEOUT_MS",
        "DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS",
        "DB_LOCK_TIMEOUT_MS",
        "DB_TCP_USER_TIMEOUT_MS",
        mode="before",
    )
    @classmethod
    def _validate_optional_positive_db_ints(cls, value: object, info) -> int | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be a positive integer when set.")
        try:
            parsed = int(value) if isinstance(value, (int, str)) else -1
        except ValueError as exc:
            raise ValueError(f"{info.field_name} must be a positive integer when set.") from exc
        if parsed <= 0:
            raise ValueError(f"{info.field_name} must be a positive integer when set.")
        return parsed

    @field_validator("DB_MAX_OVERFLOW", mode="before")
    @classmethod
    def _validate_optional_non_negative_overflow(cls, value: object) -> int | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        if isinstance(value, bool):
            raise ValueError("DB_MAX_OVERFLOW must be a non-negative integer when set.")
        try:
            parsed = int(value) if isinstance(value, (int, str)) else -1
        except ValueError as exc:
            raise ValueError("DB_MAX_OVERFLOW must be a non-negative integer when set.") from exc
        if parsed < 0:
            raise ValueError("DB_MAX_OVERFLOW must be a non-negative integer when set.")
        return parsed

    @field_validator("DOCUMENT_ENCRYPTION_KEY_VERSION", mode="before")
    @classmethod
    def _validate_document_key_version(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("DOCUMENT_ENCRYPTION_KEY_VERSION must be a string.")
        cleaned = value.strip()
        if not _KEY_VERSION_RE.match(cleaned):
            raise ValueError(
                "DOCUMENT_ENCRYPTION_KEY_VERSION must match ^[A-Za-z0-9_-]{1,32}$."
            )
        return cleaned

    @field_validator("DOCUMENT_ENCRYPTION_KEY", mode="before")
    @classmethod
    def _validate_document_encryption_key(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("DOCUMENT_ENCRYPTION_KEY must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DOCUMENT_ENCRYPTION_KEY must not be blank.")
        decode_aes_gcm_key(cleaned)
        return cleaned

    @field_validator("DOCUMENT_LEGACY_ENCRYPTION_KEYS", mode="before")
    @classmethod
    def _validate_document_legacy_keys(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("DOCUMENT_LEGACY_ENCRYPTION_KEYS must be a JSON object string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DOCUMENT_LEGACY_ENCRYPTION_KEYS must not be blank.")
        _parse_legacy_encryption_keys_json(cleaned)
        return cleaned

    @field_validator("PARSER_BACKEND", mode="before")
    @classmethod
    def _validate_parser_backend(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("PARSER_BACKEND must be a string.")
        normalized = value.strip().lower()
        if normalized not in VALID_PARSER_BACKENDS:
            raise ValueError(
                f"Invalid PARSER_BACKEND; expected one of: {sorted(VALID_PARSER_BACKENDS)}."
            )
        return normalized

    @field_validator("PARSER_SIDECAR_URL", mode="before")
    @classmethod
    def _normalize_parser_sidecar_url(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("PARSER_SIDECAR_URL must be a string.")
        cleaned = value.strip()
        return cleaned.rstrip("/") if cleaned else None

    @field_validator("PARSER_SIDECAR_TOKEN", mode="before")
    @classmethod
    def _normalize_parser_sidecar_token(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            value = value.get_secret_value()
        if not isinstance(value, str):
            raise ValueError("PARSER_SIDECAR_TOKEN must be a string.")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("PARSER_SIDECAR_TIMEOUT_SECONDS", mode="before")
    @classmethod
    def _validate_parser_sidecar_timeout(cls, value: object) -> float:
        if isinstance(value, bool):
            raise ValueError("PARSER_SIDECAR_TIMEOUT_SECONDS must be a positive finite number.")
        try:
            timeout = float(value) if isinstance(value, (int, float, str)) else -1.0
        except ValueError as exc:
            raise ValueError("PARSER_SIDECAR_TIMEOUT_SECONDS must be a positive finite number.") from exc
        if not math.isfinite(timeout) or timeout <= 0.0 or timeout > 300.0:
            raise ValueError("PARSER_SIDECAR_TIMEOUT_SECONDS must be between 0 (exclusive) and 300 seconds.")
        return timeout

    @field_validator("PARSER_MAX_REQUEST_BYTES", "PARSER_MAX_RESPONSE_BYTES", mode="before")
    @classmethod
    def _validate_parser_size_limits(cls, value: object, info) -> int:
        if isinstance(value, bool):
            raise ValueError(f"{info.field_name} must be a positive integer.")
        try:
            parsed = int(value) if isinstance(value, (int, str)) else -1
        except ValueError as exc:
            raise ValueError(f"{info.field_name} must be a positive integer.") from exc
        if parsed <= 0:
            raise ValueError(f"{info.field_name} must be a positive integer.")
        return parsed

    @model_validator(mode="after")
    def _validate_parser_configuration(self) -> "Settings":
        if self.PARSER_MAX_REQUEST_BYTES < self.DOCUMENT_MAX_FILE_SIZE_BYTES:
            raise ValueError(
                "PARSER_MAX_REQUEST_BYTES must be >= DOCUMENT_MAX_FILE_SIZE_BYTES."
            )
        if self.PARSER_MAX_REQUEST_BYTES > 67_108_864:
            raise ValueError("PARSER_MAX_REQUEST_BYTES cannot exceed 64 MiB (67108864 bytes).")
        if self.PARSER_MAX_RESPONSE_BYTES < 65_536 or self.PARSER_MAX_RESPONSE_BYTES > 16_777_216:
            raise ValueError(
                "PARSER_MAX_RESPONSE_BYTES must be between 65536 and 16777216 bytes."
            )

        if self.ENVIRONMENT == "production" and self.PARSER_BACKEND != "sidecar":
            if self.PARSER_BACKEND == "subprocess":
                raise ValueError(
                    "Unisolated PARSER_BACKEND='subprocess' is prohibited in production."
                )
            raise ValueError(
                f"Production requires explicit PARSER_BACKEND='sidecar'; "
                f"{self.PARSER_BACKEND!r} is prohibited in production."
            )

        has_url = bool(self.PARSER_SIDECAR_URL)
        has_token = self.PARSER_SIDECAR_TOKEN is not None and bool(
            self.PARSER_SIDECAR_TOKEN.get_secret_value().strip()
        )
        sidecar_active = self.PARSER_BACKEND == "sidecar" or has_url or has_token
        if not sidecar_active:
            return self

        if not has_url:
            raise ValueError("PARSER_SIDECAR_URL is required when using the parser sidecar backend.")
        if not has_token:
            raise ValueError("PARSER_SIDECAR_TOKEN is required when using the parser sidecar backend.")

        assert self.PARSER_SIDECAR_URL is not None and self.PARSER_SIDECAR_TOKEN is not None
        try:
            parsed = urlparse(self.PARSER_SIDECAR_URL)
            port = parsed.port
        except ValueError as exc:
            raise ValueError("PARSER_SIDECAR_URL is malformed or contains an invalid port.") from exc

        scheme = (parsed.scheme or "").lower()
        if (
            scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.params
            or any(ch.isspace() for ch in self.PARSER_SIDECAR_URL)
        ):
            raise ValueError(
                "PARSER_SIDECAR_URL must be a valid http:// or https:// URL without credentials, query, or fragment."
            )
        if port is not None and (port < 1 or port > 65535):
            raise ValueError("PARSER_SIDECAR_URL port must be between 1 and 65535.")

        token = self.PARSER_SIDECAR_TOKEN.get_secret_value().strip()
        min_len = (
            MIN_PRODUCTION_SIDECAR_TOKEN_LENGTH
            if self.ENVIRONMENT == "production"
            else MIN_SIDECAR_TOKEN_LENGTH
        )
        if len(token) < min_len:
            raise ValueError(
                f"PARSER_SIDECAR_TOKEN must be at least {min_len} characters in {self.ENVIRONMENT}."
            )
        if self.ENVIRONMENT == "production":
            lowered = token.lower()
            if (
                lowered in _WEAK_SECRET_EXACT
                or any(marker in lowered for marker in _WEAK_SECRET_MARKERS)
                or len(set(lowered)) < 6
            ):
                raise ValueError(
                    "PARSER_SIDECAR_TOKEN uses a weak or placeholder value and is rejected in production."
                )

        return self

    @model_validator(mode="after")
    def _validate_document_configuration(self) -> "Settings":
        if self.ENVIRONMENT == "production" and not self.DOCUMENT_ENCRYPTION_ENABLED:
            raise ValueError(
                "DOCUMENT_ENCRYPTION_ENABLED cannot be False in production."
            )
        if self.DOCUMENT_MAX_FILE_SIZE_BYTES > 52_428_800:
            raise ValueError("DOCUMENT_MAX_FILE_SIZE_BYTES cannot exceed 50 MiB (52428800 bytes).")
        if self.DOCUMENT_MAX_USER_QUOTA_BYTES < self.DOCUMENT_MAX_FILE_SIZE_BYTES:
            raise ValueError(
                "DOCUMENT_MAX_USER_QUOTA_BYTES must be >= DOCUMENT_MAX_FILE_SIZE_BYTES."
            )
        if self.DOCUMENT_MAX_PDF_PAGES > 500:
            raise ValueError("DOCUMENT_MAX_PDF_PAGES cannot exceed 500.")
        if self.DOCUMENT_MAX_IMAGE_PIXELS < 1_000 or self.DOCUMENT_MAX_IMAGE_PIXELS > 100_000_000:
            raise ValueError("DOCUMENT_MAX_IMAGE_PIXELS must be between 1000 and 100000000.")
        if self.DOCUMENT_MAX_CONCURRENT_JOBS > 16:
            raise ValueError("DOCUMENT_MAX_CONCURRENT_JOBS cannot exceed 16.")
        if self.DOCUMENT_MAX_QUEUED_JOBS < self.DOCUMENT_MAX_CONCURRENT_JOBS or self.DOCUMENT_MAX_QUEUED_JOBS > 500:
            raise ValueError(
                "DOCUMENT_MAX_QUEUED_JOBS must be between DOCUMENT_MAX_CONCURRENT_JOBS and 500."
            )
        if self.DOCUMENT_STALE_JOB_SECONDS < 10:
            raise ValueError("DOCUMENT_STALE_JOB_SECONDS must be at least 10 seconds.")
        if self.DOCUMENT_MAX_PROCESSING_ATTEMPTS > 10:
            raise ValueError("DOCUMENT_MAX_PROCESSING_ATTEMPTS cannot exceed 10.")

        if self.DOCUMENT_LEGACY_ENCRYPTION_KEYS is not None:
            if self.DOCUMENT_ENCRYPTION_KEY is None:
                raise ValueError(
                    "DOCUMENT_LEGACY_ENCRYPTION_KEYS requires an active DOCUMENT_ENCRYPTION_KEY."
                )
            legacy_map = _parse_legacy_encryption_keys_json(
                self.DOCUMENT_LEGACY_ENCRYPTION_KEYS.get_secret_value()
            )
            if self.DOCUMENT_ENCRYPTION_KEY_VERSION in legacy_map:
                raise ValueError(
                    "DOCUMENT_LEGACY_ENCRYPTION_KEYS cannot reuse the active DOCUMENT_ENCRYPTION_KEY_VERSION."
                )

        return self


def decode_aes_gcm_key(raw_key: str) -> bytes:
    """Decode a 256-bit (32-byte) AES-GCM key from URL-safe base64 or hex without leaking secrets."""
    cleaned = raw_key.strip()
    if len(cleaned) == 64 and re.fullmatch(r"[0-9a-fA-F]{64}", cleaned):
        raw_bytes = bytes.fromhex(cleaned)
        if len(raw_bytes) == AES_GCM_KEY_BYTES:
            return raw_bytes

    if re.fullmatch(r"[A-Za-z0-9+/_-]{43,44}=?", cleaned):
        padded = cleaned + ("=" * ((4 - len(cleaned) % 4) % 4))
        try:
            decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
        except (ValueError, binascii.Error) as exc:
            raise ValueError("AES-256-GCM encryption key is malformed.") from exc
        if len(decoded) == AES_GCM_KEY_BYTES:
            return decoded

    raise ValueError("AES-256-GCM encryption key must decode to exactly 32 bytes.")


def _parse_legacy_encryption_keys_json(raw_json: str) -> dict[str, bytes]:
    try:
        parsed = json.loads(raw_json)
    except ValueError as exc:
        raise ValueError("DOCUMENT_LEGACY_ENCRYPTION_KEYS must be valid JSON.") from exc
    if not isinstance(parsed, dict) or not parsed:
        raise ValueError("DOCUMENT_LEGACY_ENCRYPTION_KEYS must be a non-empty JSON object.")

    keyring: dict[str, bytes] = {}
    for version, encoded_key in parsed.items():
        if not isinstance(version, str) or not _KEY_VERSION_RE.match(version.strip()):
            raise ValueError("Invalid key version identifier in DOCUMENT_LEGACY_ENCRYPTION_KEYS.")
        if not isinstance(encoded_key, str) or not encoded_key.strip():
            raise ValueError("Invalid key value in DOCUMENT_LEGACY_ENCRYPTION_KEYS.")
        keyring[version.strip()] = decode_aes_gcm_key(encoded_key)
    return keyring


def resolve_document_encryption_keyring(
    app_settings: Settings,
) -> tuple[str, bytes, dict[str, bytes]]:
    """Return `(active_version, active_key_bytes, all_keys_by_version)` failing closed when unconfigured."""
    if not app_settings.DOCUMENT_ENCRYPTION_ENABLED:
        raise ValueError("Document encryption must be enabled; plaintext storage is prohibited.")
    if app_settings.DOCUMENT_ENCRYPTION_KEY is None:
        raise ValueError("DOCUMENT_ENCRYPTION_KEY is required for AES-256-GCM document encryption.")

    active_version = app_settings.DOCUMENT_ENCRYPTION_KEY_VERSION
    active_key = decode_aes_gcm_key(app_settings.DOCUMENT_ENCRYPTION_KEY.get_secret_value())
    all_keys: dict[str, bytes] = {}
    if app_settings.DOCUMENT_LEGACY_ENCRYPTION_KEYS is not None:
        all_keys.update(
            _parse_legacy_encryption_keys_json(
                app_settings.DOCUMENT_LEGACY_ENCRYPTION_KEYS.get_secret_value()
            )
        )
    all_keys[active_version] = active_key
    return active_version, active_key, all_keys


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()


settings = get_settings()
