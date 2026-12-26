from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from manju_backend.api import create_app
from manju_backend.application import (
    ApplicationInvariantError,
    ApplicationServices,
    ConnectionTypeNameConflictError,
    CreateConnectionResult,
    DefinitionDetail,
    InvalidPropertiesError,
    RemoveConnectionResult,
    ReplaceConnectionResult,
    ResourceAlreadyExistsError,
    VersionConflictError,
    ViewBindingVersionConflictError,
)
from manju_backend.ports import (
    AuthorizedGraphContextRequest,
    ConnectionDirectionality,
    ConnectionGraphContext,
    ConnectionKey,
    ConnectionTypeSpec,
    DefinitionRef,
    DefinitionSnapshot,
    DefinitionVersionSnapshot,
    DomainGraphContext,
    EntityPropertyPage,
    EntityPropertySnapshot,
    EntitySnapshot,
    ExactResourceLookupRequest,
    ExactResourceMatch,
    ExactResourceMatchKind,
    GraphContext,
    NeighborQuery,
    ProjectSnapshot,
    PropertyDefinition,
    PropertyKind,
    PropertyValue,
    ResourceId,
    ResourcePage,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    SemanticCardHead,
    SqlStorageBinding,
    StorageKind,
    TopicSnapshot,
    TopicTemplateSpec,
    ViewBindingKey,
    ViewBindingSnapshot,
    ViewBindingTargetKind,
    ViewLayout,
    ViewSpec,
    ViewSurface,
)


