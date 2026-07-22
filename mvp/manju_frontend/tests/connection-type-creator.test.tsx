import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  ConnectionTypeCreator,
  normalizeConnectionTypeName,
} from "../app/components/connections/ConnectionTypeCreator";
import {
  getConnectionTypeCatalogSnapshot,
  resetConnectionTypeCatalogForTests,
} from "../app/components/connections/ConnectionTypeCatalog";
import { resetConnectionTypeStructureCatalogForTests } from "../app/components/connections/ConnectionTypeStructureCatalog";
import type { ConnectionTypeOption } from "../app/components/connections/ConnectionEditor";
import { manjuApi } from "../lib/manju-api";
import type { DefinitionDetailResponse, ResourceResponse } from "../lib/manju-types";
import { resource } from "./fixtures/resources";

beforeEach(() => {
  resetConnectionTypeCatalogForTests();
  resetConnectionTypeStructureCatalogForTests();
});

afterEach(() => {
  vi.restoreAllMocks();
});

test("normalizes Connection Type names with trim, whitespace collapse, and case folding", () => {
  expect(normalizeConnectionTypeName("  Related   TO\nCustomer ")).toBe("related to customer");
});

test("new Type creator blocks a locally duplicated normalized name", async () => {
  const user = userEvent.setup();
  vi.spyOn(manjuApi, "listConnectionTypeStructures").mockResolvedValue({
    items: [topicToTopicStructure()],
  });
  const existing = resource("connection-type-related-to", "connection_type", { name: "Related to" });

  render(
    <ConnectionTypeCreator
      connectionTypes={{ [existing.resource_id]: option(existing) }}
      rootType="topic"
      direction="outgoing"
      onCreated={vi.fn()}
    />,
  );

  await user.type(screen.getByRole("textbox", { name: "Unique name" }), "  RELATED   TO  ");
  await screen.findByRole("option", { name: /directed_topic_to_topic/ });
  await user.selectOptions(screen.getByRole("combobox", { name: "Type structure" }), "directed_topic_to_topic");

  expect(screen.getByRole("alert").textContent).toMatch(/normalized name already exists/i);
  expect((screen.getByRole("button", { name: "Create and select" }) as HTMLButtonElement).disabled).toBe(true);
});

test("new Type creator submits only a governed structure key and writes through the catalog", async () => {
  const user = userEvent.setup();
  const created = resource("connection-type-customer-owns-order", "connection_type", {
    name: "Customer owns Order",
  });
  vi.spyOn(manjuApi, "listConnectionTypeStructures").mockResolvedValue({
    items: [topicToTopicStructure()],
  });
  const create = vi.spyOn(manjuApi, "createConnectionType").mockResolvedValue(
    connectionTypeDetail(created),
  );
  const onCreated = vi.fn();

  render(
    <ConnectionTypeCreator
      connectionTypes={{}}
      rootType="topic"
      direction="outgoing"
      onCreated={onCreated}
    />,
  );

  await user.type(screen.getByRole("textbox", { name: "Unique name" }), " Customer   owns Order ");
  await screen.findByRole("option", { name: /directed_topic_to_topic/ });
  await user.selectOptions(screen.getByRole("combobox", { name: "Type structure" }), "directed_topic_to_topic");
  await user.click(screen.getByRole("button", { name: "Create and select" }));

  await waitFor(() => expect(onCreated).toHaveBeenCalledWith(created));
  expect(create).toHaveBeenCalledWith({
    resource_id: "connection-type-customer-owns-order",
    name: "Customer owns Order",
    description: "",
    structure_key: "directed_topic_to_topic",
  });
  expect(getConnectionTypeCatalogSnapshot().options[created.resource_id]?.resource).toEqual(created);
});

function topicToTopicStructure() {
  return {
    structure_key: "directed_topic_to_topic",
    directionality: "directed" as const,
    allowed_source_types: ["topic" as const],
    allowed_target_types: ["topic" as const],
  };
}

function option(value: ResourceResponse): ConnectionTypeOption {
  return {
    resource: value,
    directionality: "directed",
    allowedSourceTypes: ["topic"],
    allowedTargetTypes: ["topic"],
  };
}

function connectionTypeDetail(value: ResourceResponse): DefinitionDetailResponse {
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
      structure_key: "directed_topic_to_topic",
      directionality: "directed",
      allowed_source_types: ["topic"],
      allowed_target_types: ["topic"],
      surface: null,
      layout: null,
      fields: [],
    },
  };
}
