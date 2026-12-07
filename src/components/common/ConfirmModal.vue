<script setup>
/**
 * Единый слой подтверждений портала — заменяет window.confirm(), который
 * выглядит инородно и не вписывается в дизайн приложения.
 *
 * Контракт перенесён из todo-planner/src/components/common/ConfirmModal.vue:
 * title («Подтвердите действие»), message (обязателен), confirmText («Удалить»),
 * cancelText («Отмена»), danger (по умолчанию true). События: confirm, cancel.
 *
 * Существующие вызовы в портале (views/*, components/admin/*) передают
 * title/message/confirm-text/danger — новые значения по умолчанию с ними совместимы.
 *
 * Закрытие: клик по фону (директива v-backdrop-close) и клавиша Esc.
 */
import { onBeforeUnmount, onMounted } from 'vue'

defineProps({
  title: { type: String, default: 'Подтвердите действие' },
  message: { type: String, required: true },
  confirmText: { type: String, default: 'Удалить' },
  cancelText: { type: String, default: 'Отмена' },
  danger: { type: Boolean, default: true },
})
const emit = defineEmits(['confirm', 'cancel'])

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    emit('cancel')
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div
      v-backdrop-close="() => emit('cancel')"
      class="confirm-overlay"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
    >
      <div class="confirm-modal card">
        <h3 class="confirm-title">{{ title }}</h3>
        <p class="confirm-message">{{ message }}</p>
        <div class="confirm-actions">
          <button class="btn btn-ghost" type="button" @click="emit('cancel')">{{ cancelText }}</button>
          <button
            class="btn"
            :class="danger ? 'btn-danger' : 'btn-primary'"
            type="button"
            @click="emit('confirm')"
          >
            {{ confirmText }}
          </button>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.confirm-overlay {
  position: fixed; inset: 0; z-index: 300;
  background: rgba(20, 25, 40, 0.4);
  display: flex; align-items: center; justify-content: center;
}
.confirm-modal { width: 340px; max-width: calc(100vw - 32px); padding: 20px 20px 16px; box-shadow: var(--shadow-2); }
.confirm-title { margin: 0 0 8px; font-size: 15px; }
.confirm-message { margin: 0 0 16px; font-size: 13px; color: var(--color-text-muted); line-height: 1.5; }
.confirm-actions { display: flex; justify-content: flex-end; gap: 8px; }
/* Сплошная опасная кнопка: глобальный .btn-danger красит только текст. */
.confirm-actions .btn-danger { background: var(--color-danger); border-color: var(--color-danger); color: #fff; }
.confirm-actions .btn-danger:hover { background: var(--color-danger); opacity: 0.9; }
/* В тёмной теме опасный цвет светлый — надпись на нём тёмная. */
html[data-theme='dark'] .confirm-actions .btn-danger { color: #10141c; }
</style>
