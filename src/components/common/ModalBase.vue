<script setup>
/**
 * Базовое модальное окно: Teleport + overlay + карточка (detail-modal).
 * Паттерн todo-planner (TaskDetailPanel): закрытие по фону — v-backdrop-close,
 * по Esc — слушатель на window, живёт пока смонтирована модалка (UI-ревью:
 * раньше Esc не работал ни в одном окне — «зависающие» модалки).
 * Разворот на весь экран: кнопка в шапке + класс .fullscreen (UI-ревью п.1).
 */
import { onBeforeUnmount, onMounted, ref } from 'vue'

import AppIcon from './AppIcon.vue'

defineProps({
  title: { type: String, default: '' },
  wide: { type: Boolean, default: false },
  /** Контент растягивается по высоте окна (для просмотрщиков документов) */
  fill: { type: Boolean, default: false },
  /** Надзаголовок в шапке окна (мелкая подпись над названием) */
  eyebrow: { type: String, default: '' },
  /** Подпись под названием в шапке окна */
  subtitle: { type: String, default: '' },
})
const emit = defineEmits(['close'])

const fullscreen = ref(false)

function onKeydown(event) {
  if (event.key === 'Escape') {
    event.stopPropagation()
    emit('close')
  }
  // F — разворот/возврат, но не когда пользователь печатает в поле
  if ((event.key === 'f' || event.key === 'F' || event.key === 'а' || event.key === 'А')
      && !event.ctrlKey && !event.metaKey && !event.altKey) {
    const tag = (event.target && event.target.tagName) || ''
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT'
        || (event.target && event.target.isContentEditable)) return
    event.preventDefault()
    fullscreen.value = !fullscreen.value
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Teleport to="body">
    <div v-backdrop-close="() => emit('close')" class="panel-overlay">
      <div class="card detail-modal" :class="{ wide, fullscreen, fill }" role="dialog" :aria-label="title">
        <div class="panel-header">
          <div class="panel-heading">
            <span v-if="eyebrow" class="panel-eyebrow">{{ eyebrow }}</span>
            <h3>{{ title }}</h3>
            <p v-if="subtitle" class="panel-subtitle">{{ subtitle }}</p>
          </div>
          <div class="panel-header-actions">
            <button
              class="btn btn-ghost btn-icon close-btn"
              type="button"
              :aria-label="fullscreen ? 'Вернуть обычный размер' : 'Развернуть на весь экран'"
              :title="fullscreen ? 'Вернуть обычный размер (F)' : 'Развернуть на весь экран (F)'"
              @click="fullscreen = !fullscreen"
            >
              <AppIcon :name="fullscreen ? 'minimize' : 'maximize'" :size="16" />
            </button>
            <button class="btn btn-ghost btn-icon close-btn" type="button" aria-label="Закрыть" @click="emit('close')">
              <AppIcon name="close" :size="17" />
            </button>
          </div>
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

<style scoped>
/* шапка окна: надзаголовок, название, подпись */
.panel-heading { min-width: 0; }
.panel-eyebrow {
  display: block;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.12em;
  color: var(--color-primary);
  margin-bottom: 3px;
}
.panel-subtitle {
  margin: 3px 0 0;
  font-size: 12.5px;
  color: var(--color-text-muted);
}

/* кнопки окна прижаты к правому краю шапки */
.panel-header-actions {
  display: flex;
  gap: 4px;
  align-items: center;
  margin-left: auto; /* прижим к правому краю (было на .close-btn) */
}

.panel-header-actions .close-btn {
  margin-left: 0;
}

/* Разворот на весь экран — модалка занимает вьюпорт без прокрутки фона */
.detail-modal.fullscreen {
  position: fixed;
  inset: 0;
  width: 100vw;
  max-width: 100vw;
  height: 100dvh;
  max-height: 100dvh;
  margin: 0;
  border-radius: 0;
  display: flex;
  flex-direction: column;
}

.detail-modal.fullscreen .panel-body {
  flex: 1;
  min-height: 0;
}

/* Режим просмотрщика: контент занимает всю высоту окна —
 * и в обычном размере (до max-height), и в развёрнутом */
.detail-modal.fill {
  height: min(88vh, 900px);
}

.detail-modal.fill .panel-body {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}

.detail-modal.fullscreen.fill {
  height: 100dvh;
}

/* Мобильный телефон: отступы под вырез экрана и «домашнюю» полосу
   (эталон todo-planner/src/style.css:139-149). */
@media (max-width: 768px) {
  .panel-header {
    padding-top: calc(10px + env(safe-area-inset-top));
    padding-right: calc(12px + env(safe-area-inset-right));
    padding-left: calc(12px + env(safe-area-inset-left));
  }
  .panel-body {
    padding-right: calc(12px + env(safe-area-inset-right));
    padding-bottom: calc(20px + env(safe-area-inset-bottom));
    padding-left: calc(12px + env(safe-area-inset-left));
    /* Прокрутка тела окна не «прокидывается» на страницу под окном */
    overscroll-behavior: contain;
  }
}
</style>
