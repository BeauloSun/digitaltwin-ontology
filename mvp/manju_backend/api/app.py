"""FastAPI inbound adapter for the first MVP modeling slice.

This slice has no Principal/ACL enforcement yet and is intentionally suitable
only for loopback development. Authorization must enter the Application Service
boundary before the API is exposed to another host or user.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Annotated, Literal, Protocol

from fastapi import FastAPI, Path, Query, Request
from fastapi.exceptions import RequestValidationError

from manju_backend.api.contracts import (
    ConnectionPageResponse,
    ConnectionTypeCatalogPageResponse,
    ConnectionTypeStructureCatalogResponse,
    CreateConnectionRequest,
    CreateConnectionResponse,
    CreateConnectionTypeRequest,
    CreateEntityRequest,
    CreateProjectRequest,
    CreateTopicRequest,
    CreateTopicTemplateRequest,
    CreateViewRequest,
    DefinitionDetailResponse,
    DomainGraphResponse,
    DomainResponse,
    EntityDetailResponse,
    ErrorResponse,
    HealthResponse,
    RemoveConnectionRequest,
    RemoveConnectionResponse,
    ReplaceConnectionRequest,
    ReplaceConnectionResponse,
    ResourceFinderResponse,
    ResourcePageResponse,
    ResourceResponse,
    SetViewBindingRequest,
    TopicDetailResponse,
    TopicEntityListPageResponse,
    UpdateEntityPropertiesRequest,
    ViewBindingPageResponse,
    ViewBindingResponse,
)
from manju_backend.api.errors import (
    application_error_handler,
    request_validation_error_handler,
    unexpected_error_handler,
)
from manju_backend.application import (
    RESOURCE_ID_MAX_LENGTH,
    ApplicationError,
    ApplicationServices,
    ApplicationValidationError,
    ConnectionListInput,
    ConnectionTypeListInput,
    DomainGraphInput,
    FindViewBindingsInput,
    ResourceFinderInput,
    ResourceListInput,
    TopicEntityListInput,
    validate_resource_id,
)
from manju_backend.ports import (
    MAX_CONNECTION_PAGE,
    ResourceId,
    ResourceStatus,
    ResourceType,
    ViewSurface,
)

API_PREFIX = "/api/v1"
API_DESCRIPTION = """
Versioned HTTP boundary for the Manju MVP semantic workspace.

PostgreSQL is authoritative for Resources, Domain metadata, Definitions, structured
Properties, active Connections, and View bindings. Neo4j provides the Connection Graph
and rebuildable lexical/vector Resource Search projections. Search and graph responses expose
projection state explicitly and never replace an authoritative Resource read.

