import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
export default defineConfig({ base: process.env.VITE_BASE || '/', plugins: [react(), tailwind()], build: { assetsInlineLimit: 0, chunkSizeWarningLimit: 900 }, server: { proxy: { '/api': 'http://localhost:8000' } } })
