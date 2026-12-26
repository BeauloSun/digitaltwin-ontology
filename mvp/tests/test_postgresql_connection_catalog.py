from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock

import pytest

from manju_backend.ports import MAX_CONNECTION_PAGE, ConnectionKey, ResourceId
from manju_database.postgresql import PostgresqlConnectionCatalog


def test_connection_catalog_seeks_on_all_three_fields_and_skips_deleted_keys() -> None:
    runtime = AsyncMock()
    catalog = PostgresqlConnectionCatalog(runtime)
    runtime.execute_read.return_value = (
        {
            "source_resource_id": "entity-a",
            "connection_type_resource_id": "ct-member",
            "target_resource_id": "project-b",
        },
    )
    keys = asyncio.run(catalog.list_connections(after=None, limit=2))
    assert keys == (
        ConnectionKey(ResourceId("entity-a"), ResourceId("ct-member"), ResourceId("project-b")),
    )
    query, params = runtime.execute_read.await_args.args
    assert "state = 'active'" in query
    assert "ORDER BY source_resource_id, connection_type_resource_id, target_resource_id" in query
    assert "> (%(source)s, %(type)s, %(target)s)" in query
    assert params == {"source": "", "type": "", "target": "", "limit": 2}

    runtime.execute_read.return_value = ()
    assert asyncio.run(catalog.list_connections(after=keys[0], limit=2)) == ()
    assert runtime.execute_read.await_args.args[1] == {
        "source": "entity-a",
        "type": "ct-member",
        "target": "project-b",
        "limit": 2,
    }


@pytest.mark.parametrize("limit", [False, 0, MAX_CONNECTION_PAGE + 2])
def test_connection_catalog_rejects_unbounded_fetches(limit: int) -> None:
    runtime = AsyncMock()
    with pytest.raises(ValueError):
        asyncio.run(PostgresqlConnectionCatalog(runtime).list_connections(after=None, limit=limit))
    runtime.execute_read.assert_not_awaited()
