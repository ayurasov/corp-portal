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
    rollupOptions: {
      output: {
        // Ручное разбиение на чанки: ECharts (~1 МБ) тянет за собой весь
        // дашборд, из-за чего его чанк превышал 1 МБ и предупреждение
        // сборки не помогало. Выносим тяжёлые библиотеки отдельно —
        // они грузятся только на разделах, которым нужны.
        manualChunks(id) {
          if (!id.includes('node_modules')) return undefined
          if (id.includes('echarts') || id.includes('zrender')) return 'vendor-echarts'
          if (id.includes('vue') || id.includes('pinia')) return 'vendor-vue'
          if (id.includes('marked') || id.includes('dompurify')) return 'vendor-markdown'
          return 'vendor'
        },
      },
    },
    chunkSizeWarningLimit: 700,
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.js', 'tests/**/*.test.js'],
  },
})
