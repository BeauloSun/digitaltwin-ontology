import type { ResourceType } from "./manju-types";
import {
  DEFAULT_CANVAS_VIEWPORT,
  isFinitePoint,
  normalizeViewport,
  type CanvasViewport,
  type Point,
} from "./canvas-geometry";

export const WORKSPACE_STATE_VERSION = 1 as const;
export const HOME_TAB_ID = "home" as const;

export const DOMAIN_RESOURCE_TYPES = ["project", "topic", "entity"] as const;
export type DomainResourceType = (typeof DOMAIN_RESOURCE_TYPES)[number];
export type SystemTabKind = "topics" | "ask";
export type WorkspaceTabId =
  | typeof HOME_TAB_ID
  | `resource:${string}`
  | `system:${SystemTabKind}`;

export interface DomainDescriptor {
  readonly resourceId: string;
  readonly resourceType: DomainResourceType;
}

export interface ResourceTabDescriptor {
  readonly resourceId: string;
  readonly resourceType: ResourceType;
  readonly title: string;
}

export interface HomeCanvasItemState {
  readonly resourceId: string;
  readonly resourceType: DomainResourceType;
  readonly x: number;
  readonly y: number;
  /** Whether this Domain is rendered on the home canvas. */
  readonly visibleOnHome: boolean;
  /** Whether automatic or pointer movement is forbidden for this item. */
  readonly positionLocked: boolean;
}

export interface HomeCanvasState {
  readonly viewport: CanvasViewport;
  readonly items: Readonly<Record<string, HomeCanvasItemState>>;
}

/**
 * Only user presentation preferences are persisted. Resource facts and open
 * tabs remain application/server state and are deliberately excluded.
 */
export interface PersistedWorkspaceStateV1 {
  readonly version: typeof WORKSPACE_STATE_VERSION;
  readonly home: HomeCanvasState;
}

export interface HomeWorkspaceTab {
  readonly id: typeof HOME_TAB_ID;
  readonly kind: "home";
  readonly title: "Projects";
  readonly closable: false;
}

export interface ResourceWorkspaceTab {
  readonly id: `resource:${string}`;
  readonly kind: "resource";
  readonly resourceId: string;
  readonly resourceType: ResourceType;
  readonly title: string;
  readonly closable: true;
}

export interface SystemWorkspaceTab {
  readonly id: `system:${SystemTabKind}`;
  readonly kind: "system";
  readonly systemKind: SystemTabKind;
  readonly title: string;
  readonly closable: true;
}

export type WorkspaceTab =
  | HomeWorkspaceTab
  | ResourceWorkspaceTab
  | SystemWorkspaceTab;

export interface WorkspaceState {
  /** Prevents the unhydrated default state from overwriting localStorage. */
  readonly hydrated: boolean;
  readonly home: HomeCanvasState;
  readonly knownDomains: Readonly<Record<string, DomainDescriptor>>;
  readonly tabs: readonly WorkspaceTab[];
  readonly activeTabId: WorkspaceTabId;
}

export type WorkspaceAction =
  | {
      readonly type: "HYDRATE_WORKSPACE";
      readonly persisted: PersistedWorkspaceStateV1 | null;
    }
  | {
      readonly type: "SYNC_DOMAINS";
      readonly domains: readonly DomainDescriptor[];
    }
  | {
      readonly type: "SET_HOME_VIEWPORT";
      readonly viewport: CanvasViewport;
    }
  | {
      readonly type: "SET_HOME_ITEM_VISIBILITY";
      readonly domain: DomainDescriptor;
      readonly visible: boolean;
      readonly position?: Point;
    }
  | {
      readonly type: "SET_HOME_ITEM_LOCKED";
      readonly resourceId: string;
      readonly locked: boolean;
    }
  | {
      readonly type: "MOVE_HOME_ITEM";
      readonly resourceId: string;
      readonly position: Point;
    }
  | {
      readonly type: "OPEN_RESOURCE_TAB";
      readonly resource: ResourceTabDescriptor;
    }
  | {
      readonly type: "OPEN_SYSTEM_TAB";
      readonly systemKind: SystemTabKind;
      readonly title: string;
    }
  | {
      readonly type: "ACTIVATE_TAB";
      readonly tabId: WorkspaceTabId;
    }
  | {
      readonly type: "CLOSE_TAB";
      readonly tabId: WorkspaceTabId;
    };

