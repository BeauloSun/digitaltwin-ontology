"""Read-side facade exposed to the HTTP API and trusted internal adapters."""

from __future__ import annotations

from manju_backend.ports import (
    DOMAIN_RESOURCE_TYPES,
    SYSTEM_HIERARCHY_CONNECTION_TYPE_RESOURCE_IDS,
    AuthorizedGraphContextRequest,
    ConnectionCatalog,
    ConnectionGraph,
    ConnectionKey,
    ConnectionTypeSpec,
    DefinitionCatalog,
    DefinitionRef,
    Direction,
    DomainCatalog,
    EmbeddingProvider,
    EmbeddingProviderUnavailable,
    EmbeddingRequest,
    EntityPropertyRead,
    EntitySnapshot,
    ExactResourceLookupRequest,
    ExactResourceMatchKind,
    NeighborQuery,
    ResourceExactLookup,
    ResourceId,
    ResourceListRequest,
    ResourcePage,
    ResourceRegistry,
    ResourceSearch,
    ResourceSearchHit,
    ResourceSearchRequest,
    ResourceSearchScopeRequest,
    ResourceSnapshot,
    ResourceStatus,
    ResourceType,
    ScopedExactResourceSearchRequest,
    StructuredEntityQuery,
    TopicEntityQuery,
    TopicSnapshot,
    TopicTemplateSpec,
    ViewBindingCatalog,
    ViewBindingQuery,
    ViewBindingSnapshot,
    connection_type_structure_for_spec,
)
from manju_backend.ports.semantic_card_head import (
    SemanticCardHead,
    SemanticCardHeadCatalog,
)

from .dto import (
    ConnectionListInput,
    ConnectionPage,
    ConnectionTypeCatalogItem,
    ConnectionTypeCatalogPage,
    ConnectionTypeListInput,
    DefinitionDetail,
    DomainGraphInput,
    DomainGraphNode,
    DomainGraphResult,
    EntityDetail,
    FindViewBindingsInput,
    ResourceFinderDegradedReason,
    ResourceFinderHit,
    ResourceFinderInput,
    ResourceFinderMatchKind,
    ResourceFinderMode,
    ResourceFinderResult,
    ResourceListInput,
    TopicDetail,
    TopicEntityListInput,
    TopicEntityListItem,
    TopicEntityListPage,
    validate_resource_id,
)
from .errors import (
    ApplicationInvariantError,
    ApplicationValidationError,
    ResourceNotFoundError,
)
from .modeling import ModelingService


