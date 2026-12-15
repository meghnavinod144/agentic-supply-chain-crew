import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The screen runs on port 5174 and passes /api requests to the control room's web
// server on port 8010, so both feel like one website.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8010', changeOrigin: true } },
  },
})
