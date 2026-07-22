# Manju Frontend

TypeScript frontend for the Manju MVP semantic workspace.

## Local development

Requirements: Node.js `>=22.13.0`, the Manju FastAPI process, and its configured PostgreSQL database.

```bash
npm install
npm run dev
```

The browser uses the same-origin `/api/manju/*` boundary. Its server-side proxy reads:

```text
MANJU_BACKEND_URL=http://127.0.0.1:8000
```

That is the default for local development. Set the variable to the deployed FastAPI base URL in any
non-local environment. Manju Resource data remains authoritative in the backend databases; the
frontend does not copy it into D1 or browser storage.

## Verification

```bash
npm run lint
npm test
```

The first vertical slice covers the global Domain catalog, TopicTemplate/Topic/Entity authoring,
sparse SQL Properties, Project creation, View authoring, and View Binding. Graph Connections and the
Retrieval Gateway are intentionally shown as pending until their backend application/API boundaries
exist.
