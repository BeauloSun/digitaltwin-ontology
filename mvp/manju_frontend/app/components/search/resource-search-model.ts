import type {
  ResourceResponse,
  ResourceSearchHitResponse,
  ResourceType,
} from "@/lib/manju-types";

export const RESOURCE_SEARCH_DEBOUNCE_MS = 250;

export type ResourceSearchPhase =
  | "idle"
  | "debouncing"
  | "loading"
  | "ready"
  | "empty"
  | "degraded"
  | "error";

export type ResourceMatchLabel = "Exact" | "Related";

export function normalizedResourceTypes(resourceTypes: readonly ResourceType[]): ResourceType[] {
  return [...new Set(resourceTypes)].sort();
}

export function resourceSearchKey({
  query,
  resourceTypes,
  scopeResourceId,
  limit,
}: {
  query: string;
  resourceTypes: readonly ResourceType[];
  scopeResourceId?: string;
  limit: number;
}): string {
  return JSON.stringify([
    query.trim(),
    normalizedResourceTypes(resourceTypes),
    scopeResourceId?.trim() ?? "",
    limit,
  ]);
}

export function suggestionResources({
  suggestions,
  resourceTypes,
  excludedIds,
  limit,
}: {
  suggestions: readonly ResourceResponse[];
  resourceTypes: readonly ResourceType[];
  excludedIds: ReadonlySet<string>;
  limit: number;
}): ResourceResponse[] {
  const allowedTypes = resourceTypes.length ? new Set(resourceTypes) : null;
  const seen = new Set<string>();
  const result: ResourceResponse[] = [];
  for (const resource of suggestions) {
    if (
      seen.has(resource.resource_id)
      || excludedIds.has(resource.resource_id)
      || (allowedTypes && !allowedTypes.has(resource.resource_type))
    ) {
      continue;
    }
    seen.add(resource.resource_id);
    result.push(resource);
    if (result.length === limit) break;
  }
  return result;
}

export function visibleRemoteHits({
  hits,
  resourceTypes,
  excludedIds,
  limit,
}: {
  hits: readonly ResourceSearchHitResponse[];
  resourceTypes: readonly ResourceType[];
  excludedIds: ReadonlySet<string>;
  limit: number;
}): ResourceSearchHitResponse[] {
  const allowedTypes = resourceTypes.length ? new Set(resourceTypes) : null;
  const seen = new Set<string>();
  const result: ResourceSearchHitResponse[] = [];
  for (const hit of hits) {
    const resource = hit.resource;
    if (
      seen.has(resource.resource_id)
      || excludedIds.has(resource.resource_id)
      || (allowedTypes && !allowedTypes.has(resource.resource_type))
    ) {
      continue;
    }
    seen.add(resource.resource_id);
    result.push(hit);
    if (result.length === limit) break;
  }
  return result;
}

export function nextActiveIndex(
  current: number,
  itemCount: number,
  direction: -1 | 1,
): number {
  if (itemCount <= 0) return -1;
  if (current < 0 || current >= itemCount) return direction === 1 ? 0 : itemCount - 1;
  return (current + direction + itemCount) % itemCount;
}

export function resourceMatchLabel(hit: ResourceSearchHitResponse): ResourceMatchLabel {
  return hit.match_kind === "resource_id_exact" || hit.match_kind === "name_exact"
    ? "Exact"
    : "Related";
}
