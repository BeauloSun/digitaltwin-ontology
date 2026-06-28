# ATLAS — POC (Data Ontology Platform)

Idiomatic **React + Vite** prototype: an interactive **System Design explorer**
and an interactive **3D ontology sphere** (Product POC) in one webapp. Ported
from the original Claude Design artifact (custom "dc-runtime") to standard React
so it can be modified step by step.

## Run it

```bash
npm install
npm run dev        # http://localhost:5173
npm run build      # production build -> dist/
npm run preview    # preview the build
```

React 18 is bundled via npm (no CDN). React Fast Refresh is on, so edits hot-reload.

## Project layout

```
index.html            Vite entry (loads /src/main.jsx, IBM Plex fonts)
src/
  main.jsx            React root (createRoot -> <App/>)
  App.jsx             The whole app: one React class component
                      (state + logic methods + render() JSX)
  styles.css          All styles (verbatim from the original artifact) + #root rule
  data/
    atlas.js          Mock ontologies — exports ATLAS_BIZ = { cement, lamp }
_artifact/            Pristine backup of the original downloaded artifact
                      (Atlas System Design.dc.html, support.js, atlas-data.js)
vite.config.js        Vite + @vitejs/plugin-react
```

## How it's built

`App.jsx` is a single React class component:

- **State** lives in `this.state`; `this.set(patch, cb)` wraps `setState` and
  persists to `localStorage` (`atlas-sd-v1`). "Reset to defaults" clears it.
- **Logic methods** (graph betweenness, blast-radius, silos, the sphere 3D
  projection in `drawSphere`, the dependency-resolver `resolve`, the
  `DECISIONS`/`NODE_DEFS`/`EDGE_DEFS` models, etc.) are plain JS — ported verbatim.
- **`renderVals()`** builds a flat view-model (values + bound callbacks).
- **`render()`** is normal JSX that reads from that view-model.
- Two `<canvas>` surfaces are driven imperatively via callback refs:
  the architecture diagram (drag/zoom/pan, `_wire` + `_onDown/_onMove/...`) and
  the ontology sphere (`wireSphere`, animation loop in `startLoop`).

To change content (datasets, relationships, insights), edit `src/data/atlas.js`.
To change UI/logic, edit `src/App.jsx`. To change styling, edit `src/styles.css`.

## What works (verified)

- **System Design**: Architecture Explorer (drag nodes, pan/zoom, add/remove,
  auto-layout, plane + streaming toggles, click for detail); **dependency-aware
  Tech-Choice Board** — swapping a choice propagates downstream (e.g. Delta Lake
  forces Databricks and removes the Polaris catalog) with an impact preview;
  Data Flows; Storage Router; editable Design Notes.
- **Product POC**: rotatable 3D ontology sphere (canvas) with node/link detail,
  derived insights (bottleneck/blast-radius/silo/anomaly + GraphRAG box), the
  Connect / Describe / Storage screens, and the **cement ⇄ lamp** anchor toggle.

## Suggested next refactor (optional)

`App.jsx` is one large class — faithful to the original and easy to diff against
it. When convenient, split it into smaller components/hooks by area
(`SystemDesign/`, `ProductPOC/`, `sphere/useSphere.js`, `arch/useArchCanvas.js`)
and move the static models (`DECISIONS`, `NODE_DEFS`, `EDGE_DEFS`) into `src/model/`.
