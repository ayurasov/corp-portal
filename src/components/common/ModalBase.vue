<script setup>
/**
 * Базовое модальное окно: Teleport + overlay + карточка (detail-modal).
 * Паттерн todo-planner (TaskDetailPanel): закрытие по фону — v-backdrop-close,
 * по Esc — слушатель на window, живёт пока смонтирована модалка (UI-ревью:
 * раньше Esc не работал ни в одном окне — «зависающие» модалки).
 */
import { onBeforeUnmount, onMounted } from 'vue'

import AppIcon from './AppIcon.vue'

defineProps({
  title: { type: String, default: '' },
  wide: { type: Boolean, default: false },
})
const emit = defineEmits(['close'])

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.stopPropagation()
    emit('close')
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-backdrop-close="() => emit('close')" class="panel-overlay">
      <div class="card detail-modal" :class="{ wide }" role="dialog" :aria-label="title">
        <div class="panel-header">
          <h3>{{ title }}</h3>
          <button class="btn btn-ghost btn-icon close-btn" type="button" aria-label="Закрыть" @click="emit('close')">
            <AppIcon name="close" :size="17" />
          </button>
        </div>
        <div class="panel-body scroll-thin">
          <slot />
        </div>
        <div v-if="$slots.footer" class="panel-footer" style="padding: 12px 20px; border-top: 1px solid var(--color-border); display: flex; gap: 8px; justify-content: flex-end;">
          <slot name="footer" />
        </div>
      </div>
    </div>
  </Teleport>
</template>
