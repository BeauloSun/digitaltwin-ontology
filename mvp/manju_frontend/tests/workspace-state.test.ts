import { expect, test } from "vitest";
import {
  centeredCardWorldPosition,
  clientToWorld,
  worldToClient,
  zoomViewportAtClientPoint,
} from "../lib/canvas-geometry";
import {
  HOME_TAB_ID,
  createInitialWorkspaceState,
  workspaceReducer,
} from "../lib/workspace-state";
import {
  WORKSPACE_STORAGE_KEY,
  loadPersistedWorkspaceState,
  parsePersistedWorkspaceState,
  persistWorkspaceState,
  type StorageLike,
} from "../lib/workspace-storage";

test("canvas transforms round-trip and pointer-centred zoom preserves its anchor", () => {
  const viewport = { panX: 90, panY: -35, zoom: 1.4 };
  const origin = { x: 220, y: 70 };
  const world = { x: 480, y: -120 };
  const client = worldToClient(world, viewport, origin);

  const roundTripped = clientToWorld(client, viewport, origin);
  expect(Math.abs(roundTripped.x - world.x)).toBeLessThan(1e-9);
  expect(Math.abs(roundTripped.y - world.y)).toBeLessThan(1e-9);

  const zoomed = zoomViewportAtClientPoint(viewport, 2.2, client, origin);
  const anchoredClient = worldToClient(world, zoomed, origin);
  expect(Math.abs(anchoredClient.x - client.x)).toBeLessThan(1e-9);
  expect(Math.abs(anchoredClient.y - client.y)).toBeLessThan(1e-9);
});

test("newly pinned cards stay visible in a 375px mobile canvas", () => {
  const viewport = { panX: 72, panY: 72, zoom: 1 };
  const world = centeredCardWorldPosition(
    viewport,
    { width: 375, height: 545 },
    { width: 236, height: 132 },
  );
  const client = worldToClient(world, viewport);
  expect(client.x).toBeGreaterThanOrEqual(16);
  expect(client.x + 236).toBeLessThanOrEqual(375);
  expect(client.y).toBeGreaterThanOrEqual(16);
  expect(client.y + 132).toBeLessThanOrEqual(545);
});

test("Project defaults are deterministic and never move when later Projects arrive", () => {
  const projects = [
    { resourceId: "project-z", resourceType: "project" as const },
    { resourceId: "project-a", resourceType: "project" as const },
  ];
  const first = workspaceReducer(createInitialWorkspaceState(), {
    type: "SYNC_DOMAINS",
    domains: projects,
  });
  const reversed = workspaceReducer(createInitialWorkspaceState(), {
    type: "SYNC_DOMAINS",
    domains: projects.toReversed(),
  });

  expect(first.home.items).toEqual(reversed.home.items);
  expect(first.home.items["project-a"]?.visibleOnHome).toBe(true);
  expect(first.home.items["project-z"]?.visibleOnHome).toBe(true);

  const originalA = first.home.items["project-a"];
  const originalZ = first.home.items["project-z"];
  const withEarlierProject = workspaceReducer(first, {
    type: "SYNC_DOMAINS",
    domains: [{ resourceId: "project-0", resourceType: "project" }],
  });
  expect(withEarlierProject.home.items["project-a"]).toEqual(originalA);
  expect(withEarlierProject.home.items["project-z"]).toEqual(originalZ);
});

test("visibility and position locking remain independent", () => {
  const domain = { resourceId: "entity-pump-7", resourceType: "entity" as const };
  let state = workspaceReducer(createInitialWorkspaceState(), {
    type: "SET_HOME_ITEM_VISIBILITY",
    domain,
    visible: true,
    position: { x: 100, y: 200 },
  });
  state = workspaceReducer(state, {
    type: "SET_HOME_ITEM_LOCKED",
    resourceId: domain.resourceId,
    locked: true,
  });
  const locked = state.home.items[domain.resourceId];
  state = workspaceReducer(state, {
    type: "MOVE_HOME_ITEM",
    resourceId: domain.resourceId,
    position: { x: 900, y: 900 },
  });
  expect(state.home.items[domain.resourceId]).toEqual(locked);

  state = workspaceReducer(state, {
    type: "SET_HOME_ITEM_VISIBILITY",
    domain,
    visible: false,
  });
  expect(state.home.items[domain.resourceId]?.visibleOnHome).toBe(false);
  expect(state.home.items[domain.resourceId]?.positionLocked).toBe(true);
});

test("Resource tabs deduplicate and Home cannot be closed", () => {
  const initial = createInitialWorkspaceState();
  const opened = workspaceReducer(initial, {
    type: "OPEN_RESOURCE_TAB",
    resource: {
      resourceId: "entity-pump-7",
      resourceType: "entity",
      title: "Pump 7",
    },
  });
  const reopened = workspaceReducer(opened, {
    type: "OPEN_RESOURCE_TAB",
    resource: {
      resourceId: "entity-pump-7",
      resourceType: "entity",
      title: "Pump Seven",
    },
  });

  expect(reopened.tabs).toHaveLength(2);
  expect(reopened.tabs[1]?.title).toBe("Pump Seven");
  expect(reopened.activeTabId).toBe("resource:entity-pump-7");

  const attemptedHomeClose = workspaceReducer(reopened, {
    type: "CLOSE_TAB",
    tabId: HOME_TAB_ID,
  });
  expect(attemptedHomeClose.tabs[0]).toBe(reopened.tabs[0]);
  expect(attemptedHomeClose.tabs[0]?.id).toBe(HOME_TAB_ID);

  const closedResource = workspaceReducer(reopened, {
    type: "CLOSE_TAB",
    tabId: "resource:entity-pump-7",
  });
  expect(closedResource.tabs.map((tab) => tab.id)).toEqual([HOME_TAB_ID]);
  expect(closedResource.activeTabId).toBe(HOME_TAB_ID);
});

test("storage is versioned, validated, and refuses to save before hydration", () => {
  const storage = new MemoryStorage();
  let state = createInitialWorkspaceState();
  expect(persistWorkspaceState(state, storage)).toBe(false);
  expect(storage.getItem(WORKSPACE_STORAGE_KEY)).toBeNull();

  state = workspaceReducer(state, { type: "HYDRATE_WORKSPACE", persisted: null });
  state = workspaceReducer(state, {
    type: "SYNC_DOMAINS",
    domains: [{ resourceId: "project-demo", resourceType: "project" }],
  });
  expect(persistWorkspaceState(state, storage)).toBe(true);
  expect(
    JSON.stringify(loadPersistedWorkspaceState(storage)),
  ).toBe(JSON.stringify({ version: 1, home: state.home }));

  expect(parsePersistedWorkspaceState("not JSON")).toBeNull();
  expect(
    parsePersistedWorkspaceState(
      JSON.stringify({ version: 2, home: state.home }),
    ),
  ).toBeNull();
  expect(
    parsePersistedWorkspaceState(
      JSON.stringify({
        version: 1,
        home: { ...state.home, viewport: { panX: 0, panY: 0, zoom: 99 } },
      }),
    ),
  ).toBeNull();
});

class MemoryStorage implements StorageLike {
  readonly values = new Map<string, string>();

  getItem(key: string): string | null {
    return this.values.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.values.set(key, value);
  }

  removeItem(key: string): void {
    this.values.delete(key);
  }
}
