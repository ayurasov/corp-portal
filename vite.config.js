import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// Локальный стенд: vite dev на 5174 (todo-planner занимает 5173),
// /api проксируется на Flask backend (5001) — как в todo-planner.
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5174,
    host: true, // доступ с рабочих станций локальной сети
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5001',
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: 'dist',
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.js', 'tests/**/*.test.js'],
  },
})
