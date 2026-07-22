"use client";

import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import { manjuApi } from "@/lib/manju-api";
import type {
  ConnectionTypeCatalogItemResponse,
  DefinitionDetailResponse,
  ResourceResponse,
} from "@/lib/manju-types";
import type { ConnectionTypeOption } from "./ConnectionEditor";

export type ConnectionTypeCatalogStatus = "idle" | "loading" | "ready" | "error";

export interface ConnectionTypeCatalogSnapshot {
  status: ConnectionTypeCatalogStatus;
  options: Record<string, ConnectionTypeOption>;
  resources: ResourceResponse[];
  error: string | null;
  failedResourceIds: string[];
}

export interface ConnectionTypeCatalog extends ConnectionTypeCatalogSnapshot {
  retry: () => Promise<ConnectionTypeCatalogSnapshot>;
}

const EMPTY_SNAPSHOT: ConnectionTypeCatalogSnapshot = {
  status: "idle",
  options: {},
  resources: [],
  error: null,
  failedResourceIds: [],
};

let snapshot = EMPTY_SNAPSHOT;
let catalogLoad: Promise<ConnectionTypeCatalogSnapshot> | null = null;
let listLoadFailed = false;
let writeSequence = 0;
const listeners = new Set<() => void>();
const optionCache = new Map<string, {
  sourceVersion: number;
  option: ConnectionTypeOption;
}>();
const writeSequenceByResourceId = new Map<string, number>();

export function useConnectionTypeCatalog({ enabled = true }: { enabled?: boolean } = {}): ConnectionTypeCatalog {
  const current = useSyncExternalStore(subscribe, getConnectionTypeCatalogSnapshot, getServerSnapshot);

  useEffect(() => {
    if (enabled && current.status === "idle") {
      void loadConnectionTypeCatalog();
    }
  }, [current.status, enabled]);

  const retry = useCallback(() => loadConnectionTypeCatalog({ force: true }), []);
  return useMemo(() => ({ ...current, retry }), [current, retry]);
}

export function getConnectionTypeCatalogSnapshot(): ConnectionTypeCatalogSnapshot {
  return snapshot;
}

export function loadConnectionTypeCatalog(
  { force = false }: { force?: boolean } = {},
): Promise<ConnectionTypeCatalogSnapshot> {
  if (catalogLoad) return catalogLoad;
  if (!force && snapshot.status === "ready") return Promise.resolve(snapshot);

  publish({
    ...snapshot,
    status: "loading",
    error: null,
    failedResourceIds: [],
  });

  const loadStartWriteSequence = writeSequence;
  catalogLoad = readCatalog(loadStartWriteSequence)
    .finally(() => {
      catalogLoad = null;
    });
  return catalogLoad;
}

/**
 * Makes a newly-created Definition visible to every mounted Connection editor
 * before another registry scan is needed.
 */
export function writeConnectionTypeToCatalog(
  detail: DefinitionDetailResponse,
): ConnectionTypeOption {
  const option = connectionTypeOption(detail);
  const resource = option.resource;
  writeSequence += 1;
  writeSequenceByResourceId.set(resource.resource_id, writeSequence);
  optionCache.set(resource.resource_id, {
    sourceVersion: resource.source_version,
    option,
  });

  const options = { ...snapshot.options, [resource.resource_id]: option };
  const failedResourceIds = snapshot.failedResourceIds.filter((resourceId) => resourceId !== resource.resource_id);
  const stillFailed = listLoadFailed || failedResourceIds.length > 0;
  const loadStillPending = snapshot.status === "idle" || snapshot.status === "loading";
  publish({
    status: loadStillPending ? snapshot.status : stillFailed ? "error" : "ready",
    options,
    resources: sortedResources(options),
    error: loadStillPending
      ? null
      : stillFailed
      ? snapshot.error ?? definitionFailureMessage(failedResourceIds)
      : null,
    failedResourceIds,
  });
  return option;
}

