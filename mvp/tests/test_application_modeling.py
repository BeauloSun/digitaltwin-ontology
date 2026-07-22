from __future__ import annotations

import asyncio
from datetime import date, datetime
from decimal import Decimal

import pytest

from manju_backend.application import (
    ApplicationInvariantError,
    ApplicationServices,
    ConnectionTypeListInput,
    ConnectionTypeNameConflictError,
    CreateConnectionInput,
    CreateConnectionTypeInput,
    CreateEntityInput,
    CreateProjectInput,
    CreateTopicInput,
    CreateTopicTemplateInput,
    CreateViewInput,
    FindViewBindingsInput,
    InvalidPropertiesError,
    InvalidReferenceError,
    ModelingService,
    RemoveConnectionInput,
    ReplaceConnectionInput,
    ResourceAlreadyExistsError,
    ResourceListInput,
    ResourceNotFoundError,
    SetViewBindingInput,
    TopicEntityListInput,
    TopicTemplatePropertyInput,
    UpdateEntityPropertiesInput,
    VersionConflictError,
    ViewFieldInput,
)
from manju_backend.ports import (
    PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
    ConnectionDirectionality,
    ConnectionEndpoint,
    ConnectionKey,
    ConnectionRemoveOutcome,
    ConnectionRemoveStatus,
    ConnectionReplacement,
    ConnectionReplaceOutcome,
    ConnectionReplaceStatus,
    ConnectionTypeSpec,
    ConnectionTypeStructure,
    ConnectionWrite,
    ConnectionWriteOutcome,
    ConnectionWriteStatus,
    CreateConnectionType,
    CreateEntity,
    CreateProject,
    CreateSqlTopic,
    CreateTopicTemplate,
    CreateView,
    DefinitionRef,
    DefinitionSnapshot,
    DefinitionVersionSnapshot,
    DefinitionWriteOutcome,
    DefinitionWriteStatus,
    DomainWriteOutcome,
    DomainWriteStatus,
    EntityPropertyPage,
    EntityPropertySnapshot,
    EntitySnapshot,
    ProjectSnapshot,
    PropertyDefinition,
    PropertyKind,
    PropertyValue,
    ResourceId,
    ResourcePage,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    SetViewBinding,
    SqlStorageBinding,
    StorageKind,
    TopicSnapshot,
    TopicTemplateSpec,
    UpdateEntityProperties,
    ViewBindingKey,
    ViewBindingSnapshot,
    ViewBindingTargetKind,
    ViewBindingWriteOutcome,
    ViewBindingWriteStatus,
    ViewLayout,
    ViewSpec,
    ViewSurface,
)


class _Definitions:
    def __init__(self) -> None:
        self.definitions: dict[ResourceId, DefinitionSnapshot] = {}
        self.versions: dict[DefinitionRef, DefinitionVersionSnapshot] = {}
        self.created_templates: list[CreateTopicTemplate] = []
        self.created_connection_types: list[CreateConnectionType] = []
        self.created_views: list[CreateView] = []
        self.create_status = DefinitionWriteStatus.CREATED

    async def get_definitions(
        self, resource_ids: tuple[ResourceId, ...]
    ) -> tuple[DefinitionSnapshot, ...]:
        return tuple(self.definitions[item] for item in resource_ids if item in self.definitions)

    async def get_definition_versions(
        self, refs: tuple[DefinitionRef, ...]
    ) -> tuple[DefinitionVersionSnapshot, ...]:
        return tuple(self.versions[item] for item in refs if item in self.versions)

    async def create_topic_template(self, command: CreateTopicTemplate) -> DefinitionWriteOutcome:
        self.created_templates.append(command)
        if self.create_status is DefinitionWriteStatus.ALREADY_EXISTS:
            return DefinitionWriteOutcome(command.resource_id, self.create_status)
        snapshot = _definition(command.resource_id, ResourceType("topic_template"))
        self.definitions[command.resource_id] = snapshot
        version = DefinitionVersionSnapshot(
            ref=snapshot.current_ref,
            resource_type=snapshot.resource.resource_type,
            spec=command.spec,
        )
        self.versions[version.ref] = version
        return DefinitionWriteOutcome(command.resource_id, self.create_status, snapshot)

    async def create_connection_type(self, command: CreateConnectionType) -> DefinitionWriteOutcome:
        self.created_connection_types.append(command)
        if self.create_status is DefinitionWriteStatus.ALREADY_EXISTS:
            return DefinitionWriteOutcome(command.resource_id, self.create_status)
        if self.create_status is DefinitionWriteStatus.NAME_CONFLICT:
            return DefinitionWriteOutcome(
                command.resource_id,
                self.create_status,
                existing_resource_id=ResourceId("connection-type-existing"),
            )
        snapshot = _definition(command.resource_id, ResourceType("connection_type"))
        self.definitions[command.resource_id] = snapshot
        self.versions[snapshot.current_ref] = DefinitionVersionSnapshot(
            ref=snapshot.current_ref,
            resource_type=snapshot.resource.resource_type,
            spec=command.spec,
        )
        return DefinitionWriteOutcome(command.resource_id, self.create_status, snapshot)

    async def create_view(self, command: CreateView) -> DefinitionWriteOutcome:
        self.created_views.append(command)
        snapshot = _definition(command.resource_id, ResourceType("view"))
        self.definitions[command.resource_id] = snapshot
        self.versions[snapshot.current_ref] = DefinitionVersionSnapshot(
            ref=snapshot.current_ref,
            resource_type=snapshot.resource.resource_type,
            spec=command.spec,
        )
        return DefinitionWriteOutcome(
            command.resource_id,
            DefinitionWriteStatus.CREATED,
            snapshot,
        )


