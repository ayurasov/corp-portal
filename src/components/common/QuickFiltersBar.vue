<script setup>
/**
 * Панель быстрых фильтров реестра (чисто презентационная).
 *
 * Перенос из todo-planner/src/components/common/QuickFiltersBar.vue. Логика
 * эталона (фильтры по статусам, срокам, исполнителям, stores фильтров) в портале
 * не переносится: у реестров портала свои источники данных, поэтому компонент
 * не привязан к стору и только показывает готовые кнопки-фильтры и поиск.
 *
 * items — [{ id, label, count?, active? }]; modelValue — id активного фильтра
 * ('' — все). События: update:modelValue (id), update:search (строка поиска).
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import AppIcon from './AppIcon.vue'

const props = defineProps({
  items: { type: Array, default: () => [] },
  /** id активного фильтра; '' — фильтр не выбран (показаны все записи). */
  modelValue: { type: String, default: '' },
  showSearch: { type: Boolean, default: true },
  search: { type: String, default: '' },
  totalCount: { type: Number, default: 0 },
  filteredCount: { type: Number, default: 0 },
})
const emit = defineEmits(['update:modelValue', 'update:search'])

/** Счётчик «показано из»: подсказывает, что список отфильтрован. */
const summary = computed(() => {
  if (!props.totalCount) return ''
  if (props.filteredCount === props.totalCount) return `Всего: ${props.totalCount}`
  return `Показано ${props.filteredCount} из ${props.totalCount}`
})

/** Счётчик для свёрнутой мобильной панели (эталон QuickFiltersBar.vue:128-134). */
const mobileCountLabel = computed(
  () => `Показано ${props.filteredCount} из ${props.totalCount}`,
)

/* На телефоне панель фильтров сворачивается: показываем только счётчик и кнопку. */
const mobileQuery = '(max-width: 768px)'
const isMobile = ref(typeof window !== 'undefined' && window.matchMedia(mobileQuery).matches)
const filtersOpen = ref(!isMobile.value)
let mobileMedia = null

function isActive(item) {
  return item.active === true || String(item.id) === String(props.modelValue)
}

/** Повторный клик по активному фильтру снимает его («показать все»). */
function pick(item) {
  emit('update:modelValue', isActive(item) ? '' : String(item.id))
}

/** Смена ширины окна: на десктопе панель всегда раскрыта. */
function syncMobileMode(event) {
  isMobile.value = event.matches
  filtersOpen.value = !event.matches
}

onMounted(() => {
  mobileMedia = window.matchMedia(mobileQuery)
  syncMobileMode(mobileMedia)
  if (mobileMedia.addEventListener) mobileMedia.addEventListener('change', syncMobileMode)
  else mobileMedia.addListener(syncMobileMode)
})
onBeforeUnmount(() => {
  if (!mobileMedia) return
  if (mobileMedia.removeEventListener) mobileMedia.removeEventListener('change', syncMobileMode)
  else mobileMedia.removeListener(syncMobileMode)
})
</script>

<template>
  <div class="quick-filters-bar card" :class="{ 'is-mobile': isMobile, 'filters-open': filtersOpen }">
    <div v-if="isMobile" class="mobile-filter-summary">
      <span class="mobile-filter-count" data-testid="mobile-filter-count">{{ mobileCountLabel }}</span>
      <button
        type="button"
        class="mobile-filters-toggle"
        :aria-expanded="filtersOpen"
        aria-controls="quick-filters-settings"
        @click="filtersOpen = !filtersOpen"
      >
        <AppIcon name="list" :size="16" /> Фильтры
        <AppIcon :name="filtersOpen ? 'chevronUp' : 'chevronDown'" :size="14" />
      </button>
    </div>

    <div v-show="!isMobile || filtersOpen" id="quick-filters-settings" class="filters-row">
      <div class="filter-group" role="group" aria-label="Быстрые фильтры">
        <button
          v-for="item in items"
          :key="item.id"
          type="button"
          class="filter-btn"
          :class="{ active: isActive(item) }"
          :aria-pressed="isActive(item)"
          :data-testid="`quick-filter-${item.id}`"
          @click="pick(item)"
        >
          <span>{{ item.label }}</span>
          <span v-if="item.count !== undefined && item.count !== null" class="filter-count">{{ item.count }}</span>
        </button>
        <button
          v-if="modelValue"
          type="button"
          class="filter-btn reset-btn"
          data-testid="quick-filter-reset"
          @click="emit('update:modelValue', '')"
        >
          Сбросить
        </button>
      </div>

      <label v-if="showSearch" class="quick-search">
        <AppIcon name="search" :size="16" />
        <input
          :value="search"
          type="search"
          aria-label="Поиск по реестру"
          placeholder="Поиск…"
          @input="emit('update:search', $event.target.value)"
        />
      </label>

      <span v-if="summary" class="filters-summary">{{ summary }}</span>
    </div>
  </div>