export const HOME_TAB: HomeWorkspaceTab = Object.freeze({
  id: HOME_TAB_ID,
  kind: "home",
  title: "Projects",
  closable: false,
});

const DEFAULT_CARD_WIDTH = 248;
const DEFAULT_CARD_HEIGHT = 136;
const DEFAULT_CARD_GAP = 32;
const DEFAULT_LAYOUT_COLUMNS = 4;
const DEFAULT_LAYOUT_ORIGIN: Point = Object.freeze({ x: 64, y: 64 });

export function createInitialWorkspaceState(): WorkspaceState {
  return {
    hydrated: false,
    home: createDefaultHomeCanvasState(),
    knownDomains: {},
    tabs: [HOME_TAB],
    activeTabId: HOME_TAB_ID,
  };
}

export function createDefaultHomeCanvasState(): HomeCanvasState {
  return {
    viewport: { ...DEFAULT_CANVAS_VIEWPORT },
    items: {},
  };
}

export function createEmptyPersistedWorkspaceState(): PersistedWorkspaceStateV1 {
  return {
    version: WORKSPACE_STATE_VERSION,
    home: createDefaultHomeCanvasState(),
  };
}

export function workspaceReducer(
  state: WorkspaceState,
  action: WorkspaceAction,
): WorkspaceState {
  switch (action.type) {
    case "HYDRATE_WORKSPACE": {
      const persistedHome = action.persisted?.home;
      const home: HomeCanvasState = persistedHome
        ? {
            viewport: normalizeViewport(persistedHome.viewport),
            // Persisted choices win if an early Resource request completed
            // before the localStorage hydration effect.
            items: { ...state.home.items, ...persistedHome.items },
          }
        : state.home;
      return reconcileDefaultProjectItems({
        ...state,
        hydrated: true,
        home,
      });
    }

    case "SYNC_DOMAINS": {
      const validDomains = action.domains
        .filter(isValidDomainDescriptor)
        .slice()
        .sort((left, right) => left.resourceId.localeCompare(right.resourceId));
      if (validDomains.length === 0) return state;

      const knownDomains: Record<string, DomainDescriptor> = {
        ...state.knownDomains,
      };
      const items: Record<string, HomeCanvasItemState> = {
        ...state.home.items,
      };
      const nextDefaultPosition = createDefaultHomePositionAllocator(items);

      for (const domain of validDomains) {
        knownDomains[domain.resourceId] = domain;
        const current = items[domain.resourceId];
        if (current) {
          if (current.resourceType !== domain.resourceType) {
            items[domain.resourceId] = {
              ...current,
              resourceType: domain.resourceType,
            };
          }
          continue;
        }
        if (domain.resourceType !== "project") continue;

        const position = nextDefaultPosition();
        items[domain.resourceId] = createHomeItem(domain, position, true);
      }

      return {
        ...state,
        knownDomains,
        home: { ...state.home, items },
      };
    }

    case "SET_HOME_VIEWPORT": {
      const viewport = normalizeViewport(action.viewport);
      if (sameViewport(state.home.viewport, viewport)) return state;
      return { ...state, home: { ...state.home, viewport } };
    }

    case "SET_HOME_ITEM_VISIBILITY": {
      if (!isValidDomainDescriptor(action.domain)) return state;
      const current = state.home.items[action.domain.resourceId];
      if (!current && !action.visible) return state;
      const knownDomains = {
        ...state.knownDomains,
        [action.domain.resourceId]: action.domain,
      };

      if (current) {
        if (
          current.visibleOnHome === action.visible &&
          current.resourceType === action.domain.resourceType
        ) {
          const known = state.knownDomains[action.domain.resourceId];
          return known?.resourceType === action.domain.resourceType
            ? state
            : { ...state, knownDomains };
        }
        return {
          ...state,
          knownDomains,
          home: {
            ...state.home,
            items: {
              ...state.home.items,
              [action.domain.resourceId]: {
                ...current,
                resourceType: action.domain.resourceType,
                visibleOnHome: action.visible,
              },
            },
          },
        };
      }

      const requestedPosition = action.position;
      const position =
        requestedPosition && isFinitePoint(requestedPosition)
          ? requestedPosition
          : findNextDefaultHomePosition(state.home.items);
      return {
        ...state,
        knownDomains,
        home: {
          ...state.home,
          items: {
            ...state.home.items,
            [action.domain.resourceId]: createHomeItem(
              action.domain,
              position,
              action.visible,
            ),
          },
        },
      };
    }

    case "SET_HOME_ITEM_LOCKED": {
      const current = state.home.items[action.resourceId];
      if (!current || current.positionLocked === action.locked) return state;
      return {
        ...state,
        home: {
          ...state.home,
          items: {
            ...state.home.items,
            [action.resourceId]: {
              ...current,
              positionLocked: action.locked,
            },
          },
        },
      };
    }

    case "MOVE_HOME_ITEM": {
      const current = state.home.items[action.resourceId];
      if (
        !current ||
        current.positionLocked ||
        !isFinitePoint(action.position) ||
        (current.x === action.position.x && current.y === action.position.y)
      ) {
        return state;
      }
      return {
        ...state,
        home: {
          ...state.home,
          items: {
            ...state.home.items,
            [action.resourceId]: {
              ...current,
              x: action.position.x,
              y: action.position.y,
            },
          },
        },
      };
    }

    case "OPEN_RESOURCE_TAB":
      return openResourceTab(state, action.resource);

    case "OPEN_SYSTEM_TAB":
      return openSystemTab(state, action.systemKind, action.title);

    case "ACTIVATE_TAB":
      return state.tabs.some((tab) => tab.id === action.tabId)
        ? { ...state, activeTabId: action.tabId }
        : state;

    case "CLOSE_TAB":
      return closeWorkspaceTab(state, action.tabId);
  }
}

