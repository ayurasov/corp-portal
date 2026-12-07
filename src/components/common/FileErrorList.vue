<script setup>
/**
 * Список ошибок выбора и загрузки файлов.
 * Перенос из todo-planner/src/components/common/FileErrorList.vue.
 *
 * Каждое сообщение скрывается крестиком — родитель убирает его из списка
 * по событию dismiss (индекс ошибки).
 */
import AppIcon from './AppIcon.vue'

defineProps({
  messages: { type: Array, default: () => [] },
})
const emit = defineEmits(['dismiss'])
</script>

<template>
  <ul v-if="messages.length" class="file-errors" data-testid="file-errors">
    <li
      v-for="(message, index) in messages"
      :key="`${index}-${message}`"
      class="file-error"
      role="alert"
    >
      <AppIcon name="alert" :size="12" />
      <span class="file-error-text">{{ message }}</span>
      <button
        type="button"
        class="file-error-close"
        :aria-label="`Скрыть: ${message}`"
        title="Скрыть"
        data-testid="file-error-dismiss"
        @click="emit('dismiss', index)"
      >
        <AppIcon name="close" :size="10" />
      </button>
    </li>
  </ul>
</template>

<style scoped>
.file-errors { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; width: 100%; }
.file-error {
  display: flex; align-items: flex-start; gap: 6px; padding: 5px 6px 5px 8px;
  border-radius: var(--radius-sm);
  background: rgba(229, 72, 77, 0.1);
  color: var(--color-danger);
  font-size: 12px; line-height: 1.4;
}
.file-error :deep(svg) { flex-shrink: 0; margin-top: 2px; }
.file-error-text { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.file-error-close {
  flex-shrink: 0; width: 20px; height: 20px; border: none; border-radius: 5px;
  background: transparent; color: inherit;
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer;
}
.file-error-close:hover { background: rgba(229, 72, 77, 0.16); }
@media (pointer: coarse) { .file-error-close { width: 32px; height: 32px; } }
</style>
