<script setup>
/**
 * Скелетон таблицы: серые полосы вместо строк, пока данные грузятся.
 * Показывается вместо таблицы и пагинации — экран не «прыгает» при подгрузке.
 * Ширина полос меняется псевдослучайно (по номеру строки и колонки), чтобы
 * скелетон не выглядел как ровная сетка.
 */
const props = defineProps({
  rows: { type: Number, default: 6 },
  cols: { type: Number, default: 4 },
  label: { type: String, default: 'Загрузка…' },
})

/** Ширина ячейки в процентах: от 45% до 95%, детерминированно. */
function cellWidth(row, col) {
  return 45 + ((row * 7 + col * 13) % 51)
}
</script>

<template>
  <div class="skeleton-table" role="status" :aria-label="props.label">
    <div v-for="row in props.rows" :key="row" class="skeleton-row">
      <span
        v-for="col in props.cols"
        :key="col"
        class="skeleton-cell"
        :style="{ width: `${cellWidth(row, col)}%` }"
      />
    </div>
    <span class="skeleton-hidden">{{ props.label }}</span>
  </div>
</template>

<style scoped>
.skeleton-table { display: flex; flex-direction: column; gap: 10px; padding: 14px 16px; }
.skeleton-row { display: flex; gap: 14px; align-items: center; }
.skeleton-cell {
  height: 12px;
  border-radius: var(--radius-sm, 6px);
  background: linear-gradient(90deg, var(--color-border) 25%, var(--color-surface-alt, #f1f3f8) 50%, var(--color-border) 75%);
  background-size: 200% 100%;
  animation: skeleton-shimmer 1.4s ease-in-out infinite;
}
.skeleton-hidden {
  position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip: rect(0 0 0 0); white-space: nowrap;
}
@keyframes skeleton-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
@media (prefers-reduced-motion: reduce) {
  .skeleton-cell { animation: none; }
}
</style>
