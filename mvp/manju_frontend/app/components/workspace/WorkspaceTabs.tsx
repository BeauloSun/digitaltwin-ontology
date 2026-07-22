"use client";

import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { ManjuApiError, manjuApi } from "@/lib/manju-api";
import type {
  DefinitionDetailResponse,
  DomainGraphConnectionResponse,
  DomainGraphResponse,
  EntityDetailResponse,
  ResourceResponse,
  TopicDetailResponse,
  TopicEntityListItemResponse,
  ViewBindingResponse,
} from "@/lib/manju-types";
import type { WorkspaceTab } from "@/lib/workspace-state";
import { ResourceDetail, type SelectedDetail } from "../ResourceDetail";
import {
  ConnectionEditor,
  type ConnectionEditorValue,
  type ConnectionTypeOption,
} from "../connections/ConnectionEditor";
import {
  useConnectionTypeCatalog,
} from "../connections/ConnectionTypeCatalog";
import { ConnectionTypeCreator } from "../connections/ConnectionTypeCreator";
import { DomainWorkspaceShell } from "./DomainWorkspaceShell";

export function WorkspaceTabBar({
  tabs,
  activeId,
  onActivate,
  onClose,
}: {
  tabs: WorkspaceTab[];
  activeId: string;
  onActivate: (tabId: string) => void;
  onClose: (tabId: string) => void;
}) {
  const refs = useRef(new Map<string, HTMLButtonElement>());

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const currentIndex = tabs.findIndex((tab) => tab.id === activeId);
    if (currentIndex < 0) return;
    let nextIndex = currentIndex;
    if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % tabs.length;
    else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
    else if (event.key === "Home") nextIndex = 0;
    else if (event.key === "End") nextIndex = tabs.length - 1;
    else return;
    event.preventDefault();
    const next = tabs[nextIndex];
    if (!next) return;
    onActivate(next.id);
    refs.current.get(next.id)?.focus();
  }

  return (
    <div className="workspace-tabs" role="tablist" aria-label="Open Manju tabs" onKeyDown={handleKeyDown}>
      {tabs.map((tab) => {
        const active = tab.id === activeId;
        return (
          <div className={`workspace-tab-wrap${active ? " active" : ""}`} key={tab.id}>
            <button
              ref={(node) => {
                if (node) refs.current.set(tab.id, node);
                else refs.current.delete(tab.id);
              }}
              className="workspace-tab"
              role="tab"
              aria-selected={active}
              aria-controls={`panel-${tab.id.replaceAll(":", "-")}`}
              tabIndex={active ? 0 : -1}
              onClick={() => onActivate(tab.id)}
            >
              <span className={`tab-mark tab-${tab.kind}`} />
              <span>{tab.title}</span>
            </button>
            {tab.id !== "home" && (
              <button className="tab-close" onClick={() => onClose(tab.id)} aria-label={`Close ${tab.title}`}>×</button>
            )}
          </div>
        );
      })}
    </div>
  );
}

export function ResourceWorkspace({
  resource,
  onOpen,
  onCreateEntity,
}: {
  resource: ResourceResponse;
  onOpen: (resource: ResourceResponse) => void;
  onCreateEntity: (topicResourceId: string) => void;
}) {
  if (resource.resource_type === "view" || resource.resource_type === "topic_template") {
    return <div className="missing-resource"><h1>Managed configuration</h1><p>This Resource is configured inside its owning workflow.</p></div>;
  }
  if (resource.resource_type === "project") {
    return <ProjectWorkspace key={`${resource.resource_id}:${resource.source_version}`} resource={resource} onOpen={onOpen} />;
  }
  if (resource.resource_type === "topic") {
    return <TopicWorkspace key={`${resource.resource_id}:${resource.source_version}`} resource={resource} onOpen={onOpen} onCreateEntity={onCreateEntity} />;
  }
  if (resource.resource_type === "entity") {
    return <EntityWorkspace key={`${resource.resource_id}:${resource.source_version}`} resource={resource} onOpen={onOpen} />;
  }
  return <DefinitionWorkspace key={`${resource.resource_id}:${resource.source_version}`} resource={resource} />;
}

