from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest

from manju_backend.ports import (
    ConnectionAuthorityState,
    ConnectionEndpoint,
    ConnectionKey,
    ConnectionProjectionClaim,
    ConnectionRemoveStatus,
    ConnectionReplacement,
    ConnectionReplaceStatus,
    ConnectionWrite,
    ConnectionWriteStatus,
    ResolveConnectionProjectionChanges,
    ResourceId,
    ResourceType,
)
from manju_database.config import PostgresqlSettings
from manju_database.postgresql import (
    PostgresqlConnectionCommands,
    PostgresqlConnectionProjectionChangeFeed,
    PostgresqlRuntime,
    PostgresqlSchemaManager,
    PostgresqlTransaction,
)

_DSN = os.environ.get("MANJU_POSTGRES_INTEGRATION_DSN")
pytestmark = pytest.mark.skipif(
    _DSN is None,
    reason="set MANJU_POSTGRES_INTEGRATION_DSN for PostgreSQL integration tests",
)


def test_authoritative_connection_and_outbox_lifecycle() -> None:
    asyncio.run(_run_authoritative_connection_and_outbox_lifecycle())


async def _run_authoritative_connection_and_outbox_lifecycle() -> None:
    if _DSN is None:
        raise AssertionError("integration DSN is required")

    suffix = uuid4().hex
    source_id = ResourceId(f"it-connection-source-{suffix}")
    first_target_id = ResourceId(f"it-connection-target-a-{suffix}")
    second_target_id = ResourceId(f"it-connection-target-b-{suffix}")
    connection_type_id = ResourceId(f"it-connection-type-{suffix}")
    resource_ids = (
        source_id,
        first_target_id,
        second_target_id,
        connection_type_id,
    )
    settings = PostgresqlSettings(connection_name="connection-integration", dsn=_DSN)

    async with PostgresqlRuntime(settings) as runtime:
        schema = PostgresqlSchemaManager(runtime)
        await schema.migrate()
        assert (await schema.verify()).ready
        await runtime.run_write(
            lambda transaction: _insert_resources(transaction, resource_ids)
        )

        commands = PostgresqlConnectionCommands(runtime)
        feed = PostgresqlConnectionProjectionChangeFeed(runtime)
        first = _write(source_id, connection_type_id, first_target_id)
        second = _write(source_id, connection_type_id, second_target_id)

        try:
            created = await commands.ensure_connections((first,))
            duplicate = await commands.ensure_connections((first,))
            replaced = await commands.replace_connection(
                ConnectionReplacement(
                    current_key=first.key,
                    replacement_key=second.key,
                    replacement_source=second.source,
                    replacement_target=second.target,
                )
            )
            removed = await commands.remove_connections((second.key,))
            reactivated = await commands.ensure_connections((second,))

            assert created[0].status is ConnectionWriteStatus.CREATED
            assert duplicate[0].status is ConnectionWriteStatus.ALREADY_EXISTS
            assert replaced.status is ConnectionReplaceStatus.REPLACED
            assert removed[0].status is ConnectionRemoveStatus.REMOVED
            assert reactivated[0].status is ConnectionWriteStatus.CREATED

            stored = await runtime.execute_read(
                """
                SELECT source_resource_id,
                       connection_type_resource_id,
                       target_resource_id,
                       state,
                       authority_revision
                FROM manju.connections
                WHERE source_resource_id = %(source_resource_id)s
                ORDER BY target_resource_id
                """,
                {"source_resource_id": str(source_id)},
            )
            assert tuple(
                (
                    record["target_resource_id"],
                    record["state"],
                    record["authority_revision"],
                )
                for record in stored
            ) == (
                (str(first_target_id), "deleted", 2),
                (str(second_target_id), "active", 3),
            )

            outbox = await runtime.execute_read(
                """
                SELECT target_resource_id, authority_revision
                FROM manju.connection_projection_outbox
                WHERE source_resource_id = %(source_resource_id)s
                ORDER BY outbox_id
                """,
                {"source_resource_id": str(source_id)},
            )
            assert tuple(
                (record["target_resource_id"], record["authority_revision"])
                for record in outbox
            ) == (
                (str(first_target_id), 1),
                (str(second_target_id), 1),
                (str(first_target_id), 2),
                (str(second_target_id), 2),
                (str(second_target_id), 3),
            )

            claim = await feed.claim_changes(
                ConnectionProjectionClaim(
                    consumer="connection-integration",
                    limit=10,
                )
            )
            assert claim.claim_token is not None
            assert tuple(item.current.key for item in claim.items) == (
                first.key,
                second.key,
            )
            assert tuple(item.state for item in claim.items) == (
                ConnectionAuthorityState.DELETED,
                ConnectionAuthorityState.ACTIVE,
            )
            assert tuple(item.authority_revision for item in claim.items) == (2, 3)
            await feed.complete_changes(
                ResolveConnectionProjectionChanges(
                    claim_token=claim.claim_token,
                    handles=tuple(item.handle for item in claim.items),
                )
            )
        finally:
            await runtime.run_write(
                lambda transaction: _cleanup(transaction, resource_ids)
            )


async def _insert_resources(
    transaction: PostgresqlTransaction,
    resource_ids: tuple[ResourceId, ...],
) -> None:
    rows = (
        (resource_ids[0], "project"),
        (resource_ids[1], "project"),
        (resource_ids[2], "project"),
        (resource_ids[3], "connection_type"),
    )
    for resource_id, resource_type in rows:
        await transaction.execute(
            """
            INSERT INTO manju.resources (
                resource_id,
                resource_type,
                name,
                status,
                source_version
            )
            VALUES (
                %(resource_id)s,
                %(resource_type)s,
                %(name)s,
                'active',
                1
            )
            """,
            {
                "resource_id": str(resource_id),
                "resource_type": resource_type,
                "name": str(resource_id),
            },
        )


async def _cleanup(
    transaction: PostgresqlTransaction,
    resource_ids: tuple[ResourceId, ...],
) -> None:
    values = [str(resource_id) for resource_id in resource_ids]
    await transaction.execute(
        """
        DELETE FROM manju.connection_projection_outbox
        WHERE source_resource_id = ANY(%(resource_ids)s::text[])
           OR target_resource_id = ANY(%(resource_ids)s::text[])
           OR connection_type_resource_id = ANY(%(resource_ids)s::text[])
        """,
        {"resource_ids": values},
    )
    await transaction.execute(
        """
        DELETE FROM manju.connections
        WHERE source_resource_id = ANY(%(resource_ids)s::text[])
           OR target_resource_id = ANY(%(resource_ids)s::text[])
           OR connection_type_resource_id = ANY(%(resource_ids)s::text[])
        """,
        {"resource_ids": values},
    )
    await transaction.execute(
        "DELETE FROM manju.resources WHERE resource_id = ANY(%(resource_ids)s::text[])",
        {"resource_ids": values},
    )


def _write(
    source_id: ResourceId,
    connection_type_id: ResourceId,
    target_id: ResourceId,
) -> ConnectionWrite:
    key = ConnectionKey(
        source_resource_id=source_id,
        connection_type_resource_id=connection_type_id,
        target_resource_id=target_id,
    )
    return ConnectionWrite(
        key=key,
        source=ConnectionEndpoint(
            resource_id=source_id,
            resource_type=ResourceType("project"),
            source_version=1,
        ),
        target=ConnectionEndpoint(
            resource_id=target_id,
            resource_type=ResourceType("project"),
            source_version=1,
        ),
    )
