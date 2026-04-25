# Manju Frontend

A React frontend for **Manju — Data Ontology Platform**. Built with Vite, React 18, and vanilla CSS.

## Getting started

```bash
npm install
npm run dev
```

The dev server runs on http://localhost:5173 with HMR.

## Scripts

| Command           | Description                           |
| ----------------- | ------------------------------------- |
| `npm run dev`     | Start the Vite dev server with HMR    |
| `npm run build`   | Produce an optimized production build |
| `npm run preview` | Serve the production build locally    |
| `npm run lint`    | Lint JS/JSX sources with ESLint       |

## Project layout

```
.
├── index.html              Vite entry HTML
├── vite.config.js          Build tool config
├── .eslintrc.cjs           ESLint config
├── src/
│   ├── main.jsx            React bootstrap
│   ├── App.jsx             Route/state shell (landing / auth / workspace)
│   ├── styles/
│   │   └── index.css       Design tokens + global styles
│   ├── data/
│   │   └── catalog.js      Static catalog: sources, agents, type metadata
│   └── pages/
│       ├── Landing.jsx     Marketing surface with particle sphere
│       ├── Auth.jsx        Sign in / register
│       ├── Workspace.jsx   Sidebar + top bar + canvas shell
│       └── Canvas.jsx      Node graph canvas + inspector/insight panel
```

## Production build

```bash
npm run build
npm run preview
```