export function makeResourceTabId(resourceId: string): `resource:${string}` {
  return `resource:${resourceId}`;
}

export function makeSystemTabId(
  systemKind: SystemTabKind,
): `system:${SystemTabKind}` {
  return `system:${systemKind}`;
}

export function findNextDefaultHomePosition(
  items: Readonly<Record<string, HomeCanvasItemState>>,
): Point {
  return createDefaultHomePositionAllocator(items)();
}

function createDefaultHomePositionAllocator(
  items: Readonly<Record<string, HomeCanvasItemState>>,
): () => Point {
  const cellWidth = DEFAULT_CARD_WIDTH + DEFAULT_CARD_GAP;
  const cellHeight = DEFAULT_CARD_HEIGHT + DEFAULT_CARD_GAP;
  const blockedSlots = new Set<number>();
  for (const item of Object.values(items)) {
    const approximateRow = Math.floor((item.y - DEFAULT_LAYOUT_ORIGIN.y) / cellHeight);
    for (let row = Math.max(0, approximateRow - 2); row <= approximateRow + 2; row += 1) {
      for (let column = 0; column < DEFAULT_LAYOUT_COLUMNS; column += 1) {
        const candidate = {
          x: DEFAULT_LAYOUT_ORIGIN.x + column * cellWidth,
          y: DEFAULT_LAYOUT_ORIGIN.y + row * cellHeight,
        };
        if (cardRectanglesOverlap(candidate, { x: item.x, y: item.y })) {
          blockedSlots.add(row * DEFAULT_LAYOUT_COLUMNS + column);
        }
      }
    }
  }
  let slot = 0;
  return () => {
    while (blockedSlots.has(slot)) slot += 1;
    const candidate = {
      x:
        DEFAULT_LAYOUT_ORIGIN.x +
        (slot % DEFAULT_LAYOUT_COLUMNS) * cellWidth,
      y:
        DEFAULT_LAYOUT_ORIGIN.y +
        Math.floor(slot / DEFAULT_LAYOUT_COLUMNS) * cellHeight,
    };
    blockedSlots.add(slot);
    slot += 1;
    return candidate;
  };
}

function reconcileDefaultProjectItems(state: WorkspaceState): WorkspaceState {
  const projects = Object.values(state.knownDomains)
    .filter((domain) => domain.resourceType === "project")
    .sort((left, right) => left.resourceId.localeCompare(right.resourceId));
  if (projects.length === 0) return state;

  const items: Record<string, HomeCanvasItemState> = { ...state.home.items };
  const nextDefaultPosition = createDefaultHomePositionAllocator(items);
  let changed = false;
  for (const project of projects) {
    if (items[project.resourceId]) continue;
    const position = nextDefaultPosition();
    items[project.resourceId] = createHomeItem(project, position, true);
    changed = true;
  }
  return changed ? { ...state, home: { ...state.home, items } } : state;
}