class _Domains:
    def __init__(self) -> None:
        self.domains: dict[ResourceId, ProjectSnapshot | TopicSnapshot | EntitySnapshot] = {}
        self.created_projects: list[CreateProject] = []
        self.created_topics: list[CreateSqlTopic] = []
        self.created_entities: list[CreateEntity] = []
        self.updates: list[UpdateEntityProperties] = []
        self.update_outcome: DomainWriteOutcome | None = None

    async def get_domains(
        self, resource_ids: tuple[ResourceId, ...]
    ) -> tuple[ProjectSnapshot | TopicSnapshot | EntitySnapshot, ...]:
        return tuple(self.domains[item] for item in resource_ids if item in self.domains)

    async def create_project(self, command: CreateProject) -> DomainWriteOutcome:
        self.created_projects.append(command)
        snapshot = ProjectSnapshot(
            resource=_resource(command.resource_id, ResourceType("project")),
            parent_project_resource_id=command.parent_project_resource_id,
        )
        self.domains[command.resource_id] = snapshot
        return DomainWriteOutcome(command.resource_id, DomainWriteStatus.CREATED, snapshot)

    async def create_sql_topic(self, command: CreateSqlTopic) -> DomainWriteOutcome:
        self.created_topics.append(command)
        snapshot = TopicSnapshot(
            resource=_resource(command.resource_id, ResourceType("topic")),
            template_ref=command.template_ref,
            storage=SqlStorageBinding(command.storage_role),
            parent_topic_resource_id=command.parent_topic_resource_id,
        )
        self.domains[command.resource_id] = snapshot
        return DomainWriteOutcome(command.resource_id, DomainWriteStatus.CREATED, snapshot)

    async def create_entity(self, command: CreateEntity) -> DomainWriteOutcome:
        self.created_entities.append(command)
        snapshot = EntitySnapshot(
            resource=_resource(command.resource_id, ResourceType("entity")),
            owning_topic_resource_id=command.topic_resource_id,
        )
        self.domains[command.resource_id] = snapshot
        return DomainWriteOutcome(command.resource_id, DomainWriteStatus.CREATED, snapshot)

    async def update_entity_properties(self, command: UpdateEntityProperties) -> DomainWriteOutcome:
        self.updates.append(command)
        assert self.update_outcome is not None
        return self.update_outcome


class _Resources:
    def __init__(self, resources: tuple[ResourceSnapshot, ...] = ()) -> None:
        self.resources = {item.resource_id: item for item in resources}
        self.list_request = None

    async def get_resources(
        self, resource_ids: tuple[ResourceId, ...]
    ) -> tuple[ResourceSnapshot, ...]:
        return tuple(self.resources[item] for item in resource_ids if item in self.resources)

    async def list_resources(self, request: object) -> ResourcePage:
        self.list_request = request
        return ResourcePage(tuple(self.resources.values()))


class _Structured:
    def __init__(
        self,
        rows: tuple[EntityPropertySnapshot, ...] = (),
        topic_page: EntityPropertyPage | None = None,
    ) -> None:
        self.rows = rows
        self.topic_page = topic_page or EntityPropertyPage(())
        self.topic_requests: list[object] = []

    async def read_entities(self, request: object) -> tuple[EntityPropertySnapshot, ...]:
        return self.rows

    async def query_topic(self, request: object) -> EntityPropertyPage:
        self.topic_requests.append(request)
        return self.topic_page


class _Views:
    def __init__(self) -> None:
        self.set_outcome: ViewBindingWriteOutcome | None = None
        self.bindings: tuple[ViewBindingSnapshot, ...] = ()
        self.set_commands: list[SetViewBinding] = []

    async def set_view_binding(self, command: SetViewBinding) -> ViewBindingWriteOutcome:
        self.set_commands.append(command)
        assert self.set_outcome is not None
        return self.set_outcome

    async def find_view_bindings(self, query: object) -> tuple[ViewBindingSnapshot, ...]:
        return self.bindings


class _Connections:
    def __init__(
        self,
        status: ConnectionWriteStatus = ConnectionWriteStatus.CREATED,
        *,
        remove_status: ConnectionRemoveStatus = ConnectionRemoveStatus.REMOVED,
        replace_status: ConnectionReplaceStatus = ConnectionReplaceStatus.REPLACED,
    ) -> None:
        self.status = status
        self.remove_status = remove_status
        self.replace_status = replace_status
        self.writes: list[ConnectionWrite] = []
        self.removes: list[ConnectionKey] = []
        self.replacements: list[ConnectionReplacement] = []

    async def ensure_connections(
        self, connections: tuple[ConnectionWrite, ...]
    ) -> tuple[ConnectionWriteOutcome, ...]:
        self.writes.extend(connections)
        return tuple(ConnectionWriteOutcome(item.key, self.status) for item in connections)

    async def remove_connections(
        self, keys: tuple[ConnectionKey, ...]
    ) -> tuple[ConnectionRemoveOutcome, ...]:
        self.removes.extend(keys)
        return tuple(ConnectionRemoveOutcome(item, self.remove_status) for item in keys)

    async def replace_connection(
        self, replacement: ConnectionReplacement
    ) -> ConnectionReplaceOutcome:
        self.replacements.append(replacement)
        return ConnectionReplaceOutcome(
            replacement.current_key,
            replacement.replacement_key,
            self.replace_status,
        )


