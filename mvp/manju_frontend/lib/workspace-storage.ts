import {
  WORKSPACE_STATE_VERSION,
  isDomainResourceType,
  type HomeCanvasItemState,
  type PersistedWorkspaceStateV1,
  type WorkspaceState,
} from "./workspace-state";
import {
  isViewportWithinLimits,
  normalizeViewport,
  type CanvasViewport,
} from "./canvas-geometry";
import type { ResourceType } from "./manju-types";

export const WORKSPACE_STORAGE_KEY = "manju.workspace.local.v1";

const MAX_PERSISTED_ITEMS = 20_000;
const MAX_RESOURCE_ID_LENGTH = 512;

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

/**
 * Parses and validates a versioned workspace payload. Corrupt, partial, or
 * unsupported data is ignored as a unit so it cannot poison reducer state.
 */
export function parsePersistedWorkspaceState(
  serialized: string | null,
): PersistedWorkspaceStateV1 | null {
  if (serialized === null) return null;

  let value: unknown;
  try {
    value = JSON.parse(serialized) as unknown;
  } catch {
    return null;
  }
  return validatePersistedWorkspaceState(value);
}

export function validatePersistedWorkspaceState(
  value: unknown,
): PersistedWorkspaceStateV1 | null {
  if (!isRecord(value)) return null;

  // This switch is the migration boundary for future schema versions.
  switch (value.version) {
    case WORKSPACE_STATE_VERSION:
      return parseVersionOne(value);
    default:
      return null;
  }
}

/** Safe on the server: it never references window until runtime permits it. */
export function loadPersistedWorkspaceState(
  storage: StorageLike | null = getBrowserStorage(),
): PersistedWorkspaceStateV1 | null {
  if (!storage) return null;
  try {
    return parsePersistedWorkspaceState(storage.getItem(WORKSPACE_STORAGE_KEY));
  } catch {
    return null;
  }
}

/**
 * Writes only settled user layout preferences. An unhydrated state is never
 * written, preventing the SSR/default state from erasing an existing layout.
 */
export function persistWorkspaceState(
  state: WorkspaceState,
  storage: StorageLike | null = getBrowserStorage(),
): boolean {
  if (!state.hydrated || !storage) return false;
  try {
    storage.setItem(
      WORKSPACE_STORAGE_KEY,
      JSON.stringify(toPersistedWorkspaceState(state)),
    );
    return true;
  } catch {
    return false;
  }
}

export function clearPersistedWorkspaceState(
  storage: StorageLike | null = getBrowserStorage(),
): boolean {
  if (!storage) return false;
  try {
    storage.removeItem(WORKSPACE_STORAGE_KEY);
    return true;
  } catch {
    return false;
  }
}

export function toPersistedWorkspaceState(
  state: WorkspaceState,
): PersistedWorkspaceStateV1 {
  const items: Record<string, HomeCanvasItemState> = Object.create(null) as Record<
    string,
    HomeCanvasItemState
  >;
  for (const [resourceId, item] of Object.entries(state.home.items)) {
    items[resourceId] = {
      resourceId: item.resourceId,
      resourceType: item.resourceType,
      x: item.x,
      y: item.y,
      visibleOnHome: item.visibleOnHome,
      positionLocked: item.positionLocked,
    };
  }

  return {
    version: WORKSPACE_STATE_VERSION,
    home: {
      viewport: normalizeViewport(state.home.viewport),
      items,
    },
  };
}

function parseVersionOne(
  value: Record<string, unknown>,
): PersistedWorkspaceStateV1 | null {
  if (!isRecord(value.home)) return null;
  const viewport = parseViewport(value.home.viewport);
  const items = parseItems(value.home.items);
  if (!viewport || !items) return null;

  return {
    version: WORKSPACE_STATE_VERSION,
    home: { viewport, items },
  };
}

function parseViewport(value: unknown): CanvasViewport | null {
  if (!isRecord(value)) return null;
  const viewport = {
    panX: value.panX,
    panY: value.panY,
    zoom: value.zoom,
  };
  if (!isCanvasViewport(viewport) || !isViewportWithinLimits(viewport)) {
    return null;
  }
  return viewport;
}

function parseItems(
  value: unknown,
): Record<string, HomeCanvasItemState> | null {
  if (!isRecord(value)) return null;
  const entries = Object.entries(value);
  if (entries.length > MAX_PERSISTED_ITEMS) return null;

  const items: Record<string, HomeCanvasItemState> = Object.create(null) as Record<
    string,
    HomeCanvasItemState
  >;
  for (const [key, candidate] of entries) {
    const item = parseItem(candidate);
    if (!item || item.resourceId !== key) return null;
    items[key] = item;
  }
  return items;
}

function parseItem(value: unknown): HomeCanvasItemState | null {
  if (!isRecord(value)) return null;
  if (
    !isResourceId(value.resourceId) ||
    !isDomainType(value.resourceType) ||
    !isFiniteNumber(value.x) ||
    !isFiniteNumber(value.y) ||
    typeof value.visibleOnHome !== "boolean" ||
    typeof value.positionLocked !== "boolean"
  ) {
    return null;
  }
  return {
    resourceId: value.resourceId,
    resourceType: value.resourceType,
    x: value.x,
    y: value.y,
    visibleOnHome: value.visibleOnHome,
    positionLocked: value.positionLocked,
  };
}

function getBrowserStorage(): StorageLike | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

function isCanvasViewport(value: {
  panX: unknown;
  panY: unknown;
  zoom: unknown;
}): value is CanvasViewport {
  return (
    isFiniteNumber(value.panX) &&
    isFiniteNumber(value.panY) &&
    isFiniteNumber(value.zoom)
  );
}

function isDomainType(value: unknown): value is HomeCanvasItemState["resourceType"] {
  return (
    typeof value === "string" &&
    isDomainResourceType(value as ResourceType)
  );
}

function isResourceId(value: unknown): value is string {
  return (
    typeof value === "string" &&
    value.trim().length > 0 &&
    value.length <= MAX_RESOURCE_ID_LENGTH
  );
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
