<script setup>
/** Реестр демо-стендов продуктовой линейки: кто, что и до какого времени забронировано.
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
import { formatDate } from '../utils/formatters'

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
const router = useRouter()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const status = ref('')
const facets = ref({ status: [] })
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)
// массовые операции: подтверждение удаления и признак занятости
const bulkDeleteOpen = ref(false)
const bulkBusy = ref(false)

/** Право на запись в реестры — от него зависят чекбоксы и панель операций. */
const canManage = computed(() => auth.can('registries.manage'))

/** Поля карточки стенда. */
const FIELDS = [
  { key: 'product', label: 'Продукт', type: 'text', required: true },
  { key: 'status', label: 'Статус', type: 'text' },
  { key: 'contact', label: 'Контакт', type: 'text' },
  { key: 'reservedUntil', label: 'Занят до', type: 'date' },
  { key: 'url', label: 'Ссылка на стенд', type: 'link' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// выделение записей текущей страницы
const selection = useRegistrySelection()

// сортировка и постраничная выдача — на сервере; счётчики статусов приходят в ответе
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.stands(params)
    facets.value = data?.facets || { status: [] }
    selection.setPage((data?.items || []).map((item) => item.id))
    return data
  },
  sortKey: 'product',
  buildParams: (state) => ({
    q: q.value || undefined,
    status: status.value || undefined,
    ...state,
  }),
})

/** Первая загрузка раздела: вместо таблицы — скелетон. */
const firstLoad = computed(() => table.loading && !table.items.length)

/** Быстрые фильтры: статусы стендов (счётчики с сервера). */
const quickItems = computed(() => facets.value.status.map((f) => ({
  id: `status:${f.value}`, label: f.value, count: f.count, group: 'status',
})))

const activeQuick = computed(() => (status.value ? `status:${status.value}` : ''))

/** Общее число записей реестра — для строки «Показано X из Y». */
const facetsTotal = computed(() => facets.value.status.reduce((sum, f) => sum + f.count, 0))

/** Допустимые статусы для массовой смены — из счётчиков ответа списка. */
const statusOptions = computed(() => facets.value.status.map((f) => f.value))

/** Фильтры выгрузки — те же, что и в таблице. */
const exportParams = computed(() => ({
  q: q.value || undefined,
  status: status.value || undefined,
}))
/** Выгрузка всего отфильтрованного списка. */
const exportCsvUrl = computed(() => repo.registryExportUrl('stands', {
  ...exportParams.value, format: 'csv',
}))
const exportXlsxUrl = computed(() => repo.registryExportUrl('stands', {
  ...exportParams.value, format: 'xlsx',
}))
/** Выгрузка только выбранных записей. */
const bulkCsvUrl = computed(() => repo.registryExportUrl('stands', {
  ...exportParams.value, format: 'csv', ids: selection.selectedIds.join(','),
}))
const bulkXlsxUrl = computed(() => repo.registryExportUrl('stands', {
  ...exportParams.value, format: 'xlsx', ids: selection.selectedIds.join(','),
}))

/**
 * Печать отфильтрованного списка (релиз 1.6.1): печатный лист открывается в
 * новой вкладке. Фильтры и сортировка — те же, что в таблице.
 */
function printList() {
  const href = router.resolve({
    name: 'print-registry',
    params: { name: 'stands' },
    query: {
      q: q.value || undefined,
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
    status.value = ''
    return
  }
  const value = String(id).split(':').slice(1).join(':')
  status.value = status.value === value ? '' : value
}

watch([q, status], () => {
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
  const product = deleteTarget.value.product
  deleteTarget.value = null
  try {
    await repo.deleteStand(id)
    await table.reload()
    toast.push(`Стенд «${product}» удалён из реестра`)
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
    const result = await repo.bulkRegistry('stands', {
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
    const result = await repo.bulkRegistry('stands', {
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
      <h2>Демо-стенды</h2>
      <div class="view-subtitle">Стенды продуктовой линейки: статус, ответственный и срок брони</div>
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
    registry="stands"
    :selected-ids="selection.selectedIds"
    @delete="askBulkDelete"
    @status="applyBulkStatus"
    @clear="selection.reset"
  />

  <div v-if="firstLoad" class="card" style="padding: 0">
    <SkeletonTable :rows="6" :cols="6" label="Загрузка реестра демо-стендов" />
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
            label="Продукт"
            :active="table.sortBy === 'product'"
            :dir="table.sortDir"
            @sort="table.toggleSort('product')"
          />
          <SortTh
            label="Статус"
            :active="table.sortBy === 'status'"
            :dir="table.sortDir"
            @sort="table.toggleSort('status')"
          />
          <th>Контакт</th>
          <SortTh
            label="Занят до"
            :active="table.sortBy === 'reservedUntil'"
            :dir="table.sortDir"
            @sort="table.toggleSort('reservedUntil')"
          />
          <th>Ссылка</th>
          <th v-if="canManage" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in table.items" :key="s.id" class="row-click" @click="openCard(s)">
          <td v-if="canManage" class="pick-cell" @click.stop>
            <input
              type="checkbox"
              :checked="selection.isSelected(s.id)"
              :aria-label="`Выбрать стенд «${s.product}»`"
              @change="selection.toggle(s.id)"
              @click.stop
            >
          </td>
          <td style="font-weight: 600">{{ s.product }}</td>
          <td><span class="tag">{{ s.status || '—' }}</span></td>
          <td>{{ s.contact || '—' }}</td>
          <td style="white-space: nowrap">{{ s.reservedUntil ? formatDate(s.reservedUntil) : '—' }}</td>
          <td>
            <a
              v-if="s.url"
              :href="s.url"
              class="ext-link"
              target="_blank"
              rel="noopener noreferrer"
              @click.stop
            >
              {{ s.url }} <AppIcon name="external" :size="12" />
            </a>
            <span v-else class="muted">—</span>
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
    <EmptyState v-if="table.isEmpty" icon="monitor" title="Ничего не найдено" hint="Измените фильтры" />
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
    label="Стендов"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <RegistryCardModal
    v-if="cardOpen"
    entity="stand"
    :fields="FIELDS"
    :values="cardItem"
    :initial-mode="cardMode"
    :can-manage="canManage"
    :title="cardMode === 'create' ? 'Новый демо-стенд' : (cardItem ? cardItem.product : '')"
    create-message="Стенд добавлен"
    update-message="Стенд обновлён"
    @close="closeCard"
    @saved="table.reload()"
    @delete="askDelete(cardItem)"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить стенд?"
    :message="`Стенд «${deleteTarget.product}» будет удалён из реестра демо-стендов.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />

  <ConfirmModal
    v-if="bulkDeleteOpen"
    title="Удалить выбранные записи?"
    :message="`Будет удалено стендов: ${selection.count}. Действие необратимо.`"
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
/* Ссылка на стенд */
.ext-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary-dark);
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
/* Колонка с чекбоксами выделения */
.pick-cell {
  width: 36px;
  text-align: center;
}
</style>
