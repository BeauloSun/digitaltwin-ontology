"""Environment-only configuration for the provider-neutral embedding capability."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from manju_backend.adapters import (
    OpenAICompatibleEmbeddingProvider,
    OpenAIEmbeddingSettings,
    usage_meter_from_environment,
)
from manju_database.config import DatabaseConfigError

_ENDPOINT = "MANJU_EMBEDDING_ENDPOINT"
_API_KEY = "MANJU_EMBEDDING_API_KEY"
_MODEL = "MANJU_EMBEDDING_MODEL"
_DIMENSIONS = "MANJU_EMBEDDING_DIMENSIONS"
_TIMEOUT = "MANJU_EMBEDDING_TIMEOUT_SECONDS"
_BATCH_SIZE = "MANJU_EMBEDDING_BATCH_SIZE"
_QUERY_CACHE_SIZE = "MANJU_QUERY_EMBEDDING_CACHE_SIZE"
_RESOURCE_SEARCH_VECTOR_DIMENSIONS = "MANJU_RESOURCE_SEARCH_VECTOR_DIMENSIONS"
_DEFAULT_RESOURCE_SEARCH_VECTOR_DIMENSIONS = 3


@dataclass(frozen=True, slots=True)
class EmbeddingRuntimeSettings:
    provider: OpenAIEmbeddingSettings | None
    query_cache_size: int = 256


def load_embedding_runtime_settings(
    *,
    environ: Mapping[str, str] | None = None,
    required: bool = False,
) -> EmbeddingRuntimeSettings:
    environment = os.environ if environ is None else environ
    endpoint = _optional_string(environment, _ENDPOINT)
    model = _optional_string(environment, _MODEL)
    raw_dimensions = _optional_string(environment, _DIMENSIONS)
    configured = (endpoint is not None, model is not None, raw_dimensions is not None)
    if not any(configured):
        if required:
            raise DatabaseConfigError(
                f"{_ENDPOINT}, {_MODEL}, and {_DIMENSIONS} are required"
            )
        return EmbeddingRuntimeSettings(
            provider=None,
            query_cache_size=_integer(environment, _QUERY_CACHE_SIZE, 256, 1, 10_000),
        )
    if not all(configured):
        raise DatabaseConfigError(
            f"{_ENDPOINT}, {_MODEL}, and {_DIMENSIONS} must be configured together"
        )

    try:
        provider = OpenAIEmbeddingSettings(
            endpoint=endpoint or "",
            api_key=_optional_string(environment, _API_KEY),
            model=model or "",
            dimensions=_integer(environment, _DIMENSIONS, 0, 1, 4_096),
            timeout_seconds=_number(environment, _TIMEOUT, 10.0, 0.05, 300.0),
            batch_size=_integer(environment, _BATCH_SIZE, 64, 1, 500),
        )
    except ValueError as error:
        raise DatabaseConfigError(f"invalid embedding configuration: {error}") from error
    return EmbeddingRuntimeSettings(
        provider=provider,
        query_cache_size=_integer(environment, _QUERY_CACHE_SIZE, 256, 1, 10_000),
    )


def resolve_resource_search_vector_dimensions(
    *,
    environ: Mapping[str, str],
    embedding: OpenAIEmbeddingSettings | None,
) -> int:
    """Resolve one vector dimension value shared by every composed process."""

    dimensions = _integer(
        environ,
        _RESOURCE_SEARCH_VECTOR_DIMENSIONS,
        (
            embedding.dimensions
            if embedding is not None
            else _DEFAULT_RESOURCE_SEARCH_VECTOR_DIMENSIONS
        ),
        1,
        4_096,
    )
    if embedding is not None and dimensions != embedding.dimensions:
        raise DatabaseConfigError(
            f"{_RESOURCE_SEARCH_VECTOR_DIMENSIONS} must match "
            "MANJU_EMBEDDING_DIMENSIONS"
        )
    return dimensions


def metered_embedding_provider(
    settings: OpenAIEmbeddingSettings,
) -> OpenAICompatibleEmbeddingProvider:
    """Build the configured provider with the AI usage ledger attached, if any.

    This is the default factory for every composition root, so the API process
    and the projection worker meter the same way without either of them owning
    the decision.
    """

    return OpenAICompatibleEmbeddingProvider(
        settings,
        usage_meter=usage_meter_from_environment(),
    )


def _optional_string(environment: Mapping[str, str], name: str) -> str | None:
    value = environment.get(name)
    if value is None:
        return None
    if not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} must not be blank")
    return value.strip()


def _integer(
    environment: Mapping[str, str],
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be an integer") from error
    if not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value


def _number(
    environment: Mapping[str, str],
    name: str,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be a number") from error
    if not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value
