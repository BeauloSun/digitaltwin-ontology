# Manju — POC (Data Ontology Platform)

Idiomatic **React + Vite** prototype: an interactive **System Design explorer** and the
interactive **Product POC** (galaxy of project spheres → ontology sphere → row-level traces)
in one webapp. This is the **canonical demo** of the repo — see the root
[README](../README.md) for product intent and the three-layer relation model.

## Run it

```bash
npm install
npm run dev        # http://localhost:5173
npm run build      # production build -> dist/
npm run preview    # preview the build
```

React 18 is bundled via npm (no CDN). React Fast Refresh is on, so edits hot-reload.
Demo state persists in `localStorage` (`manju-sd-v1`) — use "Reset to defaults" after changing
the data model.

## Project layout

```
index.html            Vite entry (loads /src/main.jsx, IBM Plex fonts)
src/
  main.jsx            React root (createRoot -> <App/>)
  App.jsx             The whole app: one React class component
                      (state + logic methods + render() JSX)
  styles.css          All styles
  data/
    manju.js          Mock ontologies — MANJU_BIZ = { cement, lamp }, each with:
                      nodes (datasets), edges (typed links), projects (layer 1,
                      non-exclusive membership), rowStories (layer 3 traces),
                      anomaly + preset Q&A (scripted, labeled in the UI)
_artifact/            Pristine backup of the original downloaded artifact
vite.config.js        Vite + @vitejs/plugin-react (PORT env override supported)
```

## What works (verified)

### Product POC (area B)
- **B1 Galaxy view (layer 1):** one small sphere per project; the same dataset can belong to
  several projects — shared datasets get a ⟡ ring and dashed arcs between spheres. Click a
  sphere (or a project card) to **zoom-transition** into that project's ontology: the selected
  sphere grows and centers while the others fade out, and the drilled view keeps the project's
  color so it's clear which sphere you entered. "All datasets" plays a **merge animation** —
  all spheres converge into the single whole-firm sphere. The "‹ Projects" breadcrumb plays
  the same transition in reverse (zoom back out / split back into the four spheres). Insights
  recompute per scope.
- **B1 Ontology sphere (layer 2):** rotatable 3D canvas; node/link detail with schema, sample
  rows, upstream/downstream; derived insights — bottleneck (betweenness), blast radius, silos —
  plus scripted anomaly + GraphRAG answers (labeled "scripted demo").
- **B1 Row-level traces (layer 3):** dataset detail shows which projects use the dataset and
  its row-level traces; traceable sample rows are highlighted — clicking opens the row-relation
  overlay (solid = human-pinned key join, dashed amber = AI-inferred with confidence; external
  S3 objects appear as dashed cards).
- **B2 Connect / B3 Describe / B4 Storage:** OCR → LLM parse → human review flow; guard-railed
  relationship authoring that updates the sphere; per-dataset storage-router table.
- **Cement ⇄ Lamp** anchor toggle (two authored verticals, 4 projects each).

### System Design (area A)
- **A1 Architecture Explorer (scenario-aware):** drag/pan/zoom node graph with animated data
  pulses along every edge, plane + streaming toggles, add/remove nodes, click for detail — and
  a **Scenario** toggle (shared SaaS / hybrid / dedicated VPC / air-gapped) that recolors and
  relabels each layer's trust boundary by where it physically runs, and swaps node labels to
  match (e.g. air-gapped: self-hosted LLM, local identity, signed release bundles).
- **A2 Deployment Scenarios:** the same four profiles as boundary diagrams — trust boundaries,
  LLM placement, animated flows (SMIL), facts + trade-offs panel.
- The former Tech-Choice Board, Data Flows, Storage Router and Design Notes tabs were removed
  from the UI (2026-07-06); their full content lives in
  [`docs/design-notes.md`](../docs/design-notes.md). The board's dependency logic
  (`DECISIONS()`/`resolve()`) still labels the architecture nodes.

To change content (datasets, projects, row stories, insights), edit `src/data/manju.js`.
To change UI/logic, edit `src/App.jsx`. To change styling, edit `src/styles.css`.

## Suggested next refactor (optional)

`App.jsx` is one large class — faithful to the original artifact and easy to diff against it.
When convenient, split it into components/hooks by area (`SystemDesign/`, `ProductPOC/`,
`sphere/useSphere.js`, `arch/useArchCanvas.js`) and move the static models
(`DECISIONS`, `NODE_DEFS`, `EDGE_DEFS`, `DEPLOYS`) into `src/model/`.
