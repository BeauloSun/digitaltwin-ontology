import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import {
  ConnectionPlanner,
  CreateResourceDrawer,
  type ConnectionDraft,
} from "../app/components/CreateResourceDrawer";
import {
  resetConnectionTypeCatalogForTests,
  useConnectionTypeCatalog,
} from "../app/components/connections/ConnectionTypeCatalog";
import { resetConnectionTypeStructureCatalogForTests } from "../app/components/connections/ConnectionTypeStructureCatalog";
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

test("creation Drawer is a modal dialog, receives focus, closes with Escape, and restores focus", async () => {
  const user = userEvent.setup();
  const trigger = document.createElement("button");
  trigger.textContent = "Open creator";
  document.body.append(trigger);
  trigger.focus();
  const onClose = vi.fn();
  const view = render(
    <CreateResourceDrawer
      kind="project"
      resources={[]}
      onClose={onClose}
      onCreated={vi.fn()}
    />,
  );

  const dialog = screen.getByRole("dialog", { name: "New project" });
  expect(dialog.getAttribute("aria-modal")).toBe("true");
  const name = screen.getByRole("textbox", { name: "Name" });
  await waitFor(() => expect(document.activeElement).toBe(name));

  await user.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalledTimes(1);

  view.unmount();
  expect(document.activeElement).toBe(trigger);
  trigger.remove();
});

test("creation Drawer asks before discarding edits and stays open when discard is rejected", async () => {
  const user = userEvent.setup();
  const onClose = vi.fn();
  const confirm = vi.spyOn(window, "confirm")
    .mockReturnValueOnce(false)
    .mockReturnValueOnce(true);
  render(
    <CreateResourceDrawer
      kind="project"
      resources={[]}
      onClose={onClose}
      onCreated={vi.fn()}
    />,
  );

  const name = screen.getByRole("textbox", { name: "Name" });
  await user.type(name, "Draft project");
  await user.keyboard("{Escape}");

  expect(confirm).toHaveBeenCalledWith(
    "Discard the unsaved changes in this creation panel?",
  );
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByRole("dialog", { name: "New project" })).not.toBeNull();

  await user.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalledTimes(1);
});

test("Connection Planner creates a governed Type and selects it in the empty draft", async () => {
  const user = userEvent.setup();
  const created = resource("connection-type-owned-by", "connection_type", { name: "Owned by" });
  vi.spyOn(manjuApi, "listConnectionTypes").mockResolvedValue({ items: [], next_cursor: null });
  vi.spyOn(manjuApi, "listConnectionTypeStructures").mockResolvedValue({
    items: [{
      structure_key: "directed_entity_to_project",
      directionality: "directed",
      allowed_source_types: ["entity"],
      allowed_target_types: ["project"],
    }],
  });
  const create = vi.spyOn(manjuApi, "createConnectionType").mockResolvedValue(
    connectionTypeDetail(created),
  );

  render(<ConnectionPlannerHarness />);

  await user.click(screen.getByRole("button", { name: /New type/ }));
  await user.type(screen.getByRole("textbox", { name: "Unique name" }), "Owned by");
  await screen.findByRole("option", { name: /directed_entity_to_project/ });
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Type structure" }),
    "directed_entity_to_project",
  );
  await user.click(screen.getByRole("button", { name: "Create and select" }));

  await waitFor(() => {
    expect((screen.getByRole("combobox", { name: "Existing Connection Type" }) as HTMLSelectElement).value)
      .toBe(created.resource_id);
  });
  expect(screen.getByRole("button", { name: /New type/ })).not.toBeNull();
  expect(create).toHaveBeenCalledWith({
    resource_id: "connection-type-owned-by",
    name: "Owned by",
    description: "",
    structure_key: "directed_entity_to_project",
  });
});

test("Connection Planner adds a selected draft when no empty draft exists", async () => {
  const user = userEvent.setup();
  const created = resource("connection-type-owned-by", "connection_type", { name: "Owned by" });
  vi.spyOn(manjuApi, "listConnectionTypes").mockResolvedValue({ items: [], next_cursor: null });
  vi.spyOn(manjuApi, "listConnectionTypeStructures").mockResolvedValue({
    items: [{
      structure_key: "directed_entity_to_project",
      directionality: "directed",
      allowed_source_types: ["entity"],
      allowed_target_types: ["project"],
    }],
  });
  vi.spyOn(manjuApi, "createConnectionType").mockResolvedValue(connectionTypeDetail(created));

  render(<ConnectionPlannerHarness initialDrafts={[]} />);

  await user.click(screen.getByRole("button", { name: /New type/ }));
  await user.type(screen.getByRole("textbox", { name: "Unique name" }), "Owned by");
  await screen.findByRole("option", { name: /directed_entity_to_project/ });
  await user.selectOptions(
    screen.getByRole("combobox", { name: "Type structure" }),
    "directed_entity_to_project",
  );
  await user.click(screen.getByRole("button", { name: "Create and select" }));

  await waitFor(() => {
    const picker = screen.getByRole("combobox", { name: "Existing Connection Type" }) as HTMLSelectElement;
    expect(picker.value).toBe(created.resource_id);
  });
});

function ConnectionPlannerHarness({
  initialDrafts = [{
    draftId: "draft-1",
    targetResourceId: "",
    connectionTypeResourceId: "",
    direction: "outgoing" as const,
  }],
}: {
  initialDrafts?: ConnectionDraft[];
}) {
  const catalog = useConnectionTypeCatalog();
  const [drafts, setDrafts] = useState<ConnectionDraft[]>(initialDrafts);
  return (
    <ConnectionPlanner
      drafts={drafts}
      domains={[]}
      connectionTypes={catalog.resources}
      connectionTypeRules={catalog.options}
      connectionTypesLoading={catalog.status === "idle" || catalog.status === "loading"}
      connectionTypesError={catalog.status === "error" ? catalog.error : null}
      onRetryConnectionTypes={() => void catalog.retry()}
      newResourceType="entity"
      completedDraftIds={new Set()}
      onAdd={(initial) => setDrafts((current) => [...current, {
        draftId: `draft-${current.length + 1}`,
        targetResourceId: "",
        connectionTypeResourceId: initial?.connectionTypeResourceId ?? "",
        direction: initial?.direction ?? "outgoing",
      }])}
      onChange={(draftId, patch) => setDrafts((current) =>
        current.map((draft) => draft.draftId === draftId ? { ...draft, ...patch } : draft),
      )}
      onRemove={(draftId) => setDrafts((current) =>
        current.filter((draft) => draft.draftId !== draftId),
      )}
    />
  );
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
      structure_key: "directed_entity_to_project",
      directionality: "directed",
      allowed_source_types: ["entity"],
      allowed_target_types: ["project"],
      surface: null,
      layout: null,
      fields: [],
    },
  };
}
