"""Provider-independent LLM abstraction for grounded NyayaAI generation."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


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
        model_name: str = "gemini-2.5-flash",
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
            err_msg = str(exc)
            if self._api_key and self._api_key in err_msg:
                err_msg = err_msg.replace(self._api_key, "[REDACTED]")
            raise LLMGenerationError(
                f"Gemini generation failed ({type(exc).__name__}): {err_msg}"
            ) from exc

        raw_content = getattr(response, "content", response)
        text = raw_content if isinstance(raw_content, str) else str(raw_content)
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
            model_name=model_name or "gemini-2.5-flash",
            api_key=api_key,
            temperature=temperature,
        )
    raise ValueError(
        f"Unsupported LLM provider '{provider}'. Supported providers: ['gemini']."
    )