</template>

<style scoped>
.quick-filters-bar { display: flex; flex-direction: column; gap: 6px; padding: 8px 10px; margin-bottom: 12px; }
.filters-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; width: 100%; min-width: 0; }
/* Группа фильтров — общий вид эталона линейки (todo-planner QuickFiltersBar.vue:203) */
.filter-group {
  display: flex; gap: 2px; padding: 2px; border-radius: 8px;
  background: #eef1f7; flex-wrap: wrap;
}
.filter-btn {
  display: inline-flex; align-items: center; gap: 5px;
  border: none; background: transparent; padding: 5px 10px; border-radius: var(--radius-sm);
  font-size: 12.5px; color: var(--color-text-muted); cursor: pointer; white-space: nowrap;
}
.filter-btn:hover { color: var(--color-text); }
.filter-btn.active {
  background: var(--color-surface); color: var(--color-text);
  font-weight: 600; box-shadow: var(--shadow-1);
}
.filter-count {
  min-width: 18px; padding: 0 5px; border-radius: 10px;
  background: var(--color-bg); color: var(--color-text-muted);
  font-size: 11px; font-weight: 600; text-align: center;
}
.filter-btn.active .filter-count { background: var(--color-primary); color: #fff; }
.reset-btn { color: var(--color-danger); }
.quick-search {
  display: inline-flex; align-items: center; gap: 7px;
  border: 1px solid var(--color-border); border-radius: var(--radius-md);
  background: var(--color-surface); padding: 6px 10px;
  min-width: 210px; color: var(--color-text-muted);
}
.quick-search input {
  border: none; outline: none; min-width: 0; width: 100%;
  background: transparent; font-size: 13px; color: var(--color-text);
}
.filters-summary { margin-left: auto; font-size: 12px; color: var(--color-text-muted); white-space: nowrap; }

/* Тёмная тема: светлый литерал #eef1f7 заменяем на тёмную поверхность */
html[data-theme='dark'] .filter-group { background: #1f2734; }
html[data-theme='dark'] .filter-btn.active { background: #2b3543; }

/* Свёрнутая панель на телефоне: счётчик + кнопка «Фильтры» */
.mobile-filter-summary { display: none; }

@media (max-width: 768px) {
  .quick-search { order: -1; width: 100%; min-width: 100%; min-height: 44px; box-sizing: border-box; }
  .quick-search input { font-size: 16px; }
  .filter-btn { min-height: 36px; padding-inline: 9px; font-size: 13px; }
  .filters-summary { margin-left: 0; }
  .mobile-filter-summary {
    display: flex; align-items: center; justify-content: space-between;
    gap: 8px; min-height: 44px; width: 100%;
  }
  .mobile-filter-count {
    min-width: 0; font-size: 14px; font-weight: 600; color: var(--color-text-muted); white-space: nowrap;
  }
  .mobile-filters-toggle {
    min-height: 44px; padding: 0 12px;
    border: 1px solid var(--color-border); border-radius: 10px;
    background: var(--color-surface); color: var(--color-text);
    display: inline-flex; align-items: center; gap: 7px;
    font-size: 15px; font-weight: 600; cursor: pointer;
  }
  .mobile-filters-toggle:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
}
</style>
