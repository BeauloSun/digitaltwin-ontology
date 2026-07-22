import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, test, vi } from "vitest";
import { HomeCanvas } from "../app/components/canvas/HomeCanvas";
import { ResourceFinder } from "../app/components/search/ResourceFinder";
import { resource } from "./fixtures/resources";

test("Finder opens the same Resource by click and by Enter", async () => {
  const user = userEvent.setup();
  const pump = resource("pump-7", "entity", { name: "Pump 7" });
  const onOpen = vi.fn();
  render(
    <ResourceFinder
      open
      resources={[pump]}
      pinnedIds={new Set()}
      onClose={vi.fn()}
      onOpen={onOpen}
      onPin={vi.fn()}
      onUnpin={vi.fn()}
    />,
  );

  await user.click(screen.getByText("Pump 7"));
  expect(onOpen).toHaveBeenLastCalledWith(pump);

  const input = screen.getByRole("combobox", { name: "Search resources" });
  await user.click(input);
  await user.keyboard("{Enter}");
  expect(onOpen).toHaveBeenCalledTimes(2);
  expect(onOpen).toHaveBeenLastCalledWith(pump);
});

test("Canvas keeps Resource opening separate from its drag handle", async () => {
  const user = userEvent.setup();
  const project = resource("project-plant", "project", { name: "Plant project" });
  const onOpen = vi.fn();
  const onMoveItem = vi.fn();
  render(
    <HomeCanvas
      items={[{
        resource: project,
        x: 12,
        y: 24,
        visibleOnHome: true,
        positionLocked: false,
      }]}
      viewport={{ panX: 0, panY: 0, zoom: 1 }}
      loading={false}
      onViewportChange={vi.fn()}
      onMoveItem={onMoveItem}
      onOpen={onOpen}
      onToggleLock={vi.fn()}
      onHide={vi.fn()}
      onCreateProject={vi.fn()}
    />,
  );

  const open = screen.getByRole("button", { name: "Open" });
  open.focus();
  await user.keyboard("{Enter}");
  expect(onOpen).toHaveBeenCalledWith(project);

  onOpen.mockClear();
  await user.click(screen.getByRole("button", { name: "Move Plant project" }));
  expect(onOpen).not.toHaveBeenCalled();
});
