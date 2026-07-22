import { expect, test } from "vitest";
import {
  nextActiveIndex,
  resourceMatchLabel,
  resourceSearchKey,
  suggestionResources,
  visibleRemoteHits,
} from "../app/components/search/resource-search-model";
import type {
  ResourceResponse,
  ResourceSearchHitResponse,
  ResourceType,
} from "../lib/manju-types";

test("blank-query suggestions preserve caller order while enforcing picker boundaries", () => {
  const project = resource("project-a", "project");
  const topic = resource("topic-a", "topic");
  const entity = resource("entity-a", "entity");
  const results = suggestionResources({
    suggestions: [topic, project, topic, entity],
    resourceTypes: ["project", "topic"],
    excludedIds: new Set(["project-a"]),
    limit: 10,
  });

  expect(results.map((item) => item.resource_id)).toEqual(["topic-a"]);
});

test("remote result order remains authoritative", () => {
  const second = hit(resource("entity-second", "entity"), 2, "semantic");
  const first = hit(resource("entity-first", "entity"), 1, "hybrid");
  const results = visibleRemoteHits({
    hits: [second, first, second],
    resourceTypes: ["entity"],
    excludedIds: new Set(),
    limit: 10,
  });

  expect(results.map((item) => item.resource.resource_id)).toEqual([
    "entity-second",
    "entity-first",
  ]);
});

test("keyboard active index wraps predictably", () => {
  expect(nextActiveIndex(-1, 3, 1)).toBe(0);
  expect(nextActiveIndex(-1, 3, -1)).toBe(2);
  expect(nextActiveIndex(2, 3, 1)).toBe(0);
  expect(nextActiveIndex(0, 3, -1)).toBe(2);
  expect(nextActiveIndex(0, 0, 1)).toBe(-1);
});

test("only exact matches receive the Exact user label", () => {
  expect(resourceMatchLabel(hit(resource("entity-a", "entity"), 1, "resource_id_exact"))).toBe("Exact");
  expect(resourceMatchLabel(hit(resource("entity-name", "entity"), 1, "name_exact"))).toBe("Exact");
  expect(resourceMatchLabel(hit(resource("entity-b", "entity"), 1, "lexical"))).toBe("Related");
  expect(resourceMatchLabel(hit(resource("entity-c", "entity"), 1, "semantic"))).toBe("Related");
  expect(resourceMatchLabel(hit(resource("entity-d", "entity"), 1, "hybrid"))).toBe("Related");
});

test("request keys normalize type order and retain scope", () => {
  const left = resourceSearchKey({
    query: "  pump  ",
    resourceTypes: ["topic", "entity"],
    scopeResourceId: "project-a",
    limit: 20,
  });
  const right = resourceSearchKey({
    query: "pump",
    resourceTypes: ["entity", "topic", "topic"],
    scopeResourceId: "project-a",
    limit: 20,
  });
  const otherScope = resourceSearchKey({
    query: "pump",
    resourceTypes: ["entity", "topic"],
    scopeResourceId: "project-b",
    limit: 20,
  });

  expect(left).toBe(right);
  expect(left).not.toBe(otherScope);
});

function resource(resourceId: string, resourceType: ResourceType): ResourceResponse {
  return {
    resource_id: resourceId,
    resource_type: resourceType,
    name: resourceId,
    description: "",
    status: "active",
    source_version: 1,
  };
}

function hit(
  value: ResourceResponse,
  rank: number,
  matchKind: ResourceSearchHitResponse["match_kind"],
): ResourceSearchHitResponse {
  return {
    resource: value,
    match_kind: matchKind,
    rank,
    lexical_rank: matchKind === "lexical" || matchKind === "hybrid" ? rank : null,
    semantic_rank: matchKind === "semantic" || matchKind === "hybrid" ? rank : null,
  };
}
