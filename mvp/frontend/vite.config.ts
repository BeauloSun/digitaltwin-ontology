import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev proxy forwards /api to the mock backend (mvp/mock_backend, port 4000).
// In other environments set VITE_API_BASE_URL instead — see mock_backend/BACKEND_INTEGRATION.md.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:4000', changeOrigin: true }
    }
  }
});
