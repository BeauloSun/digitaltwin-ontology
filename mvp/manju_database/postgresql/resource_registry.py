"""PostgreSQL adapter for authoritative Resource registry reads."""

from __future__ import annotations

import base64
import binascii
from typing import Any, Final

from manju_backend.ports.resource_registry import (
    ResourceListRequest,
    ResourcePage,
    ResourceRegistry,
    ResourceSnapshot,
    validate_resource_id_batch,
)
from manju_backend.ports.types import ResourceId, ResourceStatus, ResourceType
from manju_database.postgresql.runtime import PostgresqlRuntime

_CURSOR_PREFIX: Final = "v1."

_GET_RESOURCES = """
SELECT resource_id,
       resource_type,
       name,
       description,
       status,
       source_version
FROM manju.resources
WHERE resource_id = ANY(%(resource_ids)s::text[])
ORDER BY array_position(%(resource_ids)s::text[], resource_id)
"""

_LIST_RESOURCES = """
SELECT resource_id,
       resource_type,
       name,
       description,
       status,
       source_version
FROM manju.resources
WHERE (%(resource_types)s::text[] IS NULL
       OR resource_type = ANY(%(resource_types)s::text[]))
  AND (%(statuses)s::text[] IS NULL
       OR status = ANY(%(statuses)s::text[]))
  AND (%(after_resource_id)s::text IS NULL
       OR resource_id > %(after_resource_id)s::text)
ORDER BY resource_id ASC
LIMIT %(fetch_limit)s
"""


class PostgresqlResourceRegistry(ResourceRegistry):
    """Read common Resource metadata without exposing tables or SQL."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def get_resources(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[ResourceSnapshot, ...]:
        validate_resource_id_batch(resource_ids)
        records = await self._runtime.execute_read(
            _GET_RESOURCES,
            {"resource_ids": [str(resource_id) for resource_id in resource_ids]},
        )
        return tuple(_resource_snapshot(record) for record in records)

    async def list_resources(self, request: ResourceListRequest) -> ResourcePage:
        if not isinstance(request, ResourceListRequest):
            raise ValueError("request must be a ResourceListRequest")

        after_resource_id = None if request.cursor is None else _decode_cursor(request.cursor)
        records = await self._runtime.execute_read(
            _LIST_RESOURCES,
            {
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
                "after_resource_id": after_resource_id,
                # Reading one sentinel row avoids a count query and keeps pagination
                # bounded even when the registry contains millions of Resources.
                "fetch_limit": request.limit + 1,
            },
        )

        has_more = len(records) > request.limit
        page_records = records[: request.limit]
        next_cursor = (
            _encode_cursor(str(page_records[-1]["resource_id"]))
            if has_more and page_records
            else None
        )
        return ResourcePage(
            items=tuple(_resource_snapshot(record) for record in page_records),
            next_cursor=next_cursor,
        )


def _resource_snapshot(record: dict[str, Any]) -> ResourceSnapshot:
    return ResourceSnapshot(
        resource_id=ResourceId(str(record["resource_id"])),
        resource_type=ResourceType(str(record["resource_type"])),
        name=str(record["name"]),
        description=str(record["description"]),
        status=ResourceStatus(str(record["status"])),
        source_version=int(record["source_version"]),
    )


def _encode_cursor(resource_id: str) -> str:
    encoded = base64.urlsafe_b64encode(resource_id.encode("utf-8")).decode("ascii")
    return f"{_CURSOR_PREFIX}{encoded.rstrip('=')}"


def _decode_cursor(cursor: str) -> str:
    if not cursor.startswith(_CURSOR_PREFIX):
        raise ValueError("cursor is invalid")
    encoded = cursor[len(_CURSOR_PREFIX) :]
    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        resource_id = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (UnicodeError, ValueError, binascii.Error) as error:
        raise ValueError("cursor is invalid") from error
    if not resource_id:
        raise ValueError("cursor is invalid")
    return resource_id
