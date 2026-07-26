from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from psycopg import sql

from manju_backend.api import create_app
from manju_backend.application import ApplicationServices
from manju_backend.composition import (
    PostgresqlCompositionSettings,
    open_application_services,
)
from manju_database.config import PostgresqlSettings
from manju_database.postgresql.runtime import PostgresqlRuntime, PostgresqlTransaction
from manju_database.postgresql.schema import PostgresqlSchemaManager

_DSN = os.environ.get("MANJU_POSTGRES_INTEGRATION_DSN")
pytestmark = pytest.mark.skipif(
    not _DSN,
    reason="set MANJU_POSTGRES_INTEGRATION_DSN for PostgreSQL API integration tests",
)


def test_api_postgresql_modeling_lifecycle() -> None:
    """Exercise the real HTTP → Application → PostgreSQL modeling boundary."""

    if not _DSN:
        raise AssertionError("integration DSN is required")

    suffix = uuid4().hex
    template_id = f"it-api-template-{suffix}"
    topic_id = f"it-api-topic-{suffix}"
    entity_id = f"it-api-entity-{suffix}"
    invalid_entity_id = f"it-api-invalid-entity-{suffix}"
    view_id = f"it-api-view-{suffix}"
    resource_ids = (template_id, topic_id, entity_id, invalid_entity_id, view_id)

    database_settings = PostgresqlSettings(
        connection_name="api-postgresql-integration",
        dsn=_DSN,
    )
    composition_settings = PostgresqlCompositionSettings(
        database_config_path=Path("integration-test-config.toml"),
        sql_storage_role="property_store",
        postgresql=database_settings,
    )

    asyncio.run(
        _run_api_lifecycle(
            database_settings,
            composition_settings,
            template_id=template_id,
            topic_id=topic_id,
            entity_id=entity_id,
            invalid_entity_id=invalid_entity_id,
            view_id=view_id,
            resource_ids=resource_ids,
        )
    )


async def _run_api_lifecycle(
    database_settings: PostgresqlSettings,
    composition_settings: PostgresqlCompositionSettings,
    *,
    template_id: str,
    topic_id: str,
    entity_id: str,
    invalid_entity_id: str,
    view_id: str,
    resource_ids: tuple[str, ...],
) -> None:
    await _migrate(database_settings)

    @asynccontextmanager
    async def composition_factory() -> AsyncIterator[ApplicationServices]:
        async with open_application_services(composition_settings) as services:
            yield services

    app = create_app(composition_factory=composition_factory)
    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                base_url="http://testserver",
            ) as client:
                await _exercise_api(
                    client,
                    template_id=template_id,
                    topic_id=topic_id,
                    entity_id=entity_id,
                    invalid_entity_id=invalid_entity_id,
                    view_id=view_id,
                )
    finally:
        await _cleanup_database(
            database_settings,
            topic_id=topic_id,
            resource_ids=resource_ids,
        )


