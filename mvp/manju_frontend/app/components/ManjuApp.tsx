"use client";

import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import { ManjuApiError, manjuApi } from "@/lib/manju-api";
import type { ResourceResponse, ResourceType } from "@/lib/manju-types";
import {
  createInitialWorkspaceState,
  isDomainResourceType,
  workspaceReducer,
  type DomainDescriptor,
  type SystemTabKind,
} from "@/lib/workspace-state";
import {
  loadPersistedWorkspaceState,
  persistWorkspaceState,
} from "@/lib/workspace-storage";
import { centeredCardWorldPosition } from "@/lib/canvas-geometry";
import { CreateResourceDrawer, type CreateKind } from "./CreateResourceDrawer";
import { HomeCanvas, type HomeCanvasItem } from "./canvas/HomeCanvas";
import { ResourceFinder } from "./search/ResourceFinder";
import { ResourceWorkspace, WorkspaceTabBar } from "./workspace/WorkspaceTabs";

type BackendStatus = "checking" | "online" | "offline";

const SYSTEM_TABS: Record<SystemTabKind, { title: string; icon: string }> = {
  topics: { title: "Topics", icon: "T" },
  ask: { title: "Ask Manju", icon: "AI" },
};

export function ManjuApp() {
  const [workspace, dispatch] = useReducer(
    workspaceReducer,
    undefined,
    createInitialWorkspaceState,
  );
  const [resourceCache, setResourceCache] = useState<Map<string, ResourceResponse>>(
    () => new Map(),
  );
  const [loading, setLoading] = useState(true);
  const [backendStatus, setBackendStatus] = useState<BackendStatus>("checking");
  const [finderOpen, setFinderOpen] = useState(false);
  const [createKind, setCreateKind] = useState<CreateKind | null>(null);
  const [createTopicId, setCreateTopicId] = useState<string | null>(null);
  const [toast, setToast] = useState<{ message: string; error: boolean } | null>(null);

  const notice = useCallback((message: string, error = false) => {
    setToast({ message, error });
  }, []);

  const upsertResources = useCallback((incoming: readonly ResourceResponse[]) => {
    setResourceCache((current) => {
      const next = new Map(current);
      for (const resource of incoming) next.set(resource.resource_id, resource);
      return next;
    });
  }, []);

  const resources = useMemo(
    () => [...resourceCache.values()].sort((left, right) => left.resource_id.localeCompare(right.resource_id)),
    [resourceCache],
  );

  const refresh = useCallback(async (): Promise<boolean> => {
    setLoading(true);
    try {
      const [health, firstPage, projects, topics, templates, connectionTypes] = await Promise.all([
        manjuApi.health(),
        manjuApi.listResources({ limit: 200 }),
        loadAllResourcesOfType("project"),
        loadAllResourcesOfType("topic"),
        loadAllResourcesOfType("topic_template"),
        loadAllResourcesOfType("connection_type"),
      ]);
      setBackendStatus(health.status === "ok" ? "online" : "offline");
      upsertResources([
        ...firstPage.items,
        ...projects,
        ...topics,
        ...templates,
        ...connectionTypes,
      ]);
      return true;
    } catch (reason: unknown) {
      setBackendStatus("offline");
      notice(errorMessage(reason), true);
      return false;
    } finally {
      setLoading(false);
    }
  }, [notice, upsertResources]);

  useEffect(() => {
    dispatch({ type: "HYDRATE_WORKSPACE", persisted: loadPersistedWorkspaceState() });
  }, []);

  useEffect(() => {
    if (!workspace.hydrated) return;
    const timer = globalThis.setTimeout(() => {
      persistWorkspaceState(workspace);
    }, 250);
    return () => globalThis.clearTimeout(timer);
  }, [workspace]);

  useEffect(() => {
    const timer = globalThis.setTimeout(() => void refresh(), 0);
    return () => globalThis.clearTimeout(timer);
  }, [refresh]);

  useEffect(() => {
    const domains: DomainDescriptor[] = resources.flatMap((resource) =>
      isDomainResourceType(resource.resource_type)
        ? [{ resourceId: resource.resource_id, resourceType: resource.resource_type }]
        : [],
    );
    if (domains.length) dispatch({ type: "SYNC_DOMAINS", domains });
  }, [resources]);

  useEffect(() => {
    if (!workspace.hydrated) return;
    const loadedIds = new Set(resources.map((resource) => resource.resource_id));
    const missing = Object.values(workspace.home.items)
      .filter((item) => item.visibleOnHome && !loadedIds.has(item.resourceId))
      .map((item) => item.resourceId);
    if (!missing.length) return;
    const controller = new AbortController();
    void Promise.all(
      missing.map((resourceId) =>
        manjuApi.getResource(resourceId, { signal: controller.signal }).catch(() => null),
      ),
    ).then((values) => {
      if (!controller.signal.aborted) {
        upsertResources(values.filter(isResource));
      }
    });
    return () => controller.abort();
  }, [resources, upsertResources, workspace.home.items, workspace.hydrated]);

  useEffect(() => {
    function handleWorkspaceShortcut(event: KeyboardEvent) {
      if (createKind) return;
      if ((event.metaKey || event.ctrlKey) && event.key.toLocaleLowerCase() === "k") {
        event.preventDefault();
        setFinderOpen((current) => !current);
      } else if (event.key === "Escape") {
        setFinderOpen(false);
      }
    }
    globalThis.addEventListener("keydown", handleWorkspaceShortcut);
    return () => globalThis.removeEventListener("keydown", handleWorkspaceShortcut);
  }, [createKind]);

  useEffect(() => {
    if (!toast) return;
    const timer = globalThis.setTimeout(() => setToast(null), 4200);
    return () => globalThis.clearTimeout(timer);
  }, [toast]);

  const resourceById = resourceCache;
  const homeItems = useMemo<HomeCanvasItem[]>(
    () =>
      Object.values(workspace.home.items).flatMap((item) => {
        if (!item.visibleOnHome) return [];
        const resource = resourceById.get(item.resourceId);
        if (!resource) return [];
        return [{
          resource,
          x: item.x,
          y: item.y,
          visibleOnHome: item.visibleOnHome,
          positionLocked: item.positionLocked,
        }];
      }),
    [resourceById, workspace.home.items],
  );
  const pinnedIds = useMemo(
    () => new Set(homeItems.map((item) => item.resource.resource_id)),
    [homeItems],
  );
  const activeTab = workspace.tabs.find((tab) => tab.id === workspace.activeTabId) ?? workspace.tabs[0];
  function openResource(resource: ResourceResponse) {
    if (resource.resource_type === "view" || resource.resource_type === "topic_template") {
      return;
    }
    upsertResources([resource]);
    dispatch({
      type: "OPEN_RESOURCE_TAB",
      resource: {
        resourceId: resource.resource_id,
        resourceType: resource.resource_type,
        title: resource.name,
      },
    });
    setFinderOpen(false);
  }

  function openSystem(systemKind: SystemTabKind) {
    dispatch({
      type: "OPEN_SYSTEM_TAB",
      systemKind,
      title: SYSTEM_TABS[systemKind].title,
    });
  }

  function pinResource(resource: ResourceResponse) {
    if (!isDomainResourceType(resource.resource_type)) return;
    upsertResources([resource]);
    const screenWidth = globalThis.innerWidth || 1024;
    const screenHeight = globalThis.innerHeight || 768;
    const sidebarWidth = screenWidth <= 700 ? 0 : screenWidth <= 980 ? 76 : 220;
    const bottomNavigationHeight = screenWidth <= 700 ? 64 : 0;
    const position = centeredCardWorldPosition(
      workspace.home.viewport,
      {
        width: Math.max(0, screenWidth - sidebarWidth),
        height: Math.max(0, screenHeight - 58 - bottomNavigationHeight),
      },
      { width: 236, height: 132 },
    );
    dispatch({
      type: "SET_HOME_ITEM_VISIBILITY",
      domain: { resourceId: resource.resource_id, resourceType: resource.resource_type },
      visible: true,
      position,
    });
    notice(`${resource.name} is now visible on Home.`);
  }

  function hideResource(resourceId: string) {
    const item = workspace.home.items[resourceId];
    if (!item) return;
    dispatch({
      type: "SET_HOME_ITEM_VISIBILITY",
      domain: { resourceId: item.resourceId, resourceType: item.resourceType },
      visible: false,
    });
    notice(`${resourceCache.get(resourceId)?.name ?? resourceId} is no longer visible on Home.`);
  }

  async function handleCreated(resource: ResourceResponse, message: string) {
    setCreateKind(null);
    setCreateTopicId(null);
    upsertResources([resource]);
    if (isDomainResourceType(resource.resource_type)) {
      dispatch({
        type: "SYNC_DOMAINS",
        domains: [{ resourceId: resource.resource_id, resourceType: resource.resource_type }],
      });
      openResource(resource);
    }
    notice(`${message}. Refreshing workspace view…`);
    const refreshed = await refresh();
    notice(
      refreshed ? `${message}. Workspace view refreshed.` : `${message}. Saved, but the workspace view has not refreshed. Retry from the page.`,
      !refreshed,
    );
  }

  return (
    <div className={`manju-shell workspace-shell${finderOpen ? " finder-is-open" : ""}`}>
      <Sidebar
        status={backendStatus}
        activeTabId={workspace.activeTabId}
        onProjects={() => dispatch({ type: "ACTIVATE_TAB", tabId: "home" })}
        onSearch={() => setFinderOpen((current) => !current)}
        onSystem={openSystem}
      />
      <ResourceFinder
        open={finderOpen}
        resources={resources}
        pinnedIds={pinnedIds}
        onClose={() => setFinderOpen(false)}
        onOpen={openResource}
        onPin={pinResource}
        onUnpin={(resource) => hideResource(resource.resource_id)}
      />
      <main className="workspace-main">
        <header className="workspace-chrome">
          <WorkspaceTabBar
            tabs={[...workspace.tabs]}
            activeId={workspace.activeTabId}
            onActivate={(tabId) => dispatch({ type: "ACTIVATE_TAB", tabId: tabId as typeof workspace.activeTabId })}
            onClose={(tabId) => dispatch({ type: "CLOSE_TAB", tabId: tabId as typeof workspace.activeTabId })}
          />
          <div className="chrome-actions">
            <button className="chrome-search" onClick={() => setFinderOpen(true)}>⌘K <span>Find Resource</span></button>
          </div>
        </header>
        <div
          className="workspace-panel-host"
          id={`panel-${workspace.activeTabId.replaceAll(":", "-")}`}
          role="tabpanel"
        >
          {activeTab?.kind === "home" && (
            <HomeCanvas
              items={homeItems}
              viewport={workspace.home.viewport}
              loading={loading}
              onViewportChange={(viewport) => dispatch({ type: "SET_HOME_VIEWPORT", viewport })}
              onMoveItem={(resourceId, x, y) => dispatch({ type: "MOVE_HOME_ITEM", resourceId, position: { x, y } })}
              onOpen={openResource}
              onToggleLock={(resourceId) => {
                const item = workspace.home.items[resourceId];
                if (item) dispatch({ type: "SET_HOME_ITEM_LOCKED", resourceId, locked: !item.positionLocked });
              }}
              onHide={hideResource}
              onCreateProject={() => {
                setCreateTopicId(null);
                setCreateKind("project");
              }}
            />
          )}
          {activeTab?.kind === "resource" && (
            resourceById.get(activeTab.resourceId)
              ? <ResourceWorkspace
                  resource={resourceById.get(activeTab.resourceId) as ResourceResponse}
                  onOpen={openResource}
                  onCreateEntity={(topicResourceId) => {
                    setCreateTopicId(topicResourceId);
                    setCreateKind("entity");
                  }}
                />
              : <MissingResource resourceId={activeTab.resourceId} />
          )}
          {activeTab?.kind === "system" && activeTab.systemKind === "topics" && (
            <TopicCatalog
              resources={resources}
              onOpen={openResource}
              onCreate={() => {
                setCreateTopicId(null);
                setCreateKind("topic");
              }}
            />
          )}
          {activeTab?.kind === "system" && activeTab.systemKind === "ask" && (
            <AskWorkspace resources={resources} backendStatus={backendStatus} />
          )}
        </div>
      </main>
      {createKind && (
        <CreateResourceDrawer
          kind={createKind}
          resources={resources}
          initialTopicResourceId={createTopicId ?? undefined}
          onClose={() => {
            setCreateKind(null);
            setCreateTopicId(null);
          }}
          onCreated={handleCreated}
        />
      )}
      {toast && <div className={`toast${toast.error ? " error" : ""}`} role="status">{toast.message}</div>}
    </div>
  );
}

