<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { repo } from '../repositories'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import { useTableSort } from '../utils/tableSort'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import StatusBadge from '../components/StatusBadge.vue'
import PolicyEditModal from '../components/policies/PolicyEditModal.vue'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'
import { useUiStore } from '../stores/uiStore'

const portal = usePortalStore()
const ui = useUiStore()
const toast = useToastStore()
const auth = useAuthStore()
const q = ref('')

// сортировка реестра по клику на заголовок
const { sortBy, sortDir, toggle, apply } = useTableSort('title')
const sortedPolicies = computed(() => apply(portal.policies, {
  number: (x) => x.number,
  docType: (x) => x.docType,
  title: (x) => x.title,
  actionStatus: (x) => x.actionStatus,
  responsible: (x) => x.responsible,
  version: (x) => x.version,
}))
const editModal = ref(null) // null | {} (создание) | policy
const deleteTarget = ref(null)

async function removePolicy() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deletePolicy(id)
    await portal.fetchPolicies()
    toast.push('Положение удалено (файлы остались в библиотеке)')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}
const actionStatus = ref('')
const docType = ref('')

const docTypes = ['Положение', 'Регламент', 'Процедура', 'Информационная запись']

onMounted(() => portal.fetchPolicies())
watch([q, actionStatus, docType], () => {
  portal.fetchPolicies({
    q: q.value || undefined,
    actionStatus: actionStatus.value || undefined,
    docType: docType.value || undefined,
  })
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

  <div class="toolbar">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" placeholder="Поиск по названию…">
    </div>
    <select v-model="actionStatus" class="select">
      <option value="">Любой статус</option>
      <option>ДЕЙСТВУЕТ</option>
      <option>НЕ ДЕЙСТВУЕТ</option>
    </select>
    <select v-model="docType" class="select">
      <option value="">Все типы</option>
      <option v-for="t in docTypes" :key="t">{{ t }}</option>
    </select>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <SortTh label="№" :active="sortBy === 'number'" :dir="sortDir" @sort="toggle('number')" />
          <SortTh label="Тип" :active="sortBy === 'docType'" :dir="sortDir" @sort="toggle('docType')" />
          <SortTh label="Название" :active="sortBy === 'title'" :dir="sortDir" @sort="toggle('title')" />
          <SortTh label="Статус" :active="sortBy === 'actionStatus'" :dir="sortDir" @sort="toggle('actionStatus')" />
          <SortTh label="Ответственный" :active="sortBy === 'responsible'" :dir="sortDir" @sort="toggle('responsible')" />
          <SortTh label="Версия" :active="sortBy === 'version'" :dir="sortDir" @sort="toggle('version')" />
          <th v-if="auth.can('documents.manage')"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in sortedPolicies" :key="p.id" class="row-click" @click="ui.openPolicy(p.id)">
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
    <EmptyState v-if="!portal.policies.length" icon="clipboard" title="Ничего не найдено" hint="Измените фильтры" />
  </div>

  <PolicyEditModal v-if="editModal" :policy="editModal.id ? editModal : null" @close="editModal = null" @saved="portal.fetchPolicies()" />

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
