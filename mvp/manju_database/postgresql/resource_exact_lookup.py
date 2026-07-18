"""PostgreSQL exact lookup for authoritative Resource identity and name."""

from __future__ import annotations

from typing import Any

from manju_backend.ports.resource_exact_lookup import (
    ExactResourceLookupRequest,
    ExactResourceMatch,
    ExactResourceMatchKind,
    ResourceExactLookup,
)
from manju_backend.ports.types import ResourceId
from manju_database.postgresql.runtime import PostgresqlRuntime

_FIND_EXACT_RESOURCES = """
SELECT resource_id,
       source_version,
       CASE
           WHEN resource_id = %(query)s THEN 'resource_id'
           ELSE 'name'
       END AS match_kind
FROM manju.resources
WHERE (%(resource_types)s::text[] IS NULL
       OR resource_type = ANY(%(resource_types)s::text[]))
  AND (%(statuses)s::text[] IS NULL
       OR status = ANY(%(statuses)s::text[]))
  AND (%(candidate_resource_ids)s::text[] IS NULL
       OR resource_id = ANY(%(candidate_resource_ids)s::text[]))
  AND (
      resource_id = %(query)s
      OR lower(btrim(name)) = lower(%(query)s)
  )
ORDER BY CASE WHEN resource_id = %(query)s THEN 0 ELSE 1 END,
         resource_id ASC
LIMIT %(limit)s
"""


class PostgresqlResourceExactLookup(ResourceExactLookup):
    """Resolve exact matches without depending on an eventual Neo4j projection."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def find_exact_resources(
        self,
        request: ExactResourceLookupRequest,
    ) -> tuple[ExactResourceMatch, ...]:
        if not isinstance(request, ExactResourceLookupRequest):
            raise ValueError("request must be an ExactResourceLookupRequest")
        records = await self._runtime.execute_read(
            _FIND_EXACT_RESOURCES,
            {
                "query": request.query,
                "resource_types": (
                    None
                    if not request.resource_types
                    else sorted(str(value) for value in request.resource_types)
                ),
                "statuses": (
                    None
                    if not request.statuses
                    else sorted(str(value) for value in request.statuses)
                ),
                "candidate_resource_ids": (
                    None
                    if request.candidate_resource_ids is None
                    else sorted(str(value) for value in request.candidate_resource_ids)
                ),
                "limit": request.limit,
            },
        )
        return tuple(_exact_match(record) for record in records)


def _exact_match(record: dict[str, Any]) -> ExactResourceMatch:
    try:
        match_kind = ExactResourceMatchKind(str(record["match_kind"]))
        source_version = record["source_version"]
    except (KeyError, ValueError) as error:
        raise RuntimeError("PostgreSQL exact lookup returned an incomplete match") from error
    resource_id = record.get("resource_id")
    if not isinstance(resource_id, str) or not resource_id:
        raise RuntimeError("PostgreSQL exact lookup returned an invalid Resource ID")
    try:
        return ExactResourceMatch(
            resource_id=ResourceId(resource_id),
            match_kind=match_kind,
            source_version=source_version,
        )
    except ValueError as error:
        raise RuntimeError("PostgreSQL exact lookup returned an invalid match") from error