@dataclass
class _FakeBackend:
    calls: list[tuple[str, object]] = field(default_factory=list)
    failures: dict[str, Exception] = field(default_factory=dict)

    async def list_resources(self, request: object) -> ResourcePage:
        self.calls.append(("list_resources", request))
        if ResourceType("connection_type") in request.resource_types:
            return ResourcePage(
                items=(_resource("connection-type-member", "connection_type"),),
                next_cursor=None,
            )
        return ResourcePage(items=(_resource("entity-1", "entity"),), next_cursor="next-page")

    async def get_resources(
        self, resource_ids: tuple[ResourceId, ...]
    ) -> tuple[ResourceSnapshot, ...]:
        self.calls.append(("get_resources", resource_ids))
        return tuple(_resource(str(resource_id), "entity") for resource_id in resource_ids)

    async def find_exact_resources(
        self,
        request: ExactResourceLookupRequest,
    ) -> tuple[ExactResourceMatch, ...]:
        self.calls.append(("find_exact_resources", request))
        return (
            ExactResourceMatch(
                ResourceId(request.query),
                ExactResourceMatchKind.RESOURCE_ID,
                1,
            ),
        )

    async def search(self, request: object) -> tuple[object, ...]:
        self.calls.append(("search", request))
        return ()

    async def get_semantic_card_heads(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[SemanticCardHead, ...]:
        self.calls.append(("get_semantic_card_heads", resource_ids))
        return tuple(SemanticCardHead(resource_id, 1) for resource_id in resource_ids)

    async def get_definitions(
        self, resource_ids: tuple[ResourceId, ...]
    ) -> tuple[DefinitionSnapshot, ...]:
        self.calls.append(("get_definitions", resource_ids))
        values: list[DefinitionSnapshot] = []
        for resource_id in resource_ids:
            if str(resource_id).startswith("view"):
                resource_type = "view"
            elif str(resource_id).startswith("connection-type"):
                resource_type = "connection_type"
            else:
                resource_type = "topic_template"
            resource = _resource(str(resource_id), resource_type)
            values.append(DefinitionSnapshot(resource, DefinitionRef(resource_id, 1)))
        return tuple(values)

    async def get_definition_versions(
        self, refs: tuple[DefinitionRef, ...]
    ) -> tuple[DefinitionVersionSnapshot, ...]:
        self.calls.append(("get_definition_versions", refs))
        return tuple(_definition_version(ref) for ref in refs)

    async def get_domains(self, resource_ids: tuple[ResourceId, ...]) -> tuple[object, ...]:
        self.calls.append(("get_domains", resource_ids))
        values: list[object] = []
        for resource_id in resource_ids:
            if str(resource_id).startswith("project"):
                values.append(_project(str(resource_id)))
            elif str(resource_id).startswith("topic"):
                values.append(_topic(str(resource_id)))
            else:
                values.append(_entity(str(resource_id)))
        return tuple(values)

    async def find_neighbors(self, request: NeighborQuery) -> tuple[ConnectionKey, ...]:
        self.calls.append(("find_neighbors", request))
        return (
            ConnectionKey(
                source_resource_id=request.frontier_resource_ids[0],
                connection_type_resource_id=ResourceId("connection-type-member"),
                target_resource_id=ResourceId("entity-1"),
            ),
        )

    async def list_connections(
        self, *, after: ConnectionKey | None, limit: int
    ) -> tuple[ConnectionKey, ...]:
        self.calls.append(("list_connections", (after, limit)))
        keys = tuple(
            ConnectionKey(ResourceId("entity-1"), ResourceId("ct-link"), ResourceId(target))
            for target in ("entity-2", "entity-3")
        )
        start = keys.index(after) + 1 if after else 0
        return keys[start : start + limit]

    async def read_context(self, request: AuthorizedGraphContextRequest) -> GraphContext:
        self.calls.append(("read_context", request))
        domains = tuple(
            DomainGraphContext(
                resource_id=resource_id,
                resource_type=ResourceType(
                    "project" if str(resource_id).startswith("project") else "entity"
                ),
                source_version=1,
                semantic_card_version=(
                    1 if str(resource_id).startswith("entity") else None
                ),
                summary=("Primary pump" if str(resource_id).startswith("entity") else None),
            )
            for resource_id in sorted(request.authorized_domain_resource_ids)
        )
        return GraphContext(
            domains=domains,
            connections=tuple(ConnectionGraphContext(key) for key in request.connection_keys),
        )

    async def read_entities(self, request: object) -> tuple[EntityPropertySnapshot, ...]:
        self.calls.append(("read_entities", request))
        resource_id = request.resource_ids[0]
        return (
            EntityPropertySnapshot(
                entity_resource_id=resource_id,
                topic_resource_id=ResourceId("topic-1"),
                source_version=1,
                property_values=(PropertyValue("name", "Ada"), PropertyValue("age", 36)),
            ),
        )

    async def query_topic(self, request: object) -> EntityPropertyPage:
        self.calls.append(("query_topic", request))
        return EntityPropertyPage(
            items=(
                EntityPropertySnapshot(
                    entity_resource_id=ResourceId("entity-1"),
                    topic_resource_id=ResourceId("topic-1"),
                    source_version=1,
                    property_values=(
                        PropertyValue("name", "Ada"),
                        PropertyValue("age", 36),
                    ),
                ),
            ),
            next_cursor="next-topic-page",
        )

    async def find_view_bindings(self, request: object) -> tuple[ViewBindingSnapshot, ...]:
        self.calls.append(("find_view_bindings", request))
        return (_binding(str(request.target_resource_ids[0])),)

    async def create_topic_template(self, request: object) -> DefinitionDetail:
        self._capture_or_raise("create_topic_template", request)
        return _definition_detail(str(request.resource_id), "topic_template")

    async def create_connection_type(self, request: object) -> DefinitionDetail:
        self._capture_or_raise("create_connection_type", request)
        return _definition_detail(str(request.resource_id), "connection_type")

    async def create_connection(self, request: object) -> CreateConnectionResult:
        self._capture_or_raise("create_connection", request)
        return CreateConnectionResult(
            key=ConnectionKey(
                request.source_resource_id,
                request.connection_type_resource_id,
                request.target_resource_id,
            ),
            status="created",
        )

    async def remove_connection(self, request: object) -> RemoveConnectionResult:
        self._capture_or_raise("remove_connection", request)
        return RemoveConnectionResult(
            key=ConnectionKey(
                request.source_resource_id,
                request.connection_type_resource_id,
                request.target_resource_id,
            ),
            status="removed",
        )

    async def replace_connection(self, request: object) -> ReplaceConnectionResult:
        self._capture_or_raise("replace_connection", request)
        return ReplaceConnectionResult(
            current_key=ConnectionKey(
                request.current.source_resource_id,
                request.current.connection_type_resource_id,
                request.current.target_resource_id,
            ),
            replacement_key=ConnectionKey(
                request.replacement.source_resource_id,
                request.replacement.connection_type_resource_id,
                request.replacement.target_resource_id,
            ),
            status="replaced",
        )

    async def create_view(self, request: object) -> DefinitionDetail:
        self._capture_or_raise("create_view", request)
        return _definition_detail(str(request.resource_id), "view")

    async def create_project(self, request: object) -> ProjectSnapshot:
        self._capture_or_raise("create_project", request)
        return ProjectSnapshot(_resource(str(request.resource_id), "project"))

    async def create_topic(self, request: object) -> object:
        self._capture_or_raise("create_topic", request)
        return SimpleNamespace(
            resource=_resource(str(request.resource_id), "topic"),
            template_ref=request.template_ref,
            parent_topic_resource_id=request.parent_topic_resource_id,
        )

    async def create_entity(self, request: object) -> EntitySnapshot:
        self._capture_or_raise("create_entity", request)
        return _entity(str(request.resource_id))

    async def update_entity_properties(self, request: object) -> EntitySnapshot:
        self._capture_or_raise("update_entity_properties", request)
        return EntitySnapshot(
            resource=_resource(str(request.entity_resource_id), "entity", source_version=2),
            owning_topic_resource_id=ResourceId("topic-1"),
        )

    async def set_view_binding(self, request: object) -> ViewBindingSnapshot:
        self._capture_or_raise("set_view_binding", request)
        return _binding(str(request.target_resource_id))

    def _capture_or_raise(self, name: str, value: object) -> None:
        self.calls.append((name, value))
        error = self.failures.pop(name, None)
        if error is not None:
            raise error


class _CompositionFactory:
    def __init__(self, services: ApplicationServices) -> None:
        self.services = services
        self.entered = 0
        self.exited = 0

    def __call__(self) -> AbstractAsyncContextManager[ApplicationServices]:
        @asynccontextmanager
        async def context() -> AsyncIterator[ApplicationServices]:
            self.entered += 1
            try:
                yield self.services
            finally:
                self.exited += 1

        return context()


def test_health_resources_and_openapi_use_injected_lifespan() -> None:
    async def scenario() -> None:
        backend, factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                health = await client.get("/health")
                listed = await client.get(
                    "/api/v1/resources",
                    params={"resource_type": "entity", "status": "active", "limit": 10},
                )
                fetched = await client.get("/api/v1/resources/entity-1")
                schema = (await client.get("/openapi.json")).json()

        assert health.json() == {"status": "ok"}
        assert listed.status_code == 200
        assert listed.json()["items"][0]["resource_id"] == "entity-1"
        assert fetched.status_code == 200
        assert factory.entered == factory.exited == 1
        assert backend.calls[0][0] == "list_resources"
        assert schema["paths"]["/api/v1/entities/{resource_id}/properties"]["patch"]["responses"][
            "409"
        ]["content"]["application/json"]["schema"]["$ref"].endswith("/ErrorResponse")
        validation_schema = schema["paths"]["/api/v1/topics"]["post"]["responses"]["422"]
        assert validation_schema["content"]["application/json"]["schema"]["$ref"].endswith(
            "/ErrorResponse"
        )
        assert "HTTPValidationError" not in schema["components"]["schemas"]

    asyncio.run(scenario())


def test_openapi_contract_is_stable_and_frontend_handoff_ready() -> None:
    _backend, _factory, app = _test_app()
    schema = app.openapi()
    operations = [
        operation
        for path_item in schema["paths"].values()
        for method, operation in path_item.items()
        if method in {"get", "post", "put", "patch", "delete"}
    ]
    operation_ids = [operation["operationId"] for operation in operations]

    assert schema["info"]["title"] == "Manju MVP API"
    assert "PostgreSQL is authoritative" in schema["info"]["description"]
    assert {tag["name"] for tag in schema["tags"]} == {
        "system",
        "resources",
        "modeling",
    }
    assert set(operation_ids) == {
        "health",
        "list_resources",
        "find_resources",
        "get_resource",
        "get_domain_graph",
        "create_topic_template",
        "list_connection_type_structures",
        "list_connection_types",
        "list_connections",
        "create_connection_type",
        "create_connection",
        "remove_connection",
        "replace_connection",
        "create_view",
        "create_project",
        "create_topic",
        "get_topic",
        "list_topic_entities",
        "create_entity",
        "get_entity",
        "update_entity_properties",
        "get_definition",
        "set_view_binding",
        "find_view_bindings",
    }
    assert len(operation_ids) == len(set(operation_ids))
    assert all(operation.get("summary") for operation in operations)
    assert all(operation.get("description") for operation in operations)
    assert all(operation.get("tags") for operation in operations)
    assert set(
        schema["components"]["schemas"]["ResourceFinderResponse"]["properties"]["mode"]["enum"]
    ) == {"exact", "lexical", "semantic", "hybrid"}

    for operation in operations:
        for status, response in operation["responses"].items():
            if status.startswith(("4", "5")):
                schema_ref = response["content"]["application/json"]["schema"]["$ref"]
                assert schema_ref.endswith("/ErrorResponse")

    assert "HTTPValidationError" not in schema["components"]["schemas"]


def test_connection_pages_round_trip_full_structural_key() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        path = "/api/v1/connections"
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                first = await client.get(path, params={"limit": 1})
                cursor = first.json()["next_cursor"]
                second = await client.get(path, params={"cursor": cursor, "limit": 1})
                default = await client.get(path)

        assert first.status_code == second.status_code == default.status_code == 200
        item = {
            "source_resource_id": "entity-1",
            "connection_type_resource_id": "ct-link",
            "target_resource_id": "entity-2",
        }
        assert first.json()["items"] == [item]
        assert second.json() == {
            "items": [{**item, "target_resource_id": "entity-3"}],
            "next_cursor": None,
        }
        assert default.json() == {
            "items": [item, *second.json()["items"]],
            "next_cursor": None,
        }
        key = ConnectionKey(ResourceId("entity-1"), ResourceId("ct-link"), ResourceId("entity-2"))
        assert backend.calls == [
            ("list_connections", (None, 2)),
            ("list_connections", (key, 2)),
            ("list_connections", (None, 2001)),
        ]

    asyncio.run(scenario())


def test_connection_page_rejects_invalid_cursors_and_limits_before_read() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                for cursor in ("", "x", "x|y", "x|y|z|q", "x||z", "x|y|bad id", "x" * 129 + "|y|z"):
                    result = await client.get("/api/v1/connections", params={"cursor": cursor})
                    assert result.status_code == 422
                for limit in (0, -1, 2001):
                    result = await client.get("/api/v1/connections", params={"limit": limit})
                    assert result.status_code == 422
        assert not backend.calls

    asyncio.run(scenario())


def test_resource_finder_route_exposes_exact_mode_without_semantic_claims() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.get(
                    "/api/v1/search/resources",
                    params={"q": "entity-1", "resource_type": "entity", "limit": 10},
                )

        assert response.status_code == 200
        assert response.json() == {
            "query": "entity-1",
            "mode": "exact",
            "semantic_available": False,
            "degraded_reason": None,
            "items": [
                {
                    "resource": {
                        "resource_id": "entity-1",
                        "resource_type": "entity",
                        "name": "entity-1",
                        "description": "",
                        "status": "active",
                        "source_version": 1,
                    },
                    "match_kind": "resource_id_exact",
                    "rank": 1,
                    "lexical_rank": None,
                    "semantic_rank": None,
                }
            ],
        }
        assert [name for name, _value in backend.calls if name == "search"] == []

    asyncio.run(scenario())


def test_resource_finder_rejects_blank_query_without_calling_search_ports() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.get("/api/v1/search/resources", params={"q": "   "})

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_request"
        assert all(name not in {"find_exact_resources", "search"} for name, _value in backend.calls)

    asyncio.run(scenario())


def test_domain_graph_route_returns_authoritative_nodes_and_physical_connections() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.get(
                    "/api/v1/domains/project-1/graph",
                    params={"limit": 5},
                )

        assert response.status_code == 200
        assert response.json() == {
            "root": {
                "resource_id": "project-1",
                "resource_type": "project",
                "name": "project-1",
                "description": "",
                "status": "active",
                "source_version": 1,
            },
            "nodes": [
                {
                    "resource": {
                        "resource_id": "entity-1",
                        "resource_type": "entity",
                        "name": "entity-1",
                        "description": "",
                        "status": "active",
                        "source_version": 1,
                    },
                    "summary": "Primary pump",
                }
            ],
            "connections": [
                {
                    "source_resource_id": "project-1",
                    "connection_type_resource_id": "connection-type-member",
                    "target_resource_id": "entity-1",
                }
            ],
            "pending_projection": False,
            "truncated": False,
        }
        neighbor_request = next(value for name, value in backend.calls if name == "find_neighbors")
        assert neighbor_request.limit_per_seed == 6
        assert neighbor_request.total_limit == 6

    asyncio.run(scenario())


def test_modeling_and_composed_detail_routes_call_only_application_services() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                responses = [
                    await client.post(
                        "/api/v1/topic-templates",
                        json={
                            "resource_id": "template-1",
                            "name": "Employees",
                            "properties": [
                                {
                                    "key": "name",
                                    "label": "Name",
                                    "kind": "text",
                                    "required": True,
                                },
                                {"key": "age", "label": "Age", "kind": "integer"},
                            ],
                        },
                    ),
                    await client.post(
                        "/api/v1/views",
                        json={
                            "resource_id": "view-1",
                            "name": "Employee list",
                            "surface": "list",
                            "layout": "table",
                            "fields": [{"property_key": "name"}],
                        },
                    ),
                    await client.post(
                        "/api/v1/projects",
                        json={"resource_id": "project-1", "name": "Apollo"},
                    ),
                    await client.post(
                        "/api/v1/topics",
                        json={
                            "resource_id": "topic-1",
                            "name": "Employees",
                            "template_ref": {"resource_id": "template-1", "version": 1},
                        },
                    ),
                    await client.post(
                        "/api/v1/entities",
                        json={
                            "resource_id": "entity-1",
                            "topic_resource_id": "topic-1",
                            "name": "Ada",
                            "property_values": {"name": "Ada", "age": 36},
                        },
                    ),
                    await client.patch(
                        "/api/v1/entities/entity-1/properties",
                        json={"expected_source_version": 1, "set_values": {"age": 37}},
                    ),
                    await client.put(
                        "/api/v1/view-bindings/entity-1/detail",
                        json={
                            "target_kind": "domain",
                            "view_ref": {"resource_id": "view-1", "version": 1},
                        },
                    ),
                    await client.get("/api/v1/definitions/template-1"),
                    await client.get("/api/v1/topics/topic-1"),
                    await client.get("/api/v1/entities/entity-1"),
                    await client.get(
                        "/api/v1/view-bindings",
                        params={"target_resource_id": "entity-1", "surface": "detail"},
                    ),
                ]

        assert [response.status_code for response in responses] == [
            201,
            201,
            201,
            201,
            201,
            200,
            200,
            200,
            200,
            200,
            200,
        ]
        assert responses[3].json()["resource"]["resource_type"] == "topic"
        assert "storage_role" not in responses[3].json()
        assert responses[5].json()["resource"]["source_version"] == 2
        assert responses[8].json()["template_ref"] == {
            "resource_id": "template-1",
            "version": 1,
        }
        assert responses[9].json()["property_values"][1] == {"key": "age", "value": 36}
        call_names = [name for name, _value in backend.calls]
        for expected in (
            "create_topic_template",
            "create_view",
            "create_project",
            "create_topic",
            "create_entity",
            "update_entity_properties",
            "set_view_binding",
        ):
            assert expected in call_names

    asyncio.run(scenario())


def test_connection_type_and_connection_routes_keep_the_structural_contract() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                connection_type = await client.post(
                    "/api/v1/connection-types",
                    json={
                        "resource_id": "connection-type-member",
                        "name": "Member of",
                        "structure_key": "directed_entity_to_project",
                    },
                )
                connection = await client.post(
                    "/api/v1/connections",
                    json={
                        "source_resource_id": "entity-1",
                        "connection_type_resource_id": "connection-type-member",
                        "target_resource_id": "project-1",
                    },
                )
                removal = await client.request(
                    "DELETE",
                    "/api/v1/connections",
                    json={
                        "source_resource_id": "entity-1",
                        "connection_type_resource_id": "connection-type-member",
                        "target_resource_id": "project-1",
                    },
                )
                replacement = await client.put(
                    "/api/v1/connections",
                    json={
                        "current": {
                            "source_resource_id": "entity-1",
                            "connection_type_resource_id": "connection-type-member",
                            "target_resource_id": "project-1",
                        },
                        "replacement": {
                            "source_resource_id": "entity-2",
                            "connection_type_resource_id": "connection-type-member",
                            "target_resource_id": "project-1",
                        },
                    },
                )

        assert connection_type.status_code == 201
        assert connection_type.json()["spec"]["kind"] == "connection_type"
        assert connection_type.json()["spec"]["structure_key"] == "directed_entity_to_project"
        assert connection.status_code == 200
        assert connection.json() == {
            "source_resource_id": "entity-1",
            "connection_type_resource_id": "connection-type-member",
            "target_resource_id": "project-1",
            "status": "created",
        }
        assert removal.status_code == 200
        assert removal.json()["status"] == "removed"
        assert replacement.status_code == 200
        assert replacement.json() == {
            "current": {
                "source_resource_id": "entity-1",
                "connection_type_resource_id": "connection-type-member",
                "target_resource_id": "project-1",
            },
            "replacement": {
                "source_resource_id": "entity-2",
                "connection_type_resource_id": "connection-type-member",
                "target_resource_id": "project-1",
            },
            "status": "replaced",
        }
        assert [name for name, _value in backend.calls][-4:] == [
            "create_connection_type",
            "create_connection",
            "remove_connection",
            "replace_connection",
        ]

    asyncio.run(scenario())


def test_connection_type_structure_and_active_type_catalog_routes() -> None:
    async def scenario() -> None:
        _backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                structures = await client.get("/api/v1/connection-type-structures")
                types = await client.get("/api/v1/connection-types")

        assert structures.status_code == 200
        assert len(structures.json()["items"]) == 15
        assert structures.json()["items"][0]["structure_key"].startswith("directed_")
        assert types.status_code == 200
        assert types.json()["items"][0]["selectable"] is True
        assert types.json()["items"][0]["system_managed"] is False
        assert types.json()["items"][0]["spec"]["structure_key"] == "directed_entity_to_project"

    asyncio.run(scenario())


def test_topic_entity_page_hydrates_resource_metadata_and_preserves_cursor() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.get(
                    "/api/v1/topics/topic-1/entities",
                    params={"cursor": "current-page", "limit": 25},
                )

        assert response.status_code == 200
        assert response.json() == {
            "items": [
                {
                    "resource": {
                        "resource_id": "entity-1",
                        "resource_type": "entity",
                        "name": "entity-1",
                        "description": "",
                        "status": "active",
                        "source_version": 1,
                    },
                    "property_values": [
                        {"key": "name", "value": "Ada"},
                        {"key": "age", "value": 36},
                    ],
                }
            ],
            "next_cursor": "next-topic-page",
        }
        query = next(value for name, value in backend.calls if name == "query_topic")
        assert query.topic_resource_id == ResourceId("topic-1")
        assert query.cursor == "current-page"
        assert query.limit == 25

    asyncio.run(scenario())


def test_topic_entity_page_rejects_invalid_pagination_before_querying_storage() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.get(
                    "/api/v1/topics/topic-1/entities",
                    params={"limit": 201},
                )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
        assert all(name != "query_topic" for name, _value in backend.calls)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_code"),
    [
        (ResourceAlreadyExistsError("project-1"), 409, "resource_already_exists"),
        (
            ConnectionTypeNameConflictError("Member of", "connection-type-existing"),
            409,
            "connection_type_name_conflict",
        ),
        (
            InvalidPropertiesError("Bad properties", property_keys=("age",)),
            422,
            "invalid_properties",
        ),
        (VersionConflictError("entity-1", 2), 409, "version_conflict"),
        (
            ViewBindingVersionConflictError("entity-1", "detail", 3),
            409,
            "version_conflict",
        ),
    ],
)
def test_application_errors_use_one_safe_envelope(
    error: Exception,
    expected_status: int,
    expected_code: str,
) -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        if isinstance(error, ResourceAlreadyExistsError):
            backend.failures["create_project"] = error
            method = "post"
            url = "/api/v1/projects"
            body = {"resource_id": "project-1", "name": "Apollo"}
        elif isinstance(error, ConnectionTypeNameConflictError):
            backend.failures["create_connection_type"] = error
            method = "post"
            url = "/api/v1/connection-types"
            body = {
                "resource_id": "connection-type-member",
                "name": "Member of",
                "structure_key": "directed_entity_to_project",
            }
        elif isinstance(error, ViewBindingVersionConflictError):
            backend.failures["set_view_binding"] = error
            method = "put"
            url = "/api/v1/view-bindings/entity-1/detail"
            body = {
                "target_kind": "domain",
                "view_ref": {"resource_id": "view-1", "version": 1},
            }
        else:
            backend.failures["update_entity_properties"] = error
            method = "patch"
            url = "/api/v1/entities/entity-1/properties"
            body = {"expected_source_version": 1, "set_values": {"age": 37}}

        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.request(method, url, json=body)

        assert response.status_code == expected_status
        payload = response.json()
        assert set(payload) == {"error"}
        assert payload["error"]["code"] == expected_code
        if isinstance(error, VersionConflictError):
            assert payload["error"]["details"]["current_source_version"] == 2
        if isinstance(error, ViewBindingVersionConflictError):
            assert payload["error"]["details"]["current_binding_version"] == 3
        if isinstance(error, ConnectionTypeNameConflictError):
            assert payload["error"]["details"]["existing_resource_id"] == "connection-type-existing"

    asyncio.run(scenario())


