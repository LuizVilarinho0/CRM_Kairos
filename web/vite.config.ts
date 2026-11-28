import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Desenvolvimento: o site (5173) repassa /api para a API local (8080), no mesmo endereço do navegador.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: { '/api': { target: 'http://127.0.0.1:8080', changeOrigin: false } },
  },
  build: { sourcemap: false, target: 'es2022' },
})