def test_topic_storage_role_is_injected_and_not_part_of_application_input() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions)
    service = _modeling(definitions, domains, views, storage_role="structured_data")
    request = CreateTopicInput(
        resource_id=ResourceId("topic-1"),
        name="Employees",
        description="",
        status=ResourceStatus("active"),
        template_ref=template.ref,
    )

    result = asyncio.run(service.create_topic(request))

    assert not hasattr(request, "storage_role")
    assert domains.created_topics[0].storage_role == "structured_data"
    assert not hasattr(result, "storage")
    assert result.template_ref == template.ref


def test_entity_json_property_map_is_converted_from_topic_template() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions, _all_property_definitions())
    domains.domains[ResourceId("topic-1")] = _topic(template.ref)
    service = _modeling(definitions, domains, views)

    asyncio.run(
        service.create_entity(
            CreateEntityInput(
                resource_id=ResourceId("entity-1"),
                topic_resource_id=ResourceId("topic-1"),
                name="Alice",
                description="",
                status=ResourceStatus("active"),
                property_values={
                    "text": "Engineer",
                    "integer": 42,
                    "decimal": "12.30",
                    "boolean": True,
                    "date": "2026-07-14",
                    "datetime": "2026-07-14T12:00:00Z",
                },
            )
        )
    )

    values = {item.key: item.value for item in domains.created_entities[0].property_values}
    assert values == {
        "text": "Engineer",
        "integer": 42,
        "decimal": Decimal("12.30"),
        "boolean": True,
        "date": date(2026, 7, 14),
        "datetime": datetime.fromisoformat("2026-07-14T12:00:00+00:00"),
    }


@pytest.mark.parametrize(
    ("values", "bad_key"),
    [
        ({}, "text"),
        ({"text": 5}, "text"),
        ({"text": "ok", "unknown": 1}, "unknown"),
        ({"text": "ok", "integer": True}, "integer"),
        ({"text": "ok", "datetime": "2026-07-14T12:00:00"}, "datetime"),
    ],
)
def test_entity_property_validation_fails_before_authoritative_write(
    values: dict[str, object], bad_key: str
) -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions, _all_property_definitions())
    domains.domains[ResourceId("topic-1")] = _topic(template.ref)
    service = _modeling(definitions, domains, views)

    with pytest.raises(InvalidPropertiesError) as captured:
        asyncio.run(
            service.create_entity(
                CreateEntityInput(
                    resource_id=ResourceId("entity-1"),
                    topic_resource_id=ResourceId("topic-1"),
                    name="Alice",
                    description="",
                    status=ResourceStatus("active"),
                    property_values=values,  # type: ignore[arg-type]
                )
            )
        )

    assert bad_key in captured.value.details["property_keys"]
    assert domains.created_entities == []


def test_update_maps_version_conflict_and_preserves_converted_command() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions, _all_property_definitions())
    topic = _topic(template.ref)
    entity = EntitySnapshot(
        resource=_resource(ResourceId("entity-1"), ResourceType("entity"), version=3),
        owning_topic_resource_id=topic.resource.resource_id,
    )
    domains.domains[topic.resource.resource_id] = topic
    domains.domains[entity.resource.resource_id] = entity
    domains.update_outcome = DomainWriteOutcome(
        entity.resource.resource_id,
        DomainWriteStatus.VERSION_CONFLICT,
        entity,
    )
    service = _modeling(definitions, domains, views)

    with pytest.raises(VersionConflictError) as captured:
        asyncio.run(
            service.update_entity_properties(
                UpdateEntityPropertiesInput(
                    entity_resource_id=entity.resource.resource_id,
                    expected_source_version=2,
                    set_values={"decimal": "99.25"},
                )
            )
        )

    assert captured.value.details["current_source_version"] == 3
    assert domains.updates[0].set_values == (PropertyValue("decimal", Decimal("99.25")),)