function ProjectWorkspace({
  resource,
  onOpen,
}: {
  resource: ResourceResponse;
  onOpen: (resource: ResourceResponse) => void;
}) {
  const [graph, setGraph] = useState<DomainGraphResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [boundary, setBoundary] = useState<string | null>(null);
  const graphRequestGeneration = useRef(0);
  const graphRequestController = useRef<AbortController | null>(null);

  useEffect(() => {
    const generation = ++graphRequestGeneration.current;
    graphRequestController.current?.abort();
    const controller = new AbortController();
    graphRequestController.current = controller;
    void manjuApi
      .getDomainGraph(resource.resource_id, { limit: 200 }, { signal: controller.signal })
      .then((value) => {
        if (!controller.signal.aborted && generation === graphRequestGeneration.current) {
          setGraph(value);
          setBoundary(null);
        }
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted || generation !== graphRequestGeneration.current) return;
        setBoundary(
          reason instanceof ManjuApiError && reason.status === 404
            ? "The Graph Context HTTP boundary is not available yet."
            : "Neo4j graph context is currently unavailable.",
        );
      })
      .finally(() => {
        if (!controller.signal.aborted && generation === graphRequestGeneration.current) {
          setLoading(false);
        }
      });
    return () => {
      controller.abort();
      graphRequestController.current?.abort();
      graphRequestController.current = null;
    };
  }, [resource.resource_id]);

  async function refreshGraph(): Promise<boolean> {
    const generation = ++graphRequestGeneration.current;
    graphRequestController.current?.abort();
    const controller = new AbortController();
    graphRequestController.current = controller;
    setRefreshing(true);
    try {
      const value = await manjuApi.getDomainGraph(
        resource.resource_id,
        { limit: 200 },
        { signal: controller.signal },
      );
      if (controller.signal.aborted || generation !== graphRequestGeneration.current) {
        return false;
      }
      setGraph(value);
      setBoundary(null);
      return true;
    } catch (reason: unknown) {
      if (controller.signal.aborted || generation !== graphRequestGeneration.current) {
        return false;
      }
      setBoundary(
        reason instanceof ManjuApiError && reason.status === 404
          ? "The Graph Context HTTP boundary is not available yet."
          : "The Connection was accepted, but its refreshed graph context is currently unavailable.",
      );
      return false;
    } finally {
      if (generation === graphRequestGeneration.current) {
        setRefreshing(false);
        setLoading(false);
        graphRequestController.current = null;
      }
    }
  }

  const graphNodes = useMemo(() => graph?.nodes ?? [], [graph]);
  const graphResources = useMemo(
    () => [resource, ...graphNodes.map((node) => node.resource)],
    [graphNodes, resource],
  );
  return (
    <DomainWorkspaceShell
      resource={resource}
      eyebrow="Project context"
      primary={
        <section className="workspace-panel graph-panel">
          <div className="panel-heading">
            <div>
              <span>Direct context</span>
              <h2>Connected Domains</h2>
            </div>
            <span className="panel-count">{graph?.connections.length ?? 0} connections</span>
          </div>
          {loading && <PanelLoading label="Reading one-hop graph…" />}
          {!loading && boundary && (
            <CapabilityBoundary title="Graph boundary pending" copy={boundary} />
          )}
          {!loading && graph && (
            <div className="project-graph-stage">
              <button className="graph-root" onClick={() => onOpen(resource)}>
                <span>Project</span>
                <strong>{resource.name}</strong>
              </button>
              <div className="graph-neighbors">
                {graphNodes.map((node) => (
                  <button
                    className={`graph-node type-${node.resource.resource_type}`}
                    key={node.resource.resource_id}
                    onClick={() => onOpen(node.resource)}
                  >
                    <span>{node.resource.resource_type}</span>
                    <strong>{node.resource.name}</strong>
                    <small>{node.summary || node.resource.description || node.resource.resource_id}</small>
                  </button>
                ))}
              </div>
              {graphNodes.length === 0 && (
                <div className="graph-empty">
                  <strong>No projected connections</strong>
                  <p>Connecting a Domain and projecting it to Neo4j will make it appear here.</p>
                </div>
              )}
              {graph.truncated && (
                <p className="graph-truncated">
                  Showing the first {graph.connections.length} direct Connections. Open a connected Domain or use Finder to continue.
                </p>
              )}
            </div>
          )}
        </section>
      }
      connections={
        <ConnectionsInspector
          resource={resource}
          graph={graph}
          loading={loading && !graph}
          refreshing={refreshing}
          error={boundary}
          loadedDomains={graphResources}
          onOpen={onOpen}
          onRefresh={refreshGraph}
        />
      }
    />
  );
}

