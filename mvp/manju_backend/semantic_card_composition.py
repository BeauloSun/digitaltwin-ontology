"""Composition root for Semantic Card generation and Neo4j projection."""

from __future__ import annotations

import math
import os
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from manju_backend.adapters import (
    SUMMARY_PROMPT_VERSION,
    OpenAICompatibleSummaryProvider,
    OpenAISummarySettings,
)
from manju_backend.embedding_configuration import (
    load_embedding_runtime_settings,
    resolve_resource_search_vector_dimensions,
)
from manju_backend.semantic_card_worker import (
    SemanticCardGenerationWorker,
    SemanticCardProjectionWorker,
    SummaryLengthPolicy,
)
from manju_backend.summary_configuration import (
    load_summary_runtime_settings,
    metered_summary_provider,
)
from manju_database.config import (
    DatabaseConfigError,
    Neo4jSettings,
    PostgresqlSettings,
    load_neo4j_settings,
    load_postgresql_settings,
)
from manju_database.neo4j import (
    Neo4jResourceProjectionWriter,
    Neo4jRuntime,
    Neo4jSchemaManager,
)
from manju_database.postgresql import (
    PostgresqlRuntime,
    PostgresqlSchemaManager,
    PostgresqlSemanticCardStore,
)

_DATABASE_CONFIG = "MANJU_DATABASE_CONFIG"
_GENERATOR_CONSUMER = "MANJU_SEMANTIC_CARD_GENERATOR_CONSUMER"
_GENERATOR_BATCH_SIZE = "MANJU_SEMANTIC_CARD_GENERATOR_BATCH_SIZE"
_GENERATOR_LEASE_SECONDS = "MANJU_SEMANTIC_CARD_GENERATOR_LEASE_SECONDS"
_GENERATOR_RETRY_BASE = "MANJU_SEMANTIC_CARD_GENERATOR_RETRY_BASE_SECONDS"
_GENERATOR_RETRY_MAX = "MANJU_SEMANTIC_CARD_GENERATOR_RETRY_MAX_SECONDS"
_GENERATOR_ENSURE_LIMIT = "MANJU_SEMANTIC_CARD_GENERATOR_ENSURE_LIMIT"
_SUMMARY_TARGET_LENGTH = "MANJU_SEMANTIC_CARD_SUMMARY_TARGET_LENGTH"
_SUMMARY_LENGTH_POLICY = "MANJU_SEMANTIC_CARD_SUMMARY_LENGTH_POLICY"
_PROJECTOR_CONSUMER = "MANJU_SEMANTIC_CARD_PROJECTOR_CONSUMER"
_PROJECTOR_BATCH_SIZE = "MANJU_SEMANTIC_CARD_PROJECTOR_BATCH_SIZE"
_PROJECTOR_LEASE_SECONDS = "MANJU_SEMANTIC_CARD_PROJECTOR_LEASE_SECONDS"
_PROJECTOR_RETRY_BASE = "MANJU_SEMANTIC_CARD_PROJECTOR_RETRY_BASE_SECONDS"
_PROJECTOR_RETRY_MAX = "MANJU_SEMANTIC_CARD_PROJECTOR_RETRY_MAX_SECONDS"
_POLL_INTERVAL = "MANJU_SEMANTIC_CARD_POLL_INTERVAL_SECONDS"


@dataclass(frozen=True, slots=True)
class SemanticCardCompositionSettings:
    database_config_path: Path
    postgresql: PostgresqlSettings
    neo4j: Neo4jSettings
    summary: OpenAISummarySettings
    vector_dimensions: int
    generator_consumer: str = "semantic-card-generator"
    generator_batch_size: int = 8
    generator_lease_seconds: int = 240
    generator_retry_base_seconds: int = 5
    generator_retry_max_seconds: int = 3_600
    generator_ensure_limit: int = 100
    summary_target_length: int = 100
    summary_length_policy: SummaryLengthPolicy = SummaryLengthPolicy.AUTO
    projector_consumer: str = "neo4j-semantic-card-projector"
    projector_batch_size: int = 100
    projector_lease_seconds: int = 60
    projector_retry_base_seconds: int = 5
    projector_retry_max_seconds: int = 900
    poll_interval_seconds: float = 1.0


@dataclass(frozen=True, slots=True)
class SemanticCardWorkers:
    generator: SemanticCardGenerationWorker
    projector: SemanticCardProjectionWorker


