"""Fixed MVP modeling operations composed from storage-neutral capability Ports."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Final

from manju_backend.ports import (
    SYSTEM_HIERARCHY_CONNECTION_TYPE_RESOURCE_IDS,
    ConnectionCommands,
    ConnectionDirectionality,
    ConnectionEndpoint,
    ConnectionKey,
    ConnectionRemoveStatus,
    ConnectionReplacement,
    ConnectionReplaceStatus,
    ConnectionTypeSpec,
    ConnectionWrite,
    ConnectionWriteStatus,
    CreateConnectionType,
    CreateEntity,
    CreateProject,
    CreateSqlTopic,
    CreateTopicTemplate,
    CreateView,
    DefinitionCatalog,
    DefinitionCommands,
    DefinitionRef,
    DefinitionVersionSnapshot,
    DefinitionWriteStatus,
    DomainCatalog,
    DomainCommands,
    DomainWriteStatus,
    EntitySnapshot,
    ProjectSnapshot,
    PropertyDefinition,
    PropertyKind,
    PropertyValue,
    ResourceId,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    SetViewBinding,
    StorageKind,
    TopicSnapshot,
    TopicTemplateSpec,
    UpdateEntityProperties,
    ViewBindingCommands,
    ViewBindingKey,
    ViewBindingSnapshot,
    ViewBindingWriteStatus,
    connection_type_structure_for_spec,
)

from .dto import (
    CreateConnectionInput,
    CreateConnectionResult,
    CreateConnectionTypeInput,
    CreateEntityInput,
    CreateProjectInput,
    CreateTopicInput,
    CreateTopicTemplateInput,
    CreateViewInput,
    DefinitionDetail,
    JsonScalar,
    RemoveConnectionInput,
    RemoveConnectionResult,
    ReplaceConnectionInput,
    ReplaceConnectionResult,
    SetViewBindingInput,
    TopicDetail,
    UpdateEntityPropertiesInput,
)
from .errors import (
    ApplicationInvariantError,
    ConnectionTypeNameConflictError,
    InvalidPropertiesError,
    InvalidReferenceError,
    ResourceAlreadyExistsError,
    ResourceNotFoundError,
    VersionConflictError,
    ViewBindingVersionConflictError,
)

_MIN_BIGINT: Final = -(2**63)
_MAX_BIGINT: Final = 2**63 - 1


class ModelingService:
    """Validate user-level modeling input before invoking authoritative commands."""

    def __init__(
        self,
        *,
        definition_catalog: DefinitionCatalog,
        definition_commands: DefinitionCommands,
        domain_catalog: DomainCatalog,
        domain_commands: DomainCommands,
        view_binding_commands: ViewBindingCommands,
        sql_storage_role: str,
        connection_commands: ConnectionCommands | None = None,
    ) -> None:
        if not isinstance(sql_storage_role, str) or not sql_storage_role.strip():
            raise ValueError("sql_storage_role must be a non-empty string")
        self._definition_catalog = definition_catalog
        self._definition_commands = definition_commands
        self._domain_catalog = domain_catalog
        self._domain_commands = domain_commands
        self._view_binding_commands = view_binding_commands
        self._connection_commands = connection_commands
        self._sql_storage_role = sql_storage_role.strip()

    async def create_topic_template(
        self,
        request: CreateTopicTemplateInput,
    ) -> DefinitionDetail:
        spec = TopicTemplateSpec(
            storage_kind=StorageKind.SQL,
            properties=tuple(item.to_port() for item in request.properties),
        )
        outcome = await self._definition_commands.create_topic_template(
            CreateTopicTemplate(
                resource_id=request.resource_id,
                name=request.name,
                description=request.description,
                status=request.status,
                spec=spec,
            )
        )
        if outcome.status is DefinitionWriteStatus.ALREADY_EXISTS:
            raise ResourceAlreadyExistsError(str(request.resource_id))
        if outcome.status is not DefinitionWriteStatus.CREATED or outcome.snapshot is None:
            raise ApplicationInvariantError("create TopicTemplate returned an invalid outcome")
        return DefinitionDetail(
            definition=outcome.snapshot,
            version=DefinitionVersionSnapshot(
                ref=outcome.snapshot.current_ref,
                resource_type=outcome.snapshot.resource.resource_type,
                spec=spec,
            ),
        )

    async def create_connection_type(
        self,
        request: CreateConnectionTypeInput,
    ) -> DefinitionDetail:
        if request.resource_id in SYSTEM_HIERARCHY_CONNECTION_TYPE_RESOURCE_IDS:
            raise InvalidReferenceError(
                "This ConnectionType Resource identity is reserved for Manju.",
                details={"resource_id": str(request.resource_id)},
            )
        spec = request.spec()
        outcome = await self._definition_commands.create_connection_type(
            CreateConnectionType(
                resource_id=request.resource_id,
                name=request.name,
                description=request.description,
                status=request.status,
                spec=spec,
            )
        )
        if outcome.status is DefinitionWriteStatus.ALREADY_EXISTS:
            raise ResourceAlreadyExistsError(str(request.resource_id))
        if outcome.status is DefinitionWriteStatus.NAME_CONFLICT:
            if outcome.existing_resource_id is None:
                raise ApplicationInvariantError(
                    "ConnectionType name conflict omitted the existing Resource identity"
                )
            raise ConnectionTypeNameConflictError(
                request.name,
                str(outcome.existing_resource_id),
            )
        if outcome.status is not DefinitionWriteStatus.CREATED or outcome.snapshot is None:
            raise ApplicationInvariantError("create ConnectionType returned an invalid outcome")
        return DefinitionDetail(
            definition=outcome.snapshot,
            version=DefinitionVersionSnapshot(
                ref=outcome.snapshot.current_ref,
                resource_type=outcome.snapshot.resource.resource_type,
                spec=spec,
            ),
        )

    async def create_view(self, request: CreateViewInput) -> DefinitionDetail:
        spec = request.spec()
        outcome = await self._definition_commands.create_view(
            CreateView(
                resource_id=request.resource_id,
                name=request.name,
                description=request.description,
                status=request.status,
                spec=spec,
            )
        )
        if outcome.status is DefinitionWriteStatus.ALREADY_EXISTS:
            raise ResourceAlreadyExistsError(str(request.resource_id))
        if outcome.status is not DefinitionWriteStatus.CREATED or outcome.snapshot is None:
            raise ApplicationInvariantError("create View returned an invalid outcome")
        return DefinitionDetail(
            definition=outcome.snapshot,
            version=DefinitionVersionSnapshot(
                ref=outcome.snapshot.current_ref,
                resource_type=outcome.snapshot.resource.resource_type,
                spec=spec,
            ),
        )

    async def create_project(self, request: CreateProjectInput) -> ProjectSnapshot:
        outcome = await self._domain_commands.create_project(
            CreateProject(
                resource_id=request.resource_id,
                name=request.name,
                description=request.description,
                status=request.status,
                parent_project_resource_id=request.parent_project_resource_id,
            )
        )
        if outcome.status is DomainWriteStatus.ALREADY_EXISTS:
            raise ResourceAlreadyExistsError(str(request.resource_id))
        if outcome.status is DomainWriteStatus.NOT_FOUND:
            missing = request.parent_project_resource_id or request.resource_id
            raise ResourceNotFoundError(str(missing), kind="Parent Project")
        if outcome.status is not DomainWriteStatus.CREATED or not isinstance(
            outcome.snapshot, ProjectSnapshot
        ):
            raise ApplicationInvariantError("create Project returned an invalid outcome")
        return outcome.snapshot

    async def create_topic(self, request: CreateTopicInput) -> TopicDetail:
        await self._get_topic_template(request.template_ref, missing_is_invariant=False)
        outcome = await self._domain_commands.create_sql_topic(
            CreateSqlTopic(
                resource_id=request.resource_id,
                name=request.name,
                description=request.description,
                status=request.status,
                template_ref=request.template_ref,
                storage_role=self._sql_storage_role,
                parent_topic_resource_id=request.parent_topic_resource_id,
            )
        )
        if outcome.status is DomainWriteStatus.ALREADY_EXISTS:
            raise ResourceAlreadyExistsError(str(request.resource_id))
        if outcome.status is DomainWriteStatus.TEMPLATE_NOT_FOUND:
            raise ResourceNotFoundError(str(request.template_ref.resource_id), kind="TopicTemplate")
        if outcome.status is DomainWriteStatus.NOT_FOUND:
            missing = request.parent_topic_resource_id or request.resource_id
            raise ResourceNotFoundError(str(missing), kind="Parent Topic")
        if outcome.status is DomainWriteStatus.INVALID_PROPERTIES:
            raise InvalidPropertiesError("The TopicTemplate exceeds SQL Topic limits.")
        if outcome.status is not DomainWriteStatus.CREATED or not isinstance(
            outcome.snapshot, TopicSnapshot
        ):
            raise ApplicationInvariantError("create Topic returned an invalid outcome")
        return TopicDetail(
            resource=outcome.snapshot.resource,
            template_ref=outcome.snapshot.template_ref,
            parent_topic_resource_id=outcome.snapshot.parent_topic_resource_id,
        )

    async def create_entity(self, request: CreateEntityInput) -> EntitySnapshot:
        topic, template = await self._topic_template_for_topic(request.topic_resource_id)
        property_values = _convert_property_map(
            request.property_values,
            template.properties,
            creating=True,
        )
        outcome = await self._domain_commands.create_entity(
            CreateEntity(
                resource_id=request.resource_id,
                topic_resource_id=topic.resource.resource_id,
                name=request.name,
                description=request.description,
                status=request.status,
                property_values=property_values,
            )
        )
        if outcome.status is DomainWriteStatus.ALREADY_EXISTS:
            raise ResourceAlreadyExistsError(str(request.resource_id))
        if outcome.status is DomainWriteStatus.NOT_FOUND:
            raise ResourceNotFoundError(str(request.topic_resource_id), kind="Topic")
        if outcome.status is DomainWriteStatus.INVALID_PROPERTIES:
            raise InvalidPropertiesError("Entity Properties do not match its TopicTemplate.")
        if outcome.status is not DomainWriteStatus.CREATED or not isinstance(
            outcome.snapshot, EntitySnapshot
        ):
            raise ApplicationInvariantError("create Entity returned an invalid outcome")
        return outcome.snapshot

    async def update_entity_properties(
        self,
        request: UpdateEntityPropertiesInput,
    ) -> EntitySnapshot:
        entity = await self._get_entity(request.entity_resource_id)
        _, template = await self._topic_template_for_topic(entity.owning_topic_resource_id)
        definitions = {item.key: item for item in template.properties}
        unknown_unsets = tuple(
            sorted(key for key in request.unset_property_keys if key not in definitions)
        )
        required_unsets = tuple(
            sorted(
                key
                for key in request.unset_property_keys
                if key in definitions and definitions[key].required
            )
        )
        if unknown_unsets:
            raise InvalidPropertiesError(
                "Properties are outside the Entity's TopicTemplate.",
                property_keys=unknown_unsets,
            )
        if required_unsets:
            raise InvalidPropertiesError(
                "Required Properties cannot be unset.",
                property_keys=required_unsets,
            )
        set_values = _convert_property_map(
            request.set_values,
            template.properties,
            creating=False,
        )
        outcome = await self._domain_commands.update_entity_properties(
            UpdateEntityProperties(
                entity_resource_id=request.entity_resource_id,
                expected_source_version=request.expected_source_version,
                set_values=set_values,
                unset_property_keys=request.unset_property_keys,
            )
        )
        if outcome.status is DomainWriteStatus.NOT_FOUND:
            raise ResourceNotFoundError(str(request.entity_resource_id), kind="Entity")
        if outcome.status is DomainWriteStatus.VERSION_CONFLICT:
            current_version = (
                outcome.snapshot.resource.source_version if outcome.snapshot is not None else None
            )
            raise VersionConflictError(str(request.entity_resource_id), current_version)
        if outcome.status is DomainWriteStatus.INVALID_PROPERTIES:
            raise InvalidPropertiesError("Entity Properties do not match its TopicTemplate.")
        if outcome.status is not DomainWriteStatus.UPDATED or not isinstance(
            outcome.snapshot, EntitySnapshot
        ):
            raise ApplicationInvariantError("update Entity returned an invalid outcome")
        return outcome.snapshot

    async def create_connection(
        self,
        request: CreateConnectionInput,
    ) -> CreateConnectionResult:
        """Validate semantics in PostgreSQL, then write the authoritative graph edge."""

        _reject_system_connection_type(request.connection_type_resource_id)
        commands = self._require_connection_commands()
        write = await self._canonical_connection_write(request)
        outcomes = await commands.ensure_connections((write,))
        if len(outcomes) != 1 or outcomes[0].key != write.key:
            raise ApplicationInvariantError("create Connection returned an invalid write outcome")
        outcome = outcomes[0]
        if outcome.status not in (
            ConnectionWriteStatus.CREATED,
            ConnectionWriteStatus.ALREADY_EXISTS,
        ):
            raise ApplicationInvariantError(
                "create Connection returned an unsupported write status"
            )
        return CreateConnectionResult(key=write.key, status=str(outcome.status))

    async def remove_connection(
        self,
        request: RemoveConnectionInput,
    ) -> RemoveConnectionResult:
        """Remove a canonical structural identity after authoritative validation."""

        _reject_system_connection_type(request.connection_type_resource_id)
        commands = self._require_connection_commands()
        key, _endpoint_ids = await self._existing_connection_key(request)
        outcomes = await commands.remove_connections((key,))
        if len(outcomes) != 1 or outcomes[0].key != key:
            raise ApplicationInvariantError("remove Connection returned an invalid write outcome")
        outcome = outcomes[0]
        if outcome.status not in (
            ConnectionRemoveStatus.REMOVED,
            ConnectionRemoveStatus.NOT_FOUND,
        ):
            raise ApplicationInvariantError(
                "remove Connection returned an unsupported write status"
            )
        return RemoveConnectionResult(key=key, status=str(outcome.status))

    async def replace_connection(
        self,
        request: ReplaceConnectionInput,
    ) -> ReplaceConnectionResult:
        """Atomically replace a Connection while keeping its structural identity explicit."""

        _reject_system_connection_type(request.current.connection_type_resource_id)
        _reject_system_connection_type(request.replacement.connection_type_resource_id)
        commands = self._require_connection_commands()
        current_key, _current_endpoint_ids = await self._existing_connection_key(request.current)
        replacement_write = await self._canonical_connection_write(request.replacement)
        outcome = await commands.replace_connection(
            ConnectionReplacement(
                current_key=current_key,
                replacement_key=replacement_write.key,
                replacement_source=replacement_write.source,
                replacement_target=replacement_write.target,
            )
        )
        if outcome.current_key != current_key or outcome.replacement_key != replacement_write.key:
            raise ApplicationInvariantError("replace Connection returned an invalid write outcome")
        if outcome.status not in (
            ConnectionReplaceStatus.REPLACED,
            ConnectionReplaceStatus.UNCHANGED,
            ConnectionReplaceStatus.NOT_FOUND,
        ):
            raise ApplicationInvariantError(
                "replace Connection returned an unsupported write status"
            )
        return ReplaceConnectionResult(
            current_key=current_key,
            replacement_key=replacement_write.key,
            status=str(outcome.status),
        )

    def _require_connection_commands(self) -> ConnectionCommands:
        commands = self._connection_commands
        if commands is None:
            raise ApplicationInvariantError("Connection commands are not configured")
        return commands

    async def _existing_connection_key(
        self,
        request: RemoveConnectionInput,
    ) -> tuple[ConnectionKey, tuple[ResourceId, ...]]:
        """Validate an identity from Graph output without reinterpreting its direction.

        A ConnectionType can be revised after a physical edge was written. Deletion
        and replacement therefore validate that the PostgreSQL Resources still exist,
        but match the current graph triple exactly instead of applying today's spec.
        """

        endpoint_ids = tuple(
            dict.fromkeys((request.source_resource_id, request.target_resource_id))
        )
        endpoints = await self._domain_catalog.get_domains(endpoint_ids)
        endpoint_resource_ids = {item.resource.resource_id for item in endpoints}
        missing = tuple(item for item in endpoint_ids if item not in endpoint_resource_ids)
        if missing:
            raise ResourceNotFoundError(str(missing[0]), kind="Domain endpoint")

        definitions = await self._definition_catalog.get_definitions(
            (request.connection_type_resource_id,)
        )
        if len(definitions) != 1 or definitions[0].resource.resource_type != ResourceType(
            "connection_type"
        ):
            raise ResourceNotFoundError(
                str(request.connection_type_resource_id),
                kind="ConnectionType",
            )
        return (
            ConnectionKey(
                source_resource_id=request.source_resource_id,
                connection_type_resource_id=request.connection_type_resource_id,
                target_resource_id=request.target_resource_id,
            ),
            endpoint_ids,
        )

    async def _canonical_connection_write(
        self,
        request: CreateConnectionInput | RemoveConnectionInput,
    ) -> ConnectionWrite:
        """Resolve PostgreSQL semantics into the one graph identity used by every command."""

        endpoint_ids = tuple(
            dict.fromkeys((request.source_resource_id, request.target_resource_id))
        )
        endpoints = await self._domain_catalog.get_domains(endpoint_ids)
        endpoints_by_id = {item.resource.resource_id: item.resource for item in endpoints}
        missing = tuple(item for item in endpoint_ids if item not in endpoints_by_id)
        if missing:
            raise ResourceNotFoundError(str(missing[0]), kind="Domain endpoint")

        definitions = await self._definition_catalog.get_definitions(
            (request.connection_type_resource_id,)
        )
        if len(definitions) != 1 or definitions[0].resource.resource_type != ResourceType(
            "connection_type"
        ):
            raise ResourceNotFoundError(
                str(request.connection_type_resource_id),
                kind="ConnectionType",
            )
        definition = definitions[0]
        if definition.resource.status != ResourceStatus("active"):
            raise InvalidReferenceError(
                "The selected ConnectionType is not active.",
                details={
                    "connection_type_resource_id": str(request.connection_type_resource_id),
                    "status": str(definition.resource.status),
                },
            )
        versions = await self._definition_catalog.get_definition_versions((definition.current_ref,))
        if len(versions) != 1 or not isinstance(versions[0].spec, ConnectionTypeSpec):
            raise ApplicationInvariantError(
                "ConnectionType references a missing or invalid current Definition version"
            )
        spec = versions[0].spec
        if connection_type_structure_for_spec(spec) is None:
            raise InvalidReferenceError(
                "The selected ConnectionType does not use a customer-selectable structure.",
                details={
                    "connection_type_resource_id": str(request.connection_type_resource_id),
                    "reason": "unrecognized_structure",
                },
            )

        source = endpoints_by_id[request.source_resource_id]
        target = endpoints_by_id[request.target_resource_id]
        forward_allowed = (
            source.resource_type in spec.allowed_source_types
            and target.resource_type in spec.allowed_target_types
        )
        reverse_allowed = (
            target.resource_type in spec.allowed_source_types
            and source.resource_type in spec.allowed_target_types
        )
        if spec.directionality is ConnectionDirectionality.DIRECTED:
            allowed = forward_allowed
        else:
            allowed = forward_allowed or reverse_allowed
        if not allowed:
            raise InvalidReferenceError(
                "The Domain endpoint types are not allowed by this ConnectionType.",
                details={
                    "source_resource_type": str(source.resource_type),
                    "target_resource_type": str(target.resource_type),
                    "connection_type_resource_id": str(request.connection_type_resource_id),
                },
            )

        source_id = request.source_resource_id
        target_id = request.target_resource_id
        if spec.directionality is ConnectionDirectionality.SYMMETRIC and str(target_id) < str(
            source_id
        ):
            source_id, target_id = target_id, source_id
        key = ConnectionKey(
            source_resource_id=source_id,
            connection_type_resource_id=request.connection_type_resource_id,
            target_resource_id=target_id,
        )
        return ConnectionWrite(
            key=key,
            source=_connection_endpoint(endpoints_by_id[source_id]),
            target=_connection_endpoint(endpoints_by_id[target_id]),
        )

    async def set_view_binding(
        self,
        request: SetViewBindingInput,
    ) -> ViewBindingSnapshot:
        key = ViewBindingKey(
            target_resource_id=request.target_resource_id,
            surface=request.surface,
        )
        outcome = await self._view_binding_commands.set_view_binding(
            SetViewBinding(
                key=key,
                target_kind=request.target_kind,
                view_ref=request.view_ref,
                expected_binding_version=request.expected_binding_version,
            )
        )
        if outcome.status is ViewBindingWriteStatus.NOT_FOUND:
            raise ResourceNotFoundError(str(request.target_resource_id), kind="View Binding")
        if outcome.status is ViewBindingWriteStatus.INVALID_TARGET:
            raise InvalidReferenceError(
                "The View Binding target does not match target_kind.",
                details={"target_resource_id": str(request.target_resource_id)},
            )
        if outcome.status is ViewBindingWriteStatus.VIEW_NOT_FOUND:
            raise ResourceNotFoundError(str(request.view_ref.resource_id), kind="View")
        if outcome.status is ViewBindingWriteStatus.VERSION_CONFLICT:
            current = outcome.snapshot.binding_version if outcome.snapshot is not None else None
            raise ViewBindingVersionConflictError(
                str(request.target_resource_id), str(request.surface), current
            )
        if outcome.status is not ViewBindingWriteStatus.SET or outcome.snapshot is None:
            raise ApplicationInvariantError("set View Binding returned an invalid outcome")
        return outcome.snapshot

    async def _get_entity(self, resource_id: ResourceId) -> EntitySnapshot:
        domains = await self._domain_catalog.get_domains((resource_id,))
        if len(domains) != 1 or not isinstance(domains[0], EntitySnapshot):
            raise ResourceNotFoundError(str(resource_id), kind="Entity")
        return domains[0]

    async def _topic_template_for_topic(
        self,
        topic_resource_id: ResourceId,
    ) -> tuple[TopicSnapshot, TopicTemplateSpec]:
        domains = await self._domain_catalog.get_domains((topic_resource_id,))
        if len(domains) != 1 or not isinstance(domains[0], TopicSnapshot):
            raise ResourceNotFoundError(str(topic_resource_id), kind="Topic")
        topic = domains[0]
        template = await self._get_topic_template(topic.template_ref, missing_is_invariant=True)
        return topic, template

    async def _get_topic_template(
        self,
        ref: DefinitionRef,
        *,
        missing_is_invariant: bool,
    ) -> TopicTemplateSpec:
        versions = await self._definition_catalog.get_definition_versions((ref,))
        if len(versions) != 1 or not isinstance(versions[0].spec, TopicTemplateSpec):
            if missing_is_invariant:
                raise ApplicationInvariantError("Topic references a missing TopicTemplate version")
            raise ResourceNotFoundError(str(ref.resource_id), kind="TopicTemplate")
        return versions[0].spec


def _convert_property_map(
    values: Mapping[str, JsonScalar],
    definitions: tuple[PropertyDefinition, ...],
    *,
    creating: bool,
) -> tuple[PropertyValue, ...]:
    supplied = dict(values)
    by_key = {item.key: item for item in definitions}
    unknown = tuple(sorted(set(supplied) - set(by_key)))
    if unknown:
        raise InvalidPropertiesError(
            "Properties are outside the Entity's TopicTemplate.",
            property_keys=unknown,
        )
    if creating:
        missing = tuple(
            item.key
            for item in definitions
            if item.required and (item.key not in supplied or supplied[item.key] is None)
        )
        if missing:
            raise InvalidPropertiesError(
                "Required Properties are missing.",
                property_keys=missing,
            )
    converted: list[PropertyValue] = []
    for definition in definitions:
        if definition.key not in supplied:
            continue
        converted.append(
            PropertyValue(
                key=definition.key,
                value=_convert_property_value(definition, supplied[definition.key]),
            )
        )
    return tuple(converted)


def _convert_property_value(
    definition: PropertyDefinition,
    value: JsonScalar,
) -> str | int | Decimal | bool | date | datetime | None:
    if value is None:
        if definition.required:
            raise InvalidPropertiesError(
                "Required Properties cannot be null.",
                property_keys=(definition.key,),
            )
        return None
    try:
        if definition.kind is PropertyKind.TEXT:
            if not isinstance(value, str):
                raise ValueError
            return value
        if definition.kind is PropertyKind.INTEGER:
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError
            if not _MIN_BIGINT <= value <= _MAX_BIGINT:
                raise ValueError
            return value
        if definition.kind is PropertyKind.DECIMAL:
            if isinstance(value, bool) or not isinstance(value, str | int | float):
                raise ValueError
            result = Decimal(str(value))
            if not result.is_finite():
                raise ValueError
            return result
        if definition.kind is PropertyKind.BOOLEAN:
            if not isinstance(value, bool):
                raise ValueError
            return value
        if definition.kind is PropertyKind.DATE:
            if not isinstance(value, str):
                raise ValueError
            return date.fromisoformat(value)
        if definition.kind is PropertyKind.DATETIME:
            if not isinstance(value, str):
                raise ValueError
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError
            return parsed
    except (InvalidOperation, ValueError, OverflowError) as error:
        raise InvalidPropertiesError(
            f"Property {definition.key!r} must be a valid {definition.kind} value.",
            property_keys=(definition.key,),
        ) from error
    raise ApplicationInvariantError(f"unsupported Property kind: {definition.kind}")


def _connection_endpoint(resource: ResourceSnapshot) -> ConnectionEndpoint:
    """Narrow authoritative Resource metadata to the graph endpoint contract."""

    return ConnectionEndpoint(
        resource_id=resource.resource_id,
        resource_type=resource.resource_type,
        source_version=resource.source_version,
    )


def _reject_system_connection_type(resource_id: ResourceId) -> None:
    if resource_id in SYSTEM_HIERARCHY_CONNECTION_TYPE_RESOURCE_IDS:
        raise InvalidReferenceError(
            "System hierarchy Connections are managed from Project or Topic parent data.",
            details={"connection_type_resource_id": str(resource_id)},
        )
