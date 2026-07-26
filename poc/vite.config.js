import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { diagramServer } from './diagramServer.js'

// Idiomatic React (JSX + hooks/class components) on Vite. The original
// dc-runtime artifact has been ported into src/ (see _artifact/ for the
// pristine download). React Fast Refresh is enabled via @vitejs/plugin-react.
// diagramServer() adds the dev-only POST /api/diagram that the System Design
// Save button writes through — see diagramServer.js.
export default defineConfig({
  plugins: [react(), diagramServer()],
  server: {
    // 5173 belongs to the MVP frontend (mvp/start.mjs) — the POC lives next door
    port: Number(process.env.PORT) || 5273,
    host: true,
    open: false,
  },
})
