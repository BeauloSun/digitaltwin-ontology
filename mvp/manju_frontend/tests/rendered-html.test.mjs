import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function render(path = "/") {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);

  return worker.fetch(
    new Request(`http://localhost${path}`, {
      headers: { accept: "text/html" },
    }),
    {
      ASSETS: {
        fetch: async () => new Response("Not found", { status: 404 }),
      },
    },
    {
      waitUntil() {},
      passThroughOnException() {},
    },
  );
}

test("server-renders the Manju semantic workspace", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  assert.match(response.headers.get("content-type") ?? "", /^text\/html\b/i);

  const html = await response.text();
  assert.match(html, /<title>Manju · Semantic workspace<\/title>/i);
  assert.match(html, /Projects at a glance/);
  assert.match(html, /Draggable project canvas/);
  assert.match(html, /Resource Finder/);
  assert.match(html, /role="tablist"/);
  assert.match(html, />Projects</);
  assert.match(html, />Topics</);
  assert.match(html, /Ask Manju/);
  assert.doesNotMatch(html, /View library|New View|Apply a View|Home canvas|>Model</i);
  assert.doesNotMatch(html, /codex-preview|react-loading-skeleton|Your site is taking shape/i);
});

test("uses the same-origin Manju boundary without starter preview code", async () => {
  const [page, layout, packageJson, proxy, client, workspace, connectionEditor, connectionTypeCreator] = await Promise.all([
    readFile(new URL("../app/page.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/layout.tsx", import.meta.url), "utf8"),
    readFile(new URL("../package.json", import.meta.url), "utf8"),
    readFile(new URL("../app/api/manju/[...path]/route.ts", import.meta.url), "utf8"),
    readFile(new URL("../lib/manju-api.ts", import.meta.url), "utf8"),
    readFile(new URL("../app/components/workspace/WorkspaceTabs.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/components/connections/ConnectionEditor.tsx", import.meta.url), "utf8"),
    readFile(new URL("../app/components/connections/ConnectionTypeCreator.tsx", import.meta.url), "utf8"),
  ]);

  assert.match(page, /<ManjuApp \/>/);
  assert.match(layout, /Manju · Semantic workspace/);
  assert.match(packageJson, /"name": "manju-frontend"/);
  assert.doesNotMatch(packageJson, /react-loading-skeleton/);
  assert.doesNotMatch(page, /_sites-preview|SkeletonPreview/);
  assert.match(proxy, /MANJU_BACKEND_URL/);
  assert.match(client, /const API_BASE = "\/api\/manju"/);
  assert.match(proxy, /"connection-types"/);
  assert.match(proxy, /"connection-type-structures"/);
  assert.match(proxy, /"connections"/);
  assert.match(client, /createConnectionType/);
  assert.match(client, /createConnection/);
  assert.match(client, /deleteConnection/);
  assert.match(client, /replaceConnection/);
  assert.doesNotMatch(client, /createView|setViewBinding/);
  assert.doesNotMatch(proxy, /"views"|matches\(path, "view-bindings", "\*"/);
  assert.match(proxy, /export async function DELETE/);
  assert.match(workspace, /Create Connection/);
  assert.match(workspace, /<ConnectionEditor/);
  assert.match(workspace, /<ConnectionTypeCreator/);
  assert.match(connectionTypeCreator, /Create and select a Connection Type/);
  assert.match(connectionTypeCreator, /structure_key/);
  assert.match(workspace, /ConnectionCollection/);
  assert.match(workspace, /Delete this exact Connection/);
  assert.match(connectionEditor, /Reverse Connection direction/);
  assert.match(connectionEditor, /This Connection Type has no source-to-target direction/);
  assert.match(connectionEditor, /connectionAllowsTypes/);
  assert.match(connectionEditor, /<ResourcePicker/);
  assert.doesNotMatch(connectionEditor, /Source Resource ID|Target Resource ID/);
});
