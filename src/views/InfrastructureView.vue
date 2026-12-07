<script setup>
/** Реестр серверной инфраструктуры: адреса, назначение и характеристики серверов.
 * Раздел открыт только с полномочием infra.view (проверка — в маршрутизаторе). */
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import RegistryCardModal from '../components/common/RegistryCardModal.vue'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'
import { repo } from '../repositories'
import { useRegistryTable } from '../composables/useRegistryTable'
import { formatInteger } from '../utils/formatters'

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const purpose = ref('')
const platform = ref('')
const facets = ref({ purpose: [], platform: [] })
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)

/** Поля карточки сервера. */
const FIELDS = [
  { key: 'internalIp', label: 'Внутренний адрес', type: 'text', required: true },
  { key: 'externalIp', label: 'Внешний адрес', type: 'text' },
  { key: 'purpose', label: 'Назначение', type: 'text' },
  { key: 'platform', label: 'Платформа', type: 'text' },
  { key: 'cpu', label: 'CPU (ядер)', type: 'number' },
  { key: 'ram', label: 'RAM (ГБ)', type: 'number' },
  { key: 'ssd', label: 'SSD (ГБ)', type: 'number' },
  { key: 'hdd', label: 'HDD (ГБ)', type: 'number' },
  { key: 'raidConfig', label: 'RAID', type: 'text' },
  { key: 'config', label: 'Конфигурация', type: 'textarea' },
  { key: 'vms', label: 'Виртуальные машины', type: 'text' },
  { key: 'project', label: 'Проект', type: 'text' },
  { key: 'comment', label: 'Комментарий', type: 'textarea' },
  { key: 'checkNote', label: 'Отметка о проверке', type: 'text' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// сортировка и постраничная выдача — на сервере; счётчики фильтров приходят в ответе
const table = useRegistryTable({
  fetcher: async (params) => {
    const data = await repo.infrastructure(params)
    facets.value = data?.facets || { purpose: [], platform: [] }
    return data
  },
  sortKey: 'internalIp',
  buildParams: (state) => ({
    q: q.value || undefined,
    purpose: purpose.value || undefined,
    platform: platform.value || undefined,
    ...state,
  }),
})

/** Значения фильтров — из счётчиков, пришедших с сервера. */
const purposeOptions = computed(() => facets.value.purpose)
const platformOptions = computed(() => facets.value.platform)

watch([q, purpose, platform], () => {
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
  const ip = deleteTarget.value.internalIp
  deleteTarget.value = null
  try {
    await repo.deleteInfrastructure(id)
    await table.reload()
    toast.push(`Сервер ${ip} удалён из реестра`)
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Инфраструктура</h2>
      <div class="view-subtitle">Серверы компании: адреса, назначение и конфигурация</div>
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
        placeholder="Поиск по адресу, назначению…"
      >
    </div>
    <select v-model="purpose" class="select">
      <option value="">Все назначения</option>
      <option v-for="f in purposeOptions" :key="f.value" :value="f.value">{{ f.value }} ({{ f.count }})</option>
    </select>
    <select v-model="platform" class="select">
      <option value="">Все платформы</option>
      <option v-for="f in platformOptions" :key="f.value" :value="f.value">{{ f.value }} ({{ f.count }})</option>
    </select>
    <span v-if="table.loading" class="muted" style="font-size: 12.5px">Загрузка…</span>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <SortTh
            label="Внутренний адрес"
            :active="table.sortBy === 'internalIp'"
            :dir="table.sortDir"
            @sort="table.toggleSort('internalIp')"
          />
          <SortTh
            label="Назначение"
            :active="table.sortBy === 'purpose'"
            :dir="table.sortDir"
            @sort="table.toggleSort('purpose')"
          />
          <SortTh
            label="Платформа"
            :active="table.sortBy === 'platform'"
            :dir="table.sortDir"
            @sort="table.toggleSort('platform')"
          />
          <SortTh
            label="CPU"
            :active="table.sortBy === 'cpu'"
            :dir="table.sortDir"
            @sort="table.toggleSort('cpu')"
          />
          <SortTh
            label="RAM"
            :active="table.sortBy === 'ram'"
            :dir="table.sortDir"
            @sort="table.toggleSort('ram')"
          />
          <SortTh
            label="SSD"
            :active="table.sortBy === 'ssd'"
            :dir="table.sortDir"
            @sort="table.toggleSort('ssd')"
          />
          <SortTh
            label="HDD"
            :active="table.sortBy === 'hdd'"
            :dir="table.sortDir"
            @sort="table.toggleSort('hdd')"
          />
          <th>RAID</th>
          <th v-if="auth.can('registries.manage')" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="i in table.items" :key="i.id" class="row-click" @click="openCard(i)">
          <td style="font-weight: 600">{{ i.internalIp }}</td>
          <td>{{ i.purpose || '—' }}</td>
          <td>{{ i.platform || '—' }}</td>
          <td>{{ formatInteger(i.cpu) }}</td>
          <td>{{ formatInteger(i.ram) }}</td>
          <td>{{ formatInteger(i.ssd) }}</td>
          <td>{{ formatInteger(i.hdd) }}</td>
          <td class="muted">{{ i.raidConfig || '—' }}</td>
          <td v-if="auth.can('registries.manage')" style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="Изменить" @click.stop="openCard(i, 'edit')">
              <AppIcon name="edit" :size="13" />
            </button>
            <button class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="askDelete(i)">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="server" title="Ничего не найдено" hint="Измените фильтры" />
  </div>

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Серверов"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <RegistryCardModal
    v-if="cardOpen"
    entity="infrastructure"
    :fields="FIELDS"
    :values="cardItem"
    :initial-mode="cardMode"
    :can-manage="auth.can('registries.manage')"
    :title="cardMode === 'create' ? 'Новый сервер' : (cardItem ? cardItem.internalIp : '')"
    create-message="Сервер добавлен в реестр"
    update-message="Сервер обновлён"
    @close="closeCard"
    @saved="table.reload()"
    @delete="askDelete(cardItem)"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить сервер?"
    :message="`Сервер ${deleteTarget.internalIp} будет удалён из реестра инфраструктуры.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