type PostgresqlRuntimeFactory = Callable[[PostgresqlSettings], PostgresqlRuntime]
type Neo4jRuntimeFactory = Callable[[Neo4jSettings], Neo4jRuntime]
type SummaryProviderFactory = Callable[[OpenAISummarySettings], OpenAICompatibleSummaryProvider]


def load_semantic_card_settings(
    *,
    environ: Mapping[str, str] | None = None,
) -> SemanticCardCompositionSettings:
    environment = os.environ if environ is None else environ
    config_path = _required_path(environment, _DATABASE_CONFIG)
    summary_runtime = load_summary_runtime_settings(
        environ=environment,
        required=True,
    )
    if summary_runtime.provider is None:
        raise DatabaseConfigError("Summary provider is required")
    summary = summary_runtime.provider
    embedding_runtime = load_embedding_runtime_settings(environ=environment)

    generator_retry_base = _integer(
        environment,
        _GENERATOR_RETRY_BASE,
        default=5,
        minimum=1,
        maximum=86_400,
    )
    generator_retry_max = _integer(
        environment,
        _GENERATOR_RETRY_MAX,
        default=3_600,
        minimum=1,
        maximum=86_400,
    )
    if generator_retry_max < generator_retry_base:
        raise DatabaseConfigError(
            f"{_GENERATOR_RETRY_MAX} must be at least {_GENERATOR_RETRY_BASE}"
        )
    projector_retry_base = _integer(
        environment,
        _PROJECTOR_RETRY_BASE,
        default=5,
        minimum=1,
        maximum=86_400,
    )
    projector_retry_max = _integer(
        environment,
        _PROJECTOR_RETRY_MAX,
        default=900,
        minimum=1,
        maximum=86_400,
    )
    if projector_retry_max < projector_retry_base:
        raise DatabaseConfigError(
            f"{_PROJECTOR_RETRY_MAX} must be at least {_PROJECTOR_RETRY_BASE}"
        )

    minimum_lease = math.ceil(
        summary.max_attempts * summary.timeout_seconds
        + max(0, summary.max_attempts - 1) * summary.retry_max_seconds
    )
    if minimum_lease > 3_600:
        raise DatabaseConfigError(
            "configured Summary timeout/retry budget exceeds the maximum "
            f"{_GENERATOR_LEASE_SECONDS} of 3600 seconds"
        )
    generator_lease = _integer(
        environment,
        _GENERATOR_LEASE_SECONDS,
        default=max(240, minimum_lease),
        minimum=1,
        maximum=3_600,
    )
    if generator_lease < minimum_lease:
        raise DatabaseConfigError(
            f"{_GENERATOR_LEASE_SECONDS} must be at least {minimum_lease} for "
            "the configured Summary timeout/retry budget"
        )

    try:
        length_policy = SummaryLengthPolicy(
            _string(
                environment,
                _SUMMARY_LENGTH_POLICY,
                default=SummaryLengthPolicy.AUTO.value,
            )
        )
    except ValueError as error:
        allowed = ", ".join(item.value for item in SummaryLengthPolicy)
        raise DatabaseConfigError(f"{_SUMMARY_LENGTH_POLICY} must be one of: {allowed}") from error

    return SemanticCardCompositionSettings(
        database_config_path=config_path,
        postgresql=load_postgresql_settings(
            config_path,
            role="semantic_card_store",
            environ=environment,
        ),
        neo4j=load_neo4j_settings(
            config_path,
            role="resource_search",
            environ=environment,
        ),
        summary=summary,
        vector_dimensions=resolve_resource_search_vector_dimensions(
            environ=environment,
            embedding=embedding_runtime.provider,
        ),
        generator_consumer=_string(
            environment,
            _GENERATOR_CONSUMER,
            default="semantic-card-generator",
        ),
        generator_batch_size=_integer(
            environment,
            _GENERATOR_BATCH_SIZE,
            default=8,
            minimum=1,
            maximum=500,
        ),
        generator_lease_seconds=generator_lease,
        generator_retry_base_seconds=generator_retry_base,
        generator_retry_max_seconds=generator_retry_max,
        generator_ensure_limit=_integer(
            environment,
            _GENERATOR_ENSURE_LIMIT,
            default=100,
            minimum=1,
            maximum=500,
        ),
        summary_target_length=_integer(
            environment,
            _SUMMARY_TARGET_LENGTH,
            default=100,
            minimum=1,
            maximum=500,
        ),
        summary_length_policy=length_policy,
        projector_consumer=_string(
            environment,
            _PROJECTOR_CONSUMER,
            default="neo4j-semantic-card-projector",
        ),
        projector_batch_size=_integer(
            environment,
            _PROJECTOR_BATCH_SIZE,
            default=100,
            minimum=1,
            maximum=500,
        ),
        projector_lease_seconds=_integer(
            environment,
            _PROJECTOR_LEASE_SECONDS,
            default=60,
            minimum=1,
            maximum=3_600,
        ),
        projector_retry_base_seconds=projector_retry_base,
        projector_retry_max_seconds=projector_retry_max,
        poll_interval_seconds=_number(
            environment,
            _POLL_INTERVAL,
            default=1.0,
            minimum=0.05,
            maximum=60.0,
        ),
    )