function openResourceTab(
  state: WorkspaceState,
  resource: ResourceTabDescriptor,
): WorkspaceState {
  if (!resource.resourceId.trim()) return state;
  const id = makeResourceTabId(resource.resourceId);
  const title = resource.title.trim() || resource.resourceId;
  const currentIndex = state.tabs.findIndex((tab) => tab.id === id);
  if (currentIndex >= 0) {
    const current = state.tabs[currentIndex];
    if (current.kind !== "resource") return state;
    const nextTab: ResourceWorkspaceTab = {
      ...current,
      resourceType: resource.resourceType,
      title,
    };
    const tabs = state.tabs.slice();
    tabs[currentIndex] = nextTab;
    return { ...state, tabs, activeTabId: id };
  }

  const tab: ResourceWorkspaceTab = {
    id,
    kind: "resource",
    resourceId: resource.resourceId,
    resourceType: resource.resourceType,
    title,
    closable: true,
  };
  return { ...state, tabs: [...state.tabs, tab], activeTabId: id };
}

function openSystemTab(
  state: WorkspaceState,
  systemKind: SystemTabKind,
  requestedTitle: string,
): WorkspaceState {
  const id = makeSystemTabId(systemKind);
  const title = requestedTitle.trim() || defaultSystemTabTitle(systemKind);
  const currentIndex = state.tabs.findIndex((tab) => tab.id === id);
  if (currentIndex >= 0) {
    const current = state.tabs[currentIndex];
    if (current.kind !== "system") return state;
    const tabs = state.tabs.slice();
    tabs[currentIndex] = { ...current, title };
    return { ...state, tabs, activeTabId: id };
  }

  const tab: SystemWorkspaceTab = {
    id,
    kind: "system",
    systemKind,
    title,
    closable: true,
  };
  return { ...state, tabs: [...state.tabs, tab], activeTabId: id };
}

function closeWorkspaceTab(
  state: WorkspaceState,
  tabId: WorkspaceTabId,
): WorkspaceState {
  if (tabId === HOME_TAB_ID) return state;
  const closingIndex = state.tabs.findIndex((tab) => tab.id === tabId);
  if (closingIndex < 0) return state;

  const tabs = state.tabs.filter((tab) => tab.id !== tabId);
  if (state.activeTabId !== tabId) return { ...state, tabs };
  const fallbackIndex = Math.min(closingIndex, tabs.length - 1);
  const fallback = tabs[fallbackIndex] ?? HOME_TAB;
  return { ...state, tabs, activeTabId: fallback.id };
}

function createHomeItem(
  domain: DomainDescriptor,
  position: Point,
  visibleOnHome: boolean,
): HomeCanvasItemState {
  return {
    resourceId: domain.resourceId,
    resourceType: domain.resourceType,
    x: position.x,
    y: position.y,
    visibleOnHome,
    positionLocked: false,
  };
}

function cardRectanglesOverlap(left: Point, right: Point): boolean {
  return (
    left.x < right.x + DEFAULT_CARD_WIDTH + DEFAULT_CARD_GAP &&
    left.x + DEFAULT_CARD_WIDTH + DEFAULT_CARD_GAP > right.x &&
    left.y < right.y + DEFAULT_CARD_HEIGHT + DEFAULT_CARD_GAP &&
    left.y + DEFAULT_CARD_HEIGHT + DEFAULT_CARD_GAP > right.y
  );
}

function isValidDomainDescriptor(
  domain: DomainDescriptor,
): domain is DomainDescriptor {
  return (
    domain.resourceId.trim().length > 0 &&
    isDomainResourceType(domain.resourceType)
  );
}

export function isDomainResourceType(
  resourceType: ResourceType,
): resourceType is DomainResourceType {
  return (DOMAIN_RESOURCE_TYPES as readonly ResourceType[]).includes(resourceType);
}

function sameViewport(
  left: CanvasViewport,
  right: CanvasViewport,
): boolean {
  return (
    left.panX === right.panX &&
    left.panY === right.panY &&
    left.zoom === right.zoom
  );
}

function defaultSystemTabTitle(systemKind: SystemTabKind): string {
  switch (systemKind) {
    case "topics":
      return "Topics";
    case "ask":
      return "Ask Manju";
  }
}
