import { afterEach, expect, test, vi } from "vitest";
import {
  getConnectionTypeCatalogSnapshot,
  loadConnectionTypeCatalog,
  resetConnectionTypeCatalogForTests,
  writeConnectionTypeToCatalog,
} from "../app/components/connections/ConnectionTypeCatalog";
import { manjuApi } from "../lib/manju-api";
import type {
  ConnectionTypeCatalogItemResponse,
  ConnectionTypePageResponse,
  DefinitionDetailResponse,
  ResourceResponse,
} from "../lib/manju-types";
import { resource } from "./fixtures/resources";

afterEach(() => {
  resetConnectionTypeCatalogForTests();
  vi.restoreAllMocks();
});

test("Connection Type catalog uses the dedicated endpoint once for concurrent loads", async () => {
  const contains = resource("connection-type-contains", "connection_type", { name: "Contains" });
  const list = vi.spyOn(manjuApi, "listConnectionTypes").mockResolvedValue({
    items: [connectionTypeItem(contains, { allowedTargetTypes: ["entity"] })],
    next_cursor: null,
  });

  const [first, second] = await Promise.all([
    loadConnectionTypeCatalog(),
    loadConnectionTypeCatalog(),
  ]);

  expect(first).toBe(second);
  expect(list).toHaveBeenCalledTimes(1);
  expect(first.options[contains.resource_id]?.allowedTargetTypes).toEqual(["entity"]);
});

test("Connection Type catalog retains only selectable non-system entries across pages", async () => {
  const contains = resource("connection-type-contains", "connection_type", { name: "Contains" });
  const system = resource("manju.system.connection.topic_contains_topic", "connection_type", {
    name: "Topic contains Topic",
  });
  vi.spyOn(manjuApi, "listConnectionTypes")
    .mockResolvedValueOnce({
      items: [connectionTypeItem(system, { systemManaged: true, selectable: false })],
      next_cursor: "next",
    })
    .mockResolvedValueOnce({
      items: [connectionTypeItem(contains)],
      next_cursor: null,
    });

  const loaded = await loadConnectionTypeCatalog();

  expect(loaded.status).toBe("ready");
  expect(loaded.resources).toEqual([contains]);
  expect(loaded.options[system.resource_id]).toBeUndefined();
  expect(manjuApi.listConnectionTypes).toHaveBeenNthCalledWith(2, {
    cursor: "next",
    limit: 200,
  });
});

test("Connection Type catalog failures remain explicit and can be retried", async () => {
  const contains = resource("connection-type-contains", "connection_type", { name: "Contains" });
  vi.spyOn(manjuApi, "listConnectionTypes")
    .mockRejectedValueOnce(new Error("Catalog unavailable"))
    .mockResolvedValueOnce({
      items: [connectionTypeItem(contains)],
      next_cursor: null,
    });

  const failed = await loadConnectionTypeCatalog();
  expect(failed.status).toBe("error");
  expect(failed.error).toMatch(/Catalog unavailable/i);

  const retried = await loadConnectionTypeCatalog({ force: true });
  expect(retried.status).toBe("ready");
  expect(retried.resources).toEqual([contains]);
});

test("write-through wins over an older in-flight catalog page", async () => {
  const oldType = resource("connection-type-contains", "connection_type", {
    name: "Old contains",
    source_version: 1,
  });
  const newType = resource("connection-type-contains", "connection_type", {
    name: "Contains",
    source_version: 2,
  });
  const oldPage = deferred<ConnectionTypePageResponse>();
  vi.spyOn(manjuApi, "listConnectionTypes").mockReturnValue(oldPage.promise);

  const loading = loadConnectionTypeCatalog();
  await Promise.resolve();
  writeConnectionTypeToCatalog(connectionTypeDetail(newType, { directionality: "symmetric" }));
  oldPage.resolve({ items: [connectionTypeItem(oldType)], next_cursor: null });
  const loaded = await loading;

  expect(loaded.options[oldType.resource_id]?.resource.name).toBe("Contains");
  expect(loaded.options[oldType.resource_id]?.directionality).toBe("symmetric");
  expect(getConnectionTypeCatalogSnapshot().resources).toEqual([newType]);
});

function connectionTypeItem(
  value: ResourceResponse,
  {
    directionality = "directed",
    allowedTargetTypes = ["project", "topic", "entity"],
    systemManaged = false,
    selectable = true,
  }: {
    directionality?: "directed" | "symmetric";
    allowedTargetTypes?: ("project" | "topic" | "entity")[];
    systemManaged?: boolean;
    selectable?: boolean;
  } = {},
): ConnectionTypeCatalogItemResponse {
  return {
    ...connectionTypeDetail(value, { directionality, allowedTargetTypes }),
    system_managed: systemManaged,
    selectable,
  };
}

function connectionTypeDetail(
  value: ResourceResponse,
  {
    directionality = "directed",
    allowedTargetTypes = ["project", "topic", "entity"],
  }: {
    directionality?: "directed" | "symmetric";
    allowedTargetTypes?: ("project" | "topic" | "entity")[];
  } = {},
): DefinitionDetailResponse {
  return {
    definition: {
      resource: value,
      current_ref: { resource_id: value.resource_id, version: value.source_version },
    },
    version: { resource_id: value.resource_id, version: value.source_version },
    spec: {
      kind: "connection_type",
      storage_kind: null,
      properties: [],
      structure_key: directionality === "directed" ? "directed_project_to_project" : "symmetric_project_and_project",
      directionality,
      allowed_source_types: ["project", "topic", "entity"],
      allowed_target_types: allowedTargetTypes,
      surface: null,
      layout: null,
      fields: [],
    },
  };
}

function deferred<T>(): {
  promise: Promise<T>;
  resolve: (value: T) => void;
} {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((complete) => {
    resolve = complete;
  });
  return { promise, resolve };
}
