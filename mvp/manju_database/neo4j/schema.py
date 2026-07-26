"""Explicit Neo4j schema v2 for Resource identity, Search, and Connections."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from manju_database.neo4j.runtime import Neo4jRuntime

SCHEMA_VERSION: Final = 2

RESOURCE_ID_CONSTRAINT: Final = "resource_resource_id_unique"
_LEGACY_RESOURCE_ID_CONSTRAINT: Final = "searchable_resource_resource_id_unique"
RESOURCE_FULLTEXT_INDEX: Final = "resource_search_fulltext"
RESOURCE_VECTOR_INDEX: Final = "resource_search_embedding"

_FILTER_PROPERTIES: Final = (
    "resource_type",
    "status",
    "embedding_model",
)
_EXPECTED_CONSTRAINT_NAMES: Final = frozenset({RESOURCE_ID_CONSTRAINT})
_EXPECTED_INDEX_NAMES: Final = frozenset({RESOURCE_FULLTEXT_INDEX, RESOURCE_VECTOR_INDEX})

_CREATE_RESOURCE_ID_CONSTRAINT = f"""
CYPHER 25
CREATE CONSTRAINT {RESOURCE_ID_CONSTRAINT} IF NOT EXISTS
FOR (resource:Resource)
REQUIRE resource.resource_id IS UNIQUE
"""

_LABEL_EXISTING_RESOURCES = """
CYPHER 25
MATCH (resource:SearchableResource)
SET resource:Resource
RETURN count(resource) AS migrated_count
"""

_LABEL_EXISTING_DOMAINS = """
CYPHER 25
MATCH (resource:Resource)
WHERE resource.resource_type IN ['entity', 'project', 'topic']
SET resource:Domain
RETURN count(resource) AS migrated_count
"""

_DROP_LEGACY_RESOURCE_ID_CONSTRAINT = (
    f"DROP CONSTRAINT {_LEGACY_RESOURCE_ID_CONSTRAINT} IF EXISTS"
)

_CREATE_RESOURCE_FULLTEXT_INDEX = f"""
CYPHER 25
CREATE FULLTEXT INDEX {RESOURCE_FULLTEXT_INDEX} IF NOT EXISTS
FOR (resource:SearchableResource)
ON EACH [resource.search_text]
"""

_SHOW_CONSTRAINTS = """
SHOW CONSTRAINTS
YIELD name, type, entityType, labelsOrTypes, properties
RETURN name, type, entityType, labelsOrTypes, properties
ORDER BY name
"""

_SHOW_INDEXES = """
SHOW INDEXES
YIELD name, type, entityType, labelsOrTypes, properties,
      state, populationPercent, indexProvider, options
RETURN name, type, entityType, labelsOrTypes, properties,
       state, populationPercent, indexProvider, options
ORDER BY name
"""

_AWAIT_INDEXES = "CALL db.awaitIndexes($timeout_seconds)"

_DROP_RESOURCE_VECTOR_INDEX = f"DROP INDEX {RESOURCE_VECTOR_INDEX} IF EXISTS"

_CLEAR_RESOURCE_EMBEDDINGS = """
CYPHER 25
MATCH (resource:SearchableResource)
WHERE resource.embedding IS NOT NULL
   OR resource.embedding_model IS NOT NULL
   OR resource.embedding_source_version IS NOT NULL
   OR resource.embedding_content_hash IS NOT NULL
   OR resource.embedding_projection_generation IS NOT NULL
   OR resource.embedding_claim_token IS NOT NULL
   OR resource.embedding_claim_model IS NOT NULL
   OR resource.embedding_lease_until IS NOT NULL
   OR resource.embedding_retry_after IS NOT NULL
   OR resource.embedding_attempt_count IS NOT NULL
   OR resource.embedding_error_reason IS NOT NULL
   OR resource.embedding_error_model IS NOT NULL
REMOVE resource.embedding,
       resource.embedding_model,
       resource.embedding_source_version,
       resource.embedding_content_hash,
       resource.embedding_projection_generation,
       resource.embedding_claim_token,
       resource.embedding_claim_model,
       resource.embedding_lease_until,
       resource.embedding_retry_after,
       resource.embedding_attempt_count,
       resource.embedding_error_reason,
       resource.embedding_error_model
