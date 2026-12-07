<script setup>
/** Реестр контрагентов: поиск, фильтр «только с контактами», карточка записи.
 * Сортировка и постраничная выдача — на сервере. Релиз 1.6.0: выделение
 * записей, выгрузка в CSV/XLSX и массовые операции. */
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

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
const router = useRouter()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const hasContacts = ref(false)
// карточка записи: null — окно закрыто; item — открытая запись
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)
// массовые операции: подтверждение удаления и признак занятости
const bulkDeleteOpen = ref(false)
const bulkBusy = ref(false)

/** Право на запись в реестры — от него зависят чекбоксы и панель операций. */
const canManage = computed(() => auth.can('registries.manage'))

/** Поля карточки контрагента. */
const FIELDS = [
  { key: 'name', label: 'Название', type: 'text', required: true },
  { key: 'contactPerson', label: 'Контактное лицо', type: 'text' },
  { key: 'phone', label: 'Телефон', type: 'tel' },
  { key: 'email', label: 'Электронная почта', type: 'email' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// выделение записей текущей страницы
const selection = useRegistrySelection()

// сортировка и постраничная выдача — на сервере
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.counterparties(params)
    selection.setPage((data?.items || []).map((item) => item.id))
    return data
  },
  sortKey: 'name',
  buildParams: (state) => ({
    q: q.value || undefined,
    hasContacts: hasContacts.value ? 1 : undefined,
    ...state,
  }),
})

/** Первая загрузка раздела: вместо таблицы — скелетон. */
const firstLoad = computed(() => table.loading && !table.items.length)

/** Фильтры выгрузки — те же, что и в таблице. */
const exportParams = computed(() => ({
  q: q.value || undefined,
  hasContacts: hasContacts.value ? 1 : undefined,
}))
/** Выгрузка всего отфильтрованного списка. */
const exportCsvUrl = computed(() => repo.registryExportUrl('counterparties', {
  ...exportParams.value, format: 'csv',
}))
const exportXlsxUrl = computed(() => repo.registryExportUrl('counterparties', {
  ...exportParams.value, format: 'xlsx',
}))
/** Выгрузка только выбранных записей. */
const bulkCsvUrl = computed(() => repo.registryExportUrl('counterparties', {
  ...exportParams.value, format: 'csv', ids: selection.selectedIds.join(','),
}))
const bulkXlsxUrl = computed(() => repo.registryExportUrl('counterparties', {
  ...exportParams.value, format: 'xlsx', ids: selection.selectedIds.join(','),
}))

/**
 * Печать отфильтрованного списка (релиз 1.6.1): печатный лист открывается в
 * новой вкладке. Фильтры и сортировка — те же, что в таблице.
 */
function printList() {
  const href = router.resolve({
    name: 'print-registry',
    params: { name: 'counterparties' },
    query: {
      q: q.value || undefined,
      hasContacts: hasContacts.value ? 1 : undefined,
      sort: table.sortBy,
      dir: table.sortDir,
      autoprint: '1',
    },
  }).href
  window.open(href, '_blank', 'noopener')
}

watch([q, hasContacts], () => {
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
    await repo.deleteCounterparty(id)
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
    const result = await repo.bulkRegistry('counterparties', {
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
      <h2>Контрагенты</h2>
      <div class="view-subtitle">База партнёров: контактные лица, телефоны и почта</div>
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
        style="min-width: 260px; padding-left: 30px"
        type="search"
        placeholder="Поиск по названию, контактам…"
      >
    </div>
    <label class="toggle-filter">
      <input v-model="hasContacts" type="checkbox">
      Только с контактами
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
    registry="counterparties"
    :selected-ids="selection.selectedIds"
    @delete="askBulkDelete"
    @clear="selection.reset"
  />

  <div v-if="firstLoad" class="card" style="padding: 0">
    <SkeletonTable :rows="6" :cols="5" label="Загрузка реестра контрагентов" />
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
            label="Контактное лицо"
            :active="table.sortBy === 'contactPerson'"
            :dir="table.sortDir"
            @sort="table.toggleSort('contactPerson')"
          />
          <th>Телефон</th>
          <th>Электронная почта</th>
          <th v-if="canManage" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="c in table.items" :key="c.id" class="row-click" @click="openCard(c)">
          <td v-if="canManage" class="pick-cell" @click.stop>
            <input
              type="checkbox"
              :checked="selection.isSelected(c.id)"
              :aria-label="`Выбрать запись «${c.name}»`"
              @change="selection.toggle(c.id)"
              @click.stop
            >
          </td>
          <td style="font-weight: 600">{{ c.name }}</td>
          <td>{{ c.contactPerson || '—' }}</td>
          <td>{{ c.phone || '—' }}</td>
          <td>{{ c.email || '—' }}</td>
          <td v-if="canManage" style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="Изменить" @click.stop="openCard(c, 'edit')">
              <AppIcon name="edit" :size="13" />
            </button>
            <button class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="askDelete(c)">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="briefcase" title="Ничего не найдено" hint="Измените условия поиска" />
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
    label="Контрагентов"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <RegistryCardModal
    v-if="cardOpen"
    entity="counterparty"
    :fields="FIELDS"
    :values="cardItem"
    :initial-mode="cardMode"
    :can-manage="canManage"
    :title="cardMode === 'create' ? 'Новый контрагент' : (cardItem ? cardItem.name : '')"
    create-message="Контрагент добавлен"
    update-message="Контрагент обновлён"
    @close="closeCard"
    @saved="table.reload()"
    @delete="askDelete(cardItem)"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить контрагента?"
    :message="`«${deleteTarget.name}» будет удалён из реестра контрагентов.`"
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
/* Тумблер «Только с контактами» */
.toggle-filter {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--color-text-muted);
  cursor: pointer;
}
/* Колонка с чекбоксами выделения */
.pick-cell {
  width: 36px;
  text-align: center;
}
</style>
