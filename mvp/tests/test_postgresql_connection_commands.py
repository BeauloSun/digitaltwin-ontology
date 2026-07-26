from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

import pytest

from manju_backend.ports import (
    ConnectionEndpoint,
    ConnectionKey,
    ConnectionRemoveStatus,
    ConnectionReplacement,
    ConnectionReplaceStatus,
    ConnectionWrite,
    ConnectionWriteStatus,
    ProvenanceRef,
    ResourceId,
    ResourceType,
)
from manju_database.postgresql.connection_commands import PostgresqlConnectionCommands


class _StatefulTransaction:
    def __init__(self) -> None:
        self.connections: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.outbox: list[dict[str, Any]] = []
        self.execute_calls: list[tuple[str, Mapping[str, Any] | None]] = []
        self.fetch_one_calls: list[tuple[str, Mapping[str, Any] | None]] = []

    async def execute(
        self,
        query: object,
        parameters: Mapping[str, Any] | None = None,
    ) -> int:
        text = str(query)
        self.execute_calls.append((text, parameters))
        if "pg_advisory_xact_lock" in text:
            assert parameters is not None
            assert isinstance(parameters["lock_id"], int)
            return 1
        if "INSERT INTO manju.connection_projection_outbox" in text:
            assert parameters is not None
            self.outbox.append(dict(parameters))
            return 1
        raise AssertionError(f"unexpected execute query: {text}")

    async def fetch_one(
        self,
        query: object,
        parameters: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        text = str(query)
        self.fetch_one_calls.append((text, parameters))
        assert parameters is not None
        key = _stored_key(parameters)

        if "FROM manju.connections" in text and "FOR UPDATE" in text:
            return _copy_record(self.connections.get(key))
        if "INSERT INTO manju.connections" in text:
            if key in self.connections:
                return None
            record = {
                "state": "active",
                "authority_revision": 1,
                "provenance_refs": json.loads(parameters["provenance_refs_json"]),
                "created_at": "created",
                "updated_at": "created",
            }
            self.connections[key] = record
            return _copy_record(record)
        if "UPDATE manju.connections" in text and "SET state = 'active'" in text:
            record = self.connections.get(key)
            if record is None or record["state"] != "deleted":
                return None
            record["state"] = "active"
            record["authority_revision"] += 1
            record["provenance_refs"] = json.loads(parameters["provenance_refs_json"])
            record["updated_at"] = "updated"
            return _copy_record(record)
        if "UPDATE manju.connections" in text and "SET state = 'deleted'" in text:
            record = self.connections.get(key)
            if record is None or record["state"] != "active":
                return None
            record["state"] = "deleted"
            record["authority_revision"] += 1
            record["updated_at"] = "updated"
            return _copy_record(record)
        raise AssertionError(f"unexpected fetch query: {text}")


class _StatefulRuntime:
    def __init__(self) -> None:
        self.transaction = _StatefulTransaction()
        self.write_transactions = 0

    async def run_write(
        self,
        operation: Callable[[Any], Awaitable[Any]],
    ) -> Any:
        self.write_transactions += 1
        return await operation(self.transaction)


def test_ensure_remove_and_reactivate_are_versioned_and_idempotent() -> None:
    runtime = _StatefulRuntime()
    commands = PostgresqlConnectionCommands(runtime)  # type: ignore[arg-type]
    first_provenance = (ProvenanceRef(ResourceId("evidence-1"), 2, "row:4"),)
    replacement_provenance = (ProvenanceRef(ResourceId("evidence-2"), 7),)
    first = _write("project-a", "related-to", "project-b", first_provenance)

    created = asyncio.run(commands.ensure_connections((first,)))
    duplicate = asyncio.run(
        commands.ensure_connections(
            (_write("project-a", "related-to", "project-b", replacement_provenance),)
        )
    )
    removed = asyncio.run(commands.remove_connections((first.key,)))
    missing = asyncio.run(commands.remove_connections((first.key,)))
    reactivated = asyncio.run(
        commands.ensure_connections(
            (_write("project-a", "related-to", "project-b", replacement_provenance),)
        )
    )

    assert created[0].status is ConnectionWriteStatus.CREATED
    assert duplicate[0].status is ConnectionWriteStatus.ALREADY_EXISTS
    assert removed[0].status is ConnectionRemoveStatus.REMOVED
    assert missing[0].status is ConnectionRemoveStatus.NOT_FOUND
    assert reactivated[0].status is ConnectionWriteStatus.CREATED
    assert runtime.write_transactions == 5

    stored = runtime.transaction.connections[_stored_key_for(first.key)]
    assert stored["state"] == "active"
    assert stored["authority_revision"] == 3
    assert stored["provenance_refs"] == [
        {
            "locator": None,
            "resource_id": "evidence-2",
            "source_version": 7,
        }
    ]
    assert [
        event["authority_revision"] for event in runtime.transaction.outbox
    ] == [1, 2, 3]


def test_replace_handles_same_missing_new_and_existing_replacement_keys() -> None:
    runtime = _StatefulRuntime()
    commands = PostgresqlConnectionCommands(runtime)  # type: ignore[arg-type]
    current = _write(
        "project-a",
        "related-to",
        "project-b",
        (ProvenanceRef(ResourceId("evidence-current"), 3),),
    )
    asyncio.run(commands.ensure_connections((current,)))
    runtime.transaction.outbox.clear()

    unchanged = asyncio.run(
        commands.replace_connection(
            _replacement(current.key, current.key),
        )
    )
    missing_key = _key("project-missing", "related-to", "project-b")
    not_found = asyncio.run(
        commands.replace_connection(
            _replacement(missing_key, missing_key),
        )
    )
    replacement_key = _key("project-a", "depends-on", "project-c")
    replaced = asyncio.run(
        commands.replace_connection(
            _replacement(current.key, replacement_key),
        )
    )

    assert unchanged.status is ConnectionReplaceStatus.UNCHANGED
    assert not_found.status is ConnectionReplaceStatus.NOT_FOUND
    assert replaced.status is ConnectionReplaceStatus.REPLACED
    assert runtime.transaction.connections[_stored_key_for(current.key)]["state"] == "deleted"
    replacement_record = runtime.transaction.connections[_stored_key_for(replacement_key)]
    assert replacement_record["state"] == "active"
    assert replacement_record["authority_revision"] == 1
    assert replacement_record["provenance_refs"] == [
        {
            "locator": None,
            "resource_id": "evidence-current",
            "source_version": 3,
        }
    ]
    assert [
        (_event_key(event), event["authority_revision"])
        for event in runtime.transaction.outbox
    ] == [
        (_stored_key_for(replacement_key), 1),
        (_stored_key_for(current.key), 2),
    ]

    existing = _write(
        "project-x",
        "depends-on",
        "project-y",
        (ProvenanceRef(ResourceId("evidence-existing"), 4),),
    )
    second_current = _write(
        "project-x",
        "related-to",
        "project-y",
        (ProvenanceRef(ResourceId("evidence-second-current"), 5),),
    )
    asyncio.run(commands.ensure_connections((existing, second_current)))
    runtime.transaction.outbox.clear()

    merged = asyncio.run(
        commands.replace_connection(
            _replacement(second_current.key, existing.key),
        )
    )

    assert merged.status is ConnectionReplaceStatus.REPLACED
    existing_record = runtime.transaction.connections[_stored_key_for(existing.key)]
    assert existing_record["authority_revision"] == 1
    assert existing_record["provenance_refs"][0]["resource_id"] == "evidence-existing"
    assert len(runtime.transaction.outbox) == 1
    assert _event_key(runtime.transaction.outbox[0]) == _stored_key_for(second_current.key)


def test_batch_is_one_transaction_returns_input_order_and_validates_before_writing() -> None:
    runtime = _StatefulRuntime()
    commands = PostgresqlConnectionCommands(
        runtime,  # type: ignore[arg-type]
        max_batch_size=2,
    )
    last = _write("project-z", "related-to", "project-y")
    first = _write("project-a", "related-to", "project-b")

    outcomes = asyncio.run(commands.ensure_connections((last, first)))

    assert tuple(outcome.key for outcome in outcomes) == (last.key, first.key)
    assert runtime.write_transactions == 1
    lock_calls = [
        parameters
        for query, parameters in runtime.transaction.execute_calls
        if "pg_advisory_xact_lock" in query
    ]
    assert len(lock_calls) == 2

    with pytest.raises(ValueError, match="duplicate Connection keys"):
        asyncio.run(commands.ensure_connections((first, first)))
    with pytest.raises(ValueError, match="exceeds adapter limit 2"):
        asyncio.run(commands.ensure_connections((first, last, _write("p-1", "type", "p-2"))))
    with pytest.raises(ValueError, match="must be a tuple"):
        asyncio.run(commands.remove_connections([first.key]))  # type: ignore[arg-type]

    conflicting = _write(
        "project-b",
        "related-to",
        "project-c",
        source_resource_type="topic",
    )
    with pytest.raises(ValueError, match="conflicting Resource types"):
        asyncio.run(commands.ensure_connections((first, conflicting)))
    assert runtime.write_transactions == 1


def _write(
    source: str,
    connection_type: str,
    target: str,
    provenance_refs: tuple[ProvenanceRef, ...] = (),
    *,
    source_resource_type: str = "project",
    target_resource_type: str = "project",
) -> ConnectionWrite:
    key = _key(source, connection_type, target)
    return ConnectionWrite(
        key=key,
        source=ConnectionEndpoint(
            resource_id=key.source_resource_id,
            resource_type=ResourceType(source_resource_type),
            source_version=1,
        ),
        target=ConnectionEndpoint(
            resource_id=key.target_resource_id,
            resource_type=ResourceType(target_resource_type),
            source_version=1,
        ),
        provenance_refs=provenance_refs,
    )


def _replacement(
    current_key: ConnectionKey,
    replacement_key: ConnectionKey,
) -> ConnectionReplacement:
    return ConnectionReplacement(
        current_key=current_key,
        replacement_key=replacement_key,
        replacement_source=ConnectionEndpoint(
            resource_id=replacement_key.source_resource_id,
            resource_type=ResourceType("project"),
            source_version=2,
        ),
        replacement_target=ConnectionEndpoint(
            resource_id=replacement_key.target_resource_id,
            resource_type=ResourceType("project"),
            source_version=3,
        ),
    )


def _key(source: str, connection_type: str, target: str) -> ConnectionKey:
    return ConnectionKey(
        source_resource_id=ResourceId(source),
        connection_type_resource_id=ResourceId(connection_type),
        target_resource_id=ResourceId(target),
    )


def _stored_key(parameters: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(parameters["source_resource_id"]),
        str(parameters["connection_type_resource_id"]),
        str(parameters["target_resource_id"]),
    )


def _stored_key_for(key: ConnectionKey) -> tuple[str, str, str]:
    return (
        str(key.source_resource_id),
        str(key.connection_type_resource_id),
        str(key.target_resource_id),
    )


def _event_key(event: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(event["source_resource_id"]),
        str(event["connection_type_resource_id"]),
        str(event["target_resource_id"]),
    )


def _copy_record(record: dict[str, Any] | None) -> dict[str, Any] | None:
    if record is None:
        return None
    return {
        **record,
        "provenance_refs": [dict(item) for item in record["provenance_refs"]],
    }