RETURN count(resource) AS cleared_count
"""


class Neo4jSchemaError(RuntimeError):
    """Raised when the installed graph schema cannot serve its Ports safely."""


@dataclass(frozen=True, slots=True)
class Neo4jSchemaObject:
    """Vendor-neutral-enough snapshot of one relevant Neo4j schema object."""

    name: str
    object_type: str
    entity_type: str
    labels_or_types: tuple[str, ...]
    properties: tuple[str, ...]
    state: str | None = None
    population_percent: float | None = None
    provider: str | None = None


@dataclass(frozen=True, slots=True)
class Neo4jSchemaInspection:
    """Inspection result with drift and readiness separated explicitly."""

    schema_version: int
    constraints: tuple[Neo4jSchemaObject, ...]
    indexes: tuple[Neo4jSchemaObject, ...]
    missing_objects: tuple[str, ...]
    mismatched_objects: tuple[str, ...]
    offline_indexes: tuple[str, ...]

    @property
    def ready(self) -> bool:
        return not (self.missing_objects or self.mismatched_objects or self.offline_indexes)


class Neo4jSchemaManager:
    """Install and verify the exact rebuildable-projection schema.

    Migrations are deliberately separate from adapter construction.  API and Worker
    processes can inspect or verify schema at startup without receiving privileges to
    alter it, while a deployment migration job can call :meth:`migrate` explicitly.
    """

    def __init__(self, runtime: Neo4jRuntime, *, vector_dimensions: int) -> None:
        if (
            isinstance(vector_dimensions, bool)
            or not isinstance(vector_dimensions, int)
            or not 1 <= vector_dimensions <= 4_096
        ):
            raise ValueError("vector_dimensions must be an integer between 1 and 4096")
        self._runtime = runtime
        self._vector_dimensions = vector_dimensions

    async def inspect(self) -> Neo4jSchemaInspection:
        constraint_records = await self._runtime.execute_read(_SHOW_CONSTRAINTS)
        index_records = await self._runtime.execute_read(_SHOW_INDEXES)

        relevant_constraints = tuple(
            _schema_object(record)
            for record in constraint_records
            if record.get("name") in _EXPECTED_CONSTRAINT_NAMES
        )
        relevant_indexes = tuple(
            _schema_object(record)
            for record in index_records
            if record.get("name") in _EXPECTED_INDEX_NAMES
        )

        constraint_by_name = {item.name: item for item in relevant_constraints}
        index_by_name = {item.name: item for item in relevant_indexes}
        missing = tuple(
            sorted(
                (_EXPECTED_CONSTRAINT_NAMES - constraint_by_name.keys())
                | (_EXPECTED_INDEX_NAMES - index_by_name.keys())
            )
        )
        mismatches = _find_mismatches(
            constraint_by_name,
            index_by_name,
            index_records,
            vector_dimensions=self._vector_dimensions,
        )
        offline = tuple(
            sorted(
                item.name
                for item in relevant_indexes
                if item.state is None or item.state.upper() != "ONLINE"
            )
        )
        return Neo4jSchemaInspection(
            schema_version=SCHEMA_VERSION,
            constraints=relevant_constraints,
            indexes=relevant_indexes,
            missing_objects=missing,
            mismatched_objects=mismatches,
            offline_indexes=offline,
        )

    async def migrate(self) -> Neo4jSchemaInspection:
        """Idempotently install schema v2, surfacing same-name drift afterward."""

        await self._runtime.execute_write(_LABEL_EXISTING_RESOURCES)
        await self._runtime.execute_write(_LABEL_EXISTING_DOMAINS)
        await self._runtime.execute_write(_CREATE_RESOURCE_ID_CONSTRAINT)
        # Keep the narrower legacy constraint until the global Resource
        # constraint exists, so an interrupted migration never loses identity
        # protection.
        await self._runtime.execute_write(_DROP_LEGACY_RESOURCE_ID_CONSTRAINT)
        await self._runtime.execute_write(_CREATE_RESOURCE_FULLTEXT_INDEX)
        await self._runtime.execute_write(self._create_resource_vector_index())
        return await self.inspect()

    async def verify(self) -> Neo4jSchemaInspection:
        """Return a ready inspection or fail with actionable drift details."""

        inspection = await self.inspect()
        _raise_unready(inspection)
        return inspection

    async def rebuild_resource_vector_index(self) -> Neo4jSchemaInspection:
        """Explicitly rebuild the vector index after a model/dimension change.

        Embeddings are rebuildable projections.  Clearing them before creating the
        new index prevents incompatible vectors from blocking population; the
        semantic Worker will lease every retained Search Card again.
        """

        await self._runtime.execute_write(_DROP_RESOURCE_VECTOR_INDEX)
        await self._runtime.execute_write(_CLEAR_RESOURCE_EMBEDDINGS)
        await self._runtime.execute_write(self._create_resource_vector_index())
        return await self.inspect()

    async def await_indexes_online(
        self,
        *,
        timeout_seconds: int = 300,
    ) -> Neo4jSchemaInspection:
        """Wait for index population, then verify Manju's named schema objects."""

        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, int)
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be a positive integer")

        inspection = await self.inspect()
        if inspection.missing_objects or inspection.mismatched_objects:
            _raise_unready(inspection)

        await self._runtime.execute_read(
            _AWAIT_INDEXES,
            {"timeout_seconds": timeout_seconds},
        )
        return await self.verify()

    def _create_resource_vector_index(self) -> str:
        # Neo4j 2026.06+ stores these scalar properties beside embeddings, enabling
        # future in-index filters without changing the Port.  The provider is not
        # pinned so Aura or a remote deployment may use a compatible newer provider.
        filter_properties = ", ".join(
            f"resource.{property_name}" for property_name in _FILTER_PROPERTIES
        )
        return f"""
CYPHER 25
CREATE VECTOR INDEX {RESOURCE_VECTOR_INDEX} IF NOT EXISTS
FOR (resource:SearchableResource)
ON (resource.embedding)
WITH [{filter_properties}]
OPTIONS {{
    indexConfig: {{
        `vector.dimensions`: {self._vector_dimensions},
        `vector.similarity_function`: 'cosine',
        `vector.quantization.type`: 'scalar'
    }}
}}
"""