def test_modeling_creates_definition_project_and_view_binding() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    service = _modeling(definitions, domains, views)
    template = asyncio.run(
        service.create_topic_template(
            CreateTopicTemplateInput(
                resource_id=ResourceId("template-1"),
                name="Employees",
                description="",
                status=ResourceStatus("active"),
                properties=(TopicTemplatePropertyInput("name", "Name", PropertyKind.TEXT, True),),
            )
        )
    )
    view = asyncio.run(
        service.create_view(
            CreateViewInput(
                resource_id=ResourceId("view-1"),
                name="Employee detail",
                description="",
                status=ResourceStatus("active"),
                surface=ViewSurface.DETAIL,
                layout=ViewLayout.FORM,
                fields=(ViewFieldInput("name"),),
            )
        )
    )
    project = asyncio.run(
        service.create_project(
            CreateProjectInput(
                resource_id=ResourceId("project-1"),
                name="Project",
                description="",
                status=ResourceStatus("active"),
            )
        )
    )
    key = ViewBindingKey(project.resource.resource_id, ViewSurface.DETAIL)
    binding = ViewBindingSnapshot(
        key=key,
        target_kind=ViewBindingTargetKind.DOMAIN,
        view_ref=view.version.ref,
        binding_version=0,
    )
    views.set_outcome = ViewBindingWriteOutcome(key, ViewBindingWriteStatus.SET, binding)

    result = asyncio.run(
        service.set_view_binding(
            SetViewBindingInput(
                target_resource_id=project.resource.resource_id,
                surface=ViewSurface.DETAIL,
                target_kind=ViewBindingTargetKind.DOMAIN,
                view_ref=view.version.ref,
            )
        )
    )

    assert isinstance(template.version.spec, TopicTemplateSpec)
    assert template.version.spec.storage_kind is StorageKind.SQL
    assert isinstance(view.version.spec, ViewSpec)
    assert result == binding


def test_duplicate_create_is_mapped_to_application_conflict() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    definitions.create_status = DefinitionWriteStatus.ALREADY_EXISTS
    service = _modeling(definitions, domains, views)
    request = CreateTopicTemplateInput(
        resource_id=ResourceId("template-1"),
        name="Employees",
        description="",
        status=ResourceStatus("active"),
        properties=(),
    )

    with pytest.raises(ResourceAlreadyExistsError):
        asyncio.run(service.create_topic_template(request))


def test_application_reads_definition_entity_resource_page_and_bindings() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(
        definitions,
        (PropertyDefinition("name", "Name", PropertyKind.TEXT, True),),
    )
    topic = _topic(template.ref)
    entity = EntitySnapshot(
        resource=_resource(ResourceId("entity-1"), ResourceType("entity"), version=2),
        owning_topic_resource_id=topic.resource.resource_id,
    )
    domains.domains[topic.resource.resource_id] = topic
    domains.domains[entity.resource.resource_id] = entity
    row = EntityPropertySnapshot(
        entity_resource_id=entity.resource.resource_id,
        topic_resource_id=topic.resource.resource_id,
        source_version=2,
        property_values=(PropertyValue("name", "Alice"),),
    )
    resources = _Resources((entity.resource,))
    key = ViewBindingKey(entity.resource.resource_id, ViewSurface.DETAIL)
    views.bindings = (
        ViewBindingSnapshot(
            key=key,
            target_kind=ViewBindingTargetKind.DOMAIN,
            view_ref=DefinitionRef(ResourceId("view-1"), 1),
            binding_version=0,
        ),
    )
    services = ApplicationServices(
        resource_registry=resources,
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=_Structured((row,)),
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )

    assert asyncio.run(services.get_resource(entity.resource.resource_id)) == entity.resource
    assert asyncio.run(services.get_definition(template.ref.resource_id)).version == template
    detail = asyncio.run(services.get_entity_detail(entity.resource.resource_id))
    assert detail.property_definitions == template.spec.properties
    assert detail.property_values == row.property_values
    page = asyncio.run(
        services.list_resources(
            ResourceListInput(resource_types=frozenset({ResourceType("entity")}))
        )
    )
    assert page.items == (entity.resource,)
    bindings = asyncio.run(
        services.find_view_bindings(
            FindViewBindingsInput((entity.resource.resource_id,), ViewSurface.DETAIL)
        )
    )
    assert bindings == views.bindings


def test_topic_entity_page_hydrates_resources_and_keeps_property_order() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions)
    topic = _topic(template.ref)
    domains.domains[topic.resource.resource_id] = topic
    first = _resource(ResourceId("entity-1"), ResourceType("entity"), version=2)
    second = _resource(ResourceId("entity-2"), ResourceType("entity"), version=3)
    property_page = EntityPropertyPage(
        items=(
            EntityPropertySnapshot(
                entity_resource_id=first.resource_id,
                topic_resource_id=topic.resource.resource_id,
                source_version=2,
                property_values=(PropertyValue("name", "Alice"),),
            ),
            EntityPropertySnapshot(
                entity_resource_id=second.resource_id,
                topic_resource_id=topic.resource.resource_id,
                source_version=3,
                property_values=(PropertyValue("name", "Bob"),),
            ),
        ),
        next_cursor="next-page",
    )
    structured = _Structured(topic_page=property_page)
    services = ApplicationServices(
        resource_registry=_Resources((first, second)),
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=structured,
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )
    request = TopicEntityListInput(
        topic_resource_id=topic.resource.resource_id,
        cursor="current-page",
        limit=25,
    )

    page = asyncio.run(services.list_topic_entities(request))

    assert tuple(item.resource for item in page.items) == (first, second)
    assert page.items[0].property_values == (PropertyValue("name", "Alice"),)
    assert page.next_cursor == "next-page"
    query = structured.topic_requests[0]
    assert query.topic_resource_id == topic.resource.resource_id
    assert query.cursor == "current-page"
    assert query.limit == 25


