import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      '@design': fileURLToPath(new URL('../design', import.meta.url)),
    },
  },
  server: {
    fs: { allow: ['..'] },
    port: 5173,
    // The API runs on 8000; same-origin `/api` keeps the session cookie first-party. In the compose
    // stack set VITE_API_TARGET=http://api:8000 on the web service.
    proxy: { '/api': { target: process.env.VITE_API_TARGET ?? 'http://localhost:8000' } },
  },
})