class ApplicationServices:
    """Application boundary consumed by inbound adapters.

    Writes remain grouped under ``modeling`` so an HTTP router cannot mistake a
    database adapter for a user-facing write capability.
    """

    def __init__(
        self,
        *,
        resource_registry: ResourceRegistry,
        definition_catalog: DefinitionCatalog,
        domain_catalog: DomainCatalog,
        structured_entity_query: StructuredEntityQuery,
        view_binding_catalog: ViewBindingCatalog,
        modeling: ModelingService,
        resource_exact_lookup: ResourceExactLookup | None = None,
        resource_search: ResourceSearch | None = None,
        embedding_provider: EmbeddingProvider | None = None,
        connection_graph: ConnectionGraph | None = None,
        connection_catalog: ConnectionCatalog | None = None,
        semantic_card_head_catalog: SemanticCardHeadCatalog | None = None,
    ) -> None:
        self._resource_registry = resource_registry
        self._definition_catalog = definition_catalog
        self._domain_catalog = domain_catalog
        self._structured_entity_query = structured_entity_query
        self._view_binding_catalog = view_binding_catalog
        self._resource_exact_lookup = resource_exact_lookup
        self._resource_search = resource_search
        self._embedding_provider = embedding_provider
        self._connection_graph = connection_graph
        self._connection_catalog = connection_catalog
        self._semantic_card_head_catalog = semantic_card_head_catalog
        self.modeling = modeling

    async def list_resources(self, request: ResourceListInput) -> ResourcePage:
        try:
            return await self._resource_registry.list_resources(
                ResourceListRequest(
                    resource_types=request.resource_types,
                    statuses=request.statuses,
                    cursor=request.cursor,
                    limit=request.limit,
                )
            )
        except ValueError as error:
            if request.cursor is None:
                raise
            raise ApplicationValidationError("Resource cursor is invalid.") from error

    async def list_connections(self, request: ConnectionListInput) -> ConnectionPage:
        """Read one page of active keys without waiting for graph projection."""
        if self._connection_catalog is None:
            raise ApplicationInvariantError("Connection catalog is not configured")

        # A vertical bar cannot occur in a validated Resource identity.
        after = None
        if request.cursor is not None:
            try:
                source, kind, target = request.cursor.split("|", 2)
                after = ConnectionKey(
                    ResourceId(validate_resource_id(source)),
                    ResourceId(validate_resource_id(kind)),
                    ResourceId(validate_resource_id(target)),
                )
            except ValueError as error:
                raise ApplicationValidationError("Connection cursor is invalid.") from error

        keys = await self._connection_catalog.list_connections(after=after, limit=request.limit + 1)
        items = keys[: request.limit]
        next_cursor = None
        if len(keys) > request.limit:
            last = items[-1]
            next_cursor = "|".join(
                (last.source_resource_id, last.connection_type_resource_id, last.target_resource_id)
            )
        return ConnectionPage(items, next_cursor)

    async def list_connection_types(
        self,
        request: ConnectionTypeListInput,
    ) -> ConnectionTypeCatalogPage:
        """List active ConnectionTypes with their current controlled-structure status."""

        try:
            resources = await self._resource_registry.list_resources(
                ResourceListRequest(
                    resource_types=frozenset({ResourceType("connection_type")}),
                    statuses=frozenset({ResourceStatus("active")}),
                    cursor=request.cursor,
                    limit=request.limit,
                )
            )
        except ValueError as error:
            if request.cursor is None:
                raise
            raise ApplicationValidationError("ConnectionType cursor is invalid.") from error

        if not resources.items:
            return ConnectionTypeCatalogPage((), resources.next_cursor)

        resource_ids = tuple(item.resource_id for item in resources.items)
        definitions = await self._definition_catalog.get_definitions(resource_ids)
        definitions_by_id = {item.resource.resource_id: item for item in definitions}
        if set(definitions_by_id) != set(resource_ids):
            raise ApplicationInvariantError(
                "an active ConnectionType Resource has no current Definition"
            )
        refs = tuple(definitions_by_id[item].current_ref for item in resource_ids)
        versions = await self._definition_catalog.get_definition_versions(refs)
        versions_by_ref = {item.ref: item for item in versions}
        if set(versions_by_ref) != set(refs):
            raise ApplicationInvariantError(
                "an active ConnectionType references a missing current version"
            )

        items: list[ConnectionTypeCatalogItem] = []
        for resource_id in resource_ids:
            definition = definitions_by_id[resource_id]
            version = versions_by_ref[definition.current_ref]
            if definition.resource.status != ResourceStatus("active") or not isinstance(
                version.spec, ConnectionTypeSpec
            ):
                raise ApplicationInvariantError(
                    "ConnectionType catalog returned invalid authoritative data"
                )
            system_managed = resource_id in SYSTEM_HIERARCHY_CONNECTION_TYPE_RESOURCE_IDS
            items.append(
                ConnectionTypeCatalogItem(
                    detail=DefinitionDetail(definition=definition, version=version),
                    system_managed=system_managed,
                    selectable=(
                        not system_managed
                        and connection_type_structure_for_spec(version.spec) is not None
                    ),
                )
            )
        return ConnectionTypeCatalogPage(tuple(items), resources.next_cursor)

    async def get_resource(self, resource_id: ResourceId) -> ResourceSnapshot:
        _require_resource_id(resource_id)
        resources = await self._resource_registry.get_resources((resource_id,))
        if len(resources) != 1:
            raise ResourceNotFoundError(str(resource_id))
        return resources[0]

    async def get_domain_graph(self, request: DomainGraphInput) -> DomainGraphResult:
        """Return a bounded, authoritative one-hop graph around any Domain.

        Neo4j discovers structural candidates, but PostgreSQL remains authoritative
        for every endpoint.  Only Connections re-read from the graph after endpoint
        confirmation are returned, so a stale candidate can never become a
        fabricated Connection in the response.
        """

        connection_graph = self._connection_graph
        if connection_graph is None:
            raise ApplicationInvariantError("Connection Graph is not configured")

        _require_resource_id(request.root_resource_id)
        roots = await self._domain_catalog.get_domains((request.root_resource_id,))
        if len(roots) != 1 or roots[0].resource.resource_type not in DOMAIN_RESOURCE_TYPES:
            raise ResourceNotFoundError(str(request.root_resource_id), kind="Domain")
        root = roots[0].resource

        candidates = await connection_graph.find_neighbors(
            NeighborQuery(
                frontier_resource_ids=(request.root_resource_id,),
                direction=Direction.BOTH,
                limit_per_seed=request.limit + 1,
                total_limit=request.limit + 1,
            )
        )
        if len(candidates) != len(set(candidates)):
            raise ApplicationInvariantError("Connection Graph returned duplicate candidates")
        for candidate in candidates:
            if request.root_resource_id not in (
                candidate.source_resource_id,
                candidate.target_resource_id,
            ):
                raise ApplicationInvariantError(
                    "Connection Graph returned a candidate outside the requested frontier"
                )

        truncated = len(candidates) > request.limit
        candidates = candidates[: request.limit]
        endpoint_ids = tuple(
            dict.fromkeys(
                endpoint
                for candidate in candidates
                for endpoint in (
                    candidate.source_resource_id,
                    candidate.target_resource_id,
                )
                if endpoint != request.root_resource_id
            )
        )
        endpoint_domains = (
            await self._domain_catalog.get_domains(endpoint_ids) if endpoint_ids else ()
        )
        authoritative_domains = {request.root_resource_id: root}
        for domain in endpoint_domains:
            if domain.resource.resource_type in DOMAIN_RESOURCE_TYPES:
                authoritative_domains[domain.resource.resource_id] = domain.resource

        authorized_ids = frozenset(authoritative_domains)
        confirmed_candidates = tuple(
            candidate
            for candidate in candidates
            if candidate.source_resource_id in authorized_ids
            and candidate.target_resource_id in authorized_ids
        )
        context = await connection_graph.read_context(
            AuthorizedGraphContextRequest(
                authorized_domain_resource_ids=authorized_ids,
                connection_keys=confirmed_candidates,
            )
        )
        requested_keys = set(confirmed_candidates)
        connection_keys = tuple(item.key for item in context.connections)
        if any(key not in requested_keys for key in connection_keys):
            raise ApplicationInvariantError("Connection Graph returned an unrequested Connection")

        projected_domains = {item.resource_id: item for item in context.domains}
        summary_head_versions = await self._get_semantic_card_head_versions(
            tuple(item.resource_id for item in context.domains if item.summary is not None)
        )
        projected_root = projected_domains.get(request.root_resource_id)
        pending_projection = (
            projected_root is None
            or projected_root.resource_type != root.resource_type
            or projected_root.source_version != root.source_version
        )

        neighbor_ids: list[ResourceId] = []
        for key in connection_keys:
            neighbor_id = (
                key.target_resource_id
                if key.source_resource_id == request.root_resource_id
                else key.source_resource_id
            )
            if neighbor_id != request.root_resource_id and neighbor_id not in neighbor_ids:
                neighbor_ids.append(neighbor_id)

        nodes: list[DomainGraphNode] = []
        for resource_id in neighbor_ids:
            resource = authoritative_domains.get(resource_id)
            if resource is None:
                raise ApplicationInvariantError(
                    "Connection Graph returned an unauthorized endpoint"
                )
            projected = projected_domains.get(resource_id)
            summary = (
                projected.summary
                if projected is not None
                and projected.resource_type == resource.resource_type
                and projected.source_version == resource.source_version
                and projected.semantic_card_version is not None
                and (
                    summary_head_versions.get(resource_id)
                    == projected.semantic_card_version
                )
                else None
            )
            nodes.append(DomainGraphNode(resource=resource, summary=summary))

        return DomainGraphResult(
            root=root,
            nodes=tuple(nodes),
            connections=connection_keys,
            pending_projection=pending_projection,
            truncated=truncated,
        )

    async def find_resources(self, request: ResourceFinderInput) -> ResourceFinderResult:
        """Run authoritative exact, lexical, then semantic Resource addressing.

        Neo4j results are only candidate addresses. Every candidate is re-read
        from PostgreSQL and rejected if its projection version is stale. A
        successful earlier stage short-circuits every later stage, so ordinary
        lexical hits do not pay the query-embedding cost.
        """

        exact_lookup = self._resource_exact_lookup
        resource_search = self._resource_search
        if exact_lookup is None or resource_search is None:
            raise ApplicationInvariantError("Resource Finder is not configured")

        query = request.normalized_query
        scope: ResourceSearchScopeRequest | None = None
        exact_candidate_resource_ids: frozenset[ResourceId] | None = None
        if request.scope_resource_id is not None:
            roots = await self._resource_registry.get_resources((request.scope_resource_id,))
            if len(roots) != 1:
                raise ResourceNotFoundError(str(request.scope_resource_id), kind="Domain")
            root = roots[0]
            if root.resource_type not in DOMAIN_RESOURCE_TYPES:
                raise ApplicationValidationError("Resource search scope must be a Domain.")
            scope = ResourceSearchScopeRequest(
                root_resource_id=root.resource_id,
                root_resource_type=root.resource_type,
            )
            projected_exact_ids = await resource_search.find_scoped_exact_resource_ids(
                ScopedExactResourceSearchRequest(
                    query=query,
                    scope=scope,
                    resource_types=request.resource_types,
                    limit=request.limit,
                )
            )
            # The authoritative root remains exactly addressable while its graph
            # projection is catching up. Neo4j selects only the bounded exact
            # candidates, rather than materializing the entire graph scope here.
            exact_candidate_resource_ids = frozenset(projected_exact_ids) | frozenset(
                {root.resource_id}
            )

        exact_matches = await exact_lookup.find_exact_resources(
            ExactResourceLookupRequest(
                query=query,
                resource_types=request.resource_types,
                candidate_resource_ids=exact_candidate_resource_ids,
                limit=request.limit,
            )
        )
        if exact_matches:
            resource_ids = tuple(match.resource_id for match in exact_matches)
            if len(resource_ids) != len(set(resource_ids)):
                raise ApplicationInvariantError("Exact Resource lookup returned duplicates")
            resources = await self._resource_registry.get_resources(resource_ids)
            resources_by_id = {resource.resource_id: resource for resource in resources}
            items: list[ResourceFinderHit] = []
            for match in exact_matches:
                resource = resources_by_id.get(match.resource_id)
                if (
                    resource is None
                    or not _resource_matches_filter(resource, request.resource_types)
                    or resource.source_version != match.source_version
                    or not _exact_match_is_current(resource, match.match_kind, query)
                    or (
                        exact_candidate_resource_ids is not None
                        and resource.resource_id not in exact_candidate_resource_ids
                    )
                ):
                    continue
                kind = (
                    ResourceFinderMatchKind.RESOURCE_ID_EXACT
                    if match.match_kind is ExactResourceMatchKind.RESOURCE_ID
                    else ResourceFinderMatchKind.NAME_EXACT
                )
                items.append(
                    ResourceFinderHit(
                        resource=resource,
                        match_kind=kind,
                        rank=len(items) + 1,
                    )
                )
            if items:
                return ResourceFinderResult(
                    query=query,
                    mode=ResourceFinderMode.EXACT,
                    items=tuple(items),
                    semantic_available=self._embedding_provider is not None,
                )

        lexical_candidates = await resource_search.search(
            ResourceSearchRequest(
                text=query,
                resource_types=request.resource_types,
                scope=scope,
                limit=request.limit,
            )
        )
        lexical_items = await self._hydrate_projected_search_hits(
            lexical_candidates,
            request=request,
            match_kind=ResourceFinderMatchKind.LEXICAL,
        )
        if lexical_items:
            return ResourceFinderResult(
                query=query,
                mode=ResourceFinderMode.LEXICAL,
                items=lexical_items,
                semantic_available=self._embedding_provider is not None,
            )

        if self._embedding_provider is None:
            return ResourceFinderResult(
                query=query,
                mode=ResourceFinderMode.LEXICAL,
                items=(),
                semantic_available=False,
                degraded_reason=ResourceFinderDegradedReason.EMBEDDING_PROVIDER_NOT_CONFIGURED,
            )

        try:
            embedded = await self._embedding_provider.embed(EmbeddingRequest((query,)))
            if len(embedded.embeddings) != 1:
                raise EmbeddingProviderUnavailable("unexpected_embedding_count")
        except EmbeddingProviderUnavailable:
            return ResourceFinderResult(
                query=query,
                mode=ResourceFinderMode.LEXICAL,
                items=(),
                semantic_available=False,
                degraded_reason=ResourceFinderDegradedReason.EMBEDDING_PROVIDER_UNAVAILABLE,
            )

        semantic_candidates = await resource_search.search(
            ResourceSearchRequest(
                embedding=embedded.embeddings[0],
                embedding_model=embedded.model_version,
                resource_types=request.resource_types,
                scope=scope,
                limit=request.limit,
            )
        )
        semantic_items = await self._hydrate_projected_search_hits(
            semantic_candidates,
            request=request,
            match_kind=ResourceFinderMatchKind.SEMANTIC,
        )
        return ResourceFinderResult(
            query=query,
            mode=ResourceFinderMode.SEMANTIC,
            items=semantic_items,
            semantic_available=True,
        )

    async def _hydrate_projected_search_hits(
        self,
        candidates: tuple[ResourceSearchHit, ...],
        *,
        request: ResourceFinderInput,
        match_kind: ResourceFinderMatchKind,
    ) -> tuple[ResourceFinderHit, ...]:
        if match_kind not in {
            ResourceFinderMatchKind.LEXICAL,
            ResourceFinderMatchKind.SEMANTIC,
        }:
            raise ApplicationInvariantError("projected search stage must be lexical or semantic")

        candidate_ids = tuple(candidate.resource_id for candidate in candidates)
        if len(candidate_ids) != len(set(candidate_ids)):
            raise ApplicationInvariantError("Resource Search returned duplicate candidates")
        if not candidate_ids:
            return ()

        resources = await self._resource_registry.get_resources(candidate_ids)
        semantic_card_head_versions = await self._get_semantic_card_head_versions(
            candidate_ids
        )
        resources_by_id = {resource.resource_id: resource for resource in resources}
        items: list[ResourceFinderHit] = []
        for candidate in candidates:
            if (
                match_kind is ResourceFinderMatchKind.LEXICAL
                and candidate.semantic_rank is not None
            ) or (
                match_kind is ResourceFinderMatchKind.SEMANTIC
                and candidate.lexical_rank is not None
            ):
                raise ApplicationInvariantError(
                    "Resource Search returned a rank from an unrequested channel"
                )
            resource = resources_by_id.get(candidate.resource_id)
            channel_rank = (
                candidate.lexical_rank
                if match_kind is ResourceFinderMatchKind.LEXICAL
                else candidate.semantic_rank
            )
            if (
                resource is None
                or resource.source_version != candidate.source_version
                or resource.resource_type != candidate.resource_type
                or not _resource_matches_filter(resource, request.resource_types)
                or channel_rank is None
                or (
                    semantic_card_head_versions.get(candidate.resource_id)
                    != candidate.semantic_card_version
                )
            ):
                continue
            items.append(
                ResourceFinderHit(
                    resource=resource,
                    match_kind=match_kind,
                    rank=len(items) + 1,
                    lexical_rank=(
                        candidate.lexical_rank
                        if match_kind is ResourceFinderMatchKind.LEXICAL
                        else None
                    ),
                    semantic_rank=(
                        candidate.semantic_rank
                        if match_kind is ResourceFinderMatchKind.SEMANTIC
                        else None
                    ),
                )
            )
        return tuple(items)

    async def _get_semantic_card_head_versions(
        self,
        resource_ids: tuple[ResourceId, ...],
    ) -> dict[ResourceId, int]:
        if not resource_ids:
            return {}
        catalog = self._semantic_card_head_catalog
        if catalog is None:
            raise ApplicationInvariantError(
                "Semantic Card Head Catalog is not configured"
            )

        heads = await catalog.get_semantic_card_heads(resource_ids)
        if any(not isinstance(head, SemanticCardHead) for head in heads):
            raise ApplicationInvariantError(
                "Semantic Card Head Catalog returned an invalid snapshot"
            )
        head_versions = {head.resource_id: head.card_version for head in heads}
        if len(head_versions) != len(heads):
            raise ApplicationInvariantError(
                "Semantic Card Head Catalog returned duplicate Resources"
            )
        if any(resource_id not in resource_ids for resource_id in head_versions):
            raise ApplicationInvariantError(
                "Semantic Card Head Catalog returned an unrequested Resource"
            )
        return head_versions

    async def get_definition(
        self,
        resource_id: ResourceId,
        version: int | None = None,
    ) -> DefinitionDetail:
        _require_resource_id(resource_id)
        definitions = await self._definition_catalog.get_definitions((resource_id,))
        if len(definitions) != 1:
            raise ResourceNotFoundError(str(resource_id), kind="Definition")
        definition = definitions[0]
        if version is None:
            ref = definition.current_ref
        else:
            if isinstance(version, bool) or not isinstance(version, int) or version <= 0:
                raise ValueError("version must be a positive integer")
            ref = DefinitionRef(resource_id=resource_id, version=version)
        versions = await self._definition_catalog.get_definition_versions((ref,))
        if len(versions) != 1:
            raise ResourceNotFoundError(
                str(resource_id),
                kind=f"Definition version {ref.version}",
            )
        return DefinitionDetail(definition=definition, version=versions[0])

    async def get_entity_detail(self, resource_id: ResourceId) -> EntityDetail:
        _require_resource_id(resource_id)
        # Domain metadata and generated Property tables are exposed by separate
        # storage-neutral Ports. A concurrent Property update can therefore land
        # between the two reads. Retry the whole composed read before treating a
        # persistent version disagreement as corrupted authoritative state.
        for _attempt in range(3):
            detail = await self._read_entity_detail_once(resource_id)
            if detail is not None:
                return detail
        raise ApplicationInvariantError(
            "Entity metadata and Properties remained at different versions"
        )

    async def get_topic_detail(self, resource_id: ResourceId) -> TopicDetail:
        """Return the Topic metadata needed to route Entity creation.

        Resource Registry rows intentionally contain only shared metadata.  A
        client that creates an Entity also needs the Topic's exact template
        reference, so that read is exposed as one storage-neutral application
        operation instead of asking an inbound adapter to inspect PostgreSQL.
        """

        _require_resource_id(resource_id)
        domains = await self._domain_catalog.get_domains((resource_id,))
        if len(domains) != 1 or not isinstance(domains[0], TopicSnapshot):
            raise ResourceNotFoundError(str(resource_id), kind="Topic")
        topic = domains[0]
        return TopicDetail(
            resource=topic.resource,
            template_ref=topic.template_ref,
            parent_topic_resource_id=topic.parent_topic_resource_id,
        )

    async def list_topic_entities(
        self,
        request: TopicEntityListInput,
    ) -> TopicEntityListPage:
        """Return one version-coherent Entity page for a SQL-backed Topic.

        Topic Property rows and common Resource metadata are separate read models.
        A concurrent Entity update can land between those reads, so retry the
        composed page before treating a persistent disagreement as corrupted
        authoritative state.
        """

        _require_resource_id(request.topic_resource_id)
        domains = await self._domain_catalog.get_domains((request.topic_resource_id,))
        if len(domains) != 1 or not isinstance(domains[0], TopicSnapshot):
            raise ResourceNotFoundError(str(request.topic_resource_id), kind="Topic")

        for _attempt in range(3):
            try:
                page = await self._read_topic_entity_page_once(request)
            except ValueError as error:
                if request.cursor is None:
                    raise
                raise ApplicationValidationError("Topic Entity cursor is invalid.") from error
            if page is not None:
                return page
        raise ApplicationInvariantError(
            "Topic Entity metadata and Properties remained at different versions"
        )

    async def _read_topic_entity_page_once(
        self,
        request: TopicEntityListInput,
    ) -> TopicEntityListPage | None:
        property_page = await self._structured_entity_query.query_topic(
            TopicEntityQuery(
                topic_resource_id=request.topic_resource_id,
                cursor=request.cursor,
                limit=request.limit,
            )
        )
        if not property_page.items:
            return TopicEntityListPage(items=(), next_cursor=property_page.next_cursor)

        entity_ids = tuple(item.entity_resource_id for item in property_page.items)
        if len(entity_ids) != len(set(entity_ids)):
            raise ApplicationInvariantError("Topic Entity page contains duplicate Resources")
        resources = await self._resource_registry.get_resources(entity_ids)
        resources_by_id = {resource.resource_id: resource for resource in resources}
        if len(resources_by_id) != len(entity_ids):
            raise ApplicationInvariantError("Topic Entity page references a missing Resource")

        items: list[TopicEntityListItem] = []
        for property_row in property_page.items:
            if property_row.topic_resource_id != request.topic_resource_id:
                raise ApplicationInvariantError("Topic Entity row belongs to a different Topic")
            resource = resources_by_id[property_row.entity_resource_id]
            if resource.resource_type != "entity":
                raise ApplicationInvariantError("Topic Entity page references a non-Entity")
            if resource.source_version != property_row.source_version:
                return None
            items.append(
                TopicEntityListItem(
                    resource=resource,
                    property_values=property_row.property_values,
                )
            )
        return TopicEntityListPage(items=tuple(items), next_cursor=property_page.next_cursor)

    async def _read_entity_detail_once(
        self,
        resource_id: ResourceId,
    ) -> EntityDetail | None:
        domains = await self._domain_catalog.get_domains((resource_id,))
        if len(domains) != 1 or not isinstance(domains[0], EntitySnapshot):
            raise ResourceNotFoundError(str(resource_id), kind="Entity")
        entity = domains[0]
        topics = await self._domain_catalog.get_domains((entity.owning_topic_resource_id,))
        if len(topics) != 1 or not isinstance(topics[0], TopicSnapshot):
            raise ApplicationInvariantError("Entity references a missing Topic")
        topic = topics[0]
        versions = await self._definition_catalog.get_definition_versions((topic.template_ref,))
        if len(versions) != 1 or not isinstance(versions[0].spec, TopicTemplateSpec):
            raise ApplicationInvariantError("Topic references a missing TopicTemplate version")
        property_rows = await self._structured_entity_query.read_entities(
            EntityPropertyRead(resource_ids=(resource_id,))
        )
        if len(property_rows) != 1:
            raise ApplicationInvariantError("Entity is missing its structured Property row")
        row = property_rows[0]
        if row.topic_resource_id != entity.owning_topic_resource_id:
            raise ApplicationInvariantError("Entity Property routing disagrees with its Topic")
        if row.source_version != entity.resource.source_version:
            return None
        return EntityDetail(
            resource=entity.resource,
            owning_topic_resource_id=entity.owning_topic_resource_id,
            topic_template_ref=topic.template_ref,
            property_definitions=versions[0].spec.properties,
            property_values=row.property_values,
        )

    async def find_view_bindings(
        self,
        request: FindViewBindingsInput,
    ) -> tuple[ViewBindingSnapshot, ...]:
        return await self._view_binding_catalog.find_view_bindings(
            ViewBindingQuery(
                target_resource_ids=request.target_resource_ids,
                surface=request.surface,
            )
        )


def _require_resource_id(resource_id: ResourceId) -> None:
    validate_resource_id(resource_id)


def _resource_matches_filter(
    resource: ResourceSnapshot,
    resource_types: frozenset[ResourceType],
) -> bool:
    return not resource_types or resource.resource_type in resource_types


def _exact_match_is_current(
    resource: ResourceSnapshot,
    match_kind: ExactResourceMatchKind,
    query: str,
) -> bool:
    if match_kind is ExactResourceMatchKind.RESOURCE_ID:
        return resource.resource_id == query
    return resource.name.strip().lower() == query.lower()
