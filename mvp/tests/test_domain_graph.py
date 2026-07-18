from __future__ import annotations

import asyncio
from dataclasses import dataclass, field

import pytest

from manju_backend.application import (
    ApplicationInvariantError,
    ApplicationServices,
    DomainGraphInput,
    ResourceNotFoundError,
)
from manju_backend.ports import (
    AuthorizedGraphContextRequest,
    ConnectionGraphContext,
    ConnectionKey,
    DomainGraphContext,
    DomainSnapshot,
    EntitySnapshot,
    GraphContext,
    NeighborQuery,
    ProjectSnapshot,
    ResourceId,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
)


@dataclass
class _Backend:
    domains: dict[ResourceId, DomainSnapshot]
    candidates: tuple[ConnectionKey, ...] = ()
    context: GraphContext = GraphContext(domains=())
    domain_calls: list[tuple[ResourceId, ...]] = field(default_factory=list)
    neighbor_calls: list[NeighborQuery] = field(default_factory=list)
    context_calls: list[AuthorizedGraphContextRequest] = field(default_factory=list)

    async def get_domains(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[DomainSnapshot, ...]:
        self.domain_calls.append(resource_ids)
        return tuple(self.domains[item] for item in resource_ids if item in self.domains)

    async def find_neighbors(self, request: NeighborQuery) -> tuple[ConnectionKey, ...]:
        self.neighbor_calls.append(request)
        return self.candidates

    async def read_context(self, request: AuthorizedGraphContextRequest) -> GraphContext:
        self.context_calls.append(request)
        return self.context


def test_domain_graph_hydrates_authoritative_nodes_and_bounds_candidates() -> None:
    project = ProjectSnapshot(_resource("project-1", "project"))
    entity = EntitySnapshot(_resource("entity-1", "entity"), ResourceId("topic-1"))
    first = _connection("project-1", "member", "entity-1")
    overflow = _connection("project-1", "member", "entity-2")
    backend = _Backend(
        domains={
            project.resource.resource_id: project,
            entity.resource.resource_id: entity,
        },
        candidates=(first, overflow),
        context=GraphContext(
            domains=(
                _graph_domain(project.resource),
                _graph_domain(entity.resource, summary="Primary pump"),
            ),
            connections=(ConnectionGraphContext(first),),
        ),
    )

    result = asyncio.run(
        _services(backend).get_domain_graph(
            DomainGraphInput(root_resource_id=project.resource.resource_id, limit=1)
        )
    )

    assert result.root == project.resource
    assert tuple(item.resource for item in result.nodes) == (entity.resource,)
    assert result.nodes[0].summary == "Primary pump"
    assert result.connections == (first,)
    assert result.pending_projection is False
    assert result.truncated is True
    assert backend.domain_calls == [
        (project.resource.resource_id,),
        (entity.resource.resource_id,),
    ]
    assert backend.neighbor_calls[0].limit_per_seed == 2
    assert backend.neighbor_calls[0].total_limit == 2
    assert backend.context_calls[0].authorized_domain_resource_ids == frozenset(
        {project.resource.resource_id, entity.resource.resource_id}
    )


def test_domain_graph_does_not_promote_unconfirmed_candidates_to_connections() -> None:
    project = ProjectSnapshot(_resource("project-1", "project"))
    entity = EntitySnapshot(_resource("entity-1", "entity"), ResourceId("topic-1"))
    candidate = _connection("project-1", "member", "entity-1")
    backend = _Backend(
        domains={
            project.resource.resource_id: project,
            entity.resource.resource_id: entity,
        },
        candidates=(candidate,),
        context=GraphContext(
            domains=(_graph_domain(project.resource), _graph_domain(entity.resource)),
            connections=(),
        ),
    )

    result = asyncio.run(
        _services(backend).get_domain_graph(DomainGraphInput(project.resource.resource_id))
    )

    assert result.nodes == ()
    assert result.connections == ()
    assert result.pending_projection is False


def test_domain_graph_marks_an_unprojected_authoritative_root_as_pending() -> None:
    project = ProjectSnapshot(_resource("project-1", "project", source_version=2))
    backend = _Backend(
        domains={project.resource.resource_id: project},
        context=GraphContext(domains=()),
    )

    result = asyncio.run(
        _services(backend).get_domain_graph(DomainGraphInput(project.resource.resource_id))
    )

    assert result.root == project.resource
    assert result.nodes == ()
    assert result.connections == ()
    assert result.pending_projection is True
    assert result.truncated is False


def test_domain_graph_requires_a_domain_root_and_configured_graph() -> None:
    backend = _Backend(domains={})
    with pytest.raises(ResourceNotFoundError):
        asyncio.run(_services(backend).get_domain_graph(DomainGraphInput(ResourceId("missing"))))

    services = _services(backend, with_graph=False)
    with pytest.raises(ApplicationInvariantError, match="not configured"):
        asyncio.run(services.get_domain_graph(DomainGraphInput(ResourceId("missing"))))


def _services(backend: _Backend, *, with_graph: bool = True) -> ApplicationServices:
    return ApplicationServices(
        resource_registry=backend,  # type: ignore[arg-type]
        definition_catalog=backend,  # type: ignore[arg-type]
        domain_catalog=backend,
        structured_entity_query=backend,  # type: ignore[arg-type]
        view_binding_catalog=backend,  # type: ignore[arg-type]
        modeling=backend,  # type: ignore[arg-type]
        connection_graph=backend if with_graph else None,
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


def _graph_domain(
    resource: ResourceSnapshot,
    *,
    summary: str | None = None,
) -> DomainGraphContext:
    return DomainGraphContext(
        resource_id=resource.resource_id,
        resource_type=resource.resource_type,
        source_version=resource.source_version,
        summary=summary,
    )


def _connection(source: str, connection_type: str, target: str) -> ConnectionKey:
    return ConnectionKey(
        source_resource_id=ResourceId(source),
        connection_type_resource_id=ResourceId(connection_type),
        target_resource_id=ResourceId(target),
    )
