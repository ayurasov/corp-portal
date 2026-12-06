<script setup>
/** Структура компании: отделы и должности. */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import ConfirmModal from '../common/ConfirmModal.vue'
import EmptyState from '../common/EmptyState.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'

const portal = usePortalStore()
const toast = useToastStore()

const tab = ref('departments')
const deptModal = ref(false)
const deptForm = ref({ id: null, name: '', description: '', parentId: null })
const deleteTarget = ref(null)
const newPosition = ref('')

onMounted(() => portal.fetchDirectories())

const parentCandidates = computed(() =>
  portal.directories.departments.filter((d) => d.id !== deptForm.value.id))

function openDept(d = null) {
  deptForm.value = d ? { ...d, parentId: d.parentId ?? null } : { id: null, name: '', description: '', parentId: null }
  deptModal.value = true
}

async function saveDept() {
  try {
    if (deptForm.value.id) await repo.updateDepartment(deptForm.value.id, deptForm.value)
    else await repo.createDepartment(deptForm.value)
    deptModal.value = false
    await portal.fetchDirectories()
    toast.push('Отдел сохранён')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сохранить', 'error')
  }
}

async function addPosition() {
  const name = newPosition.value.trim()
  if (!name) return
  try {
    await repo.createPosition({ name })
    newPosition.value = ''
    await portal.fetchDirectories()
    toast.push('Должность добавлена')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось добавить', 'error')
  }
}

async function confirmDelete() {
  const t = deleteTarget.value
  deleteTarget.value = null
  try {
    if (t.kind === 'dept') await repo.deleteDepartment(t.id)
    else await repo.deletePosition(t.id)
    await portal.fetchDirectories()
    toast.push('Удалено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}
</script>

<template>
  <div class="toolbar">
    <div class="view-toggle">
      <button :class="{ active: tab === 'departments' }" type="button" @click="tab = 'departments'">
        <AppIcon name="building" :size="14" /> Отделы
      </button>
      <button :class="{ active: tab === 'positions' }" type="button" @click="tab = 'positions'">
        <AppIcon name="briefcase" :size="14" /> Должности
      </button>
    </div>
    <button v-if="tab === 'departments'" class="btn btn-primary" style="margin-left: auto" type="button" @click="openDept()">
      <AppIcon name="plus" :size="14" /> Новый отдел
    </button>
  </div>

  <div v-if="tab === 'departments'" class="card" style="overflow-x: auto">
    <EmptyState v-if="!portal.directories.departments.length" icon="building" title="Отделов нет" />
    <table v-else class="grid">
      <thead>
        <tr><th>Отдел</th><th>Описание</th><th style="width: 110px"></th></tr>
      </thead>
      <tbody>
        <tr v-for="d in portal.directories.departments" :key="d.id">
          <td style="font-weight: 600">{{ d.name }}</td>
          <td class="muted">{{ d.description || '—' }}</td>
          <td style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" @click="openDept(d)"><AppIcon name="edit" :size="13" /></button>
            <button class="btn btn-sm btn-danger" type="button" @click="deleteTarget = { kind: 'dept', id: d.id, name: d.name }">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <div v-else class="card card-pad" style="max-width: 640px">
    <div class="toolbar" style="margin-bottom: 10px">
      <input v-model="newPosition" class="input" style="flex: 1" type="text" placeholder="Название должности…" @keydown.enter="addPosition">
      <button class="btn" type="button" @click="addPosition"><AppIcon name="plus" :size="14" /> Добавить</button>
    </div>
    <div class="chips" style="gap: 6px">
      <span v-for="p in portal.directories.positions" :key="p.id" class="chip">
        {{ p.name }}
        <button type="button" :aria-label="`Удалить ${p.name}`" @click="deleteTarget = { kind: 'pos', id: p.id, name: p.name }">
          <AppIcon name="close" :size="11" />
        </button>
      </span>
    </div>
    <EmptyState v-if="!portal.directories.positions.length" icon="briefcase" title="Должностей нет" />
  </div>

  <ModalBase v-if="deptModal" :title="deptForm.id ? 'Редактирование отдела' : 'Новый отдел'" @close="deptModal = false">
    <form @submit.prevent="saveDept">
      <div class="field">
        <label for="d-name">Название</label>
        <input id="d-name" v-model="deptForm.name" class="input" type="text" maxlength="160" autofocus>
      </div>
      <div class="field">
        <label for="d-parent">Входит в (уровень выше)</label>
        <select id="d-parent" v-model="deptForm.parentId" class="input">
          <option :value="null">— верхний уровень —</option>
          <option v-for="d in parentCandidates" :key="d.id" :value="d.id">{{ d.name }}</option>
        </select>
      </div>
      <div class="field">
        <label for="d-desc">Описание</label>
        <input id="d-desc" v-model="deptForm.description" class="input" type="text">
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="deptModal = false">Отмена</button>
        <button class="btn btn-primary" type="submit">Сохранить</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить?"
    :message="deleteTarget.kind === 'dept' ? `Отдел «${deleteTarget.name}» будет удалён (если в нём нет сотрудников).` : `Должность «${deleteTarget.name}» будет удалена (если не занята).`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