def test_request_validation_uses_the_same_error_schema_without_calling_service() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.patch(
                    "/api/v1/entities/entity-1/properties",
                    json={
                        "expected_source_version": True,
                        "set_values": {"age": 37},
                        "unexpected": "field",
                    },
                )

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"
        assert "fields" in response.json()["error"]["details"]
        assert all(name != "update_entity_properties" for name, _ in backend.calls)

    asyncio.run(scenario())


def test_unexpected_application_failures_do_not_leak_internal_details() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        backend.failures["create_project"] = ApplicationInvariantError(
            "stored row contains secret-database-role"
        )
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.post(
                    "/api/v1/projects",
                    json={"resource_id": "project-1", "name": "Apollo"},
                )

        assert response.status_code == 500
        assert response.json() == {
            "error": {
                "code": "internal_error",
                "message": "The request could not be completed.",
                "details": {},
            }
        }
        assert "secret-database-role" not in response.text

    asyncio.run(scenario())


def test_unexpected_value_errors_do_not_become_public_validation_messages() -> None:
    async def scenario() -> None:
        backend, _factory, app = _test_app()
        backend.failures["create_project"] = ValueError("dsn=postgresql://admin:secret@db/internal")
        async with app.router.lifespan_context(app):
            async with _client(app) as client:
                response = await client.post(
                    "/api/v1/projects",
                    json={"resource_id": "project-1", "name": "Apollo"},
                )

        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
        assert "postgresql" not in response.text
        assert "secret" not in response.text

    asyncio.run(scenario())


