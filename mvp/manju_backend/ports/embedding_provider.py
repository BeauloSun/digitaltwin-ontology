"""Storage-neutral capability for generating text embeddings.

The application and projection workers depend only on this Port.  HTTP payloads,
provider credentials, and vendor-specific response shapes remain in an outbound
adapter.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from .types import require_non_empty_string


class EmbeddingProviderUnavailable(RuntimeError):
    """The configured provider could not serve a valid embedding request."""


@dataclass(frozen=True, slots=True)
class EmbeddingRequest:
    texts: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.texts, tuple) or not self.texts:
            raise ValueError("texts must be a non-empty tuple")
        for text in self.texts:
            require_non_empty_string(text, "texts item")


@dataclass(frozen=True, slots=True)
class EmbeddingResult:
    model_version: str
    embeddings: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        require_non_empty_string(self.model_version, "model_version")
        if not isinstance(self.embeddings, tuple) or not self.embeddings:
            raise ValueError("embeddings must be a non-empty tuple")
        dimensions: int | None = None
        for embedding in self.embeddings:
            if not isinstance(embedding, tuple) or not embedding:
                raise ValueError("each embedding must be a non-empty tuple")
            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in embedding
            ):
                raise ValueError("embedding values must be finite numbers")
            if dimensions is None:
                dimensions = len(embedding)
            elif len(embedding) != dimensions:
                raise ValueError("all embeddings must use the same dimensions")


class EmbeddingProvider(Protocol):
    """Generate embeddings without exposing the provider transport."""

    async def embed(self, request: EmbeddingRequest) -> EmbeddingResult: ...
