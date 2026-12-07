<script setup>
/** Реестр совместимого программного обеспечения: быстрые фильтры по категориям
 * и статусам со счётчиками с сервера, сортировка и постраничная выдача — на сервере.
 * Релиз 1.6.0: выделение записей, выгрузка в CSV/XLSX и массовые операции. */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import QuickFiltersBar from '../components/common/QuickFiltersBar.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import RegistryCardModal from '../components/common/RegistryCardModal.vue'
import RegistryBulkBar from '../components/common/RegistryBulkBar.vue'
import SkeletonTable from '../components/common/SkeletonTable.vue'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'
import { repo } from '../repositories'
import { useRegistryTable } from '../composables/useRegistryTable'
import { useRegistrySelection } from '../composables/useRegistrySelection'

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
const router = useRouter()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const category = ref('')
const status = ref('')
const facets = ref({ category: [], status: [] })
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)
// массовые операции: подтверждение удаления и признак занятости
const bulkDeleteOpen = ref(false)
const bulkBusy = ref(false)

/** Право на запись в реестры — от него зависят чекбоксы и панель операций. */
const canManage = computed(() => auth.can('registries.manage'))

/** Поля карточки программного обеспечения. */
const FIELDS = [
  { key: 'name', label: 'Название', type: 'text', required: true },
  { key: 'title', label: 'Полное наименование', type: 'text' },
  { key: 'category', label: 'Категория', type: 'text' },
  { key: 'status', label: 'Статус', type: 'text' },
  { key: 'technology', label: 'Технология', type: 'text' },
  { key: 'variant', label: 'Вариант', type: 'text' },
  { key: 'version', label: 'Версия', type: 'text' },
  { key: 'links', label: 'Ссылки', type: 'links', placeholder: 'https://…, https://…' },
  { key: 'notes', label: 'Примечания', type: 'textarea' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// выделение записей текущей страницы
const selection = useRegistrySelection()

// сортировка и постраничная выдача — на сервере; счётчики фильтров приходят в ответе
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.software(params)
    facets.value = data?.facets || { category: [], status: [] }
    selection.setPage((data?.items || []).map((item) => item.id))
    return data
  },
  sortKey: 'name',
  buildParams: (state) => ({
    q: q.value || undefined,
    category: category.value || undefined,
    status: status.value || undefined,
    ...state,
  }),
})

/** Первая загрузка раздела: вместо таблицы — скелетон. */
const firstLoad = computed(() => table.loading && !table.items.length)

/** Быстрые фильтры: категории и статусы (счётчики с сервера). */
const quickItems = computed(() => [
  ...facets.value.category.map((f) => ({
    id: `category:${f.value}`, label: f.value, count: f.count, group: 'category',
  })),
  ...facets.value.status.map((f) => ({
    id: `status:${f.value}`, label: f.value, count: f.count, group: 'status',
  })),
])

const activeQuick = computed(() => {
  if (category.value) return `category:${category.value}`
  if (status.value) return `status:${status.value}`
  return ''
})

/** Общее число записей реестра — для строки «Показано X из Y». */
const facetsTotal = computed(() => facets.value.category
  .reduce((sum, f) => sum + f.count, 0))

/** Допустимые статусы для массовой смены — из счётчиков ответа списка. */
const statusOptions = computed(() => facets.value.status.map((f) => f.value))

/** Фильтры выгрузки — те же, что и в таблице. */
const exportParams = computed(() => ({
  q: q.value || undefined,
  category: category.value || undefined,
  status: status.value || undefined,
}))
/** Выгрузка всего отфильтрованного списка. */
const exportCsvUrl = computed(() => repo.registryExportUrl('software', {
  ...exportParams.value, format: 'csv',
}))
const exportXlsxUrl = computed(() => repo.registryExportUrl('software', {
  ...exportParams.value, format: 'xlsx',
}))
/** Выгрузка только выбранных записей. */
const bulkCsvUrl = computed(() => repo.registryExportUrl('software', {
  ...exportParams.value, format: 'csv', ids: selection.selectedIds.join(','),
}))
const bulkXlsxUrl = computed(() => repo.registryExportUrl('software', {
  ...exportParams.value, format: 'xlsx', ids: selection.selectedIds.join(','),
}))

