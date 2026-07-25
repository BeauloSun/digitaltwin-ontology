"""Configuration-driven composition for the independent semantic projector."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from manju_backend.adapters import OpenAICompatibleEmbeddingProvider, OpenAIEmbeddingSettings
from manju_backend.embedding_configuration import (
    load_embedding_runtime_settings,
    metered_embedding_provider,
    resolve_resource_search_vector_dimensions,
)
from manju_backend.semantic_projection_worker import SemanticProjectionWorker
from manju_database.config import DatabaseConfigError, Neo4jSettings, load_neo4j_settings
from manju_database.neo4j import (
    Neo4jResourceProjectionWriter,
    Neo4jRuntime,
    Neo4jSchemaManager,
    Neo4jSemanticProjectionSource,
)

_DATABASE_CONFIG = "MANJU_DATABASE_CONFIG"
_BATCH_SIZE = "MANJU_SEMANTIC_PROJECTOR_BATCH_SIZE"
_LEASE_SECONDS = "MANJU_SEMANTIC_PROJECTOR_LEASE_SECONDS"
_RETRY_BASE_SECONDS = "MANJU_SEMANTIC_PROJECTOR_RETRY_BASE_SECONDS"
_RETRY_MAX_SECONDS = "MANJU_SEMANTIC_PROJECTOR_RETRY_MAX_SECONDS"
_POLL_INTERVAL = "MANJU_SEMANTIC_PROJECTOR_POLL_INTERVAL_SECONDS"


@dataclass(frozen=True, slots=True)
class SemanticProjectionCompositionSettings:
    database_config_path: Path
    neo4j: Neo4jSettings
    embedding: OpenAIEmbeddingSettings
    vector_dimensions: int
    batch_size: int
    lease_seconds: int = 60
    retry_base_seconds: int = 5
    retry_max_seconds: int = 900
    poll_interval_seconds: float = 1.0


type Neo4jRuntimeFactory = Callable[[Neo4jSettings], Neo4jRuntime]
type EmbeddingProviderFactory = Callable[
    [OpenAIEmbeddingSettings], OpenAICompatibleEmbeddingProvider
]


def load_semantic_projection_settings(
    *,
    environ: Mapping[str, str] | None = None,
) -> SemanticProjectionCompositionSettings:
    environment = os.environ if environ is None else environ
    raw_path = environment.get(_DATABASE_CONFIG)
    if raw_path is None or not raw_path.strip():
        raise DatabaseConfigError(f"environment variable {_DATABASE_CONFIG!r} is required")
    embedding_runtime = load_embedding_runtime_settings(environ=environment, required=True)
    if embedding_runtime.provider is None:  # defensive narrowing for type checkers
        raise DatabaseConfigError("embedding provider is required")
    embedding = embedding_runtime.provider
    batch_size = _integer(
        environment,
        _BATCH_SIZE,
        default=embedding.batch_size,
        minimum=1,
        maximum=embedding.batch_size,
    )
    retry_base = _integer(environment, _RETRY_BASE_SECONDS, 5, 1, 86_400)
    retry_max = _integer(environment, _RETRY_MAX_SECONDS, 900, 1, 86_400)
    if retry_max < retry_base:
        raise DatabaseConfigError(f"{_RETRY_MAX_SECONDS} must be at least {_RETRY_BASE_SECONDS}")
    config_path = Path(raw_path.strip()).expanduser()
    return SemanticProjectionCompositionSettings(
        database_config_path=config_path,
        neo4j=load_neo4j_settings(
            config_path,
            role="resource_search",
            environ=environment,
        ),
        embedding=embedding,
        vector_dimensions=resolve_resource_search_vector_dimensions(
            environ=environment,
            embedding=embedding,
        ),
        batch_size=batch_size,
        lease_seconds=_integer(environment, _LEASE_SECONDS, 60, 1, 3_600),
        retry_base_seconds=retry_base,
        retry_max_seconds=retry_max,
        poll_interval_seconds=_number(environment, _POLL_INTERVAL, 1.0, 0.05, 60.0),
    )


@asynccontextmanager
async def open_semantic_projection_worker(
    settings: SemanticProjectionCompositionSettings,
    *,
    neo4j_runtime_factory: Neo4jRuntimeFactory = Neo4jRuntime,
    embedding_provider_factory: EmbeddingProviderFactory = metered_embedding_provider,
) -> AsyncIterator[SemanticProjectionWorker]:
    if not isinstance(settings, SemanticProjectionCompositionSettings):
        raise ValueError("settings must be SemanticProjectionCompositionSettings")
    async with AsyncExitStack() as stack:
        neo4j = neo4j_runtime_factory(settings.neo4j)
        await stack.enter_async_context(neo4j)
        await neo4j.health()
        await Neo4jSchemaManager(
            neo4j,
            vector_dimensions=settings.vector_dimensions,
        ).verify()

        provider = embedding_provider_factory(settings.embedding)
        await stack.enter_async_context(provider)
        yield SemanticProjectionWorker(
            source=Neo4jSemanticProjectionSource(neo4j),
            provider=provider,
            projection_writer=Neo4jResourceProjectionWriter(neo4j),
            model_version=settings.embedding.model,
            batch_size=settings.batch_size,
            lease_seconds=settings.lease_seconds,
            retry_base_seconds=settings.retry_base_seconds,
            retry_max_seconds=settings.retry_max_seconds,
        )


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
