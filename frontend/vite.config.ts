import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: process.env.API_URL ?? (mode === 'demo' ? 'http://127.0.0.1:8010' : 'http://127.0.0.1:8000'), changeOrigin: true } },
  },
}))
