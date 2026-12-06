"""Production Legal-Aware Chunker v2 package (Stage 1 offline pipeline)."""

from .constitution_chunker_v2 import (
    ConstitutionChunkerV2,
    validate_article_zero_text_loss,
)
from .models import (
    AmendmentNote,
    ChunkingReport,
    ClauseNode,
    LegalChunkV2,
    ReconstructedArticle,
    SourceSpan,
)

__all__ = [
    "AmendmentNote",
    "ChunkingReport",
    "ClauseNode",
    "ConstitutionChunkerV2",
    "LegalChunkV2",
    "ReconstructedArticle",
    "SourceSpan",
    "validate_article_zero_text_loss",
]

