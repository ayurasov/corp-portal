<script setup>
/** Реестр контрагентов: поиск, фильтр «только с контактами», карточка записи.
 * Сортировка и постраничная выдача — на сервере. */
import { ref, watch } from 'vue'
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

const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()
// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const hasContacts = ref(false)
// карточка записи: null — окно закрыто; item — открытая запись
const cardItem = ref(null)
const cardMode = ref('view')
const cardOpen = ref(false)
const deleteTarget = ref(null)

/** Поля карточки контрагента. */
const FIELDS = [
  { key: 'name', label: 'Название', type: 'text', required: true },
  { key: 'contactPerson', label: 'Контактное лицо', type: 'text' },
  { key: 'phone', label: 'Телефон', type: 'tel' },
  { key: 'email', label: 'Электронная почта', type: 'email' },
  { key: 'createdAt', label: 'Добавлено в реестр', type: 'date', viewOnly: true },
]

// сортировка и постраничная выдача — на сервере
const table = useRegistryTable({
  fetcher: (params) => repo.counterparties(params),
  sortKey: 'name',
  buildParams: (state) => ({
    q: q.value || undefined,
    hasContacts: hasContacts.value ? 1 : undefined,
    ...state,
  }),
})

watch([q, hasContacts], () => {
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
    await repo.deleteCounterparty(id)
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
      <h2>Контрагенты</h2>
      <div class="view-subtitle">База партнёров: контактные лица, телефоны и почта</div>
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
        style="min-width: 260px; padding-left: 30px"
        type="search"
        placeholder="Поиск по названию, контактам…"
      >
    </div>
    <label class="toggle-filter">
      <input v-model="hasContacts" type="checkbox">
      Только с контактами
    </label>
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
            label="Контактное лицо"
            :active="table.sortBy === 'contactPerson'"
            :dir="table.sortDir"
            @sort="table.toggleSort('contactPerson')"
          />
          <th>Телефон</th>
          <th>Электронная почта</th>
          <th v-if="auth.can('registries.manage')" style="width: 88px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="c in table.items" :key="c.id" class="row-click" @click="openCard(c)">
          <td style="font-weight: 600">{{ c.name }}</td>
          <td>{{ c.contactPerson || '—' }}</td>
          <td>{{ c.phone || '—' }}</td>
          <td>{{ c.email || '—' }}</td>
          <td v-if="auth.can('registries.manage')" style="white-space: nowrap; text-align: right">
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
    :can-manage="auth.can('registries.manage')"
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
</template>

<style scoped>
/* Тумблер «Только с контактами» */
.toggle-filter {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--color-text-muted);
  cursor: pointer;
}
</style>