function ConnectionComposer({
  root,
  loadedDomains,
  connectionTypes,
  connectionTypeResources,
  typesLoading,
  typesUnavailable,
  onCreated,
}: {
  root: ResourceResponse;
  loadedDomains: ResourceResponse[];
  connectionTypes: Record<string, ConnectionTypePresentation>;
  connectionTypeResources: ResourceResponse[];
  typesLoading: boolean;
  typesUnavailable: boolean;
  onCreated: () => Promise<boolean>;
}) {
  const [otherDomain, setOtherDomain] = useState<ResourceResponse | null>(null);
  const [direction, setDirection] = useState<"outgoing" | "incoming">("outgoing");
  const [selectedTypeId, setSelectedTypeId] = useState("");
  const [showTypeCreator, setShowTypeCreator] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const [refreshDegraded, setRefreshDegraded] = useState(false);

  const editorValue: ConnectionEditorValue = {
    connectionTypeResourceId: selectedTypeId,
    direction,
    otherResource: otherDomain,
  };

  async function submit(connection: DomainGraphConnectionResponse) {
    if (submitting) return;
    setSubmitting(true);
    setError(null);
    setResult(null);
    setRefreshDegraded(false);
    try {
      const response = await manjuApi.createConnection(connection);
      setResult(
        response.status === "created"
          ? "Connection created. Refreshing this Domain context…"
          : "This Connection already exists. The Domain context has been refreshed.",
      );
      const refreshed = await onCreated();
      if (refreshed) {
        setResult(
          response.status === "created"
            ? "Connection created and graph context refreshed."
            : "This Connection already exists; no duplicate was written.",
        );
      } else {
        setRefreshDegraded(true);
        setResult(
          response.status === "created"
            ? "Connection created, but graph context could not be refreshed yet."
            : "This Connection already exists, but graph context could not be refreshed yet.",
        );
      }
    } catch (reason: unknown) {
      setError(errorMessage(reason));
    } finally {
      setSubmitting(false);
    }
  }

  async function retryRefresh() {
    if (submitting) return;
    setSubmitting(true);
    setResult("Refreshing the saved Connection view…");
    const refreshed = await onCreated();
    setRefreshDegraded(!refreshed);
    setResult(refreshed
      ? "Saved Connection view refreshed."
      : "Connection is saved, but the graph view still could not be refreshed.");
    setSubmitting(false);
  }

  function acceptConnectionType(resource: ResourceResponse) {
    setSelectedTypeId(resource.resource_id);
    setShowTypeCreator(false);
    setError(null);
  }

  return (
    <section className="connection-composer" aria-labelledby={`connection-composer-${root.resource_id}`}>
      <div className="connection-composer-heading">
        <div>
          <span>Write relationship</span>
          <h3 id={`connection-composer-${root.resource_id}`}>Create Connection</h3>
        </div>
        <button
          type="button"
          className="text-button"
          onClick={() => setShowTypeCreator((current) => !current)}
          aria-expanded={showTypeCreator}
        >
          {showTypeCreator ? "Cancel type" : "+ New type"}
        </button>
      </div>

      {showTypeCreator && (
        <ConnectionTypeCreator
          connectionTypes={connectionTypes}
          rootType={root.resource_type as "project" | "topic" | "entity"}
          direction={direction}
          onCreated={acceptConnectionType}
        />
      )}

      <ConnectionEditor
        root={root}
        value={editorValue}
        suggestions={loadedDomains}
        connectionTypes={connectionTypes}
        typesLoading={typesLoading}
        submitting={submitting}
        submitLabel="Create Connection"
        onChange={(value) => {
          setSelectedTypeId(value.connectionTypeResourceId);
          setDirection(value.direction);
          setOtherDomain(value.otherResource);
          setError(null);
          setResult(null);
        }}
        onSubmit={submit}
        message={
          <>
            {!typesLoading && !typesUnavailable && connectionTypeResources.length === 0 && !showTypeCreator && (
              <p className="connection-form-note">Create a Connection Type before writing a Connection.</p>
            )}
            {error && <p className="connection-submit-message error" role="alert">{error}</p>}
            {result && (
              <p className="connection-submit-message" role="status" data-write-phase={refreshDegraded ? "degraded" : submitting ? "refreshing" : "success"}>
                {result}{refreshDegraded && <> <button type="button" className="text-button" onClick={() => void retryRefresh()}>Retry refresh</button></>}
              </p>
            )}
          </>
        }
      />
    </section>
  );
}

