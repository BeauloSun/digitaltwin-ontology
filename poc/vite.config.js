import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Idiomatic React (JSX + hooks/class components) on Vite. The original
// dc-runtime artifact has been ported into src/ (see _artifact/ for the
// pristine download). React Fast Refresh is enabled via @vitejs/plugin-react.
export default defineConfig({
  plugins: [react()],
  server: {
    port: Number(process.env.PORT) || 5173,
    host: true,
    open: false,
  },
})