def test_topic_entity_page_retries_a_transient_resource_version_change() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions)
    topic = _topic(template.ref)
    domains.domains[topic.resource.resource_id] = topic
    stale = _resource(ResourceId("entity-1"), ResourceType("entity"), version=1)
    current = _resource(ResourceId("entity-1"), ResourceType("entity"), version=2)
    property_page = EntityPropertyPage(
        items=(
            EntityPropertySnapshot(
                entity_resource_id=current.resource_id,
                topic_resource_id=topic.resource.resource_id,
                source_version=2,
                property_values=(),
            ),
        )
    )
    resources = _Resources((current,))
    resource_reads = 0

    async def get_resources_with_concurrent_update(
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[ResourceSnapshot, ...]:
        nonlocal resource_reads
        resource_reads += 1
        assert resource_ids == (current.resource_id,)
        return (stale if resource_reads == 1 else current,)

    resources.get_resources = get_resources_with_concurrent_update  # type: ignore[method-assign]
    structured = _Structured(topic_page=property_page)
    services = ApplicationServices(
        resource_registry=resources,
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=structured,
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )

    page = asyncio.run(
        services.list_topic_entities(TopicEntityListInput(topic.resource.resource_id))
    )

    assert page.items[0].resource.source_version == 2
    assert resource_reads == 2
    assert len(structured.topic_requests) == 2


def test_missing_application_reads_use_safe_not_found_error() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    services = ApplicationServices(
        resource_registry=_Resources(),
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=_Structured(),
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )

    with pytest.raises(ResourceNotFoundError):
        asyncio.run(services.get_resource(ResourceId("missing")))
    with pytest.raises(ResourceNotFoundError):
        asyncio.run(services.get_entity_detail(ResourceId("missing")))


def test_connection_type_creation_reuses_the_existing_definition_model() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    service = _modeling(definitions, domains, views)

    detail = asyncio.run(
        service.create_connection_type(
            CreateConnectionTypeInput(
                resource_id=ResourceId("connection-type-member"),
                name="Member of",
                description="",
                status=ResourceStatus("active"),
                structure_key=ConnectionTypeStructure.DIRECTED_ENTITY_TO_PROJECT,
            )
        )
    )

    assert detail.definition.resource.resource_type == "connection_type"
    assert definitions.created_connection_types[0].spec == detail.version.spec
    assert detail.version.spec == ConnectionTypeSpec(
        ConnectionDirectionality.DIRECTED,
        frozenset({ResourceType("entity")}),
        frozenset({ResourceType("project")}),
    )


def test_connection_type_catalog_marks_system_and_legacy_specs_non_selectable() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    specs = {
        TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID: ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("topic")}),
            frozenset({ResourceType("topic")}),
        ),
        ResourceId("connection-type-member"): ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
        ResourceId("connection-type-legacy"): ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity"), ResourceType("topic")}),
            frozenset({ResourceType("project")}),
        ),
    }
    resources: list[ResourceSnapshot] = []
    for resource_id, spec in specs.items():
        snapshot = _definition(resource_id, ResourceType("connection_type"))
        definitions.definitions[resource_id] = snapshot
        definitions.versions[snapshot.current_ref] = DefinitionVersionSnapshot(
            snapshot.current_ref,
            ResourceType("connection_type"),
            spec,
        )
        resources.append(snapshot.resource)
    registry = _Resources(tuple(resources))
    services = ApplicationServices(
        resource_registry=registry,
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=_Structured(),
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )

    page = asyncio.run(services.list_connection_types(ConnectionTypeListInput()))
    by_id = {item.detail.definition.resource.resource_id: item for item in page.items}
    assert by_id[TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID].system_managed is True
    assert by_id[TOPIC_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID].selectable is False
    assert by_id[ResourceId("connection-type-member")].selectable is True
    assert by_id[ResourceId("connection-type-legacy")].selectable is False
    assert registry.list_request.resource_types == frozenset({ResourceType("connection_type")})
    assert registry.list_request.statuses == frozenset({ResourceStatus("active")})


def test_connection_type_creation_rejects_name_conflict_and_reserved_identity() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    definitions.create_status = DefinitionWriteStatus.NAME_CONFLICT
    service = _modeling(definitions, domains, views)
    request = CreateConnectionTypeInput(
        resource_id=ResourceId("connection-type-member"),
        name="Member of",
        description="",
        status=ResourceStatus("active"),
        structure_key=ConnectionTypeStructure.DIRECTED_ENTITY_TO_PROJECT,
    )

    with pytest.raises(ConnectionTypeNameConflictError) as conflict:
        asyncio.run(service.create_connection_type(request))
    assert conflict.value.details["existing_resource_id"] == "connection-type-existing"

    reserved = CreateConnectionTypeInput(
        resource_id=PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
        name="Reserved",
        description="",
        status=ResourceStatus("active"),
        structure_key=ConnectionTypeStructure.DIRECTED_PROJECT_TO_PROJECT,
    )
    with pytest.raises(InvalidReferenceError, match="reserved"):
        asyncio.run(service.create_connection_type(reserved))


