"""Grounded legal generation and provider-independent LLM abstractions."""

from app.rag.generation.answer_generator import (
    LegalAnswerGenerator,
    format_document_context,
)
from app.rag.generation.grounded_orchestrator import (
    CitationValidationResult,
    GroundedAnswerResponse,
    GroundedClaim,
    GroundedLegalAnswerOrchestrator,
    LEGAL_DISCLAIMER,
    VerifiedSourceBlock,
)
from app.rag.generation.llm_provider import (
    GeminiLLMProvider,
    LLMGenerationError,
    LLMProvider,
    LLMResponse,
    create_llm_provider,
)

__all__ = [
    "CitationValidationResult",
    "GeminiLLMProvider",
    "GroundedAnswerResponse",
    "GroundedClaim",
    "GroundedLegalAnswerOrchestrator",
    "LEGAL_DISCLAIMER",
    "LLMGenerationError",
    "LLMProvider",
    "LLMResponse",
    "LegalAnswerGenerator",
    "VerifiedSourceBlock",
    "create_llm_provider",
    "format_document_context",
]

