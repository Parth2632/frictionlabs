import base from './vite.config'
import { defineConfig, mergeConfig } from 'vite'
export default mergeConfig(base, defineConfig({
  define: { 'import.meta.env.VITE_API_URL': '"/api"' },
  server: { proxy: { '/api': { target: 'http://localhost:8000', rewrite: (p) => p.replace(/^\/api/, '') } } },
}))
