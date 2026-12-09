"""Provider-independent LLM abstraction for grounded NyayaAI generation."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

_GOOGLE_KEY_RE = re.compile(r"AIza[0-9A-Za-z_\-]{12,}")
_BEARER_TOKEN_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")
_KV_SECRET_RE = re.compile(r"(?i)\b(x-goog-api-key|authorization|api[_-]?key|access_token|secret|token|key)\s*([:=])\s*([^\s,;'\"&}]+)")
_PROMPT_MARKER_RE = re.compile(r"(?is)\b(?:LEGAL CONTEXT|USER QUESTION|SYSTEM PROMPT)\s*:.*")


def sanitize_error_text(raw: str, *, extra_secret: str | None = None, max_len: int = 300) -> str:
    """Redact API keys, auth headers, and prompt content from diagnostic messages."""
    text = str(raw or "")
    for secret in (extra_secret, os.getenv("GOOGLE_API_KEY")):
        if secret and secret in text:
            text = text.replace(secret, "[REDACTED]")
    text = _PROMPT_MARKER_RE.sub("[PROMPT_OMITTED]", text)
    text = _GOOGLE_KEY_RE.sub("[REDACTED_KEY]", text)
    text = _BEARER_TOKEN_RE.sub("Bearer [REDACTED]", text)
    text = _KV_SECRET_RE.sub(r"\1\2[REDACTED]", text)
    text = " ".join(text.split())
    if len(text) > max_len:
        text = text[: max_len - 3].rstrip() + "..."
    return text


def _extract_text_from_block(block: Any) -> str:
    """Extract readable text from a single provider content block without serializing metadata."""
    if block is None:
        return ""
    if isinstance(block, str):
        return block.strip()
    if isinstance(block, dict):
        block_type = str(block.get("type") or "").strip().lower()
        if block_type not in ("", "text", "output_text"):
            return ""
        text_val = block.get("text")
        return text_val.strip() if isinstance(text_val, str) else ""
    block_type_attr = getattr(block, "type", None)
    if block_type_attr is not None and str(block_type_attr).strip().lower() not in ("", "text", "output_text"):
        return ""
    text_attr = getattr(block, "text", None)
    return text_attr.strip() if isinstance(text_attr, str) else ""


def normalize_llm_content(raw_content: Any) -> str:
    """Normalize plain string or structured block-list LLM content into plain text."""
    if raw_content is None:
        return ""
    if isinstance(raw_content, str):
        return raw_content.strip()
    if isinstance(raw_content, (list, tuple)):
        parts = [_extract_text_from_block(item) for item in raw_content]
        cleaned = [p for p in parts if p]
        return "\n\n".join(cleaned)
    if isinstance(raw_content, dict):
        return _extract_text_from_block(raw_content)
    extracted = _extract_text_from_block(raw_content)
    if extracted:
        return extracted
    return ""


class LLMGenerationError(RuntimeError):
    """Raised when the configured LLM provider fails to produce a valid response."""


@dataclass(frozen=True)
class LLMResponse:
    """Normalized response returned by any LLMProvider implementation."""

    content: str
    provider: str
    model_name: str
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class LLMProvider(Protocol):
    """Provider-independent contract for text generation."""

    provider: str
    model_name: str

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
    ) -> LLMResponse:
        """Generate a completion from explicit system and user prompts."""


class GeminiLLMProvider:
    """Google Gemini adapter behind the provider-independent LLMProvider interface."""

    def __init__(
        self,
        *,
        model_name: str = "gemini-3.8-flash",
        api_key: str | None = None,
        temperature: float = 0.1,
    ) -> None:
        resolved_key = api_key or os.getenv("GOOGLE_API_KEY")
        if not resolved_key:
            from dotenv import load_dotenv

            load_dotenv()
            resolved_key = os.getenv("GOOGLE_API_KEY")

        if not resolved_key:
            raise ValueError("GOOGLE_API_KEY is not configured.")
        if not isinstance(model_name, str) or not model_name.strip():
            raise ValueError("Gemini model_name must be a non-empty string.")

        self.provider = "gemini"
        self.model_name = model_name.strip()
        self.default_temperature = float(temperature)
        self._api_key = resolved_key
        self._clients_by_temp: dict[float, Any] = {}

    def _get_client(self, temperature: float) -> Any:
        cached = self._clients_by_temp.get(temperature)
        if cached is not None:
            return cached

        from langchain_google_genai import ChatGoogleGenerativeAI

        client = ChatGoogleGenerativeAI(
            model=self.model_name,
            google_api_key=self._api_key,
            temperature=temperature,
        )
        self._clients_by_temp[temperature] = client
        return client

    def generate(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float | None = None,
    ) -> LLMResponse:
        """Invoke Gemini safely and wrap provider exceptions cleanly."""
        if not isinstance(user_prompt, str) or not user_prompt.strip():
            raise ValueError("user_prompt must be a non-empty string.")

        effective_temp = (
            self.default_temperature if temperature is None else float(temperature)
        )
        try:
            from langchain_core.messages import HumanMessage, SystemMessage

            client = self._get_client(effective_temp)
            messages: list[Any] = []
            if system_prompt.strip():
                messages.append(SystemMessage(content=system_prompt))
            messages.append(HumanMessage(content=user_prompt))
            response = client.invoke(messages)
        except Exception as exc:  # noqa: BLE001
            err_msg = sanitize_error_text(str(exc), extra_secret=self._api_key)
            raise LLMGenerationError(
                f"Gemini generation failed ({type(exc).__name__}): {err_msg}"
            ) from exc

        raw_content = getattr(response, "content", response)
        text = normalize_llm_content(raw_content)
        if not text:
            raise LLMGenerationError(
                "Gemini returned an empty or non-textual response without readable text content."
            )
        response_meta = getattr(response, "response_metadata", None)
        usage_meta = getattr(response, "usage_metadata", None)
        metadata: dict[str, Any] = {}
        if isinstance(response_meta, dict):
            metadata["response_metadata"] = dict(response_meta)
        if isinstance(usage_meta, dict):
            metadata["usage_metadata"] = dict(usage_meta)

        return LLMResponse(
            content=text.strip(),
            provider=self.provider,
            model_name=self.model_name,
            raw_metadata=metadata,
        )


def create_llm_provider(
    provider: str = "gemini",
    *,
    model_name: str | None = None,
    api_key: str | None = None,
    temperature: float = 0.1,
) -> LLMProvider:
    """Factory returning a provider-independent LLMProvider instance."""
    normalized = (provider or "").strip().lower()
    if normalized in ("gemini", "google"):
        return GeminiLLMProvider(
            model_name=model_name or "gemini-3.8-flash",
            api_key=api_key,
            temperature=temperature,
        )
    raise ValueError(
        f"Unsupported LLM provider '{provider}'. Supported providers: ['gemini']."
    )