function Sidebar({
  status,
  activeTabId,
  onProjects,
  onSearch,
  onSystem,
}: {
  status: BackendStatus;
  activeTabId: string;
  onProjects: () => void;
  onSearch: () => void;
  onSystem: (kind: SystemTabKind) => void;
}) {
  return (
    <>
      <aside className="sidebar workspace-sidebar">
        <div className="brand"><span className="brand-mark" /><span className="brand-name">manju</span><span className="brand-version">MVP</span></div>
        <button className="sidebar-search" onClick={onSearch}><span>⌕</span><span>Find Resource</span><kbd>⌘K</kbd></button>
        <p className="sidebar-label">Workspace</p>
        <nav className="primary-nav" aria-label="Primary navigation">
          <button className={`nav-button${activeTabId === "home" ? " active" : ""}`} onClick={onProjects}>
            <span className="nav-icon">P</span><span className="nav-label">Projects</span>
          </button>
          {(Object.entries(SYSTEM_TABS) as [SystemTabKind, { title: string; icon: string }][]).map(([kind, item]) => (
            <button
              className={`nav-button${activeTabId === `system:${kind}` ? " active" : ""}`}
              key={kind}
              onClick={() => onSystem(kind)}
            >
              <span className="nav-icon">{item.icon}</span><span className="nav-label">{item.title}</span>
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="environment-label"><span className={`status-dot ${status}`} /><span>{status === "online" ? "Backend connected" : status === "offline" ? "Backend offline" : "Checking backend"}</span></div>
          <p className="sidebar-note">Local workspace · no ACL</p>
        </div>
      </aside>
      <nav className="mobile-navigation" aria-label="Mobile navigation">
        <button type="button" onClick={onSearch}><span>⌕</span><small>Find</small></button>
        <button type="button" className={activeTabId === "home" ? "active" : ""} onClick={onProjects}><span>P</span><small>Projects</small></button>
        {(Object.entries(SYSTEM_TABS) as [SystemTabKind, { title: string; icon: string }][]).map(([kind, item]) => (
          <button
            type="button"
            className={activeTabId === `system:${kind}` ? "active" : ""}
            key={kind}
            onClick={() => onSystem(kind)}
          >
            <span>{item.icon}</span><small>{item.title}</small>
          </button>
        ))}
      </nav>
    </>
  );
}

function TopicCatalog({
  resources,
  onOpen,
  onCreate,
}: {
  resources: ResourceResponse[];
  onOpen: (resource: ResourceResponse) => void;
  onCreate: () => void;
}) {
  const topics = resources.filter((resource) => resource.resource_type === "topic");
  const [visibleCount, setVisibleCount] = useState(100);
  const visibleTopics = topics.slice(0, visibleCount);
  return (
    <div className="system-tab-content topic-catalog">
      <div className="system-heading topic-catalog-heading">
        <div>
          <p className="workspace-eyebrow">Structured domains</p>
          <h1>Topics</h1>
          <p>Open a Topic to inspect its Entities. Its template is selected or created while the Topic is created.</p>
        </div>
        <button className="primary-button" onClick={onCreate}>+ New topic</button>
      </div>
      {topics.length === 0 ? (
        <div className="workspace-panel topic-catalog-empty">
          <strong>No Topics yet</strong>
          <p>Create the first Topic and define its Property template in the same flow.</p>
          <button className="primary-button" onClick={onCreate}>Create Topic</button>
        </div>
      ) : (
        <div className="topic-catalog-grid">
          {visibleTopics.map((topic) => (
            <article className="workspace-panel topic-catalog-card" key={topic.resource_id}>
              <span>Topic</span>
              <h2>
                <button
                  className="topic-catalog-name"
                  type="button"
                  onClick={() => onOpen(topic)}
                >
                  {topic.name}
                </button>
              </h2>
              <p>{topic.description || "No description has been added yet."}</p>
              <small>{topic.resource_id}</small>
              <button className="secondary-button" onClick={() => onOpen(topic)}>Open Topic</button>
            </article>
          ))}
          {visibleCount < topics.length && (
            <button
              type="button"
              className="secondary-button topic-catalog-load-more"
              onClick={() => setVisibleCount((current) => current + 100)}
            >
              Load 100 more Topics · {topics.length - visibleCount} remaining
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function AskWorkspace({ resources, backendStatus }: { resources: ResourceResponse[]; backendStatus: BackendStatus }) {
  const domains = resources.filter((item) => isDomainResourceType(item.resource_type));
  return (
    <div className="system-tab-content ask-workspace">
      <div className="system-heading"><p className="workspace-eyebrow">Retrieval</p><h1>Ask with an explicit scope</h1><p>Resource finding, graph expansion, authoritative reads, then an evidence-backed answer.</p></div>
      <section className="ask-composer">
        <textarea placeholder="Ask a question about your semantic twin…" aria-label="Question" />
        <div><select defaultValue="global" aria-label="Retrieval scope"><option value="global">Global scope</option>{domains.map((item) => <option key={item.resource_id} value={item.resource_id}>{item.resource_type} · {item.name}</option>)}</select><button disabled>Run retrieval</button></div>
      </section>
      <div className="capability-roadmap">
        <CapabilityItem title="Resource Registry" ready={backendStatus === "online"} />
        <CapabilityItem title="Resource Finder" ready={backendStatus === "online"} />
        <CapabilityItem title="Graph Context" ready={false} />
        <CapabilityItem title="Evidence answer" ready={false} />
      </div>
      <p className="boundary-copy">Answer generation stays disabled until the Retrieval Gateway can return grounded context. The interface does not substitute mock AI output.</p>
    </div>
  );
}

function CapabilityItem({ title, ready }: { title: string; ready: boolean }) {
  return <div><span className={ready ? "ready" : "pending"} /><strong>{title}</strong><small>{ready ? "ready" : "pending"}</small></div>;
}

function MissingResource({ resourceId }: { resourceId: string }) {
  return <div className="missing-resource"><span>404</span><h1>Resource not loaded</h1><p>{resourceId}</p><small>Use Resource Finder to reload this address from the backend.</small></div>;
}

async function loadAllResourcesOfType(resourceType: ResourceType): Promise<ResourceResponse[]> {
  const items: ResourceResponse[] = [];
  let cursor: string | undefined;
  do {
    const page = await manjuApi.listResources({ resourceTypes: [resourceType], cursor, limit: 200 });
    items.push(...page.items);
    cursor = page.next_cursor ?? undefined;
  } while (cursor);
  return items;
}

function isResource(value: ResourceResponse | null): value is ResourceResponse {
  return value !== null;
}

function errorMessage(reason: unknown): string {
  if (reason instanceof ManjuApiError) return reason.message;
  if (reason instanceof Error) return reason.message;
  return "Manju could not complete the request.";
}
