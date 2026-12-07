<script setup>
/**
 * Постраничная навигация реестра: общее число, текущая страница, размер
 * страницы и выбор конкретной страницы. Паттерн todo-planner (HistoryView)
 * — перенесён в общий компонент, чтобы разделы портала выглядели одинаково.
 *
 * Выбор страницы реализован двумя способами:
 *   1. кнопки с номерами страниц (окно вокруг текущей + первая/последняя);
 *   2. поле «Перейти к странице» — ввод номера и Enter.
 */
import { computed, ref, useId, watch } from 'vue'

import AppIcon from './AppIcon.vue'

const props = defineProps({
  total: { type: Number, default: 0 },
  page: { type: Number, default: 1 },
  pages: { type: Number, default: 1 },
  from: { type: Number, default: 0 },
  to: { type: Number, default: 0 },
  perPage: { type: Number, default: 50 },
  perPageOptions: { type: Array, default: () => [25, 50, 100, 200] },
  loading: { type: Boolean, default: false },
  label: { type: String, default: '' },
})
const emit = defineEmits(['page', 'per-page'])

const visible = computed(() => props.total > 0)
const options = computed(() => {
  const list = [...props.perPageOptions]
  if (!list.includes(props.perPage)) list.push(props.perPage)
  return list.sort((a, b) => a - b)
})

/** Номера страниц для кнопок: первая, последняя и окно вокруг текущей. */
const pageItems = computed(() => {
  const total = props.pages
  if (total <= 1) return []
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1)
  const current = props.page
  const items = []
  // У краёв списка показываем первые/последние пять страниц подряд,
  // в середине — окно вокруг текущей страницы.
  if (current <= 4) {
    for (let i = 1; i <= 5; i += 1) items.push(i)
    items.push('…')
    items.push(total)
  } else if (current >= total - 3) {
    items.push(1)
    items.push('…')
    for (let i = total - 4; i <= total; i += 1) items.push(i)
  } else {
    items.push(1)
    items.push('…')
    for (let i = current - 1; i <= current + 1; i += 1) items.push(i)
    items.push('…')
    items.push(total)
  }
  return items
})

const jumpValue = ref('')
const jumpId = `page-jump-${useId()}`
watch(() => props.page, () => { jumpValue.value = '' })

function goTo(value) {
  const num = Number(value)
  if (!Number.isFinite(num)) return
  const target = Math.min(Math.max(1, Math.trunc(num)), Math.max(1, props.pages))
  jumpValue.value = ''
  emit('page', target)
}

function submitJump() {
  if (jumpValue.value === '') return
  goTo(jumpValue.value)
}
</script>

<template>
  <div v-if="visible" class="pagination" :class="{ loading }">
    <div class="pagination-size">
      <select
        class="page-size-select"
        :value="perPage"
        title="Записей на странице"
        aria-label="Записей на странице"
        @change="emit('per-page', Number($event.target.value))"
      >
        <option v-for="size in options" :key="size" :value="size">{{ size }} на странице</option>
      </select>
    </div>

    <div class="pagination-nav">
      <button
        class="btn btn-ghost btn-sm"
        type="button"
        :disabled="page <= 1 || loading"
        @click="emit('page', page - 1)"
      >
        <AppIcon name="chevronLeft" :size="12" /> Назад
      </button>

      <nav v-if="pageItems.length" class="page-numbers" aria-label="Выбор страницы">
        <template v-for="(item, idx) in pageItems" :key="`${item}-${idx}`">
          <span v-if="item === '…'" class="page-gap">…</span>
          <button
            v-else
            class="page-number"
            type="button"
            :class="{ active: item === page }"
            :aria-current="item === page ? 'page' : undefined"
            :aria-label="`Страница ${item}`"
            :disabled="loading"
            @click="emit('page', item)"
          >{{ item }}</button>
        </template>
      </nav>

      <span class="pagination-info">
        <span v-if="label">{{ label }} · </span>
        Страница {{ page }} из {{ pages }} · {{ from }}–{{ to }} из {{ total }}
      </span>

      <button
        class="btn btn-ghost btn-sm"
        type="button"
        :disabled="page >= pages || loading"
        @click="emit('page', page + 1)"
      >
        Вперёд <AppIcon name="chevronRight" :size="12" />
      </button>
    </div>

    <form class="pagination-jump" @submit.prevent="submitJump">
      <label class="page-jump-label" :for="jumpId">Перейти к странице</label>
      <input
        :id="jumpId"
        class="page-jump-input"
        type="number"
        inputmode="numeric"
        min="1"
        :max="Math.max(1, pages)"
        :value="jumpValue"
        :placeholder="String(page)"
        :disabled="loading"
        aria-label="Перейти к странице"
        @input="jumpValue = $event.target.value"
      />
      <button class="btn btn-ghost btn-sm" type="submit" :disabled="loading || jumpValue === ''">Перейти</button>
    </form>
  </div>
</template>

<style scoped>
.pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 12px;
}
.pagination.loading { opacity: 0.6; pointer-events: none; }
.pagination-nav {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.pagination-info {
  font-size: 12.5px;
  color: var(--color-text-muted);
  white-space: nowrap;
}
.page-size-select {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  padding: 5px 8px;
  font-size: 12.5px;
  background: var(--color-surface);
  color: var(--color-text);
  min-width: 0;
}
.page-numbers {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.page-number {
  min-width: 30px;
  height: 28px;
  padding: 0 7px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  background: var(--color-surface);
  color: var(--color-text);
  font-size: 12.5px;
  font-family: inherit;
  cursor: pointer;
  transition: background .12s, border-color .12s, color .12s;
}
.page-number:hover:not(:disabled) {
  background: #e6ecff;
  border-color: var(--color-primary);
  color: var(--color-primary-dark);
}
.page-number.active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
  font-weight: 600;
}
.page-number:disabled { opacity: .55; cursor: default; }
.page-gap {
  min-width: 18px;
  text-align: center;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.pagination-jump {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.page-jump-label {
  font-size: 12px;
  color: var(--color-text-muted);
  white-space: nowrap;
}
.page-jump-input {
  width: 72px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  padding: 5px 7px;
  font-size: 12.5px;
  background: var(--color-surface);
  color: var(--color-text);
}
.page-jump-input:focus {
  outline: 2px solid rgba(79, 124, 255, 0.25);
  border-color: var(--color-primary);
}
@media (max-width: 640px) {
  .pagination { justify-content: center; }
  .pagination-info { white-space: normal; }
  .pagination-nav { justify-content: center; }
  .page-numbers { order: 3; flex-basis: 100%; justify-content: center; }
  .page-number { min-width: 34px; height: 32px; }
  .page-jump-input { width: 62px; }
}
</style>
