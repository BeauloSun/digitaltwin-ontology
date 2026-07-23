from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from typing import Any

import pytest

from manju_backend.ports.types import ResourceId
from manju_database.postgresql.semantic_card_head import (
    PostgresqlSemanticCardHeadCatalog,
)


class _StubRuntime:
    def __init__(self, records: tuple[dict[str, Any], ...]) -> None:
        self.records = records
        self.calls: list[tuple[str, Mapping[str, Any] | Sequence[Any] | None]] = []

    async def execute_read(
        self,
        query: str,
        parameters: Mapping[str, Any] | Sequence[Any] | None = None,
    ) -> tuple[dict[str, Any], ...]:
        self.calls.append((query, parameters))
        return self.records


def test_semantic_card_head_catalog_reads_existing_heads_in_request_order() -> None:
    runtime = _StubRuntime(
        (
            {"resource_id": "entity-b", "card_version": 4},
            {"resource_id": "entity-a", "card_version": 2},
        )
    )
    catalog = PostgresqlSemanticCardHeadCatalog(runtime)  # type: ignore[arg-type]
    resource_ids = (ResourceId("entity-b"), ResourceId("entity-a"))

    heads = asyncio.run(catalog.get_semantic_card_heads(resource_ids))

    assert [(head.resource_id, head.card_version) for head in heads] == [
        (ResourceId("entity-b"), 4),
        (ResourceId("entity-a"), 2),
    ]
    query, parameters = runtime.calls[0]
    assert "FROM manju.semantic_card_heads AS head" in query
    assert "array_position(%(resource_ids)s::text[], head.resource_id)" in query
    assert parameters == {"resource_ids": ["entity-b", "entity-a"]}


@pytest.mark.parametrize(
    "resource_ids",
    [
        (),
        (ResourceId("entity-a"), ResourceId("entity-a")),
    ],
)
def test_semantic_card_head_catalog_rejects_invalid_batches(
    resource_ids: tuple[ResourceId, ...],
) -> None:
    runtime = _StubRuntime(())
    catalog = PostgresqlSemanticCardHeadCatalog(runtime)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        asyncio.run(catalog.get_semantic_card_heads(resource_ids))

    assert runtime.calls == []


@pytest.mark.parametrize(
    "record",
    [
        {"resource_id": None, "card_version": 1},
        {"resource_id": "entity-a", "card_version": True},
        {"resource_id": "entity-a", "card_version": 0},
    ],
)
def test_semantic_card_head_catalog_rejects_invalid_database_rows(
    record: dict[str, Any],
) -> None:
    catalog = PostgresqlSemanticCardHeadCatalog(  # type: ignore[arg-type]
        _StubRuntime((record,))
    )

    with pytest.raises(RuntimeError, match="Semantic Card head"):
        asyncio.run(
            catalog.get_semantic_card_heads((ResourceId("entity-a"),))
        )
