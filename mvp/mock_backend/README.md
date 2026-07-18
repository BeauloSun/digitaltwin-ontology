# Manju Mock Backend (throwaway)

Serves the frontend contract ([`openapi.yaml`](./openapi.yaml)) over JSON fixtures for
**Meridian Cement Works**. Exists only so `mvp/frontend` can exercise every feature
before the real Python backend lands — see [`BACKEND_INTEGRATION.md`](./BACKEND_INTEGRATION.md)
for how to replace it.

```bash
npm install
npm start        # http://localhost:4000  (frontend dev proxy points here)
npm run reset    # discard persisted mutations, reseed from seed.js on next start
```

- State lives in memory, seeded from [`seed.js`](./seed.js); mutations (confirmed
  candidates, onboarded datasets) persist to `fixtures/state.json` so demos survive restarts.
- `POST /api/debug/frame` is a dev-only helper that saves a posted canvas frame to
  `debug-frame.png` (used by tooling to inspect the 3D views); not part of the contract.
