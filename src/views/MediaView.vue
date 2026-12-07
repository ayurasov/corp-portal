<script setup>
/** Реестр контроля СМИ: упоминания компании в публикациях.
 * Фильтры по датам публикации, сортировка и постраничная выдача — на сервере.
 * Релиз 1.6.0: выделение записей, выгрузка в CSV/XLSX и массовые операции. */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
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
const from = ref('')
const to = ref('')
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)
// массовые операции: подтверждение удаления и признак занятости
const bulkDeleteOpen = ref(false)
const bulkBusy = ref(false)

/** Право на запись в реестры — от него зависят чекбоксы и панель операций. */
const canManage = computed(() => auth.can('registries.manage'))

/** Поля карточки публикации. */
const FIELDS = [
  { key: 'publishedAt', label: 'Дата публикации', type: 'date' },
  { key: 'source', label: 'Источник', type: 'text' },
  { key: 'title', label: 'Заголовок', type: 'text', required: true },
  { key: 'url', label: 'Ссылка на публикацию', type: 'link' },
  { key: 'comment', label: 'Комментарий', type: 'textarea' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// выделение записей текущей страницы
const selection = useRegistrySelection()

// сортировка и постраничная выдача — на сервере; по умолчанию — свежие публикации
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.media(params)
    selection.setPage((data?.items || []).map((item) => item.id))
    return data
  },
  sortKey: 'publishedAt',
  sortDir: 'desc',
  buildParams: (state) => ({
    q: q.value || undefined,
    from: from.value || undefined,
    to: to.value || undefined,
    ...state,
  }),
})

/** Первая загрузка раздела: вместо таблицы — скелетон. */
const firstLoad = computed(() => table.loading && !table.items.length)

/** Фильтры выгрузки — те же, что и в таблице. */
const exportParams = computed(() => ({
  q: q.value || undefined,
  from: from.value || undefined,
  to: to.value || undefined,
}))
/** Выгрузка всего отфильтрованного списка. */
const exportCsvUrl = computed(() => repo.registryExportUrl('media', {
  ...exportParams.value, format: 'csv',
}))
const exportXlsxUrl = computed(() => repo.registryExportUrl('media', {
  ...exportParams.value, format: 'xlsx',
}))
/** Выгрузка только выбранных записей. */
const bulkCsvUrl = computed(() => repo.registryExportUrl('media', {
  ...exportParams.value, format: 'csv', ids: selection.selectedIds.join(','),
}))
const bulkXlsxUrl = computed(() => repo.registryExportUrl('media', {
  ...exportParams.value, format: 'xlsx', ids: selection.selectedIds.join(','),
}))

/**
 * Печать отфильтрованного списка (релиз 1.6.1): печатный лист открывается в
 * новой вкладке. Фильтры и сортировка — те же, что в таблице.
 */
function printList() {
  const href = router.resolve({
    name: 'print-registry',
    params: { name: 'media' },
    query: {
      q: q.value || undefined,
      from: from.value || undefined,
      to: to.value || undefined,
      sort: table.sortBy,
      dir: table.sortDir,
      autoprint: '1',
    },
  }).href
  window.open(href, '_blank', 'noopener')
}

watch([q, from, to], () => {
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
  const title = deleteTarget.value.title
  deleteTarget.value = null
  try {
    await repo.deleteMedia(id)
    await table.reload()
    toast.push(`«${title}» удалён из реестра СМИ`)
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
    const result = await repo.bulkRegistry('media', {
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
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Контроль СМИ</h2>
      <div class="view-subtitle">Упоминания компании в публикациях: источник, дата и ссылка</div>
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

  <div class="toolbar">
    <div style="position: relative">
      <AppIcon
        name="search"
        :size="14"
        style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none"
      />
      <input
        v-model="q"
        class="input"
        style="min-width: 240px; padding-left: 30px"
        type="search"
        placeholder="Поиск по заголовку, источнику…"
      >
    </div>
    <label class="date-filter">
      <span>С</span>
      <input v-model="from" class="input" type="date" aria-label="Публикации с даты">
    </label>
    <label class="date-filter">
      <span>По</span>
      <input v-model="to" class="input" type="date" aria-label="Публикации по дату">
    </label>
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
    :busy="bulkBusy"
    registry="media"
    :selected-ids="selection.selectedIds"
    @delete="askBulkDelete"
    @clear="selection.reset"
  />

  <div v-if="firstLoad" class="card" style="padding: 0">
    <SkeletonTable :rows="6" :cols="5" label="Загрузка реестра контроля СМИ" />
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
            label="Дата"
            :active="table.sortBy === 'publishedAt'"
            :dir="table.sortDir"
            @sort="table.toggleSort('publishedAt')"
          />
          <th>Источник</th>
          <SortTh
            label="Заголовок"
            :active="table.sortBy === 'title'"
            :dir="table.sortDir"
            @sort="table.toggleSort('title')"
          />
          <th>Комментарий</th>
          <th v-if="canManage" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="m in table.items" :key="m.id" class="row-click" @click="openCard(m)">
          <td v-if="canManage" class="pick-cell" @click.stop>
            <input
              type="checkbox"
              :checked="selection.isSelected(m.id)"
              :aria-label="`Выбрать публикацию «${m.title || m.url}»`"
              @change="selection.toggle(m.id)"
              @click.stop
            >
          </td>
          <td style="white-space: nowrap">{{ formatDate(m.publishedAt) }}</td>
          <td>{{ m.source || '—' }}</td>
          <td>
            <a
              v-if="m.url"
              :href="m.url"
              class="ext-link"
              target="_blank"
              rel="noopener noreferrer"
              @click.stop
            >
              {{ m.title || m.url }} <AppIcon name="external" :size="12" />
            </a>
            <span v-else>{{ m.title || '—' }}</span>
          </td>
          <td class="muted">{{ m.comment || '—' }}</td>
          <td v-if="canManage" style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="Изменить" @click.stop="openCard(m, 'edit')">
              <AppIcon name="edit" :size="13" />
            </button>
            <button class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="askDelete(m)">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="megaphone" title="Ничего не найдено" hint="Измените условия поиска" />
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
    label="Публикаций"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <RegistryCardModal
    v-if="cardOpen"
    entity="media"
    :fields="FIELDS"
    :values="cardItem"
    :initial-mode="cardMode"
    :can-manage="canManage"
    :title="cardMode === 'create' ? 'Новая публикация' : (cardItem ? cardItem.title : '')"
    create-message="Публикация добавлена"
    update-message="Публикация обновлена"
    @close="closeCard"
    @saved="table.reload()"
    @delete="askDelete(cardItem)"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить публикацию?"
    :message="`«${deleteTarget.title}» будет удалена из реестра контроля СМИ.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />

  <ConfirmModal
    v-if="bulkDeleteOpen"
    title="Удалить выбранные записи?"
    :message="`Будет удалено публикаций: ${selection.count}. Действие необратимо.`"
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
/* Фильтр по датам публикации */
.date-filter {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.date-filter .input { min-width: 150px; }
/* Заголовок публикации — внешняя ссылка */
.ext-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary-dark);
  max-width: 420px;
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
