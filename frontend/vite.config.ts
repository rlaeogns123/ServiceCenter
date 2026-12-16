import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const server = {
  host: '127.0.0.1',
  port: 5186,
  strictPort: true,
  proxy: { '/api': process.env.SERVICE_CENTER_API_ORIGIN || 'http://127.0.0.1:8026' },
}

export default defineConfig({
  base: process.env.SERVICE_CENTER_WEB_BASE || '/',
  plugins: [react()], server, preview: server,
  build: { license: { fileName: 'third-party-licenses.md' } },
})
