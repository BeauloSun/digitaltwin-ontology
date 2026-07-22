import type {
  ResourceResponse,
  ResourceSearchHitResponse,
  ResourceType,
} from "../../lib/manju-types";

export function resource(
  resourceId: string,
  resourceType: ResourceType = "entity",
  overrides: Partial<ResourceResponse> = {},
): ResourceResponse {
  return {
    resource_id: resourceId,
    resource_type: resourceType,
    name: overrides.name ?? resourceId,
    description: overrides.description ?? "",
    status: overrides.status ?? "active",
    source_version: overrides.source_version ?? 1,
  };
}

export function searchHit(
  value: ResourceResponse,
  matchKind: ResourceSearchHitResponse["match_kind"] = "hybrid",
  rank = 1,
): ResourceSearchHitResponse {
  return {
    resource: value,
    match_kind: matchKind,
    rank,
    lexical_rank: matchKind === "lexical" || matchKind === "hybrid" ? rank : null,
    semantic_rank: matchKind === "semantic" || matchKind === "hybrid" ? rank : null,
  };
}