/**
 * Печать отфильтрованного списка (релиз 1.6.1): печатный лист открывается в
 * новой вкладке. Фильтры и сортировка — те же, что в таблице.
 */
function printList() {
  const href = router.resolve({
    name: 'print-registry',
    params: { name: 'software' },
    query: {
      q: q.value || undefined,
      category: category.value || undefined,
      status: status.value || undefined,
      sort: table.sortBy,
      dir: table.sortDir,
      autoprint: '1',
    },
  }).href
  window.open(href, '_blank', 'noopener')
}

function onQuickPick(id) {
  if (!id) {
    category.value = ''
    status.value = ''
    return
  }
  const [group, ...rest] = String(id).split(':')
  const value = rest.join(':')
  if (group === 'category') {
    category.value = category.value === value ? '' : value
    status.value = ''
  } else {
    status.value = status.value === value ? '' : value
    category.value = ''
  }
}

/** Ссылки записи: строка со ссылками через запятую или готовый массив. */
function linksOf(item) {
  const raw = item.links
  if (!raw) return []
  const list = Array.isArray(raw) ? raw : String(raw).split(',')
  return list.map((link) => String(link).trim()).filter(Boolean)
}

watch([q, category, status], () => {
  selection.reset()
  table.page = 1
  table.load()
})

// смена страницы сбрасывает выделение: выбранное относится к прежней странице
watch(() => table.page, () => selection.reset())

function openCard(item, mode = 'view') {
  cardItem.value = item
  cardMode.value = mode
  cardOpen.value = true
}

function closeCard() {
  cardOpen.value = false
  cardItem.value = null
}

