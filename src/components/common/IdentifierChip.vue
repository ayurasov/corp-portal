<script>
/**
 * Короткий идентификатор сущности (перенос из todo-planner,
 * src/domain/identifiers/identifiers.js).
 *
 * Портал показывает первые 8 символов полного ID — их достаточно, чтобы
 * назвать запись коллеге. Полный ID копируется кнопкой: обычное нажатие —
 * короткий ID, Shift+нажатие — полный.
 */

/** Длина короткого идентификатора. */
export const SHORT_ID_LENGTH = 8

/**
 * Короткое представление ID: UUID — первые 8 символов без многоточия,
 * короткие номера (например, regNumber) — целиком, длинные — 8 символов и «…».
 */
export function shortId(id) {
  if (!id) return ''
  const value = String(id)
  const isUuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(value)
  if (isUuid) return value.slice(0, SHORT_ID_LENGTH).toLowerCase()
  return value.length <= 12 ? value : `${value.slice(0, SHORT_ID_LENGTH)}…`
}

/**
 * Копирование текста в буфер обмена с запасным путём для on-premise
 * без HTTPS, где Clipboard API недоступен.
 */
export async function copyText(text) {
  const value = String(text ?? '')
  try {
    if (typeof navigator !== 'undefined' && navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(value)
      return true
    }
  } catch { /* переходим к запасному пути */ }
  try {
    const area = document.createElement('textarea')
    area.value = value
    area.setAttribute('readonly', '')
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(area)
    return ok
  } catch {
    return false
  }
}
</script>

<script setup>
/**
 * Чип с коротким идентификатором сущности: подпись + короткий ID.
 * Перенос из todo-planner/src/components/common/IdentifierChip.vue.
 *
 * Пригодится в реестрах портала: regNumber (корреспонденция), number (положения).
 */
import { computed, onBeforeUnmount, ref } from 'vue'

const props = defineProps({
  id: { type: String, required: true },
  label: { type: String, required: true },
})

const copied = ref('')
let timer = null
const short = computed(() => shortId(props.id))

// Копируется то, что видно (короткий ID); Shift — полный ID.
async function copy(event) {
  const full = Boolean(event?.shiftKey)
  const ok = await copyText(full ? props.id : short.value)
  copied.value = ok ? (full ? 'полный ID скопирован' : 'скопировано') : ''
  clearTimeout(timer)
  timer = setTimeout(() => { copied.value = '' }, 1500)
}

onBeforeUnmount(() => clearTimeout(timer))
</script>

<template>
  <button
    type="button"
    class="id-chip"
    :title="`${label}: ${id}\nНажмите — скопировать ${short}, Shift+нажатие — полный ID`"
    :aria-label="`Скопировать идентификатор: ${label} ${short}`"
    data-testid="identifier-chip"
    @click="copy"
  >
    <span class="id-label">{{ label }}</span>
    <code class="id-value">{{ short }}</code>
    <span class="id-state" aria-live="polite">{{ copied }}</span>
  </button>
</template>

<style scoped>
.id-chip {
  display: inline-flex; align-items: center; gap: 4px; max-width: 100%;
  border: 1px dashed var(--color-border); background: transparent;
  border-radius: var(--radius-sm); padding: 1px 6px;
  font: inherit; font-size: 11px; color: var(--color-text-muted);
  cursor: copy; line-height: 1.6;
}
.id-chip:hover, .id-chip:focus-visible { border-style: solid; color: var(--color-text); outline: none; }
.id-label { white-space: nowrap; }
.id-value { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 11px; letter-spacing: 0.02em; }
.id-state:empty { display: none; }
.id-state { color: var(--color-success); }
@media (max-width: 720px) { .id-chip { min-height: 32px; } }
</style>