@asynccontextmanager
async def open_semantic_card_workers(
    settings: SemanticCardCompositionSettings,
    *,
    postgresql_runtime_factory: PostgresqlRuntimeFactory = PostgresqlRuntime,
    neo4j_runtime_factory: Neo4jRuntimeFactory = Neo4jRuntime,
    summary_provider_factory: SummaryProviderFactory = metered_summary_provider,
) -> AsyncIterator[SemanticCardWorkers]:
    if not isinstance(settings, SemanticCardCompositionSettings):
        raise ValueError("settings must be SemanticCardCompositionSettings")

    async with AsyncExitStack() as stack:
        postgresql = postgresql_runtime_factory(settings.postgresql)
        await stack.enter_async_context(postgresql)
        await postgresql.health()
        await PostgresqlSchemaManager(postgresql).verify()

        neo4j = neo4j_runtime_factory(settings.neo4j)
        await stack.enter_async_context(neo4j)
        await neo4j.health()
        await Neo4jSchemaManager(
            neo4j,
            vector_dimensions=settings.vector_dimensions,
        ).verify()

        provider = summary_provider_factory(settings.summary)
        await stack.enter_async_context(provider)
        store = PostgresqlSemanticCardStore(postgresql)
        yield SemanticCardWorkers(
            generator=SemanticCardGenerationWorker(
                store=store,
                provider=provider,
                model_version=settings.summary.model,
                prompt_version=SUMMARY_PROMPT_VERSION,
                consumer=settings.generator_consumer,
                batch_size=settings.generator_batch_size,
                lease_seconds=settings.generator_lease_seconds,
                target_length=settings.summary_target_length,
                length_policy=settings.summary_length_policy,
                retry_base_seconds=settings.generator_retry_base_seconds,
                retry_max_seconds=settings.generator_retry_max_seconds,
                ensure_limit=settings.generator_ensure_limit,
            ),
            projector=SemanticCardProjectionWorker(
                store=store,
                projection_writer=Neo4jResourceProjectionWriter(neo4j),
                consumer=settings.projector_consumer,
                batch_size=settings.projector_batch_size,
                lease_seconds=settings.projector_lease_seconds,
                retry_base_seconds=settings.projector_retry_base_seconds,
                retry_max_seconds=settings.projector_retry_max_seconds,
            ),
        )


def _required_path(environment: Mapping[str, str], name: str) -> Path:
    value = environment.get(name)
    if value is None or not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} is required")
    return Path(value.strip()).expanduser()


def _string(environment: Mapping[str, str], name: str, *, default: str) -> str:
    value = environment.get(name, default)
    if not isinstance(value, str) or not value.strip():
        raise DatabaseConfigError(f"environment variable {name!r} must not be blank")
    return value.strip()


def _integer(
    environment: Mapping[str, str],
    name: str,
    *,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError) as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be an integer") from error
    if not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value


def _number(
    environment: Mapping[str, str],
    name: str,
    *,
    default: float,
    minimum: float,
    maximum: float,
) -> float:
    raw = environment.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except (TypeError, ValueError) as error:
        raise DatabaseConfigError(f"environment variable {name!r} must be a number") from error
    if not math.isfinite(value) or not minimum <= value <= maximum:
        raise DatabaseConfigError(
            f"environment variable {name!r} must be between {minimum} and {maximum}"
        )
    return value
