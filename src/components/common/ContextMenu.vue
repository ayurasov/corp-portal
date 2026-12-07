<script setup>
/**
 * Контекстное меню портала: правая кнопка мыши (на телефоне — долгое нажатие).
 * Перенос из todo-planner/src/components/common/ContextMenu.vue.
 *
 * Открывается у курсора и не выходит за край окна; закрывается кликом мимо,
 * Esc, прокруткой и изменением размера окна. Стрелки ↑/↓ — переход по пунктам,
 * Enter — выбор пункта.
 *
 * Пункты: [{ id, label, icon?, danger?, disabled?, divider? }].
 * События: select (id пункта), close.
 *
 * Эмодзи-реакции эталона в портал не перенесены — портал их не использует,
 * поэтому проп items остаётся единственным источником пунктов меню.
 */
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'

import AppIcon from './AppIcon.vue'

const props = defineProps({
  x: { type: Number, required: true },
  y: { type: Number, required: true },
  items: { type: Array, default: () => [] },
  label: { type: String, default: 'Действия' },
})
const emit = defineEmits(['select', 'close'])

const root = ref(null)
const position = ref({ left: props.x, top: props.y })

function close() {
  emit('close')
}

function choose(item) {
  if (item.disabled || item.divider) return
  emit('select', item.id)
  close()
}

function onPointer(event) {
  if (root.value && !root.value.contains(event.target)) close()
}

function onKey(event) {
  if (event.key === 'Escape') {
    event.preventDefault()
    close()
    return
  }
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
  event.preventDefault()
  const buttons = [...(root.value?.querySelectorAll('button:not(:disabled)') || [])]
  if (!buttons.length) return
  const index = buttons.indexOf(document.activeElement)
  const next = event.key === 'ArrowDown'
    ? (index + 1) % buttons.length
    : (index - 1 + buttons.length) % buttons.length
  buttons[next].focus()
}

onMounted(async () => {
  // Подписка — сразу: меню могут закрыть раньше, чем оно встанет на место
  document.addEventListener('pointerdown', onPointer, true)
  document.addEventListener('keydown', onKey, true)
  window.addEventListener('resize', close)
  window.addEventListener('blur', close)
  document.addEventListener('scroll', close, true)
  await nextTick()
  const el = root.value
  if (el) {
    const box = el.getBoundingClientRect()
    position.value = {
      left: Math.max(8, Math.min(props.x, window.innerWidth - box.width - 8)),
      top: Math.max(8, Math.min(props.y, window.innerHeight - box.height - 8)),
    }
    el.querySelector('button:not(:disabled)')?.focus({ preventScroll: true })
  }
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onPointer, true)
  document.removeEventListener('keydown', onKey, true)
  window.removeEventListener('resize', close)
  window.removeEventListener('blur', close)
  document.removeEventListener('scroll', close, true)
})
</script>

<template>
  <Teleport to="body">
    <div
      ref="root"
      class="context-menu"
      role="menu"
      :aria-label="label"
      data-testid="context-menu"
      :style="{ left: `${position.left}px`, top: `${position.top}px` }"
      @contextmenu.prevent
    >
      <template v-for="(item, index) in items" :key="item.id || `divider-${index}`">
        <hr v-if="item.divider" class="context-divider" />
        <button
          v-else
          type="button"
          role="menuitem"
          class="context-item"
          :class="{ danger: item.danger }"
          :disabled="item.disabled"
          :data-testid="`context-${item.id}`"
          @click="choose(item)"
        >
          <AppIcon v-if="item.icon" :name="item.icon" :size="15" />
          <span>{{ item.label }}</span>
        </button>
      </template>
    </div>
  </Teleport>
</template>

<style scoped>
.context-menu {
  position: fixed; z-index: 1400; min-width: 220px; max-width: 300px; padding: 5px;
  border: 1px solid var(--color-border); border-radius: var(--radius-md);
  background: var(--color-surface); box-shadow: var(--shadow-2); color: var(--color-text);
}
.context-item {
  display: flex; align-items: center; gap: 9px; width: 100%; padding: 7px 10px;
  border: 0; border-radius: var(--radius-sm); background: none; color: inherit;
  font: inherit; font-size: 13px; text-align: left; cursor: pointer;
}
.context-item:hover:not(:disabled), .context-item:focus-visible { background: var(--color-bg); outline: none; }
.context-item:disabled { opacity: 0.45; cursor: default; }
.context-item.danger { color: var(--color-danger); }
.context-divider { margin: 4px 6px; border: 0; border-top: 1px solid var(--color-border); }

/* Телефон: меню не шире экрана и прокручивается, пункты — крупные (эталон style.css:126-129) */
@media (max-width: 768px) {
  .context-menu {
    width: min(320px, calc(100vw - 16px));
    max-width: min(320px, calc(100vw - 16px));
    max-height: calc(100dvh - 16px);
    overflow-y: auto;
  }
  .context-item { min-height: 44px; }
}
</style>
