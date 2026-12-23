import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Docker Desktop on Windows/macOS does not forward file-change events into bind mounts,
  // so poll instead (harmless elsewhere).
  server: { watch: { usePolling: true } },
})