type ConnectionTypePresentation = ConnectionTypeOption;

function DomainConnections({
  resource,
  onOpen,
}: {
  resource: ResourceResponse;
  onOpen: (resource: ResourceResponse) => void;
}) {
  const [graph, setGraph] = useState<DomainGraphResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const generationRef = useRef(0);

  async function refresh(): Promise<boolean> {
    const generation = ++generationRef.current;
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setLoading(true);
    try {
      const value = await manjuApi.getDomainGraph(
        resource.resource_id,
        { limit: 200 },
        { signal: controller.signal },
      );
      if (controller.signal.aborted || generation !== generationRef.current) return false;
      setGraph(value);
      setError(null);
      return true;
    } catch (reason: unknown) {
      if (controller.signal.aborted || generation !== generationRef.current) return false;
      setError(errorMessage(reason));
      return false;
    } finally {
      if (!controller.signal.aborted && generation === generationRef.current) setLoading(false);
    }
  }

  useEffect(() => {
    void Promise.resolve().then(() => refresh());
    return () => controllerRef.current?.abort();
    // The Resource ID is the graph address; source_version does not change the endpoint.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resource.resource_id]);

  return (
    <ConnectionsInspector
      resource={resource}
      graph={graph}
      loading={loading && !graph}
      refreshing={loading && Boolean(graph)}
      error={error}
      loadedDomains={[resource, ...(graph?.nodes ?? []).map((node) => node.resource)]}
      onOpen={onOpen}
      onRefresh={refresh}
    />
  );
}

function ConnectionsInspector({
  resource,
  graph,
  loading,
  refreshing,
  error,
  loadedDomains,
  onOpen,
  onRefresh,
}: {
  resource: ResourceResponse;
  graph: DomainGraphResponse | null;
  loading: boolean;
  refreshing: boolean;
  error: string | null;
  loadedDomains: ResourceResponse[];
  onOpen: (resource: ResourceResponse) => void;
  onRefresh: () => Promise<boolean>;
}) {
  const [composerOpen, setComposerOpen] = useState(false);
  const connectionTypeCatalog = useConnectionTypeCatalog();
  const connectionTypesLoading = connectionTypeCatalog.status === "idle"
    || connectionTypeCatalog.status === "loading";

  return (
    <section className="workspace-panel connections-inspector">
      <div className="panel-heading connections-inspector-heading">
        <div>
          <span>Evidence graph</span>
          <h2>Connections</h2>
        </div>
        <div className="connections-inspector-actions">
          {refreshing && <span className="connection-refreshing">Refreshing…</span>}
          <span className="panel-count">{graph?.connections.length ?? 0}</span>
          <button
            type="button"
            className="primary-button connection-create-toggle"
            aria-expanded={composerOpen}
            onClick={() => setComposerOpen((current) => !current)}
          >
            {composerOpen ? "Close" : "+ Connection"}
          </button>
        </div>
      </div>
      {error && (
        <p className="connection-action-message error connection-read-error" role="alert">
          {error}
        </p>
      )}
      {connectionTypeCatalog.status === "error" && (
        <p className="connection-action-message error" role="alert">
          {connectionTypeCatalog.error ?? "Connection Type definitions are unavailable."}{" "}
          <button
            type="button"
            className="text-button"
            onClick={() => void connectionTypeCatalog.retry()}
          >
            Retry types
          </button>
        </p>
      )}
      {composerOpen && (
        <ConnectionComposer
          root={resource}
          loadedDomains={loadedDomains}
          connectionTypes={connectionTypeCatalog.options}
          connectionTypeResources={connectionTypeCatalog.resources}
          typesLoading={connectionTypesLoading}
          typesUnavailable={connectionTypeCatalog.status === "error"}
          onCreated={onRefresh}
        />
      )}
      {graph?.pending_projection && (
        <p className="projection-note">This Resource is waiting for graph projection.</p>
      )}
      {graph?.truncated && (
        <p className="projection-note">
          Showing the first {graph.connections.length} direct Connections. Open a connected Domain or use Finder to continue.
        </p>
      )}
      {loading && <PanelLoading label="Reading Connections…" />}
      {graph && (
        <ConnectionCollection
          root={resource}
          graph={graph}
          connectionTypes={connectionTypeCatalog.options}
          typesLoading={connectionTypesLoading}
          onOpen={onOpen}
          onRefresh={onRefresh}
        />
      )}
      {!loading && graph?.connections.length === 0 && (
        <p className="muted-copy">This Domain has no Connections yet.</p>
      )}
    </section>
  );
}

function ConnectionCollection({
  root,
  graph,
  connectionTypes,
  typesLoading,
  onOpen,
  onRefresh,
}: {
  root: ResourceResponse;
  graph: DomainGraphResponse;
  connectionTypes: Record<string, ConnectionTypePresentation>;
  typesLoading: boolean;
  onOpen: (resource: ResourceResponse) => void;
  onRefresh: () => Promise<boolean>;
}) {
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [viewDegraded, setViewDegraded] = useState(false);

  const resourceById = useMemo(() => new Map(
    [root, ...graph.nodes.map((node) => node.resource)].map((resource) => [resource.resource_id, resource]),
  ), [graph.nodes, root]);

  async function remove(current: DomainGraphConnectionResponse): Promise<boolean> {
    const key = connectionExactKey(current);
    setBusyKey(key);
    setError(null);
    setNotice(null);
    setViewDegraded(false);
    try {
      const response = await manjuApi.deleteConnection(current);
      if (response.status === "not_found") {
        setError("This Connection changed elsewhere and was not found. The list has been refreshed.");
        await onRefresh();
        return false;
      }
      const refreshed = await onRefresh();
      setViewDegraded(!refreshed);
      setNotice(refreshed
        ? "Connection removed and graph view refreshed."
        : "Connection removed. The authoritative write is saved, but the graph view has not refreshed.");
      return true;
    } catch (reason: unknown) {
      setError(errorMessage(reason));
      return false;
    } finally {
      setBusyKey(null);
    }
  }

  async function replace(
    current: DomainGraphConnectionResponse,
    replacement: DomainGraphConnectionResponse,
  ): Promise<boolean> {
    const key = connectionExactKey(current);
    setBusyKey(key);
    setError(null);
    setNotice(null);
    setViewDegraded(false);
    try {
      const response = await replaceConnectionWithProjectionRetry({ current, replacement });
      if (response.status === "not_found") {
        setError("This exact Connection changed elsewhere. Nothing was overwritten; the list has been refreshed.");
        await onRefresh();
        return false;
      }
      const refreshed = await onRefresh();
      setViewDegraded(!refreshed);
      setNotice(refreshed
        ? response.status === "unchanged" ? "Connection is already up to date." : "Connection updated and graph view refreshed."
        : "Connection is saved, but the graph view has not refreshed.");
      return true;
    } catch (reason: unknown) {
      setError(errorMessage(reason));
      return false;
    } finally {
      setBusyKey(null);
    }
  }

  async function retryRefresh() {
    setError(null);
    setNotice("Refreshing the saved Connection view…");
    const refreshed = await onRefresh();
    setViewDegraded(!refreshed);
    setNotice(refreshed
      ? "Saved Connection view refreshed."
      : "Connection is saved, but the graph view still could not be refreshed.");
  }

  return (
    <div className="connection-collection">
      {typesLoading && <p className="connection-type-loading">Resolving Connection Types…</p>}
      {notice && (
        <p className="connection-action-message" role="status" data-write-phase={viewDegraded ? "degraded" : "success"}>
          {notice}{viewDegraded && <> <button type="button" className="text-button" onClick={() => void retryRefresh()}>Retry refresh</button></>}
        </p>
      )}
      {error && <p className="connection-action-message error" role="alert">{error}</p>}
      {graph.connections.map((connection) => (
        <ConnectionListItem
          key={connectionExactKey(connection)}
          root={root}
          connection={connection}
          resources={resourceById}
          connectionTypes={connectionTypes}
          busy={busyKey === connectionExactKey(connection)}
          onOpen={onOpen}
          onDelete={remove}
          onReplace={replace}
        />
      ))}
    </div>
  );
}

function ConnectionListItem({
  root,
  connection,
  resources,
  connectionTypes,
  busy,
  onOpen,
  onDelete,
  onReplace,
}: {
  root: ResourceResponse;
  connection: DomainGraphConnectionResponse;
  resources: Map<string, ResourceResponse>;
  connectionTypes: Record<string, ConnectionTypePresentation>;
  busy: boolean;
  onOpen: (resource: ResourceResponse) => void;
  onDelete: (current: DomainGraphConnectionResponse) => Promise<boolean>;
  onReplace: (current: DomainGraphConnectionResponse, replacement: DomainGraphConnectionResponse) => Promise<boolean>;
}) {
  const [expanded, setExpanded] = useState(false);
  const [editing, setEditing] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const type = connectionTypes[connection.connection_type_resource_id];
  const rootIsSource = connection.source_resource_id === root.resource_id;
  const neighborId = rootIsSource ? connection.target_resource_id : connection.source_resource_id;
  const neighbor = resources.get(neighborId);
  const [editorValue, setEditorValue] = useState<ConnectionEditorValue>(() => ({
    connectionTypeResourceId: connection.connection_type_resource_id,
    direction: rootIsSource ? "outgoing" : "incoming",
    otherResource: neighbor ?? null,
  }));
  const direction = type?.directionality === "symmetric"
    ? "↔"
    : type?.directionality === "directed"
      ? rootIsSource ? "→" : "←"
      : "—";

  async function submitEdit(replacement: DomainGraphConnectionResponse) {
    if (await onReplace(connection, replacement)) setEditing(false);
  }

  return (
    <article className={`connection-list-item${expanded ? " expanded" : ""}`}>
      <div className="connection-item-row">
        <span className="connection-type-name">{type?.resource.name ?? connection.connection_type_resource_id}</span>
        <span className={`connection-direction-mark${type?.directionality === "symmetric" ? " symmetric" : ""}`}>{direction}</span>
        <button
          type="button"
          className="connection-neighbor"
          disabled={!neighbor}
          onClick={(event) => {
            event.preventDefault();
            event.stopPropagation();
            if (neighbor) onOpen(neighbor);
          }}
        >
          <strong>{neighbor?.name ?? neighborId}</strong>
          <small>{neighbor?.resource_type ?? "Domain"}</small>
        </button>
        <button
          type="button"
          className="connection-expand-button"
          aria-expanded={expanded}
          aria-label={`${expanded ? "Collapse" : "Expand"} Connection to ${neighbor?.name ?? neighborId}`}
          onClick={() => setExpanded((current) => !current)}
        >
          <span aria-hidden="true">⌄</span>
        </button>
      </div>
      {expanded && (
        <div className="connection-expanded">
          <div className="connection-exact-path">
            <EndpointLink resourceId={connection.source_resource_id} resources={resources} onOpen={onOpen} />
            <span>{type?.directionality === "symmetric" ? "↔" : "→"}</span>
            <strong>{type?.resource.name ?? connection.connection_type_resource_id}</strong>
            <span>{type?.directionality === "symmetric" ? "↔" : "→"}</span>
            <EndpointLink resourceId={connection.target_resource_id} resources={resources} onOpen={onOpen} />
          </div>
          {!editing && (
            <div className="connection-item-actions">
              <button type="button" className="text-button" disabled={busy} onClick={() => {
                setEditorValue({
                  connectionTypeResourceId: connection.connection_type_resource_id,
                  direction: rootIsSource ? "outgoing" : "incoming",
                  otherResource: neighbor ?? null,
                });
                setEditing(true);
                setConfirmingDelete(false);
              }}>Edit</button>
              {!confirmingDelete ? (
                <button type="button" className="text-button danger" disabled={busy} onClick={() => setConfirmingDelete(true)}>Delete</button>
              ) : (
                <span className="connection-delete-confirm">
                  <small>Delete this exact Connection?</small>
                  <button type="button" disabled={busy} onClick={() => void onDelete(connection)}>{busy ? "Deleting…" : "Confirm"}</button>
                  <button type="button" disabled={busy} onClick={() => setConfirmingDelete(false)}>Cancel</button>
                </span>
              )}
            </div>
          )}
          {editing && (
            <ConnectionEditor
              root={root}
              value={editorValue}
              suggestions={[...resources.values()]}
              connectionTypes={connectionTypes}
              submitting={busy}
              submitLabel="Save Connection"
              className="connection-edit-form"
              onChange={setEditorValue}
              onSubmit={submitEdit}
              onCancel={() => setEditing(false)}
            />
          )}
        </div>
      )}
    </article>
  );
}

function EndpointLink({
  resourceId,
  resources,
  onOpen,
}: {
  resourceId: string;
  resources: Map<string, ResourceResponse>;
  onOpen: (resource: ResourceResponse) => void;
}) {
  const resource = resources.get(resourceId);
  return (
    <button type="button" disabled={!resource} onClick={() => resource && onOpen(resource)}>
      <strong>{resource?.name ?? resourceId}</strong><small>{resource?.resource_type ?? resourceId}</small>
    </button>
  );
}

async function replaceConnectionWithProjectionRetry(input: {
  current: DomainGraphConnectionResponse;
  replacement: DomainGraphConnectionResponse;
}) {
  const retryDelays = [180, 420, 900];
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await manjuApi.replaceConnection(input);
    } catch (reason: unknown) {
      const delay = retryDelays[attempt];
      if (!(reason instanceof ManjuApiError) || reason.code !== "projection_pending" || delay === undefined) throw reason;
      await new Promise<void>((resolve) => globalThis.setTimeout(resolve, delay));
    }
  }
}