async def _exercise_api(
    client: httpx.AsyncClient,
    *,
    template_id: str,
    topic_id: str,
    entity_id: str,
    invalid_entity_id: str,
    view_id: str,
) -> None:
    template_response = await client.post(
        "/api/v1/topic-templates",
        json={
            "resource_id": template_id,
            "name": "API integration assets",
            "description": "Typed Property conversion fixture",
            "properties": [
                {"key": "name", "label": "Name", "kind": "text", "required": True},
                {
                    "key": "valuation",
                    "label": "Valuation",
                    "kind": "decimal",
                    "required": True,
                },
                {
                    "key": "commissioned_on",
                    "label": "Commissioned on",
                    "kind": "date",
                    "required": True,
                },
                {
                    "key": "observed_at",
                    "label": "Observed at",
                    "kind": "datetime",
                    "required": True,
                },
                {"key": "active", "label": "Active", "kind": "boolean"},
            ],
        },
    )
    assert template_response.status_code == 201, template_response.text
    template = template_response.json()
    assert template["version"] == {"resource_id": template_id, "version": 1}
    assert template["spec"]["kind"] == "topic_template"

    topic_response = await client.post(
        "/api/v1/topics",
        json={
            "resource_id": topic_id,
            "name": "API integration asset topic",
            "template_ref": {"resource_id": template_id, "version": 1},
        },
    )
    assert topic_response.status_code == 201, topic_response.text
    assert topic_response.json()["template_ref"] == {
        "resource_id": template_id,
        "version": 1,
    }

    initial_properties = {
        "name": "Turbine A",
        "valuation": "1250000.50",
        "commissioned_on": "2024-01-31",
        "observed_at": "2026-07-14T09:30:00Z",
        "active": True,
    }
    entity_response = await client.post(
        "/api/v1/entities",
        json={
            "resource_id": entity_id,
            "topic_resource_id": topic_id,
            "name": "Turbine A",
            "property_values": initial_properties,
        },
    )
    assert entity_response.status_code == 201, entity_response.text
    assert entity_response.json()["resource"]["source_version"] == 1

    detail_response = await client.get(f"/api/v1/entities/{entity_id}")
    assert detail_response.status_code == 200, detail_response.text
    detail = detail_response.json()
    assert detail["owning_topic_resource_id"] == topic_id
    assert detail["topic_template_ref"] == {"resource_id": template_id, "version": 1}
    assert _property_map(detail) == initial_properties

    invalid_response = await client.post(
        "/api/v1/entities",
        json={
            "resource_id": invalid_entity_id,
            "topic_resource_id": topic_id,
            "name": "Invalid turbine",
            "property_values": {
                **initial_properties,
                "outside_template": "must be rejected",
            },
        },
    )
    assert invalid_response.status_code == 422, invalid_response.text
    invalid_error = invalid_response.json()["error"]
    assert invalid_error["code"] == "invalid_properties"
    assert invalid_error["details"]["property_keys"] == ["outside_template"]

    update_response = await client.patch(
        f"/api/v1/entities/{entity_id}/properties",
        json={
            "expected_source_version": 1,
            "set_values": {
                "valuation": "1300000.75",
                "commissioned_on": "2024-02-29",
                "observed_at": "2026-07-15T10:45:00Z",
                "active": False,
            },
        },
    )
    assert update_response.status_code == 200, update_response.text
    assert update_response.json()["resource"]["source_version"] == 2

    stale_response = await client.patch(
        f"/api/v1/entities/{entity_id}/properties",
        json={
            "expected_source_version": 1,
            "set_values": {"valuation": "1.00"},
        },
    )
    assert stale_response.status_code == 409, stale_response.text
    stale_error = stale_response.json()["error"]
    assert stale_error["code"] == "version_conflict"
    assert stale_error["details"] == {
        "resource_id": entity_id,
        "current_source_version": 2,
    }

    updated_detail_response = await client.get(f"/api/v1/entities/{entity_id}")
    assert updated_detail_response.status_code == 200, updated_detail_response.text
    updated_detail = updated_detail_response.json()
    assert updated_detail["resource"]["source_version"] == 2
    assert _property_map(updated_detail) == {
        "name": "Turbine A",
        "valuation": "1300000.75",
        "commissioned_on": "2024-02-29",
        "observed_at": "2026-07-15T10:45:00Z",
        "active": False,
    }

    view_response = await client.post(
        "/api/v1/views",
        json={
            "resource_id": view_id,
            "name": "Asset detail",
            "surface": "detail",
            "layout": "form",
            "fields": [
                {"property_key": "name", "label": "Asset"},
                {"property_key": "valuation"},
                {"property_key": "commissioned_on"},
                {"property_key": "observed_at"},
            ],
        },
    )
    assert view_response.status_code == 201, view_response.text
    assert view_response.json()["spec"]["surface"] == "detail"

    binding_response = await client.put(
        f"/api/v1/view-bindings/{entity_id}/detail",
        json={
            "target_kind": "domain",
            "view_ref": {"resource_id": view_id, "version": 1},
        },
    )
    assert binding_response.status_code == 200, binding_response.text
    binding = binding_response.json()
    assert binding == {
        "target_resource_id": entity_id,
        "surface": "detail",
        "target_kind": "domain",
        "view_ref": {"resource_id": view_id, "version": 1},
        "binding_version": 1,
    }

    binding_query = await client.get(
        "/api/v1/view-bindings",
        params={"target_resource_id": entity_id, "surface": "detail"},
    )
    assert binding_query.status_code == 200, binding_query.text
    assert binding_query.json() == {"items": [binding]}

    resource_query = await client.get(
        "/api/v1/resources",
        params={"resource_type": "entity", "status": "active", "limit": 200},
    )
    assert resource_query.status_code == 200, resource_query.text
    assert entity_id in {item["resource_id"] for item in resource_query.json()["items"]}


def _property_map(detail: dict[str, object]) -> dict[str, object]:
    values = detail["property_values"]
    if not isinstance(values, list):
        raise AssertionError("property_values must be a JSON array")
    return {str(item["key"]): item["value"] for item in values}


async def _migrate(settings: PostgresqlSettings) -> None:
    async with PostgresqlRuntime(settings) as runtime:
        schema = PostgresqlSchemaManager(runtime)
        await schema.migrate()
        assert (await schema.verify()).ready


async def _cleanup_database(
    settings: PostgresqlSettings,
    *,
    topic_id: str,
    resource_ids: tuple[str, ...],
) -> None:
    async with PostgresqlRuntime(settings) as runtime:
        await runtime.run_write(
            lambda transaction: _cleanup(
                transaction,
                topic_id=topic_id,
                resource_ids=resource_ids,
            )
        )


async def _cleanup(
    transaction: PostgresqlTransaction,
    *,
    topic_id: str,
    resource_ids: tuple[str, ...],
) -> None:
    binding = await transaction.fetch_one(
        """
        SELECT namespace
        FROM manju.topic_storage_bindings
        WHERE topic_resource_id = %(topic_resource_id)s
        """,
        {"topic_resource_id": topic_id},
    )
    if binding is not None:
        await transaction.execute(
            sql.SQL("DROP TABLE IF EXISTS {}.{}").format(
                sql.Identifier("topic_data"),
                sql.Identifier(str(binding["namespace"])),
            )
        )

    await transaction.execute(
        """
        DELETE FROM manju.resource_projection_outbox
        WHERE resource_id = ANY(%(resource_ids)s::text[])
        """,
        {"resource_ids": list(resource_ids)},
    )

    template_id, topic_id, entity_id, invalid_entity_id, view_id = resource_ids
    for resource_id in (entity_id, invalid_entity_id, topic_id, view_id, template_id):
        await transaction.execute(
            "DELETE FROM manju.resources WHERE resource_id = %(resource_id)s",
            {"resource_id": resource_id},
        )