All errors use the `ErrorResponse` envelope. Resource mutations use optimistic versions
where concurrent writes would otherwise overwrite data. The current MVP is intended for
loopback development and does not yet enforce Principal/ACL authorization.
""".strip()
OPENAPI_TAGS = [
    {
        "name": "system",
        "description": "Process health and operational readiness.",
    },
    {
        "name": "resources",
        "description": (
            "Read, search, and traverse Resources through authoritative application "
            "services and bounded projections."
        ),
    },
    {
        "name": "modeling",
        "description": (
            "Create or mutate the minimal MVP model. Request bodies reject unknown fields."
        ),
    },
]
SERVER_ERROR_RESPONSE = {500: {"model": ErrorResponse}}
VALIDATION_ERROR_RESPONSE = {
    422: {"model": ErrorResponse},
    **SERVER_ERROR_RESPONSE,
}
READ_ERROR_RESPONSES = {
    404: {"model": ErrorResponse},
    **VALIDATION_ERROR_RESPONSE,
}
CREATE_ERROR_RESPONSES = {
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    **VALIDATION_ERROR_RESPONSE,
}
MUTATION_ERROR_RESPONSES = CREATE_ERROR_RESPONSES
ResourceTypeParameter = Literal[
    "entity",
    "project",
    "topic",
    "topic_template",
    "connection_type",
    "view",
    "action",
    "calculation",
]


class CompositionFactory(Protocol):
    def __call__(self) -> AbstractAsyncContextManager[ApplicationServices]: ...


def create_app(*, composition_factory: CompositionFactory | None = None) -> FastAPI:
    """Create an API whose infrastructure is opened only inside ASGI lifespan."""

    selected_factory = composition_factory or _default_composition_factory

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with selected_factory() as services:
            app.state.services = services
            yield

    app = FastAPI(
        title="Manju MVP API",
        description=API_DESCRIPTION,
        version="0.1.0",
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    app.add_exception_handler(ApplicationError, application_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, request_validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unexpected_error_handler)
    _register_routes(app)
    return app


def _register_routes(app: FastAPI) -> None:
    @app.get(
        "/health",
        response_model=HealthResponse,
        tags=["system"],
        operation_id="health",
    )
    async def health() -> HealthResponse:
        """Confirm that the API lifespan and all required adapters started successfully."""

        return HealthResponse()

    @app.get(
        f"{API_PREFIX}/resources",
        response_model=ResourcePageResponse,
        responses=VALIDATION_ERROR_RESPONSE,
        tags=["resources"],
        operation_id="list_resources",
    )
    async def list_resources(
        request: Request,
        resource_type: Annotated[list[ResourceTypeParameter] | None, Query()] = None,
        status: Annotated[list[Literal["active"]] | None, Query()] = None,
        cursor: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> ResourcePageResponse:
        """List authoritative Resources with stable cursor pagination and optional filters."""

        page = await _services(request).list_resources(
            ResourceListInput(
                resource_types=frozenset(ResourceType(value) for value in (resource_type or ())),
                statuses=frozenset(ResourceStatus(value) for value in (status or ())),
                cursor=cursor,
                limit=limit,
            )
        )
        return ResourcePageResponse.from_port(page)

    @app.get(
        f"{API_PREFIX}/search/resources",
        response_model=ResourceFinderResponse,
        responses=VALIDATION_ERROR_RESPONSE,
        tags=["resources"],
        operation_id="find_resources",
    )
    async def find_resources(
        request: Request,
        q: Annotated[str, Query(min_length=1, max_length=256)],
        resource_type: Annotated[list[ResourceTypeParameter] | None, Query()] = None,
        scope_resource_id: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> ResourceFinderResponse:
        """Find scoped Resources through an exact, lexical, then semantic chain.

        A current lexical result short-circuits semantic lookup. Only a lexical miss calls the
        Embedding provider; an unavailable provider then returns an explicit degradation reason.
        Every projected hit and its current Semantic Card head are re-read from PostgreSQL.
        """

        try:
            finder_input = ResourceFinderInput(
                query=q,
                resource_types=frozenset(ResourceType(value) for value in (resource_type or ())),
                scope_resource_id=(
                    None if scope_resource_id is None else ResourceId(scope_resource_id)
                ),
                limit=limit,
            )
        except ValueError as error:
            raise ApplicationValidationError(str(error)) from error
        result = await _services(request).find_resources(finder_input)
        return ResourceFinderResponse.from_application(result)

    @app.get(
        f"{API_PREFIX}/resources/{{resource_id}}",
        response_model=ResourceResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="get_resource",
    )
    async def get_resource(
        request: Request,
        resource_id: Annotated[str, Path(min_length=1)],
    ) -> ResourceResponse:
        """Read current authoritative metadata for one Resource."""

        value = await _services(request).get_resource(_resource_id(resource_id))
        return ResourceResponse.from_port(value)

    @app.get(
        f"{API_PREFIX}/domains/{{root_id}}/graph",
        response_model=DomainGraphResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="get_domain_graph",
    )
    async def get_domain_graph(
        request: Request,
        root_id: Annotated[str, Path(min_length=1)],
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> DomainGraphResponse:
        """Read an authoritative, bounded one-hop Connection graph around a Domain.

        `pending_projection` reports whether the root's Neo4j projection is missing or stale;
        `truncated` reports that more direct Connections exist than the requested limit.
        """

        result = await _services(request).get_domain_graph(
            DomainGraphInput(root_resource_id=_resource_id(root_id), limit=limit)
        )
        return DomainGraphResponse.from_application(result)

    @app.post(
        f"{API_PREFIX}/topic-templates",
        response_model=DefinitionDetailResponse,
        status_code=201,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_topic_template",
    )
    async def create_topic_template(
        request: Request,
        body: CreateTopicTemplateRequest,
    ) -> DefinitionDetailResponse:
        """Create a version-one SQL TopicTemplate with a closed Property schema."""

        detail = await _services(request).modeling.create_topic_template(body.to_application())
        return DefinitionDetailResponse.from_application(detail)

    @app.post(
        f"{API_PREFIX}/connection-types",
        response_model=DefinitionDetailResponse,
        status_code=201,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_connection_type",
    )
    async def create_connection_type(
        request: Request,
        body: CreateConnectionTypeRequest,
    ) -> DefinitionDetailResponse:
        """Create a version-one ConnectionType and its permitted Domain endpoints."""

        detail = await _services(request).modeling.create_connection_type(body.to_application())
        return DefinitionDetailResponse.from_application(detail)

    @app.get(
        f"{API_PREFIX}/connection-type-structures",
        response_model=ConnectionTypeStructureCatalogResponse,
        tags=["modeling"],
        operation_id="list_connection_type_structures",
    )
    async def list_connection_type_structures() -> ConnectionTypeStructureCatalogResponse:
        """List the closed endpoint signatures accepted for new ConnectionTypes."""

        return ConnectionTypeStructureCatalogResponse.from_port()

    @app.get(
        f"{API_PREFIX}/connection-types",
        response_model=ConnectionTypeCatalogPageResponse,
        responses=VALIDATION_ERROR_RESPONSE,
        tags=["modeling"],
        operation_id="list_connection_types",
    )
    async def list_connection_types(
        request: Request,
        cursor: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> ConnectionTypeCatalogPageResponse:
        """List active ConnectionTypes and whether each may be selected by customers."""

        page = await _services(request).list_connection_types(
            ConnectionTypeListInput(cursor=cursor, limit=limit)
        )
        return ConnectionTypeCatalogPageResponse.from_application(page)

    @app.get(
        f"{API_PREFIX}/connections",
        response_model=ConnectionPageResponse,
        responses=VALIDATION_ERROR_RESPONSE,
        tags=["resources"],
        operation_id="list_connections",
    )
    async def list_connections(
        request: Request,
        cursor: Annotated[
            str | None, Query(min_length=1, max_length=3 * RESOURCE_ID_MAX_LENGTH + 2)
        ] = None,
        limit: Annotated[int, Query(ge=1, le=MAX_CONNECTION_PAGE)] = MAX_CONNECTION_PAGE,
    ) -> ConnectionPageResponse:
        """Page through active Connection keys in source, type, target order."""

        page = await _services(request).list_connections(
            ConnectionListInput(cursor=cursor, limit=limit)
        )
        return ConnectionPageResponse.from_application(page)

    @app.post(
        f"{API_PREFIX}/connections",
        response_model=CreateConnectionResponse,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_connection",
    )
    async def create_connection(
        request: Request,
        body: CreateConnectionRequest,
    ) -> CreateConnectionResponse:
        """Idempotently create a structural Connection between two Domain endpoints."""

        result = await _services(request).modeling.create_connection(body.to_application())
        return CreateConnectionResponse.from_application(result)

    @app.delete(
        f"{API_PREFIX}/connections",
        response_model=RemoveConnectionResponse,
        responses=MUTATION_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="remove_connection",
    )
    async def remove_connection(
        request: Request,
        body: RemoveConnectionRequest,
    ) -> RemoveConnectionResponse:
        """Idempotently remove the exact structural Connection supplied in the request body."""

        result = await _services(request).modeling.remove_connection(body.to_application())
        return RemoveConnectionResponse.from_application(result)

    @app.put(
        f"{API_PREFIX}/connections",
        response_model=ReplaceConnectionResponse,
        responses=MUTATION_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="replace_connection",
    )
    async def replace_connection(
        request: Request,
        body: ReplaceConnectionRequest,
    ) -> ReplaceConnectionResponse:
        """Atomically replace one exact Connection key with another validated Connection."""

        result = await _services(request).modeling.replace_connection(body.to_application())
        return ReplaceConnectionResponse.from_application(result)

    @app.post(
        f"{API_PREFIX}/views",
        response_model=DefinitionDetailResponse,
        status_code=201,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_view",
    )
    async def create_view(
        request: Request,
        body: CreateViewRequest,
    ) -> DefinitionDetailResponse:
        """Create a version-one View Definition for a supported surface and layout."""

        detail = await _services(request).modeling.create_view(body.to_application())
        return DefinitionDetailResponse.from_application(detail)

    @app.post(
        f"{API_PREFIX}/projects",
        response_model=DomainResponse,
        status_code=201,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_project",
    )
    async def create_project(
        request: Request,
        body: CreateProjectRequest,
    ) -> DomainResponse:
        """Create a Project, optionally beneath another Project."""

        snapshot = await _services(request).modeling.create_project(body.to_application())
        return DomainResponse.from_port(snapshot)

    @app.post(
        f"{API_PREFIX}/topics",
        response_model=TopicDetailResponse,
        status_code=201,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_topic",
    )
    async def create_topic(
        request: Request,
        body: CreateTopicRequest,
    ) -> TopicDetailResponse:
        """Create a Topic governed by one exact TopicTemplate version."""

        detail = await _services(request).modeling.create_topic(body.to_application())
        return TopicDetailResponse.from_application(detail)

    @app.get(
        f"{API_PREFIX}/topics/{{resource_id}}",
        response_model=TopicDetailResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="get_topic",
    )
    async def get_topic_detail(
        request: Request,
        resource_id: Annotated[str, Path(min_length=1)],
    ) -> TopicDetailResponse:
        """Read authoritative Topic metadata and its governing TopicTemplate reference."""

        detail = await _services(request).get_topic_detail(_resource_id(resource_id))
        return TopicDetailResponse.from_application(detail)

    @app.get(
        f"{API_PREFIX}/topics/{{topic_id}}/entities",
        response_model=TopicEntityListPageResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="list_topic_entities",
    )
    async def list_topic_entities(
        request: Request,
        topic_id: Annotated[str, Path(min_length=1)],
        cursor: Annotated[str | None, Query(min_length=1)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> TopicEntityListPageResponse:
        """List Entities physically owned by a Topic, including their sparse Properties."""

        page = await _services(request).list_topic_entities(
            TopicEntityListInput(
                topic_resource_id=_resource_id(topic_id),
                cursor=cursor,
                limit=limit,
            )
        )
        return TopicEntityListPageResponse.from_application(page)

    @app.post(
        f"{API_PREFIX}/entities",
        response_model=DomainResponse,
        status_code=201,
        responses=CREATE_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="create_entity",
    )
    async def create_entity(
        request: Request,
        body: CreateEntityRequest,
    ) -> DomainResponse:
        """Create an Entity in exactly one Topic and validate its supplied Properties."""

        snapshot = await _services(request).modeling.create_entity(body.to_application())
        return DomainResponse.from_port(snapshot)

    @app.get(
        f"{API_PREFIX}/entities/{{resource_id}}",
        response_model=EntityDetailResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="get_entity",
    )
    async def get_entity_detail(
        request: Request,
        resource_id: Annotated[str, Path(min_length=1)],
    ) -> EntityDetailResponse:
        """Read an Entity with its TopicTemplate schema and current sparse Property values."""

        detail = await _services(request).get_entity_detail(_resource_id(resource_id))
        return EntityDetailResponse.from_application(detail)

    @app.patch(
        f"{API_PREFIX}/entities/{{resource_id}}/properties",
        response_model=DomainResponse,
        responses=MUTATION_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="update_entity_properties",
    )
    async def update_entity_properties(
        request: Request,
        resource_id: Annotated[str, Path(min_length=1)],
        body: UpdateEntityPropertiesRequest,
    ) -> DomainResponse:
        """Set or unset Entity Properties using optimistic `source_version` concurrency."""

        snapshot = await _services(request).modeling.update_entity_properties(
            body.to_application(_validated_resource_id(resource_id))
        )
        return DomainResponse.from_port(snapshot)

    @app.get(
        f"{API_PREFIX}/definitions/{{resource_id}}",
        response_model=DefinitionDetailResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="get_definition",
    )
    async def get_definition_detail(
        request: Request,
        resource_id: Annotated[str, Path(min_length=1)],
        version: Annotated[int | None, Query(ge=1)] = None,
    ) -> DefinitionDetailResponse:
        """Read the current or an explicitly requested immutable Definition version."""

        detail = await _services(request).get_definition(
            _resource_id(resource_id),
            version=version,
        )
        return DefinitionDetailResponse.from_application(detail)

    @app.put(
        f"{API_PREFIX}/view-bindings/{{target_resource_id}}/{{surface}}",
        response_model=ViewBindingResponse,
        responses=MUTATION_ERROR_RESPONSES,
        tags=["modeling"],
        operation_id="set_view_binding",
    )
    async def set_view_binding(
        request: Request,
        target_resource_id: Annotated[str, Path(min_length=1)],
        surface: ViewSurface,
        body: SetViewBindingRequest,
    ) -> ViewBindingResponse:
        """Create or replace the View selected for a Resource surface."""

        binding = await _services(request).modeling.set_view_binding(
            body.to_application(_validated_resource_id(target_resource_id), surface)
        )
        return ViewBindingResponse.from_port(binding)

    @app.get(
        f"{API_PREFIX}/view-bindings",
        response_model=ViewBindingPageResponse,
        responses=READ_ERROR_RESPONSES,
        tags=["resources"],
        operation_id="find_view_bindings",
    )
    async def find_view_bindings(
        request: Request,
        target_resource_id: Annotated[list[str], Query(min_length=1)],
        surface: ViewSurface | None = None,
    ) -> ViewBindingPageResponse:
        """Resolve View bindings for one or more target Resources and an optional surface."""

        values = await _services(request).find_view_bindings(
            FindViewBindingsInput(
                target_resource_ids=tuple(_resource_id(value) for value in target_resource_id),
                surface=surface,
            )
        )
        return ViewBindingPageResponse(
            items=tuple(ViewBindingResponse.from_port(value) for value in values)
        )


def _services(request: Request) -> ApplicationServices:
    services = request.app.state.services
    if not isinstance(services, ApplicationServices):
        raise RuntimeError("ASGI lifespan did not install ApplicationServices")
    return services


def _validated_resource_id(value: str) -> str:
    try:
        return validate_resource_id(value)
    except ValueError as error:
        raise ApplicationValidationError(str(error)) from error


def _resource_id(value: str) -> ResourceId:
    return ResourceId(_validated_resource_id(value))


def _default_composition_factory() -> AbstractAsyncContextManager[ApplicationServices]:
    # Importing composition is intentionally deferred until lifespan starts, so
    # importing this module never reads environment configuration or opens pools.
    from manju_backend.composition import open_application_services_from_environment

    return open_application_services_from_environment()
