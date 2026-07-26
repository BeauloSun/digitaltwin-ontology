import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { askEndpoint } from './askServer';
import { usageEndpoint } from './usageServer';

// Dev proxy forwards /api/v1 to the real backend (manju_backend, port 8000).
// Same-origin in dev means no CORS work on the loopback-only API.
// /api/ask is served by askServer.ts in this dev server so the DashScope key
// stays server-side (the backend has no Retrieval Gateway route yet).
// /api/usage reads the shared AI spend ledger both this server and the Python
// workers append to (usageServer.ts).
// In other environments set VITE_API_BASE_URL instead.
export default defineConfig({
  plugins: [react(), askEndpoint(), usageEndpoint()],
  server: {
    port: 5173,
    proxy: {
      '/api/v1': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      '/health': { target: 'http://127.0.0.1:8000', changeOrigin: true }
    }
  }
});
