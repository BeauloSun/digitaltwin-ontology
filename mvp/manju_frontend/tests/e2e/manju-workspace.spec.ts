import { expect, test, type Page } from "@playwright/test";

// Local integration data is seeded by the MVP database bootstrap. Override only
// when intentionally running this suite against a compatible non-default seed.
const SEEDED_ENTITY_NAME = process.env.MANJU_E2E_ENTITY_NAME ?? "Pump 7";

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => globalThis.localStorage.clear());
});

test("workspace shell and Finder remain usable without page-level horizontal overflow", async ({ page }) => {
  const consoleErrors = collectConsoleErrors(page);
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "Projects at a glance" })).toBeVisible();
  await expect(page.getByRole("tablist", { name: "Open Manju tabs" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Draggable project canvas" })).toBeVisible();
  await expectNoDocumentOverflow(page);

  await openFinder(page);
  const search = page.getByRole("combobox", { name: "Search resources" });
  await expect(search).toBeFocused();
  await search.fill(SEEDED_ENTITY_NAME);
  await expect(page.getByRole("row").filter({ hasText: SEEDED_ENTITY_NAME }).first()).toBeVisible();
  await search.press("Escape");
  await expect(search).not.toBeVisible();

  await expectNoDocumentOverflow(page);
  expect(consoleErrors).toEqual([]);
});

test("exact Resource opening and Connection controls share the same responsive interaction", async ({ page }, testInfo) => {
  const consoleErrors = collectConsoleErrors(page);
  await page.goto("/");
  await openFinder(page);

  const search = page.getByRole("combobox", { name: "Search resources" });
  await search.fill(SEEDED_ENTITY_NAME);
  await expect(page.getByRole("row").filter({ hasText: SEEDED_ENTITY_NAME }).first()).toBeVisible();
  await search.press("Enter");

  await expect(page.getByRole("heading", { name: SEEDED_ENTITY_NAME, exact: true }).first()).toBeVisible();
  const connectionsHeading = page.getByRole("heading", { name: "Connections", exact: true });
  await connectionsHeading.scrollIntoViewIfNeeded();
  await expect(connectionsHeading).toBeVisible();

  const primary = page.locator(".domain-primary");
  const inspector = page.locator(".domain-connections");
  const [primaryBox, inspectorBox] = await Promise.all([
    primary.boundingBox(),
    inspector.boundingBox(),
  ]);
  expect(primaryBox).not.toBeNull();
  expect(inspectorBox).not.toBeNull();
  if (testInfo.project.name === "chromium-1440") {
    expect((inspectorBox as NonNullable<typeof inspectorBox>).x)
      .toBeGreaterThan((primaryBox as NonNullable<typeof primaryBox>).x);
  } else {
    expect((inspectorBox as NonNullable<typeof inspectorBox>).y)
      .toBeGreaterThanOrEqual(
        (primaryBox as NonNullable<typeof primaryBox>).y
          + (primaryBox as NonNullable<typeof primaryBox>).height
          - 1,
      );
  }

  const expand = page.getByRole("button", { name: /Expand Connection to/i }).first();
  await expect(expand).toBeVisible();
  await expand.click();
  await page.getByRole("button", { name: "Edit", exact: true }).first().click();
  await page.getByRole("button", { name: "Change", exact: true }).first().click();
  await expect(page.getByLabel("Other Domain")).toBeVisible();
  await expect(page.getByLabel(/Source Resource ID|Target Resource ID/)).toHaveCount(0);
  await page.getByRole("button", { name: "Cancel", exact: true }).first().click();

  await page.getByRole("button", { name: "Delete", exact: true }).first().click();
  await expect(page.getByText("Delete this exact Connection?")).toBeVisible();
  await page.getByRole("button", { name: "Cancel", exact: true }).first().click();

  const createToggle = page.locator(".connection-create-toggle");
  await expect(createToggle).toHaveText("+ Connection");
  await createToggle.click();
  await expect(createToggle).toHaveText("Close");
  await expect(page.getByLabel("Other Domain")).toBeVisible();

  await expectNoDocumentOverflow(page);
  expect(consoleErrors).toEqual([]);
});

async function openFinder(page: Page): Promise<void> {
  // The first development-server response may finish SSR before hydration.
  // A projected canvas card is a concrete signal that client effects and event
  // handlers are live, so the first E2E case cannot lose its opening click.
  await expect(page.locator(".domain-canvas-card").first()).toBeVisible();
  const mobile = (page.viewportSize()?.width ?? 0) <= 700;
  const trigger = mobile
    ? page.locator(".mobile-navigation button").filter({ hasText: "Find" })
    : page.locator(".sidebar-search");
  await expect(trigger).toHaveCount(1);
  await expect(trigger).toBeVisible();
  await trigger.click();
  await expect(page.getByRole("combobox", { name: "Search resources" })).toBeVisible();
}

async function expectNoDocumentOverflow(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
  }));
  expect(overflow.document).toBeLessThanOrEqual(overflow.viewport + 1);
}

function collectConsoleErrors(page: Page): string[] {
  const messages: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") messages.push(message.text());
  });
  page.on("pageerror", (error) => messages.push(error.message));
  return messages;
}
