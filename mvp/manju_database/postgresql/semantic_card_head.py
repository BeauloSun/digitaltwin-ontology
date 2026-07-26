"""PostgreSQL adapter for authoritative Semantic Card head reads."""

from __future__ import annotations

from typing import Any

from manju_backend.ports.semantic_card_head import (
    SemanticCardHead,
    SemanticCardHeadCatalog,
    validate_semantic_card_head_resource_ids,
)
from manju_backend.ports.types import ResourceId
from manju_database.postgresql.runtime import PostgresqlRuntime

_GET_SEMANTIC_CARD_HEADS = """
SELECT head.resource_id,
       head.card_version
FROM manju.semantic_card_heads AS head
WHERE head.resource_id = ANY(%(resource_ids)s::text[])
ORDER BY array_position(%(resource_ids)s::text[], head.resource_id)
"""


class PostgresqlSemanticCardHeadCatalog(SemanticCardHeadCatalog):
    """Read current Card pointers in caller order; absent heads stay absent."""

    def __init__(self, runtime: PostgresqlRuntime) -> None:
        self._runtime = runtime

    async def get_semantic_card_heads(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[SemanticCardHead, ...]:
        validate_semantic_card_head_resource_ids(resource_ids)
        records = await self._runtime.execute_read(
            _GET_SEMANTIC_CARD_HEADS,
            {"resource_ids": [str(resource_id) for resource_id in resource_ids]},
        )
        return tuple(_semantic_card_head(record) for record in records)


def _semantic_card_head(record: dict[str, Any]) -> SemanticCardHead:
    resource_id = record.get("resource_id")
    card_version = record.get("card_version")
    if not isinstance(resource_id, str) or not resource_id:
        raise RuntimeError("PostgreSQL returned an invalid Semantic Card head Resource ID")
    if (
        isinstance(card_version, bool)
        or not isinstance(card_version, int)
        or card_version <= 0
    ):
        raise RuntimeError("PostgreSQL returned an invalid Semantic Card head version")
    return SemanticCardHead(
        resource_id=ResourceId(resource_id),
        card_version=card_version,
    )