function askDelete(item) {
  deleteTarget.value = item
  closeCard()
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  const name = deleteTarget.value.name
  deleteTarget.value = null
  try {
    await repo.deleteSoftware(id)
    await table.reload()
    toast.push(`«${name}» удалён из реестра`)
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}

/** Массовое удаление: подтверждение с количеством записей. */
function askBulkDelete() {
  bulkDeleteOpen.value = true
}

async function confirmBulkDelete() {
  bulkDeleteOpen.value = false
  bulkBusy.value = true
  try {
    const result = await repo.bulkRegistry('software', {
      ids: selection.selectedIds, action: 'delete',
    })
    toast.push(`Удалено записей: ${result?.deleted ?? 0}`)
    selection.reset()
    await table.reload()
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить записи', 'error')
  } finally {
    bulkBusy.value = false
  }
}

/** Массовая смена статуса выбранных записей. */
async function applyBulkStatus(value) {
  bulkBusy.value = true
  try {
    const result = await repo.bulkRegistry('software', {
      ids: selection.selectedIds, action: 'status', value,
    })
    toast.push(`Статус изменён у записей: ${result?.updated ?? 0}`)
    selection.reset()
    await table.reload()
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сменить статус', 'error')
  } finally {
    bulkBusy.value = false
  }
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Программное обеспечение</h2>
      <div class="view-subtitle">Каталог совместимого ПО: категории, статусы и ссылки на продукты</div>
    </div>
    <div class="view-actions">
      <button
        class="btn"
        type="button"
        title="Напечатать отфильтрованный список реестра"
        @click="printList"
      >
        Печать списка
      </button>
      <button
        v-if="canManage"
        class="btn btn-primary"
        type="button"
        @click="openCard(null, 'create')"
      >
        <AppIcon name="plus" :size="14" /> Добавить
      </button>
    </div>
  </div>

  <QuickFiltersBar
    :items="quickItems"
    :model-value="activeQuick"
    :search="q"
    :total-count="facetsTotal"
    :filtered-count="table.total"
    @update:model-value="onQuickPick"
    @update:search="q = $event"
  />

  <div class="toolbar">
    <select v-model="category" class="select">
      <option value="">Все категории</option>
      <option v-for="f in facets.category" :key="f.value" :value="f.value">{{ f.value }} ({{ f.count }})</option>
    </select>
    <select v-model="status" class="select">
      <option value="">Любой статус</option>
      <option v-for="f in facets.status" :key="f.value" :value="f.value">{{ f.value }} ({{ f.count }})</option>
    </select>
    <a
      class="btn"
      :href="exportCsvUrl"
      target="_blank"
      rel="noopener"
      title="Выгрузить отфильтрованный список в CSV"
    >
      <AppIcon name="download" :size="14" /> CSV
    </a>
    <a
      class="btn"
      :href="exportXlsxUrl"
      target="_blank"
      rel="noopener"
      title="Выгрузить отфильтрованный список в XLSX"
    >
      <AppIcon name="download" :size="14" /> XLSX
    </a>
    <span v-if="table.loading && !firstLoad" class="muted" style="font-size: 12.5px">Загрузка…</span>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
  </div>

  <RegistryBulkBar
    v-if="canManage && selection.count"
    :count="selection.count"
    :csv-url="bulkCsvUrl"
    :xlsx-url="bulkXlsxUrl"
    :statuses="statusOptions"
    :busy="bulkBusy"
    registry="software"
    :selected-ids="selection.selectedIds"
    @delete="askBulkDelete"
    @status="applyBulkStatus"
    @clear="selection.reset"
  />

  <div v-if="firstLoad" class="card" style="padding: 0">
    <SkeletonTable :rows="6" :cols="6" label="Загрузка реестра программного обеспечения" />
  </div>
  <div v-else class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <th v-if="canManage" class="pick-cell">
            <input
              type="checkbox"
              :checked="selection.allSelected"
              :indeterminate.prop="selection.someSelected"
              aria-label="Выбрать все записи на странице"
              @change="selection.toggleAll"
            >
          </th>
          <SortTh
            label="Название"
            :active="table.sortBy === 'name'"
            :dir="table.sortDir"
            @sort="table.toggleSort('name')"
          />
          <SortTh
            label="Категория"
            :active="table.sortBy === 'category'"
            :dir="table.sortDir"
            @sort="table.toggleSort('category')"
          />
          <SortTh
            label="Статус"
            :active="table.sortBy === 'status'"
            :dir="table.sortDir"
            @sort="table.toggleSort('status')"
          />
          <th>Технология</th>
          <th>Ссылки</th>
          <th v-if="canManage" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in table.items" :key="s.id" class="row-click" @click="openCard(s)">
          <td v-if="canManage" class="pick-cell" @click.stop>
            <input
              type="checkbox"
              :checked="selection.isSelected(s.id)"
              :aria-label="`Выбрать запись «${s.name}»`"
              @change="selection.toggle(s.id)"
              @click.stop
            >
          </td>
          <td style="font-weight: 600">{{ s.name }}</td>
          <td><span class="tag">{{ s.category || '—' }}</span></td>
          <td>{{ s.status || '—' }}</td>
          <td class="muted">{{ s.technology || '—' }}</td>
          <td>
            <a
              v-for="(link, index) in linksOf(s)"
              :key="index"
              :href="link"
              class="ext-link"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ link }} <AppIcon name="external" :size="12" />
            </a>
            <span v-if="!linksOf(s).length" class="muted">—</span>
          </td>
          <td v-if="canManage" style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="Изменить" @click.stop="openCard(s, 'edit')">
              <AppIcon name="edit" :size="13" />
            </button>
            <button class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="askDelete(s)">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="package" title="Ничего не найдено" hint="Измените фильтры" />
  </div>

  <TablePagination
    v-if="!firstLoad"
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Записей"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <RegistryCardModal
    v-if="cardOpen"
    entity="software"
    :fields="FIELDS"
    :values="cardItem"
    :initial-mode="cardMode"
    :can-manage="canManage"
    :title="cardMode === 'create' ? 'Новая запись ПО' : (cardItem ? cardItem.name : '')"
    create-message="Запись ПО добавлена"
    update-message="Запись ПО обновлена"
    @close="closeCard"
    @saved="table.reload()"
    @delete="askDelete(cardItem)"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить запись ПО?"
    :message="`«${deleteTarget.name}» будет удалена из реестра программного обеспечения.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />

  <ConfirmModal
    v-if="bulkDeleteOpen"
    title="Удалить выбранные записи?"
    :message="`Будет удалено записей: ${selection.count}. Действие необратимо.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmBulkDelete"
    @cancel="bulkDeleteOpen = false"
  />
</template>

<style scoped>
/* Кнопки действий в шапке раздела */
.view-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
/* Внешняя ссылка в таблице: каждая ссылка — отдельным элементом */
.ext-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary-dark);
  margin-right: 8px;
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: bottom;
}
/* Колонка с чекбоксами выделения */
.pick-cell {
  width: 36px;
  text-align: center;
}
</style>