def _schema_object(record: Mapping[str, Any]) -> Neo4jSchemaObject:
    population = record.get("populationPercent")
    return Neo4jSchemaObject(
        name=str(record["name"]),
        object_type=str(record["type"]),
        entity_type=str(record["entityType"]),
        labels_or_types=tuple(record.get("labelsOrTypes") or ()),
        properties=tuple(record.get("properties") or ()),
        state=None if record.get("state") is None else str(record["state"]),
        population_percent=None if population is None else float(population),
        provider=(None if record.get("indexProvider") is None else str(record["indexProvider"])),
    )


def _find_mismatches(
    constraints: Mapping[str, Neo4jSchemaObject],
    indexes: Mapping[str, Neo4jSchemaObject],
    raw_index_records: tuple[dict[str, Any], ...],
    *,
    vector_dimensions: int,
) -> tuple[str, ...]:
    issues: list[str] = []
    constraint = constraints.get(RESOURCE_ID_CONSTRAINT)
    if constraint is not None and (
        constraint.object_type != "NODE_PROPERTY_UNIQUENESS"
        or constraint.entity_type != "NODE"
        or constraint.labels_or_types != ("Resource",)
        or constraint.properties != ("resource_id",)
    ):
        issues.append(f"{RESOURCE_ID_CONSTRAINT}: unexpected constraint definition")

    fulltext = indexes.get(RESOURCE_FULLTEXT_INDEX)
    if fulltext is not None and (
        fulltext.object_type != "FULLTEXT"
        or fulltext.entity_type != "NODE"
        or fulltext.labels_or_types != ("SearchableResource",)
        or fulltext.properties != ("search_text",)
    ):
        issues.append(f"{RESOURCE_FULLTEXT_INDEX}: unexpected index definition")

    vector = indexes.get(RESOURCE_VECTOR_INDEX)
    expected_vector_properties = ("embedding", *_FILTER_PROPERTIES)
    if vector is not None and (
        vector.object_type != "VECTOR"
        or vector.entity_type != "NODE"
        or vector.labels_or_types != ("SearchableResource",)
        or vector.properties != expected_vector_properties
    ):
        issues.append(f"{RESOURCE_VECTOR_INDEX}: unexpected index definition")

    raw_vector = next(
        (record for record in raw_index_records if record.get("name") == RESOURCE_VECTOR_INDEX),
        None,
    )
    if raw_vector is not None:
        options = raw_vector.get("options")
        config = options.get("indexConfig") if isinstance(options, Mapping) else None
        if not isinstance(config, Mapping) or config.get("vector.dimensions") != vector_dimensions:
            issues.append(f"{RESOURCE_VECTOR_INDEX}: vector.dimensions must be {vector_dimensions}")
        similarity = (
            config.get("vector.similarity_function") if isinstance(config, Mapping) else None
        )
        if not isinstance(similarity, str) or similarity.casefold() != "cosine":
            issues.append(f"{RESOURCE_VECTOR_INDEX}: vector.similarity_function must be cosine")

    return tuple(issues)


def _raise_unready(inspection: Neo4jSchemaInspection) -> None:
    if inspection.ready:
        return
    details: list[str] = []
    if inspection.missing_objects:
        details.append("missing=" + ",".join(inspection.missing_objects))
    if inspection.mismatched_objects:
        details.append("mismatched=" + "; ".join(inspection.mismatched_objects))
    if inspection.offline_indexes:
        details.append("offline=" + ",".join(inspection.offline_indexes))
    raise Neo4jSchemaError("Neo4j schema v2 is not ready: " + " | ".join(details))