async function readCatalog(loadStartWriteSequence: number): Promise<ConnectionTypeCatalogSnapshot> {
  let items: ConnectionTypeCatalogItemResponse[];
  try {
    items = await listConnectionTypes();
    listLoadFailed = false;
  } catch (reason: unknown) {
    listLoadFailed = true;
    const failedSnapshot = {
      ...snapshot,
      status: "error" as const,
      error: `Connection Type registry could not be loaded: ${errorMessage(reason)}`,
      failedResourceIds: [],
    };
    publish(failedSnapshot);
    return failedSnapshot;
  }

  const options: Record<string, ConnectionTypeOption> = {};
  const failedResourceIds: string[] = [];
  const failureReasons: unknown[] = [];
  for (const item of items) {
    const resource = item.definition.resource;
    if (!item.selectable) continue;
    if ((writeSequenceByResourceId.get(resource.resource_id) ?? 0) > loadStartWriteSequence) {
      continue;
    }
    try {
      const option = connectionTypeOption(item);
      options[resource.resource_id] = option;
      optionCache.set(resource.resource_id, {
        sourceVersion: resource.source_version,
        option,
      });
    } catch (reason: unknown) {
      failedResourceIds.push(resource.resource_id);
      failureReasons.push(reason);
    }
  }

  // A type can be created while the registry scan is in flight. Its
  // write-through value is newer than this list response and must win.
  for (const [resourceId, sequence] of writeSequenceByResourceId) {
    if (sequence <= loadStartWriteSequence) continue;
    const written = optionCache.get(resourceId)?.option;
    if (!written) continue;
    options[resourceId] = written;
    const failedIndex = failedResourceIds.indexOf(resourceId);
    if (failedIndex >= 0) failedResourceIds.splice(failedIndex, 1);
  }

  const next: ConnectionTypeCatalogSnapshot = failedResourceIds.length > 0
    ? {
        status: "error",
        options,
        resources: sortedResources(options),
        error: `${definitionFailureMessage(failedResourceIds)} ${errorMessage(failureReasons[0])}`,
        failedResourceIds,
      }
    : {
        status: "ready",
        options,
        resources: sortedResources(options),
        error: null,
        failedResourceIds: [],
      };
  publish(next);
  return next;
}

async function listConnectionTypes(): Promise<ConnectionTypeCatalogItemResponse[]> {
  const byId = new Map<string, ConnectionTypeCatalogItemResponse>();
  let cursor: string | undefined;
  do {
    const page = await manjuApi.listConnectionTypes({
      cursor,
      limit: 200,
    });
    for (const item of page.items) {
      byId.set(item.definition.resource.resource_id, item);
    }
    cursor = page.next_cursor ?? undefined;
  } while (cursor);
  return [...byId.values()];
}

function connectionTypeOption(
  detail: DefinitionDetailResponse | ConnectionTypeCatalogItemResponse,
  listedResource?: ResourceResponse,
): ConnectionTypeOption {
  if (detail.spec.kind !== "connection_type" || !detail.spec.directionality) {
    throw new Error(`${detail.definition.resource.resource_id} is not a valid Connection Type Definition.`);
  }
  const resource = listedResource ?? detail.definition.resource;
  if (resource.resource_id !== detail.definition.resource.resource_id) {
    throw new Error(`Connection Type Definition identity does not match ${resource.resource_id}.`);
  }
  return {
    resource,
    directionality: detail.spec.directionality,
    allowedSourceTypes: [...detail.spec.allowed_source_types],
    allowedTargetTypes: [...detail.spec.allowed_target_types],
    systemManaged: "system_managed" in detail ? detail.system_managed : false,
    selectable: "selectable" in detail ? detail.selectable : true,
  };
}

function sortedResources(options: Record<string, ConnectionTypeOption>): ResourceResponse[] {
  return Object.values(options)
    .map((option) => option.resource)
    .sort((left, right) => left.name.localeCompare(right.name) || left.resource_id.localeCompare(right.resource_id));
}

function definitionFailureMessage(resourceIds: string[]): string {
  if (resourceIds.length === 0) return "Connection Type definitions are incomplete.";
  const visible = resourceIds.slice(0, 3).join(", ");
  const suffix = resourceIds.length > 3 ? ` and ${resourceIds.length - 3} more` : "";
  return `Could not load ${resourceIds.length} Connection Type definition${resourceIds.length === 1 ? "" : "s"}: ${visible}${suffix}.`;
}

function errorMessage(reason: unknown): string {
  return reason instanceof Error ? reason.message : "Unknown error";
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getServerSnapshot(): ConnectionTypeCatalogSnapshot {
  return EMPTY_SNAPSHOT;
}

function publish(next: ConnectionTypeCatalogSnapshot): void {
  snapshot = next;
  for (const listener of listeners) listener();
}

/** @internal Test isolation for the module-level client cache. */
export function resetConnectionTypeCatalogForTests(): void {
  snapshot = EMPTY_SNAPSHOT;
  catalogLoad = null;
  listLoadFailed = false;
  writeSequence = 0;
  optionCache.clear();
  writeSequenceByResourceId.clear();
  for (const listener of listeners) listener();
}
