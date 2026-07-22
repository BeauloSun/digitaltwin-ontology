"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { manjuApi } from "@/lib/manju-api";
import type {
  ResourceResponse,
  ResourceSearchHitResponse,
  ResourceSearchMode,
  ResourceType,
} from "@/lib/manju-types";
import {
  RESOURCE_SEARCH_DEBOUNCE_MS,
  nextActiveIndex,
  normalizedResourceTypes,
  resourceMatchLabel,
  resourceSearchKey,
  suggestionResources,
  visibleRemoteHits,
  type ResourceMatchLabel,
  type ResourceSearchPhase,
} from "./resource-search-model";

interface RemoteSearchState {
  key: string | null;
  phase: ResourceSearchPhase;
  hits: ResourceSearchHitResponse[];
  mode: ResourceSearchMode | null;
  semanticAvailable: boolean;
  degradedReason: string | null;
  error: string | null;
}

export interface ResourceSearchItem {
  resource: ResourceResponse;
  hit: ResourceSearchHitResponse | null;
  matchLabel: ResourceMatchLabel | null;
}

export interface UseResourceSearchOptions {
  query: string;
  suggestions?: readonly ResourceResponse[];
  resourceTypes?: readonly ResourceType[];
  scopeResourceId?: string;
  excludedIds?: Iterable<string>;
  limit?: number;
  enabled?: boolean;
}

export interface ResourceSearchControllerState {
  normalizedQuery: string;
  items: ResourceSearchItem[];
  phase: ResourceSearchPhase;
  loading: boolean;
  mode: ResourceSearchMode | null;
  semanticAvailable: boolean;
  degradedReason: string | null;
  error: string | null;
  activeIndex: number;
  activeItem: ResourceSearchItem | null;
  setActiveIndex: (index: number) => void;
  moveActive: (direction: -1 | 1) => void;
  retry: () => void;
}

const INITIAL_REMOTE_STATE: RemoteSearchState = {
  key: null,
  phase: "idle",
  hits: [],
  mode: null,
  semanticAvailable: false,
  degradedReason: null,
  error: null,
};

