import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { expect, test, vi } from "vitest";
import { ResourcePicker } from "../app/components/search/ResourcePicker";
import { manjuApi } from "../lib/manju-api";
import type { ResourceResponse } from "../lib/manju-types";
import { resource, searchHit } from "./fixtures/resources";

test("ResourcePicker exposes one predictable Arrow/Enter/Escape keyboard flow", async () => {
  const user = userEvent.setup();
  const first = resource("project-alpha", "project", { name: "Alpha project" });
  const second = resource("pump-7", "entity", { name: "Pump 7" });
  const onSelect = vi.fn();
  const onEscape = vi.fn();

  render(
    <PickerHarness
      suggestions={[first, second]}
      onSelect={onSelect}
      onEscape={onEscape}
    />,
  );

  const input = screen.getByRole("combobox", { name: "Search resources" });
  expect(input.getAttribute("aria-activedescendant")).toMatch(/option-0$/);

  await user.click(input);
  await user.keyboard("{ArrowDown}{Enter}");
  expect(onSelect).toHaveBeenCalledTimes(1);
  expect(onSelect).toHaveBeenCalledWith(second);

  await user.keyboard("{Escape}");
  expect(onEscape).toHaveBeenCalledTimes(1);
});

test("ResourcePicker keeps lexical results usable when semantic search degrades", async () => {
  const pump = resource("pump-7", "entity", {
    name: "Pump 7",
    description: "Cooling-water circulation pump",
  });
  const search = vi.spyOn(manjuApi, "searchResources").mockResolvedValue({
    query: "cooling equipment",
    mode: "lexical",
    semantic_available: false,
    degraded_reason: "embedding_provider_unavailable",
    items: [searchHit(pump, "lexical")],
  });

  render(
    <PickerHarness
      initialQuery="cooling equipment"
      resourceTypes={["entity"]}
      scopeResourceId="project-plant"
      onSelect={vi.fn()}
    />,
  );

  const option = await screen.findByRole("option", { name: /Pump 7/ }, { timeout: 1_500 });
  expect(option).not.toBeNull();
  expect(screen.getByText(/Semantic matching is temporarily unavailable/)).not.toBeNull();
  expect(screen.getAllByText("Related").length).toBeGreaterThan(0);
  expect(search).toHaveBeenCalledWith(
    "cooling equipment",
    {
      resourceTypes: ["entity"],
      scopeResourceId: "project-plant",
      limit: 40,
    },
    { signal: expect.any(AbortSignal) },
  );
});

test("ResourcePicker debounces changes and never falls back to local suggestions for a query", async () => {
  const user = userEvent.setup();
  const localOnly = resource("local-only", "entity", { name: "Local suggestion" });
  const remote = resource("remote-result", "entity", { name: "Remote motor" });
  const search = vi.spyOn(manjuApi, "searchResources").mockResolvedValue({
    query: "motor",
    mode: "hybrid",
    semantic_available: true,
    degraded_reason: null,
    items: [searchHit(remote)],
  });

  render(
    <PickerHarness suggestions={[localOnly]} onSelect={vi.fn()} />,
  );

  const input = screen.getByRole("combobox", { name: "Search resources" });
  await user.type(input, "pump");
  await user.clear(input);
  await user.type(input, "motor");

  await screen.findByRole("option", { name: /Remote motor/ }, { timeout: 1_500 });
  expect(search).toHaveBeenCalledTimes(1);
  expect(search).toHaveBeenLastCalledWith(
    "motor",
    expect.any(Object),
    { signal: expect.any(AbortSignal) },
  );
  expect(screen.queryByText("Local suggestion")).toBeNull();
});

function PickerHarness({
  initialQuery = "",
  suggestions = [],
  resourceTypes,
  scopeResourceId,
  onSelect,
  onEscape,
}: {
  initialQuery?: string;
  suggestions?: ResourceResponse[];
  resourceTypes?: ResourceResponse["resource_type"][];
  scopeResourceId?: string;
  onSelect: (value: ResourceResponse) => void;
  onEscape?: () => void;
}) {
  const [query, setQuery] = useState(initialQuery);
  return (
    <ResourcePicker
      query={query}
      onQueryChange={setQuery}
      suggestions={suggestions}
      resourceTypes={resourceTypes}
      scopeResourceId={scopeResourceId}
      onSelect={onSelect}
      onEscape={onEscape}
    />
  );
}