def _test_app() -> tuple[_FakeBackend, _CompositionFactory, Any]:
    backend = _FakeBackend()
    services = ApplicationServices(
        resource_registry=backend,  # type: ignore[arg-type]
        definition_catalog=backend,  # type: ignore[arg-type]
        domain_catalog=backend,  # type: ignore[arg-type]
        structured_entity_query=backend,  # type: ignore[arg-type]
        view_binding_catalog=backend,  # type: ignore[arg-type]
        modeling=backend,  # type: ignore[arg-type]
        resource_exact_lookup=backend,
        resource_search=backend,  # type: ignore[arg-type]
        connection_graph=backend,
        connection_catalog=backend,
        semantic_card_head_catalog=backend,
    )
    factory = _CompositionFactory(services)
    return backend, factory, create_app(composition_factory=factory)


def _client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
        base_url="http://testserver",
    )


def _resource(
    resource_id: str,
    resource_type: str,
    *,
    source_version: int = 1,
) -> ResourceSnapshot:
    return ResourceSnapshot(
        resource_id=ResourceId(resource_id),
        resource_type=ResourceType(resource_type),
        name=resource_id,
        description="",
        status=ResourceStatus("active"),
        source_version=source_version,
    )


def _definition_version(ref: DefinitionRef) -> DefinitionVersionSnapshot:
    if str(ref.resource_id).startswith("view"):
        return DefinitionVersionSnapshot(
            ref=ref,
            resource_type=ResourceType("view"),
            spec=ViewSpec(ViewSurface.LIST, ViewLayout.TABLE),
        )
    if str(ref.resource_id).startswith("connection-type"):
        return DefinitionVersionSnapshot(
            ref=ref,
            resource_type=ResourceType("connection_type"),
            spec=ConnectionTypeSpec(
                ConnectionDirectionality.DIRECTED,
                frozenset({ResourceType("entity")}),
                frozenset({ResourceType("project")}),
            ),
        )
    return DefinitionVersionSnapshot(
        ref=ref,
        resource_type=ResourceType("topic_template"),
        spec=TopicTemplateSpec(
            StorageKind.SQL,
            (
                PropertyDefinition("name", "Name", PropertyKind.TEXT, True),
                PropertyDefinition("age", "Age", PropertyKind.INTEGER),
            ),
        ),
    )