def test_directed_connection_validates_domain_types_before_graph_write() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("entity-1")] = EntitySnapshot(
        _resource(ResourceId("entity-1"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    domains.domains[ResourceId("project-1")] = ProjectSnapshot(
        _resource(ResourceId("project-1"), ResourceType("project"))
    )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)

    result = asyncio.run(
        service.create_connection(
            CreateConnectionInput(
                ResourceId("entity-1"),
                ResourceId("connection-type-1"),
                ResourceId("project-1"),
            )
        )
    )

    assert result.status == "created"
    assert connections.writes == [
        ConnectionWrite(
            key=ConnectionKey(
                ResourceId("entity-1"),
                ResourceId("connection-type-1"),
                ResourceId("project-1"),
            ),
            source=ConnectionEndpoint(ResourceId("entity-1"), ResourceType("entity"), 1),
            target=ConnectionEndpoint(ResourceId("project-1"), ResourceType("project"), 1),
        )
    ]

    with pytest.raises(InvalidReferenceError):
        asyncio.run(
            service.create_connection(
                CreateConnectionInput(
                    ResourceId("project-1"),
                    ResourceId("connection-type-1"),
                    ResourceId("entity-1"),
                )
            )
        )
    assert len(connections.writes) == 1


def test_legacy_multi_endpoint_connection_type_cannot_create_graph_edge() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity"), ResourceType("topic")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("entity-1")] = EntitySnapshot(
        _resource(ResourceId("entity-1"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    domains.domains[ResourceId("project-1")] = ProjectSnapshot(
        _resource(ResourceId("project-1"), ResourceType("project"))
    )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)

    with pytest.raises(InvalidReferenceError, match="customer-selectable structure"):
        asyncio.run(
            service.create_connection(
                CreateConnectionInput(
                    ResourceId("entity-1"),
                    ResourceId("connection-type-1"),
                    ResourceId("project-1"),
                )
            )
        )

    assert connections.writes == []


def test_inactive_connection_type_cannot_create_but_can_remove_existing_edge() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
        status="inactive",
    )
    domains.domains[ResourceId("entity-1")] = EntitySnapshot(
        _resource(ResourceId("entity-1"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    domains.domains[ResourceId("project-1")] = ProjectSnapshot(
        _resource(ResourceId("project-1"), ResourceType("project"))
    )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)
    create = CreateConnectionInput(
        ResourceId("entity-1"),
        ResourceId("connection-type-1"),
        ResourceId("project-1"),
    )

    with pytest.raises(InvalidReferenceError, match="not active"):
        asyncio.run(service.create_connection(create))
    assert connections.writes == []

    removed = asyncio.run(
        service.remove_connection(
            RemoveConnectionInput(
                create.source_resource_id,
                create.connection_type_resource_id,
                create.target_resource_id,
            )
        )
    )
    assert removed.status == "removed"

    with pytest.raises(InvalidReferenceError, match="not active"):
        asyncio.run(
            service.replace_connection(
                ReplaceConnectionInput(
                    current=RemoveConnectionInput(
                        create.source_resource_id,
                        create.connection_type_resource_id,
                        create.target_resource_id,
                    ),
                    replacement=create,
                )
            )
        )
    assert connections.replacements == []


def test_symmetric_connection_accepts_reverse_type_pair_and_normalizes_identity() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.SYMMETRIC,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("z-project")] = ProjectSnapshot(
        _resource(ResourceId("z-project"), ResourceType("project"))
    )
    domains.domains[ResourceId("a-entity")] = EntitySnapshot(
        _resource(ResourceId("a-entity"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    connections = _Connections(ConnectionWriteStatus.ALREADY_EXISTS)
    service = _modeling(definitions, domains, views, connections=connections)

    result = asyncio.run(
        service.create_connection(
            CreateConnectionInput(
                ResourceId("z-project"),
                ResourceId("connection-type-1"),
                ResourceId("a-entity"),
            )
        )
    )

    assert result.status == "already_exists"
    assert result.key.source_resource_id == "a-entity"
    assert result.key.target_resource_id == "z-project"


def test_connection_missing_domain_then_immediately_writes_validated_endpoint_stubs() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("entity-1")] = EntitySnapshot(
        _resource(ResourceId("entity-1"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    service = _modeling(definitions, domains, views, connections=_Connections())
    request = CreateConnectionInput(
        ResourceId("entity-1"),
        ResourceId("connection-type-1"),
        ResourceId("missing-project"),
    )
    with pytest.raises(ResourceNotFoundError):
        asyncio.run(service.create_connection(request))

    domains.domains[ResourceId("missing-project")] = ProjectSnapshot(
        _resource(ResourceId("missing-project"), ResourceType("project"))
    )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)

    result = asyncio.run(service.create_connection(request))

    assert result.status == "created"
    assert connections.writes[0].source == ConnectionEndpoint(
        ResourceId("entity-1"), ResourceType("entity"), 1
    )
    assert connections.writes[0].target == ConnectionEndpoint(
        ResourceId("missing-project"), ResourceType("project"), 1
    )


def test_public_connection_commands_reject_system_hierarchy_types() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    for resource_id in ("project-parent", "project-child"):
        domains.domains[ResourceId(resource_id)] = ProjectSnapshot(
            _resource(ResourceId(resource_id), ResourceType("project"))
        )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)
    current = RemoveConnectionInput(
        ResourceId("project-parent"),
        PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
        ResourceId("project-child"),
    )
    replacement = CreateConnectionInput(
        ResourceId("project-child"),
        PROJECT_HIERARCHY_CONNECTION_TYPE_RESOURCE_ID,
        ResourceId("project-parent"),
    )

    with pytest.raises(InvalidReferenceError, match="System hierarchy"):
        asyncio.run(service.create_connection(replacement))
    with pytest.raises(InvalidReferenceError, match="System hierarchy"):
        asyncio.run(service.remove_connection(current))
    with pytest.raises(InvalidReferenceError, match="System hierarchy"):
        asyncio.run(
            service.replace_connection(
                ReplaceConnectionInput(current=current, replacement=replacement)
            )
        )

    assert connections.writes == []
    assert connections.removes == []
    assert connections.replacements == []


def test_connection_removal_matches_the_graph_key_without_recanonicalizing_it() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.SYMMETRIC,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("z-project")] = ProjectSnapshot(
        _resource(ResourceId("z-project"), ResourceType("project"))
    )
    domains.domains[ResourceId("a-entity")] = EntitySnapshot(
        _resource(ResourceId("a-entity"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    connections = _Connections(remove_status=ConnectionRemoveStatus.NOT_FOUND)
    service = _modeling(definitions, domains, views, connections=connections)

    result = asyncio.run(
        service.remove_connection(
            RemoveConnectionInput(
                ResourceId("z-project"),
                ResourceId("connection-type-1"),
                ResourceId("a-entity"),
            )
        )
    )

    exact_graph_key = ConnectionKey(
        ResourceId("z-project"),
        ResourceId("connection-type-1"),
        ResourceId("a-entity"),
    )
    assert connections.removes == [exact_graph_key]
    assert result.key == exact_graph_key
    assert result.status == "not_found"


def test_connection_replacement_keeps_current_exact_and_canonicalizes_replacement() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.SYMMETRIC,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("z-project")] = ProjectSnapshot(
        _resource(ResourceId("z-project"), ResourceType("project"))
    )
    for resource_id in ("a-entity", "b-entity"):
        domains.domains[ResourceId(resource_id)] = EntitySnapshot(
            _resource(ResourceId(resource_id), ResourceType("entity")),
            ResourceId("topic-1"),
        )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)

    result = asyncio.run(
        service.replace_connection(
            ReplaceConnectionInput(
                current=RemoveConnectionInput(
                    ResourceId("z-project"),
                    ResourceId("connection-type-1"),
                    ResourceId("a-entity"),
                ),
                replacement=CreateConnectionInput(
                    ResourceId("z-project"),
                    ResourceId("connection-type-1"),
                    ResourceId("b-entity"),
                ),
            )
        )
    )

    expected = ConnectionReplacement(
        current_key=ConnectionKey(
            ResourceId("z-project"),
            ResourceId("connection-type-1"),
            ResourceId("a-entity"),
        ),
        replacement_key=ConnectionKey(
            ResourceId("b-entity"),
            ResourceId("connection-type-1"),
            ResourceId("z-project"),
        ),
        replacement_source=ConnectionEndpoint(ResourceId("b-entity"), ResourceType("entity"), 1),
        replacement_target=ConnectionEndpoint(ResourceId("z-project"), ResourceType("project"), 1),
    )
    assert connections.replacements == [expected]
    assert result.current_key == expected.current_key
    assert result.replacement_key == expected.replacement_key
    assert result.status == "replaced"


def test_connection_replacement_carries_validated_endpoint_stubs() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    _install_connection_type(
        definitions,
        ConnectionTypeSpec(
            ConnectionDirectionality.DIRECTED,
            frozenset({ResourceType("entity")}),
            frozenset({ResourceType("project")}),
        ),
    )
    domains.domains[ResourceId("entity-1")] = EntitySnapshot(
        _resource(ResourceId("entity-1"), ResourceType("entity")),
        ResourceId("topic-1"),
    )
    for resource_id in ("project-1", "project-2"):
        domains.domains[ResourceId(resource_id)] = ProjectSnapshot(
            _resource(ResourceId(resource_id), ResourceType("project"))
        )
    connections = _Connections()
    service = _modeling(definitions, domains, views, connections=connections)

    result = asyncio.run(
        service.replace_connection(
            ReplaceConnectionInput(
                current=RemoveConnectionInput(
                    ResourceId("entity-1"),
                    ResourceId("connection-type-1"),
                    ResourceId("project-1"),
                ),
                replacement=CreateConnectionInput(
                    ResourceId("entity-1"),
                    ResourceId("connection-type-1"),
                    ResourceId("project-2"),
                ),
            )
        )
    )

    assert result.status == "replaced"
    assert connections.replacements[0].replacement_source == ConnectionEndpoint(
        ResourceId("entity-1"), ResourceType("entity"), 1
    )
    assert connections.replacements[0].replacement_target == ConnectionEndpoint(
        ResourceId("project-2"), ResourceType("project"), 1
    )


def test_entity_detail_rejects_a_mixed_metadata_and_property_version() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions)
    topic = _topic(template.ref)
    entity = EntitySnapshot(
        resource=_resource(ResourceId("entity-1"), ResourceType("entity"), version=2),
        owning_topic_resource_id=topic.resource.resource_id,
    )
    domains.domains[topic.resource.resource_id] = topic
    domains.domains[entity.resource.resource_id] = entity
    stale_row = EntityPropertySnapshot(
        entity_resource_id=entity.resource.resource_id,
        topic_resource_id=topic.resource.resource_id,
        source_version=1,
        property_values=(),
    )
    services = ApplicationServices(
        resource_registry=_Resources((entity.resource,)),
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=_Structured((stale_row,)),
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )

    with pytest.raises(ApplicationInvariantError, match="different versions"):
        asyncio.run(services.get_entity_detail(entity.resource.resource_id))


def test_entity_detail_retries_a_transient_concurrent_version_change() -> None:
    definitions, domains, views = _Definitions(), _Domains(), _Views()
    template = _install_template(definitions)
    topic = _topic(template.ref)
    stale_entity = EntitySnapshot(
        resource=_resource(ResourceId("entity-1"), ResourceType("entity"), version=1),
        owning_topic_resource_id=topic.resource.resource_id,
    )
    current_entity = EntitySnapshot(
        resource=_resource(ResourceId("entity-1"), ResourceType("entity"), version=2),
        owning_topic_resource_id=topic.resource.resource_id,
    )
    domains.domains[topic.resource.resource_id] = topic
    domains.domains[current_entity.resource.resource_id] = current_entity
    entity_reads = 0
    original_get_domains = domains.get_domains

    async def get_domains_with_concurrent_update(
        resource_ids: tuple[ResourceId, ...],
    ) -> tuple[ProjectSnapshot | TopicSnapshot | EntitySnapshot, ...]:
        nonlocal entity_reads
        if resource_ids == (current_entity.resource.resource_id,):
            entity_reads += 1
            return (stale_entity if entity_reads == 1 else current_entity,)
        return await original_get_domains(resource_ids)

    domains.get_domains = get_domains_with_concurrent_update  # type: ignore[method-assign]
    current_row = EntityPropertySnapshot(
        entity_resource_id=current_entity.resource.resource_id,
        topic_resource_id=topic.resource.resource_id,
        source_version=2,
        property_values=(),
    )
    services = ApplicationServices(
        resource_registry=_Resources((current_entity.resource,)),
        definition_catalog=definitions,
        domain_catalog=domains,
        structured_entity_query=_Structured((current_row,)),
        view_binding_catalog=views,
        modeling=_modeling(definitions, domains, views),
    )

    detail = asyncio.run(services.get_entity_detail(current_entity.resource.resource_id))

    assert detail.resource.source_version == 2
    assert entity_reads == 2


def _modeling(
    definitions: _Definitions,
    domains: _Domains,
    views: _Views,
    *,
    storage_role: str = "structured_data",
    connections: _Connections | None = None,
) -> ModelingService:
    return ModelingService(
        definition_catalog=definitions,
        definition_commands=definitions,
        domain_catalog=domains,
        domain_commands=domains,
        view_binding_commands=views,
        sql_storage_role=storage_role,
        connection_commands=connections,
    )


def _resource(
    resource_id: ResourceId,
    resource_type: ResourceType,
    *,
    version: int = 1,
    status: str = "active",
) -> ResourceSnapshot:
    return ResourceSnapshot(
        resource_id=resource_id,
        resource_type=resource_type,
        name=str(resource_id),
        description="",
        status=ResourceStatus(status),
        source_version=version,
    )


def _definition(
    resource_id: ResourceId,
    resource_type: ResourceType,
    *,
    status: str = "active",
) -> DefinitionSnapshot:
    resource = _resource(resource_id, resource_type, status=status)
    return DefinitionSnapshot(resource, DefinitionRef(resource_id, resource.source_version))


def _install_template(
    definitions: _Definitions,
    properties: tuple[PropertyDefinition, ...] = (),
) -> DefinitionVersionSnapshot:
    snapshot = _definition(ResourceId("template-1"), ResourceType("topic_template"))
    version = DefinitionVersionSnapshot(
        ref=snapshot.current_ref,
        resource_type=snapshot.resource.resource_type,
        spec=TopicTemplateSpec(StorageKind.SQL, properties),
    )
    definitions.definitions[snapshot.resource.resource_id] = snapshot
    definitions.versions[version.ref] = version
    return version


def _install_connection_type(
    definitions: _Definitions,
    spec: ConnectionTypeSpec,
    *,
    status: str = "active",
) -> DefinitionVersionSnapshot:
    snapshot = _definition(
        ResourceId("connection-type-1"),
        ResourceType("connection_type"),
        status=status,
    )
    version = DefinitionVersionSnapshot(
        ref=snapshot.current_ref,
        resource_type=snapshot.resource.resource_type,
        spec=spec,
    )
    definitions.definitions[snapshot.resource.resource_id] = snapshot
    definitions.versions[version.ref] = version
    return version


def _topic(template_ref: DefinitionRef) -> TopicSnapshot:
    return TopicSnapshot(
        resource=_resource(ResourceId("topic-1"), ResourceType("topic")),
        template_ref=template_ref,
        storage=SqlStorageBinding("structured_data"),
    )


def _all_property_definitions() -> tuple[PropertyDefinition, ...]:
    return (
        PropertyDefinition("text", "Text", PropertyKind.TEXT, True),
        PropertyDefinition("integer", "Integer", PropertyKind.INTEGER),
        PropertyDefinition("decimal", "Decimal", PropertyKind.DECIMAL),
        PropertyDefinition("boolean", "Boolean", PropertyKind.BOOLEAN),
        PropertyDefinition("date", "Date", PropertyKind.DATE),
        PropertyDefinition("datetime", "Datetime", PropertyKind.DATETIME),
    )