function connectionExactKey(connection: DomainGraphConnectionResponse): string {
  return `${connection.source_resource_id}\u0000${connection.connection_type_resource_id}\u0000${connection.target_resource_id}`;
}

function TopicWorkspace({
  resource,
  onOpen,
  onCreateEntity,
}: {
  resource: ResourceResponse;
  onOpen: (resource: ResourceResponse) => void;
  onCreateEntity: (topicResourceId: string) => void;
}) {
  const [topic, setTopic] = useState<TopicDetailResponse | null>(null);
  const [template, setTemplate] = useState<DefinitionDetailResponse | null>(null);
  const [items, setItems] = useState<TopicEntityListItemResponse[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const topicRequest = manjuApi.getTopicDetail(resource.resource_id, { signal: controller.signal });
    const templateRequest = topicRequest.then((topicValue) =>
      manjuApi.getDefinition(topicValue.template_ref.resource_id, topicValue.template_ref.version, {
        signal: controller.signal,
      }),
    );
    void Promise.all([
      topicRequest,
      templateRequest,
      manjuApi.listTopicEntities(resource.resource_id, { limit: 100 }, { signal: controller.signal }),
    ])
      .then(([topicValue, templateValue, page]) => {
        if (controller.signal.aborted) return;
        setTopic(topicValue);
        setTemplate(templateValue);
        setItems(page.items);
        setNextCursor(page.next_cursor);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [resource.resource_id]);

  const propertyKeys = useMemo(() => {
    const keys = new Set<string>(template?.spec.properties.map((property) => property.key));
    for (const item of items) for (const property of item.property_values) keys.add(property.key);
    return [...keys];
  }, [items, template]);

  async function loadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const page = await manjuApi.listTopicEntities(resource.resource_id, { cursor: nextCursor, limit: 100 });
      setItems((current) => mergeEntityItems(current, page.items));
      setNextCursor(page.next_cursor);
      setError(null);
    } catch (reason: unknown) {
      setError(errorMessage(reason));
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <DomainWorkspaceShell
      resource={resource}
      eyebrow="Topic storage boundary"
      primary={
        <section className="workspace-panel topic-table-panel">
        <div className="panel-heading">
          <div><span>Structured contents</span><h2>{resource.name} entities</h2></div>
          <div className="topic-routing">
            <span>{topic ? `${topic.template_ref.resource_id} v${topic.template_ref.version}` : "Resolving template"}</span>
            <strong>{items.length} loaded</strong>
            <button className="primary-button" onClick={() => onCreateEntity(resource.resource_id)}>+ New entity</button>
          </div>
        </div>
        {loading && <PanelLoading label="Reading Topic entities…" />}
        {error && <CapabilityBoundary title="Topic read failed" copy={error} />}
        {!loading && !error && items.length === 0 && (
          <div className="table-empty"><strong>This Topic has no Entities yet.</strong><p>Create an Entity using the Topic template.</p></div>
        )}
        {items.length > 0 && (
          <div className="topic-table-scroll">
            <table className="topic-entity-table">
              <thead><tr><th>Entity</th>{propertyKeys.map((key) => <th key={key}>{key}</th>)}<th /></tr></thead>
              <tbody>
                {items.map((item) => {
                  const values = new Map(item.property_values.map((property) => [property.key, property.value]));
                  return (
                    <tr key={item.resource.resource_id}>
                      <td><button className="topic-entity-name" onClick={() => onOpen(item.resource)}><strong>{item.resource.name}</strong><small>{item.resource.resource_id}</small></button></td>
                      {propertyKeys.map((key) => <td key={key}>{formatValue(values.get(key))}</td>)}
                      <td><button className="text-button" onClick={() => onOpen(item.resource)}>Open</button></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {nextCursor && (
          <button className="secondary-button load-more" disabled={loadingMore} onClick={() => void loadMore()}>
            {loadingMore ? "Loading…" : "Load more"}
          </button>
        )}
        </section>
      }
      connections={<DomainConnections resource={resource} onOpen={onOpen} />}
    />
  );
}

function EntityWorkspace({
  resource,
  onOpen,
}: {
  resource: ResourceResponse;
  onOpen: (resource: ResourceResponse) => void;
}) {
  const [detail, setDetail] = useState<SelectedDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void loadEntityDetail(resource.resource_id, controller.signal)
      .then((value) => {
        if (!controller.signal.aborted) {
          setDetail(value);
          setError(null);
        }
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(reason));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [resource.resource_id]);

  return (
    <DomainWorkspaceShell
      resource={resource}
      eyebrow="Entity record"
      primary={
        error && !loading
          ? <section className="workspace-panel entity-primary-error"><CapabilityBoundary title="Entity read failed" copy={error} /></section>
          : <ResourceDetail resource={resource} detail={detail} loading={loading} embedded />
      }
      connections={<DomainConnections resource={resource} onOpen={onOpen} />}
    />
  );
}

function DefinitionWorkspace({ resource }: { resource: ResourceResponse }) {
  const [detail, setDetail] = useState<SelectedDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void manjuApi
      .getDefinition(resource.resource_id, undefined, { signal: controller.signal })
      .then((value: DefinitionDetailResponse) => {
        if (!controller.signal.aborted) setDetail({ kind: "definition", value });
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setError(errorMessage(reason));
        setDetail({ kind: "resource", value: resource });
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [resource]);

  return (
    <div className="resource-workspace definition-workspace">
      {error && <p className="inline-boundary">Definition detail unavailable: {error}</p>}
      <ResourceDetail resource={resource} detail={detail} loading={loading} />
    </div>
  );
}

function PanelLoading({ label }: { label: string }) {
  return <div className="panel-loading"><span />{label}</div>;
}

function CapabilityBoundary({ title, copy }: { title: string; copy: string }) {
  return <div className="capability-boundary"><span>Boundary</span><strong>{title}</strong><p>{copy}</p></div>;
}

async function loadEntityDetail(resourceId: string, signal: AbortSignal): Promise<SelectedDetail> {
  const entity: EntityDetailResponse = await manjuApi.getEntityDetail(resourceId, { signal });
  try {
    const bindings = await manjuApi.findViewBindings(
      {
        targetResourceIds: [entity.resource.resource_id, entity.topic_template_ref.resource_id],
        surface: "detail",
      },
      { signal },
    );
    const selected: ViewBindingResponse | undefined =
      bindings.items.find((item) => item.target_resource_id === entity.resource.resource_id) ??
      bindings.items.find((item) => item.target_resource_id === entity.topic_template_ref.resource_id);
    const resolvedView = selected
      ? await manjuApi.getDefinition(selected.view_ref.resource_id, selected.view_ref.version, { signal })
      : null;
    return { kind: "entity", value: entity, resolvedView };
  } catch (reason: unknown) {
    if (signal.aborted) throw reason;
    return { kind: "entity", value: entity, resolvedView: null };
  }
}

function mergeEntityItems(
  current: TopicEntityListItemResponse[],
  incoming: TopicEntityListItemResponse[],
): TopicEntityListItemResponse[] {
  const byId = new Map(current.map((item) => [item.resource.resource_id, item]));
  for (const item of incoming) byId.set(item.resource.resource_id, item);
  return [...byId.values()];
}

function formatValue(value: unknown): string {
  if (value === undefined || value === null || value === "") return "—";
  if (typeof value === "boolean") return value ? "True" : "False";
  return String(value);
}

function errorMessage(reason: unknown): string {
  if (reason instanceof ManjuApiError) return reason.message;
  if (reason instanceof Error) return reason.message;
  return "Manju could not complete the request.";
}