def _definition_detail(resource_id: str, resource_type: str) -> DefinitionDetail:
    ref = DefinitionRef(ResourceId(resource_id), 1)
    return DefinitionDetail(
        definition=DefinitionSnapshot(_resource(resource_id, resource_type), ref),
        version=_definition_version(ref),
    )


def _topic(resource_id: str) -> TopicSnapshot:
    return TopicSnapshot(
        resource=_resource(resource_id, "topic"),
        template_ref=DefinitionRef(ResourceId("template-1"), 1),
        storage=SqlStorageBinding("property_store"),
    )


def _project(resource_id: str) -> ProjectSnapshot:
    return ProjectSnapshot(resource=_resource(resource_id, "project"))


def _entity(resource_id: str) -> EntitySnapshot:
    return EntitySnapshot(
        resource=_resource(resource_id, "entity"),
        owning_topic_resource_id=ResourceId("topic-1"),
    )


def _binding(target_resource_id: str) -> ViewBindingSnapshot:
    return ViewBindingSnapshot(
        key=ViewBindingKey(ResourceId(target_resource_id), ViewSurface.DETAIL),
        target_kind=ViewBindingTargetKind.DOMAIN,
        view_ref=DefinitionRef(ResourceId("view-1"), 1),
        binding_version=1,
    )
