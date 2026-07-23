"""Outbound adapters for non-database capabilities."""

from .openai_embeddings import (
    BoundedEmbeddingCache,
    OpenAICompatibleEmbeddingProvider,
    OpenAIEmbeddingSettings,
)
from .openai_summaries import (
    SUMMARY_PROMPT_VERSION,
    OpenAICompatibleSummaryProvider,
    OpenAISummarySettings,
)

__all__ = [
    "BoundedEmbeddingCache",
    "OpenAICompatibleEmbeddingProvider",
    "OpenAICompatibleSummaryProvider",
    "OpenAIEmbeddingSettings",
    "OpenAISummarySettings",
    "SUMMARY_PROMPT_VERSION",
]
