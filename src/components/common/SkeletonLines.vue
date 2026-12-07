<script setup>
/**
 * Скелетон карточки или списка: несколько полос разной ширины.
 * Используется там, где вместо таблицы показывается список карточек,
 * подсказка или содержимое панели.
 */
const props = defineProps({
  lines: { type: Number, default: 3 },
  label: { type: String, default: 'Загрузка…' },
})

/** Ширина полосы: последняя строка короче — как в обычном тексте. */
function lineWidth(index) {
  return index === props.lines ? 55 : 70 + ((index * 11) % 30)
}
</script>

<template>
  <div class="skeleton-lines" role="status" :aria-label="props.label">
    <span
      v-for="line in props.lines"
      :key="line"
      class="skeleton-line"
      :style="{ width: `${lineWidth(line)}%` }"
    />
    <span class="skeleton-hidden">{{ props.label }}</span>
  </div>
</template>

<style scoped>
.skeleton-lines { display: flex; flex-direction: column; gap: 9px; padding: 14px 16px; }
.skeleton-line {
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
  .skeleton-line { animation: none; }
}
</style>
