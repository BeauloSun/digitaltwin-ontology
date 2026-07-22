"use client";

import { useCallback, useEffect, useMemo, useSyncExternalStore } from "react";
import { manjuApi } from "@/lib/manju-api";
import type { ConnectionTypeStructureResponse } from "@/lib/manju-types";

export type ConnectionTypeStructureCatalogStatus = "idle" | "loading" | "ready" | "error";

export interface ConnectionTypeStructureCatalogSnapshot {
  status: ConnectionTypeStructureCatalogStatus;
  items: ConnectionTypeStructureResponse[];
  error: string | null;
}

export interface ConnectionTypeStructureCatalog extends ConnectionTypeStructureCatalogSnapshot {
  retry: () => Promise<ConnectionTypeStructureCatalogSnapshot>;
}

const EMPTY_SNAPSHOT: ConnectionTypeStructureCatalogSnapshot = {
  status: "idle",
  items: [],
  error: null,
};

let snapshot = EMPTY_SNAPSHOT;
let catalogLoad: Promise<ConnectionTypeStructureCatalogSnapshot> | null = null;
const listeners = new Set<() => void>();

export function useConnectionTypeStructureCatalog(
  { enabled = true }: { enabled?: boolean } = {},
): ConnectionTypeStructureCatalog {
  const current = useSyncExternalStore(subscribe, getConnectionTypeStructureCatalogSnapshot, getServerSnapshot);

  useEffect(() => {
    if (enabled && current.status === "idle") {
      void loadConnectionTypeStructureCatalog();
    }
  }, [current.status, enabled]);

  const retry = useCallback(() => loadConnectionTypeStructureCatalog({ force: true }), []);
  return useMemo(() => ({ ...current, retry }), [current, retry]);
}

export function getConnectionTypeStructureCatalogSnapshot(): ConnectionTypeStructureCatalogSnapshot {
  return snapshot;
}

export function loadConnectionTypeStructureCatalog(
  { force = false }: { force?: boolean } = {},
): Promise<ConnectionTypeStructureCatalogSnapshot> {
  if (catalogLoad) return catalogLoad;
  if (!force && snapshot.status === "ready") return Promise.resolve(snapshot);

  publish({ ...snapshot, status: "loading", error: null });
  catalogLoad = manjuApi.listConnectionTypeStructures()
    .then(({ items }) => {
      const keys = new Set<string>();
      const validItems = [...items]
        .filter((item) => {
          if (!item.structure_key || keys.has(item.structure_key)) return false;
          keys.add(item.structure_key);
          return true;
        })
        .sort((left, right) => left.structure_key.localeCompare(right.structure_key));
      const next = { status: "ready" as const, items: validItems, error: null };
      publish(next);
      return next;
    })
    .catch((reason: unknown) => {
      const next = {
        ...snapshot,
        status: "error" as const,
        error: `Connection Type structures could not be loaded: ${errorMessage(reason)}`,
      };
      publish(next);
      return next;
    })
    .finally(() => {
      catalogLoad = null;
    });
  return catalogLoad;
}

function errorMessage(reason: unknown): string {
  return reason instanceof Error ? reason.message : "Unknown error";
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function getServerSnapshot(): ConnectionTypeStructureCatalogSnapshot {
  return EMPTY_SNAPSHOT;
}

function publish(next: ConnectionTypeStructureCatalogSnapshot): void {
  snapshot = next;
  for (const listener of listeners) listener();
}

/** @internal Test isolation for the module-level client cache. */
export function resetConnectionTypeStructureCatalogForTests(): void {
  snapshot = EMPTY_SNAPSHOT;
  catalogLoad = null;
  for (const listener of listeners) listener();
}