export function useResourceSearch({
  query,
  suggestions = [],
  resourceTypes = [],
  scopeResourceId,
  excludedIds = [],
  limit = 40,
  enabled = true,
}: UseResourceSearchOptions): ResourceSearchControllerState {
  const normalizedQuery = query.trim();
  const resourceTypesKey = JSON.stringify(normalizedResourceTypes(resourceTypes));
  const stableResourceTypes = useMemo(
    () => JSON.parse(resourceTypesKey) as ResourceType[],
    [resourceTypesKey],
  );
  const excludedIdsKey = JSON.stringify([...new Set(excludedIds)].sort());
  const stableExcludedIds = useMemo(
    () => new Set(JSON.parse(excludedIdsKey) as string[]),
    [excludedIdsKey],
  );
  const currentKey = resourceSearchKey({
    query: normalizedQuery,
    resourceTypes: stableResourceTypes,
    scopeResourceId,
    limit,
  });
  const [remote, setRemote] = useState<RemoteSearchState>(INITIAL_REMOTE_STATE);
  const [requestRevision, setRequestRevision] = useState(0);
  const [activeSelection, setActiveSelection] = useState({ key: "", index: -1 });

  useEffect(() => {
    if (!enabled || !normalizedQuery) return;

    const controller = new AbortController();
    const timer = globalThis.setTimeout(() => {
      setRemote({
        key: currentKey,
        phase: "loading",
        hits: [],
        mode: null,
        semanticAvailable: false,
        degradedReason: null,
        error: null,
      });
      void manjuApi.searchResources(
        normalizedQuery,
        {
          resourceTypes: stableResourceTypes,
          scopeResourceId,
          limit,
        },
        { signal: controller.signal },
      ).then((response) => {
        if (controller.signal.aborted) return;
        setRemote({
          key: currentKey,
          phase: response.degraded_reason ? "degraded" : response.items.length ? "ready" : "empty",
          hits: response.items,
          mode: response.mode,
          semanticAvailable: response.semantic_available,
          degradedReason: response.degraded_reason,
          error: null,
        });
      }).catch((reason: unknown) => {
        if (controller.signal.aborted) return;
        setRemote({
          key: currentKey,
          phase: "error",
          hits: [],
          mode: null,
          semanticAvailable: false,
          degradedReason: null,
          error: reason instanceof Error ? reason.message : "Resource Search is unavailable.",
        });
      });
    }, RESOURCE_SEARCH_DEBOUNCE_MS);

    return () => {
      globalThis.clearTimeout(timer);
      controller.abort();
    };
  }, [
    currentKey,
    enabled,
    limit,
    normalizedQuery,
    requestRevision,
    scopeResourceId,
    stableResourceTypes,
  ]);

  const currentRemote = remote.key === currentKey ? remote : null;
  const remoteHits = useMemo(
    () => visibleRemoteHits({
      hits: currentRemote?.hits ?? [],
      resourceTypes: stableResourceTypes,
      excludedIds: stableExcludedIds,
      limit,
    }),
    [currentRemote?.hits, limit, stableExcludedIds, stableResourceTypes],
  );
  const visibleSuggestions = useMemo(
    () => suggestionResources({
      suggestions,
      resourceTypes: stableResourceTypes,
      excludedIds: stableExcludedIds,
      limit,
    }),
    [limit, stableExcludedIds, stableResourceTypes, suggestions],
  );
  const items = useMemo<ResourceSearchItem[]>(
    () => normalizedQuery
      ? remoteHits.map((hit) => ({
          resource: hit.resource,
          hit,
          matchLabel: resourceMatchLabel(hit),
        }))
      : visibleSuggestions.map((resource) => ({ resource, hit: null, matchLabel: null })),
    [normalizedQuery, remoteHits, visibleSuggestions],
  );
  const itemsKey = items.map((item) => item.resource.resource_id).join("\u0000");
  const selectionKey = `${currentKey}\u0001${itemsKey}`;

  const phase: ResourceSearchPhase = !enabled
    ? "idle"
    : !normalizedQuery
      ? items.length ? "idle" : "empty"
      : !currentRemote
        ? "debouncing"
        : currentRemote.phase === "ready" && items.length === 0
          ? "empty"
          : currentRemote.phase;
  const initialActiveIndex = items.length ? 0 : -1;
  const selectedIndex = activeSelection.key === selectionKey
    ? activeSelection.index
    : initialActiveIndex;
  const safeActiveIndex = selectedIndex >= 0 && selectedIndex < items.length
    ? selectedIndex
    : initialActiveIndex;
  const setActiveIndex = useCallback((index: number) => {
    setActiveSelection({ key: selectionKey, index });
  }, [selectionKey]);
  const moveActive = useCallback((direction: -1 | 1) => {
    setActiveSelection((current) => {
      const currentIndex = current.key === selectionKey ? current.index : initialActiveIndex;
      return {
        key: selectionKey,
        index: nextActiveIndex(currentIndex, items.length, direction),
      };
    });
  }, [initialActiveIndex, items.length, selectionKey]);
  const retry = useCallback(() => {
    setRemote(INITIAL_REMOTE_STATE);
    setRequestRevision((current) => current + 1);
  }, []);

  return {
    normalizedQuery,
    items,
    phase,
    loading: phase === "debouncing" || phase === "loading",
    mode: currentRemote?.mode ?? null,
    semanticAvailable: currentRemote?.semanticAvailable ?? false,
    degradedReason: currentRemote?.degradedReason ?? null,
    error: currentRemote?.error ?? null,
    activeIndex: safeActiveIndex,
    activeItem: safeActiveIndex < 0 ? null : items[safeActiveIndex] ?? null,
    setActiveIndex,
    moveActive,
    retry,
  };
}
