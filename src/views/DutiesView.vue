<script setup>
/** Реестр функциональных обязанностей: поиск, фильтр отдела,
 * раскрываемая строка с полным описанием (UI-ревью: «нельзя посмотреть»).
 * Сортировка и постраничная выдача — на сервере. */
import { onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import DutyEditModal from '../components/duties/DutyEditModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import StatusBadge from '../components/StatusBadge.vue'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'
import { repo } from '../repositories'
import { useRegistryTable } from '../composables/useRegistryTable'

const portal = usePortalStore()
const auth = useAuthStore()
const toast = useToastStore()
const q = ref('')
const department = ref('')
const expanded = ref(null) // id раскрытой строки
const editTarget = ref(null) // null — закрыто, {} — создание
const deleteTarget = ref(null)

const table = useRegistryTable({
  store: portal,
  key: 'duties',
  sortKey: 'title',
  buildParams: (state) => ({ q: q.value || undefined, department: department.value || undefined, ...state }),
})

onMounted(async () => {
  await portal.fetchDirectories()
})
watch([q, department], () => {
  expanded.value = null
  table.page = 1
  table.load()
})

function toggle(id) {
  expanded.value = expanded.value === id ? null : id
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deleteDuty(id)
    await table.reload()
    toast.push('Обязанность удалена')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Функциональные обязанности</h2>
      <div class="view-subtitle">Реестр обязанностей по отделам и ответственным должностям</div>
    </div>
    <button v-if="auth.can('documents.manage')" class="btn btn-primary" type="button" @click="editTarget = {}">
      <AppIcon name="plus" :size="14" /> Добавить
    </button>
  </div>

  <div class="toolbar">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" placeholder="Поиск…">
    </div>
    <select v-model="department" class="select">
      <option value="">Все отделы</option>
      <option v-for="d in portal.directories.departments" :key="d.id" :value="d.name">{{ d.name }}</option>
    </select>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <th style="width: 30px"></th>
          <SortTh label="Обязанность" :active="table.sortBy === 'title'" :dir="table.sortDir" @sort="table.toggleSort('title')" />
          <SortTh label="Отдел" :active="table.sortBy === 'department'" :dir="table.sortDir" @sort="table.toggleSort('department')" />
          <SortTh label="Ответственный" :active="table.sortBy === 'responsiblePosition'" :dir="table.sortDir" @sort="table.toggleSort('responsiblePosition')" />
          <SortTh label="Статус" :active="table.sortBy === 'status'" :dir="table.sortDir" @sort="table.toggleSort('status')" />
          <SortTh label="Версия" :active="table.sortBy === 'version'" :dir="table.sortDir" @sort="table.toggleSort('version')" />
          <th style="width: 44px"></th>
        </tr>
      </thead>
      <tbody>
        <template v-for="d in table.items" :key="d.id">
          <tr class="row-click" @click="toggle(d.id)">
            <td>
              <AppIcon name="more" :size="12"
                       :style="{ transform: expanded === d.id ? 'rotate(90deg)' : 'none', transition: 'transform .15s', color: 'var(--color-text-muted)' }" />
            </td>
            <td style="font-weight: 600">{{ d.title }}</td>
            <td>{{ d.department }}</td>
            <td>{{ d.responsiblePosition }}</td>
            <td><StatusBadge :action-status="d.status" /></td>
            <td class="muted">{{ d.version }}</td>
            <td style="white-space: nowrap; text-align: right">
              <button v-if="auth.can('documents.manage')" class="btn btn-sm" type="button" title="Изменить" @click.stop="editTarget = d">
                <AppIcon name="edit" :size="13" />
              </button>
              <button v-if="auth.can('documents.manage')" class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="deleteTarget = d">
                <AppIcon name="trash" :size="13" />
              </button>
            </td>
          </tr>
          <tr v-if="expanded === d.id">
            <td></td>
            <td colspan="6">
              <div class="duty-detail">
                <div class="muted" style="font-size: 11px; text-transform: uppercase; letter-spacing: 0.4px; margin-bottom: 4px">Описание</div>
                <div class="duty-text">{{ d.description || 'Описание не заполнено' }}</div>
                <div v-if="d.responsiblePosition" class="muted" style="margin-top: 8px; font-size: 12.5px">
                  <AppIcon name="user" :size="12" /> Ответственный: {{ d.responsiblePosition }}
                </div>
              </div>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="list" title="Ничего не найдено" hint="Измените фильтры" />
  </div>

  <DutyEditModal
    v-if="editTarget"
    :duty="editTarget.id ? editTarget : null"
    @close="editTarget = null"
    @saved="table.reload()"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить обязанность?"
    :message="`«${deleteTarget.title}» будет удалена из реестра.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Обязанностей"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />
</template>

<style scoped>
.duty-detail { padding: 10px 0 14px; }
.duty-text { white-space: pre-wrap; line-height: 1.55; font-size: 13.5px; max-width: 900px; }
</style>
