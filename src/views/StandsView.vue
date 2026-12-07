<script setup>
/** Реестр демо-стендов продуктовой линейки: кто, что и до какого времени забронировано. */
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import QuickFiltersBar from '../components/common/QuickFiltersBar.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import RegistryCardModal from '../components/common/RegistryCardModal.vue'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'
import { repo } from '../repositories'
import { useRegistryTable } from '../composables/useRegistryTable'
import { formatDate } from '../utils/formatters'

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const status = ref('')
const facets = ref({ status: [] })
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)

/** Поля карточки стенда. */
const FIELDS = [
  { key: 'product', label: 'Продукт', type: 'text', required: true },
  { key: 'status', label: 'Статус', type: 'text' },
  { key: 'contact', label: 'Контакт', type: 'text' },
  { key: 'reservedUntil', label: 'Занят до', type: 'date' },
  { key: 'url', label: 'Ссылка на стенд', type: 'link' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// сортировка и постраничная выдача — на сервере; счётчики статусов приходят в ответе
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.stands(params)
    facets.value = data?.facets || { status: [] }
    return data
  },
  sortKey: 'product',
  buildParams: (state) => ({
    q: q.value || undefined,
    status: status.value || undefined,
    ...state,
  }),
})

/** Быстрые фильтры: статусы стендов (счётчики с сервера). */
const quickItems = computed(() => facets.value.status.map((f) => ({
  id: `status:${f.value}`, label: f.value, count: f.count, group: 'status',
})))

const activeQuick = computed(() => (status.value ? `status:${status.value}` : ''))

/** Общее число записей реестра — для строки «Показано X из Y». */
const facetsTotal = computed(() => facets.value.status.reduce((sum, f) => sum + f.count, 0))

function onQuickPick(id) {
  if (!id) {
    status.value = ''
    return
  }
  const value = String(id).split(':').slice(1).join(':')
  status.value = status.value === value ? '' : value
}

watch([q, status], () => {
  table.page = 1
  table.load()
})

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
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Демо-стенды</h2>
      <div class="view-subtitle">Стенды продуктовой линейки: статус, ответственный и срок брони</div>
    </div>
    <button
      v-if="auth.can('registries.manage')"
      class="btn btn-primary"
      type="button"
      @click="openCard(null, 'create')"
    >
      <AppIcon name="plus" :size="14" /> Добавить
    </button>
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
    <span v-if="table.loading" class="muted" style="font-size: 12.5px">Загрузка…</span>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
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
          <th v-if="auth.can('registries.manage')" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in table.items" :key="s.id" class="row-click" @click="openCard(s)">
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
          <td v-if="auth.can('registries.manage')" style="white-space: nowrap; text-align: right">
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
    :can-manage="auth.can('registries.manage')"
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
</template>

<style scoped>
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
</style>
