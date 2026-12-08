<script setup>
/** Переключатель режима представления (карточки/таблица/…). */
import AppIcon from './AppIcon.vue'

defineProps({
  modes: { type: Array, required: true }, // [{ value, label, icon }]
  modelValue: { type: String, required: true },
})
const emit = defineEmits(['update:modelValue'])
</script>

<template>
  <div class="view-toggle" role="tablist">
    <button
      v-for="m in modes"
      :key="m.value"
      type="button"
      role="tab"
      :aria-selected="modelValue === m.value"
      :class="{ active: modelValue === m.value }"
      :data-testid="`view-mode-${m.value}`"
      @click="emit('update:modelValue', m.value)"
    >
      <AppIcon :name="m.icon" :size="14" />
      <span class="view-toggle-label">{{ m.label }}</span>
    </button>
  </div>
</template>

<style scoped>
/* Переключатель — общий вид эталона линейки (todo-planner ViewModeToggle.vue:48) */
.view-toggle {
  display: inline-flex; gap: 2px; padding: 2px;
  background: #eef1f7; border: none; border-radius: 8px; overflow: visible;
}
.view-toggle button {
  border: none; background: transparent; padding: 5px 12px; border-radius: 6px;
  font-size: 12.5px; color: var(--color-text-muted); cursor: pointer; white-space: nowrap;
  display: inline-flex; align-items: center; gap: 6px;
}
.view-toggle button + button { border-left: none; }
.view-toggle button.active {
  background: var(--color-surface); color: var(--color-text);
  font-weight: 600; box-shadow: var(--shadow-1);
}
.view-toggle button:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 1px; }

/* Тёмная тема: светлый литерал #eef1f7 заменяем на тёмную поверхность */
html[data-theme='dark'] .view-toggle { background: #1f2734; }
html[data-theme='dark'] .view-toggle button.active { background: #2b3543; }

@media (max-width: 768px) {
  /* Крупная цель нажатия на телефоне (эталон ViewModeToggle.vue:53) */
  .view-toggle button { min-height: 44px; }
}
</style>
