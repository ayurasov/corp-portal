<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { repo } from '../repositories'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import QuickFiltersBar from '../components/common/QuickFiltersBar.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import StatusBadge from '../components/StatusBadge.vue'
import PolicyEditModal from '../components/policies/PolicyEditModal.vue'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'
import { useUiStore } from '../stores/uiStore'
import { useRegistryTable } from '../composables/useRegistryTable'

const portal = usePortalStore()
const ui = useUiStore()
const toast = useToastStore()
const auth = useAuthStore()
const q = ref('')
const actionStatus = ref('')
const docType = ref('')
const facets = ref({ actionStatus: [], docType: [] })

const docTypes = ['Положение', 'Регламент', 'Правило', 'Приказ', 'Процедура', 'Учетная политика']

onMounted(async () => {
  try {
    facets.value = await repo.policyFacets()
  } catch {
    facets.value = { actionStatus: [], docType: [] }
  }
})

/** Быстрые фильтры: статус действия и тип документа (счётчики с сервера). */
const quickItems = computed(() => [
  ...facets.value.actionStatus.map((f) => ({
    id: `status:${f.value}`, label: f.value, count: f.count, group: 'status',
  })),
  ...facets.value.docType.map((f) => ({
    id: `type:${f.value}`, label: f.value, count: f.count, group: 'type',
  })),
])

const activeQuick = computed(() => {
  if (actionStatus.value) return `status:${actionStatus.value}`
  if (docType.value) return `type:${docType.value}`
  return ''
})

/** Общее число записей реестра — для строки «Показано X из Y». */
const facetsTotal = computed(() => facets.value.actionStatus
  .reduce((sum, f) => sum + f.count, 0))

function onQuickPick(id) {
  if (!id) {
    actionStatus.value = ''
    docType.value = ''
    return
  }
  const [group, ...rest] = String(id).split(':')
  const value = rest.join(':')
  if (group === 'status') {
    actionStatus.value = actionStatus.value === value ? '' : value
    docType.value = ''
  } else {
    docType.value = docType.value === value ? '' : value
    actionStatus.value = ''
  }
}

// сортировка и постраничная выдача — на сервере
const table = useRegistryTable({
  store: portal,
  key: 'policies',
  sortKey: 'title',
  buildParams: (state) => ({
    q: q.value || undefined,
    actionStatus: actionStatus.value || undefined,
    docType: docType.value || undefined,
    ...state,
  }),
})
const editModal = ref(null) // null | {} (создание) | policy
const deleteTarget = ref(null)

async function removePolicy() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deletePolicy(id)
    await table.reload()
    toast.push('Положение удалено (файлы остались в библиотеке)')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}

watch([q, actionStatus, docType], () => {
  table.page = 1
  table.load()
})
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Внутренняя политика</h2>
      <div class="view-subtitle">Свод положений: статусы, фокус-группы, ответственные</div>
    </div>
    <button v-if="auth.can('documents.manage')" class="btn btn-primary" type="button" @click="editModal = {}">
      <AppIcon name="plus" :size="14" /> Новое положение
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
    <select v-model="actionStatus" class="select">
      <option value="">Любой статус</option>
      <option>ДЕЙСТВУЕТ</option>
      <option>НЕ ДЕЙСТВУЕТ</option>
    </select>
    <select v-model="docType" class="select">
      <option value="">Все типы</option>
      <option v-for="t in docTypes" :key="t">{{ t }}</option>
    </select>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <SortTh label="№" :active="table.sortBy === 'number'" :dir="table.sortDir" @sort="table.toggleSort('number')" />
          <SortTh label="Тип" :active="table.sortBy === 'docType'" :dir="table.sortDir" @sort="table.toggleSort('docType')" />
          <SortTh label="Название" :active="table.sortBy === 'title'" :dir="table.sortDir" @sort="table.toggleSort('title')" />
          <SortTh label="Статус" :active="table.sortBy === 'actionStatus'" :dir="table.sortDir" @sort="table.toggleSort('actionStatus')" />
          <SortTh label="Ответственный" :active="table.sortBy === 'responsible'" :dir="table.sortDir" @sort="table.toggleSort('responsible')" />
          <SortTh label="Версия" :active="table.sortBy === 'version'" :dir="table.sortDir" @sort="table.toggleSort('version')" />
          <th v-if="auth.can('documents.manage')"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in table.items" :key="p.id" class="row-click" @click="ui.openPolicy(p.id)">
          <td class="muted">{{ p.number }}</td>
          <td><span class="tag">{{ p.docType }}</span></td>
          <td>
            <div style="font-weight: 600">{{ p.title }}</div>
            <div class="muted" style="font-size: 12px; margin-top: 1px">{{ p.section }}<template v-if="p.focusGroups.length"> · {{ p.focusGroups.join(', ') }}</template></div>
          </td>
          <td><StatusBadge :action-status="p.actionStatus" :approval-status="p.approvalStatus" /></td>
          <td>{{ p.responsible }}</td>
          <td class="muted">{{ p.version }}</td>
          <td v-if="auth.can('documents.manage')" style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="Редактировать" @click.stop="editModal = p"><AppIcon name="edit" :size="13" /></button>
            <button class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="deleteTarget = p"><AppIcon name="trash" :size="13" /></button>
          </td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="clipboard" title="Ничего не найдено" hint="Измените фильтры" />
  </div>

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Положений"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <PolicyEditModal v-if="editModal" :policy="editModal.id ? editModal : null" @close="editModal = null" @saved="table.reload()" />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить положение?"
    :message="`«${deleteTarget.title}» будет удалено из реестра; привязанные файлы останутся в библиотеке.`"
    confirm-text="Удалить"
    danger
    @confirm="removePolicy"
    @cancel="deleteTarget = null"
  />
</template>
