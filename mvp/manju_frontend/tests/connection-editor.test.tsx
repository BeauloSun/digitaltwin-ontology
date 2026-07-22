import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import {
  ConnectionEditor,
  type ConnectionEditorValue,
  type ConnectionTypeOption,
} from "../app/components/connections/ConnectionEditor";
import type { CreateConnectionInput, ResourceResponse } from "../lib/manju-types";
import { resource } from "./fixtures/resources";

test("ConnectionEditor selects a typed endpoint without exposing raw IDs and submits the exact edge", async () => {
  const user = userEvent.setup();
  const root = resource("project-plant", "project", { name: "Plant project" });
  const pump = resource("pump-7", "entity", { name: "Pump 7" });
  const excludedTopic = resource("topic-assets", "topic", { name: "Assets" });
  const type = resource("connection-contained", "connection_type", { name: "Contains" });
  const connectionTypes: Record<string, ConnectionTypeOption> = {
    [type.resource_id]: {
      resource: type,
      directionality: "directed",
      allowedSourceTypes: ["project"],
      allowedTargetTypes: ["entity"],
    },
  };
  const onSubmit = vi.fn();

  render(
    <ConnectionEditorHarness
      root={root}
      initialValue={{
        connectionTypeResourceId: type.resource_id,
        direction: "outgoing",
        otherResource: null,
      }}
      suggestions={[pump, excludedTopic]}
      connectionTypes={connectionTypes}
      onSubmit={onSubmit}
    />,
  );

  expect(screen.queryByRole("option", { name: /Assets/ })).toBeNull();
  await user.click(screen.getByRole("option", { name: /Pump 7/ }));
  expect(screen.queryByLabelText(/Source Resource ID|Target Resource ID/)).toBeNull();

  await user.click(screen.getByRole("button", { name: "Save Connection" }));
  expect(onSubmit).toHaveBeenCalledWith({
    source_resource_id: root.resource_id,
    connection_type_resource_id: type.resource_id,
    target_resource_id: pump.resource_id,
  });
});

test("ConnectionEditor blocks an endpoint that violates its Connection Type", () => {
  const root = resource("project-plant", "project", { name: "Plant project" });
  const topic = resource("topic-assets", "topic", { name: "Assets" });
  const type = resource("connection-contained", "connection_type", { name: "Contains" });

  render(
    <ConnectionEditor
      root={root}
      value={{
        connectionTypeResourceId: type.resource_id,
        direction: "outgoing",
        otherResource: topic,
      }}
      suggestions={[]}
      connectionTypes={{
        [type.resource_id]: {
          resource: type,
          directionality: "directed",
          allowedSourceTypes: ["project"],
          allowedTargetTypes: ["entity"],
        },
      }}
      submitLabel="Save Connection"
      onChange={vi.fn()}
      onSubmit={vi.fn()}
    />,
  );

  expect(screen.getByRole("alert").textContent).toMatch(/does not allow/i);
  expect((screen.getByRole("button", { name: "Save Connection" }) as HTMLButtonElement).disabled).toBe(true);
});

test("ConnectionEditor requires an explicit existing Type and hides incompatible or system Types", () => {
  const root = resource("project-plant", "project", { name: "Plant project" });
  const contains = resource("connection-contained", "connection_type", { name: "Contains" });
  const topicOnly = resource("connection-topic-link", "connection_type", { name: "Topic link" });
  const system = resource("manju.system.connection.project_contains_project", "connection_type", {
    name: "Project contains Project",
  });

  render(
    <ConnectionEditor
      root={root}
      value={{ connectionTypeResourceId: "", direction: "outgoing", otherResource: null }}
      suggestions={[]}
      connectionTypes={{
        [contains.resource_id]: {
          resource: contains,
          directionality: "directed",
          allowedSourceTypes: ["project"],
          allowedTargetTypes: ["entity"],
        },
        [topicOnly.resource_id]: {
          resource: topicOnly,
          directionality: "directed",
          allowedSourceTypes: ["topic"],
          allowedTargetTypes: ["entity"],
        },
        [system.resource_id]: {
          resource: system,
          directionality: "directed",
          allowedSourceTypes: ["project"],
          allowedTargetTypes: ["project"],
          systemManaged: true,
          selectable: false,
        },
      }}
      submitLabel="Save Connection"
      onChange={vi.fn()}
      onSubmit={vi.fn()}
    />,
  );

  const typePicker = screen.getByRole("combobox", { name: "Existing Connection Type" });
  expect((typePicker as HTMLSelectElement).value).toBe("");
  expect(screen.getByRole("option", { name: /Contains/ })).not.toBeNull();
  expect(screen.queryByRole("option", { name: /Topic link/ })).toBeNull();
  expect(screen.queryByRole("option", { name: /Project contains Project/ })).toBeNull();
  expect((screen.getByRole("button", { name: "Save Connection" }) as HTMLButtonElement).disabled).toBe(true);
});

function ConnectionEditorHarness({
  root,
  initialValue,
  suggestions,
  connectionTypes,
  onSubmit,
}: {
  root: ResourceResponse;
  initialValue: ConnectionEditorValue;
  suggestions: ResourceResponse[];
  connectionTypes: Record<string, ConnectionTypeOption>;
  onSubmit: (connection: CreateConnectionInput) => void | Promise<void>;
}) {
  const [value, setValue] = useState(initialValue);
  return (
    <ConnectionEditor
      root={root}
      value={value}
      suggestions={suggestions}
      connectionTypes={connectionTypes}
      submitLabel="Save Connection"
      onChange={setValue}
      onSubmit={onSubmit}
    />
  );
}
