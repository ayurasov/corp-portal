<script setup>
/** Управление учётными записями: создание, полномочия, сброс пароля.
 * Сортировка и постраничная выдача — на сервере. */
import { onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import SortTh from '../common/SortTh.vue'
import TablePagination from '../common/TablePagination.vue'
import ConfirmModal from '../common/ConfirmModal.vue'
import EmptyState from '../common/EmptyState.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'
import { useRegistryTable } from '../../composables/useRegistryTable'
import { getInitials, getAvatarColor } from '../../utils/avatar'

const toast = useToastStore()
const portal = usePortalStore()

const capabilities = ref([])
const q = ref('')
const editOpen = ref(false)
const deleteTarget = ref(null)
const tempPassword = ref(null)
const form = ref({})
const saving = ref(false)

const table = useRegistryTable({
  fetcher: async (state) => {
    const data = await repo.users({ q: q.value || undefined, ...state })
    capabilities.value = data.capabilities || []
    return data
  },
  sortKey: 'login',
  buildParams: (state) => state,
})

watch(q, () => {
  table.page = 1
  table.load()
})

const CAP_LABELS = {
  'org.manage': 'Структура компании',
  'users.manage': 'Пользователи',
  'settings.manage': 'Настройки',
  'news.manage': 'Извещения',
  'documents.manage': 'Документы',
  'correspondence.manage': 'Корреспонденция',
  'integrations.manage': 'Интеграции',
}

async function load() {
  await table.reload()
}
onMounted(() => {
  load()
  if (!portal.employeeDirectory.length) portal.fetchEmployeeDirectory()
})

function openCreate() {
  form.value = { id: null, login: '', displayName: '', email: '', role: 'user', capabilities: [], employeeId: null }
  tempPassword.value = null
  editOpen.value = true
}
function openEdit(u) {
  form.value = { ...u, capabilities: [...(u.capabilities || [])] }
  tempPassword.value = null
  editOpen.value = true
}

async function save() {
  saving.value = true
  try {
    if (form.value.id) {
      await repo.updateUser(form.value.id, form.value)
      toast.push('Пользователь обновлён')
    } else {
      const data = await repo.createUser(form.value)
      tempPassword.value = data.temporaryPassword
      toast.push('Пользователь создан')
      await load()
      return
    }
    editOpen.value = false
    await load()
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сохранить', 'error')
  } finally {
    saving.value = false
  }
}

async function resetPassword(u) {
  try {
    const data = await repo.resetUserPassword(u.id)
    form.value = { ...u, capabilities: [...(u.capabilities || [])] }
    tempPassword.value = data.temporaryPassword
    editOpen.value = true
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сбросить пароль', 'error')
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deleteUser(id)
    await load()
    toast.push('Пользователь удалён')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}

function toggleCap(cap) {
  const list = form.value.capabilities
  const i = list.indexOf(cap)
  if (i >= 0) list.splice(i, 1)
  else list.push(cap)
}
</script>

<template>
  <div class="toolbar">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 240px; padding-left: 30px" type="search" placeholder="Поиск…">
    </div>
    <span class="muted" style="font-size: 12.5px">записей: {{ table.total }}</span>
    <button class="btn btn-primary" type="button" style="margin-left: auto" @click="openCreate">
      <AppIcon name="plus" :size="14" /> Новый пользователь
    </button>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <EmptyState v-if="table.isEmpty" icon="users" title="Пользователей не найдено" />
    <table v-else class="grid">
      <thead>
        <tr>
          <th style="width: 44px"></th>
          <SortTh label="Логин" :active="table.sortBy === 'login'" :dir="table.sortDir" @sort="table.toggleSort('login')" />
          <SortTh label="Имя" :active="table.sortBy === 'name'" :dir="table.sortDir" @sort="table.toggleSort('name')" />
          <SortTh label="Роль" :active="table.sortBy === 'role'" :dir="table.sortDir" @sort="table.toggleSort('role')" />
          <th>Полномочия</th>
          <SortTh label="Статус" :active="table.sortBy === 'status'" :dir="table.sortDir" @sort="table.toggleSort('status')" />
          <th style="width: 130px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="u in table.items" :key="u.id">
          <td><div class="avatar avatar-sm" :style="{ background: getAvatarColor(u.displayName) }">{{ getInitials(u.displayName) }}</div></td>
          <td style="font-weight: 600">{{ u.login }}</td>
          <td>{{ u.displayName }}</td>
          <td>
            <span class="badge" :class="u.role === 'admin' ? 'badge-medium' : 'badge-low'">
              {{ u.role === 'admin' ? 'Администратор' : 'Пользователь' }}
            </span>
          </td>
          <td>
            <span v-for="c in u.capabilities" :key="c" class="tag" style="margin: 1px 3px 1px 0">{{ CAP_LABELS[c] || c }}</span>
            <span v-if="u.role === 'admin'" class="muted" style="font-size: 12px">все</span>
          </td>
          <td>
            <span class="badge" :class="u.isActive ? 'badge-success' : 'badge-urgent'">{{ u.isActive ? 'Активен' : 'Отключён' }}</span>
          </td>
          <td style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="Редактировать" @click="openEdit(u)"><AppIcon name="edit" :size="13" /></button>
            <button class="btn btn-sm" type="button" title="Сбросить пароль" @click="resetPassword(u)"><AppIcon name="shield" :size="13" /></button>
            <button class="btn btn-sm btn-danger" type="button" title="Удалить" @click="deleteTarget = u"><AppIcon name="trash" :size="13" /></button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Пользователей"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <ModalBase v-if="editOpen" :title="form.id ? `Пользователь ${form.login}` : 'Новый пользователь'" @close="editOpen = false">
    <div v-if="tempPassword" class="card card-pad" style="background: #f0faf4; border-color: #bfe5cf; margin-bottom: 16px">
      <div style="font-weight: 600; margin-bottom: 4px">Временный пароль</div>
      <div style="font-family: monospace; font-size: 16px; letter-spacing: 0.03em">{{ tempPassword }}</div>
      <div class="muted" style="font-size: 12px; margin-top: 4px">Передайте пользователю и попросите сменить после входа</div>
    </div>

    <form @submit.prevent="save">
      <div v-if="!form.id" class="field">
        <label for="u-login">Логин</label>
        <input id="u-login" v-model="form.login" class="input" type="text" autocomplete="off">
      </div>
      <div class="field">
        <label for="u-name">Отображаемое имя</label>
        <input id="u-name" v-model="form.displayName" class="input" type="text">
      </div>
      <div class="field">
        <label for="u-email">Email</label>
        <input id="u-email" v-model="form.email" class="input" type="email">
      </div>
      <div class="field">
        <label for="u-role">Роль</label>
        <select id="u-role" v-model="form.role" class="select">
          <option value="user">Пользователь</option>
          <option value="admin">Администратор (все полномочия)</option>
        </select>
      </div>
      <div v-if="form.role !== 'admin'" class="field">
        <label>Полномочия</label>
        <div style="display: flex; flex-direction: column; gap: 6px">
          <label v-for="c in capabilities" :key="c" style="display: flex; gap: 8px; align-items: center; font-size: 13px">
            <input type="checkbox" :checked="form.capabilities.includes(c)" @change="toggleCap(c)">
            {{ CAP_LABELS[c] || c }}
          </label>
        </div>
      </div>
      <div class="field">
        <label for="u-employee">Сотрудник справочника (для прав по подразделению)</label>
        <select id="u-employee" v-model="form.employeeId" class="select">
          <option :value="null">— не привязан —</option>
          <option v-for="e in portal.employeeDirectory" :key="e.id" :value="e.id">{{ e.fullName }} · {{ e.department || '—' }}</option>
        </select>
      </div>
      <div v-if="form.id" class="field">
        <label style="display: flex; gap: 8px; align-items: center; font-size: 13px">
          <input v-model="form.isActive" type="checkbox"> Учётная запись активна
        </label>
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="editOpen = false">Закрыть</button>
        <button v-if="!tempPassword" class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Сохранение…' : 'Сохранить' }}</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить пользователя?"
    :message="`Учётная запись ${deleteTarget.login} будет удалена.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
