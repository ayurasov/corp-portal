<script setup>
/** Реестр совместимого программного обеспечения: быстрые фильтры по категориям
 * и статусам со счётчиками с сервера, сортировка и постраничная выдача — на сервере. */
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

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const category = ref('')
const status = ref('')
const facets = ref({ category: [], status: [] })
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)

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

// сортировка и постраничная выдача — на сервере; счётчики фильтров приходят в ответе
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.software(params)
    facets.value = data?.facets || { category: [], status: [] }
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
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Программное обеспечение</h2>
      <div class="view-subtitle">Каталог совместимого ПО: категории, статусы и ссылки на продукты</div>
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
    <select v-model="category" class="select">
      <option value="">Все категории</option>
      <option v-for="f in facets.category" :key="f.value" :value="f.value">{{ f.value }} ({{ f.count }})</option>
    </select>
    <select v-model="status" class="select">
      <option value="">Любой статус</option>
      <option v-for="f in facets.status" :key="f.value" :value="f.value">{{ f.value }} ({{ f.count }})</option>
    </select>
    <span v-if="table.loading" class="muted" style="font-size: 12.5px">Загрузка…</span>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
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
          <th v-if="auth.can('registries.manage')" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in table.items" :key="s.id" class="row-click" @click="openCard(s)">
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
    <EmptyState v-if="table.isEmpty" icon="package" title="Ничего не найдено" hint="Измените фильтры" />
  </div>

  <TablePagination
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
    :can-manage="auth.can('registries.manage')"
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
</template>

<style scoped>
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
</style>
