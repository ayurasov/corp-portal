<script setup>
/** Управление учётными записями: создание, правка, полномочия, сброс пароля.
 * Фильтры (роль, статус, подразделение), сводка по сводным счётчикам facets,
 * опасные действия — через подтверждение, самозащита от действий над собой.
 * Сортировка и постраничная выдача — на сервере. */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import ConfirmModal from '../common/ConfirmModal.vue'
import EmptyState from '../common/EmptyState.vue'
import EntityHistoryModal from '../common/EntityHistoryModal.vue'
import ModalBase from '../common/ModalBase.vue'
import SortTh from '../common/SortTh.vue'
import TablePagination from '../common/TablePagination.vue'
import { repo } from '../../repositories'
import { useAuthStore } from '../../stores/authStore'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'
import { useRegistryTable } from '../../composables/useRegistryTable'
import { getInitials, getAvatarColor } from '../../utils/avatar'

const toast = useToastStore()
const portal = usePortalStore()
const auth = useAuthStore()

const capabilities = ref([])
/** Подписи полномочий и ролей с сервера — чтобы новые полномочия не требовали правок вёрстки. */
const capabilityLabels = ref({})
const roleLabels = ref({})
/** Сводные счётчики (facets): роли, статусы, подразделения. */
const facets = ref({ total: 0, roles: {}, statuses: {}, departments: {} })

const q = ref('')
const roleFilter = ref('')
const statusFilter = ref('')
const departmentFilter = ref('')

const editOpen = ref(false)
const tempPassword = ref(null)
/** Временный пароль скопирован в буфер обмена. */
const copied = ref(false)
const form = ref({})
const saving = ref(false)
const deleting = ref(false)
/** id пользователя, для которого идёт сброс пароля. */
const resettingId = ref(null)
/** id пользователя, которому выдаётся доступ. */
const grantingId = ref(null)
/** Окно истории изменений учётной записи. */
const historyOpen = ref(false)
/** Учётная запись, для которой открыта история. */
const historyTarget = ref(null)
/** Активность учётной записи до правки — чтобы отличить отключение от других изменений. */
const originalActive = ref(true)
/** Ожидающее подтверждение опасное действие. */
const confirmAction = ref(null)
/** Действие из подтверждения выполняется — блокируем повторное нажатие. */
const actionBusy = ref(false)

const CAP_LABELS = {
  'org.manage': 'Структура компании',
  'users.manage': 'Пользователи',
  'settings.manage': 'Настройки',
  'news.manage': 'Извещения',
  'documents.manage': 'Документы',
  'correspondence.manage': 'Корреспонденция',
  'integrations.manage': 'Интеграции',
  'audit.view': 'Журнал аудита',
  'health.view': 'Состояние системы',
  'analytics.view': 'Аналитика',
}

const ROLE_LABELS = { admin: 'Администратор', manager: 'Руководитель', user: 'Пользователь' }

/** Подпись полномочия: серверная важнее локальной (сервер знает о новых полномочиях). */
const capLabel = (c) => capabilityLabels.value[c] || CAP_LABELS[c] || c
/** Подпись роли: серверная важнее локальной. */
const roleLabel = (r) => roleLabels.value[r] || ROLE_LABELS[r] || r

/** Параметры фильтров для запроса списка (пустые значения серверу не передаём). */
function filterParams() {
  return {
    role: roleFilter.value || undefined,
    status: statusFilter.value || undefined,
    department: departmentFilter.value || undefined,
  }
}

const table = useRegistryTable({
  fetcher: async (state) => {
    const data = await repo.users({ q: q.value || undefined, ...filterParams(), ...state })
    capabilities.value = data.capabilities || []
    capabilityLabels.value = data.capabilityLabels || {}
    roleLabels.value = data.roleLabels || {}
    facets.value = normalizeFacets(data.facets)
    return data
  },
  sortKey: 'login',
  buildParams: (state) => state,
})

watch([q, roleFilter, statusFilter, departmentFilter], () => {
  table.page = 1
  table.load()
})

/**
 * Приводит facets к единому виду. Сервер может прислать счётчики объектом
 * ({admin: 3}) или списком ([{value, count}]) — поддерживаем оба формата.
 * Если facets не пришёл, сводка считается по загруженным строкам:
 * интерфейс не должен ломаться.
 */
function normalizeFacets(raw) {
  const toMap = (src) => {
    const map = {}
    if (!src || typeof src !== 'object') return map
    if (Array.isArray(src)) {
      for (const item of src) {
        const value = item?.value ?? item?.key ?? item?.name
        if (value !== undefined && value !== null) map[value] = Number(item.count ?? item.n ?? 0)
      }
      return map
    }
    for (const [key, value] of Object.entries(src)) {
      const count = typeof value === 'object' && value !== null ? (value.count ?? 0) : value
      map[key] = Number(count ?? 0)
    }
    return map
  }
  const src = raw && typeof raw === 'object' ? raw : {}
  return {
    total: Number(src.total ?? 0) || 0,
    roles: toMap(src.roles ?? src.role),
    statuses: toMap(src.statuses ?? src.status),
    departments: toMap(src.departments ?? src.department),
  }
}

/** Сводка: всего записей, администраторов, руководителей и отключённых учётных записей. */
const summary = computed(() => {
  const rows = table.items || []
  const admins = facets.value.roles.admin ?? rows.filter((u) => u.role === 'admin').length
  const managers = facets.value.roles.manager ?? rows.filter((u) => u.role === 'manager').length
  const disabled = facets.value.statuses.inactive ?? rows.filter((u) => u.isActive === false).length
  return {
    total: facets.value.total || table.total,
    admins,
    managers,
    disabled,
  }
})

/** Подразделения для фильтра: из facets, из загруженных строк и из справочника. */
const departmentOptions = computed(() => {
  const names = new Set(Object.keys(facets.value.departments))
  for (const u of table.items || []) if (u.department) names.add(u.department)
  for (const d of portal.directories.departments || []) if (d?.name) names.add(d.name)
  return [...names].sort((a, b) => a.localeCompare(b, 'ru'))
})

/** Ссылка на CSV-выгрузку списка с теми же фильтрами. */
const exportUrl = computed(() => repo.usersExportUrl({
  q: q.value || undefined,
  role: roleFilter.value || undefined,
  status: statusFilter.value || undefined,
  department: departmentFilter.value || undefined,
}))

/** Свою учётную запись нельзя отключить, удалить или лишить роли администратора. */
function isSelf(u) {
  if (!auth.user || !u || auth.user.id === undefined || u.id === undefined) return false
  return Number(auth.user.id) === Number(u.id)
}

/** То же, но для формы правки. */
const isSelfForm = computed(() => isSelf(form.value))

const SELF_HINT = 'Нельзя применить действие к собственной учётной записи'

async function load() {
  await table.reload()
}

onMounted(() => {
  if (!portal.employeeDirectory.length) portal.fetchEmployeeDirectory()
  if (!portal.directories.departments.length) portal.fetchDirectories()
})

function openCreate() {
  form.value = {
    id: null, login: '', displayName: '', email: '', role: 'user',
    capabilities: [], employeeId: null, visibilityScope: 'direct',
  }
  tempPassword.value = null
  copied.value = false
  originalActive.value = true
  editOpen.value = true
}

function openEdit(u) {
  form.value = {
    ...u,
    capabilities: [...(u.capabilities || [])],
    visibilityScope: u.visibilityScope || 'direct',
  }
  tempPassword.value = null
  copied.value = false
  originalActive.value = u.isActive !== false
  editOpen.value = true
}

/** История изменений учётной записи. */
function openHistory(u) {
  historyTarget.value = { id: u.id, login: u.login }
  historyOpen.value = true
}

/** Отключение учётной записи из формы — тоже опасное действие, спрашиваем. */
function save() {
  if (saving.value) return
  if (form.value.id && originalActive.value && !form.value.isActive) {
    confirmAction.value = {
      kind: 'save-disable',
      title: 'Отключить учётную запись?',
      message: `Пользователь ${form.value.login} не сможет войти в портал.`,
      confirmText: 'Отключить и сохранить',
    }
    return
  }
  doSave()
}

async function doSave() {
  saving.value = true
  try {
    if (form.value.id) {
      await repo.updateUser(form.value.id, form.value)
      toast.push('Пользователь обновлён')
    } else {
      const data = await repo.createUser(form.value)
      tempPassword.value = data.temporaryPassword
      copied.value = false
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

/** Отключение учётной записи из списка. */
function askDisable(u) {
  confirmAction.value = {
    kind: 'disable',
    user: u,
    title: 'Отключить учётную запись?',
    message: `Пользователь ${u.login} не сможет войти в портал, пока учётная запись включена.`,
    confirmText: 'Отключить',
  }
}

/** Включение учётной записи — безопасное действие, подтверждения не требует. */
async function enable(u) {
  try {
    await repo.updateUser(u.id, { ...u, isActive: true })
    await load()
    toast.push('Учётная запись включена')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось включить учётную запись', 'error')
  }
}

function askResetPassword(u) {
  confirmAction.value = {
    kind: 'reset',
    user: u,
    title: 'Сбросить пароль?',
    message: `У пользователя ${u.login} будет новый временный пароль, прежний перестанет действовать.`,
    confirmText: 'Сбросить пароль',
  }
}

function askDelete(u) {
  confirmAction.value = {
    kind: 'delete',
    user: u,
    title: 'Удалить пользователя?',
    message: `Учётная запись ${u.login} (${u.displayName}) будет удалена безвозвратно.`,
    confirmText: 'Удалить',
  }
}

/** Выдать доступ без пароля: вход по доменной учётной записи. */
async function grantAccess(u) {
  if (grantingId.value) return
  grantingId.value = u.id
  try {
    await repo.grantUserAccess(u.id, { password: false })
    await load()
    toast.push(`Доступ выдан: ${u.login} входит по учётной записи домена`)
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось выдать доступ', 'error')
  } finally {
    grantingId.value = null
  }
}

/** Скрытое поле выбора файла для импорта — кнопка в панели его «нажимает». */
const importInput = ref(null)
/** Идёт загрузка файла — блокируем повторный выбор. */
const importing = ref(false)
/** Отчёт импорта: {created, skipped, errors[]} — показываем в окне. */
const importReport = ref(null)

function askImport() {
  if (importing.value) return
  importInput.value?.click()
}

/** Импорт учётных записей из CSV: читаем файл как текст и отправляем на сервер. */
async function onImportFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || importing.value) return
  importing.value = true
  try {
    const content = await file.text()
    const data = await repo.importUsers({ content })
    importReport.value = {
      fileName: file.name,
      created: data.created || 0,
      skipped: data.skipped || 0,
      errors: data.errors || [],
    }
    await load()
    toast.push(`Импорт: создано ${data.created || 0}, пропущено ${data.skipped || 0}`)
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось импортировать файл', 'error')
  } finally {
    importing.value = false
  }
}

/** Подтверждение опасного действия. */
async function onConfirm() {
  const action = confirmAction.value
  if (!action || actionBusy.value) return
  actionBusy.value = true
  const u = action.user
  try {
    if (action.kind === 'delete') {
      deleting.value = true
      await repo.deleteUser(u.id)
      await load()
      toast.push('Пользователь удалён')
    } else if (action.kind === 'reset') {
      resettingId.value = u.id
      const data = await repo.resetUserPassword(u.id)
      form.value = { ...u, capabilities: [...(u.capabilities || [])], visibilityScope: u.visibilityScope || 'direct' }
      tempPassword.value = data.temporaryPassword
      copied.value = false
      originalActive.value = u.isActive !== false
      editOpen.value = true
      toast.push('Пароль сброшен')
    } else if (action.kind === 'disable') {
      saving.value = true
      await repo.updateUser(u.id, { ...u, isActive: false })
      await load()
      toast.push('Учётная запись отключена')
    } else if (action.kind === 'save-disable') {
      await doSave()
    }
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось выполнить действие', 'error')
  } finally {
    deleting.value = false
    resettingId.value = null
    saving.value = false
    actionBusy.value = false
    confirmAction.value = null
  }
}

/** Надпись на кнопке подтверждения: во время выполнения показываем ход работы. */
const confirmText = computed(() => {
  const action = confirmAction.value
  if (!action) return ''
  if (!actionBusy.value) return action.confirmText
  return {
    delete: 'Удаление…',
    reset: 'Сброс…',
    disable: 'Отключение…',
    'save-disable': 'Сохранение…',
  }[action.kind] || 'Выполняется…'
})

/** Копирование в буфер обмена с запасным вариантом для незащищённого контекста. */
async function copyToClipboard(text) {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text)
    return
  }
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '')
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.select()
  const done = document.execCommand('copy')
  document.body.removeChild(area)
  if (!done) throw new Error('copy_failed')
}

async function copyTempPassword() {
  if (!tempPassword.value) return
  try {
    await copyToClipboard(tempPassword.value)
    copied.value = true
    toast.push('Пароль скопирован')
    setTimeout(() => { copied.value = false }, 2500)
  } catch {
    toast.push('Не удалось скопировать пароль', 'error')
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
      <input v-model="q" class="input" style="min-width: 240px; padding-left: 30px" type="search" placeholder="Поиск: логин, имя, почта…" aria-label="Поиск пользователей">
    </div>
    <select v-model="roleFilter" class="select" aria-label="Фильтр по роли">
      <option value="">Все роли</option>
      <option value="admin">Администраторы</option>
      <option value="manager">Руководители</option>
      <option value="user">Пользователи</option>
    </select>
    <select v-model="statusFilter" class="select" aria-label="Фильтр по статусу">
      <option value="">Все статусы</option>
      <option value="active">Активные</option>
      <option value="inactive">Отключённые</option>
    </select>
    <select v-model="departmentFilter" class="select" aria-label="Фильтр по подразделению">
      <option value="">Все подразделения</option>
      <option v-for="d in departmentOptions" :key="d" :value="d">{{ d }}</option>
    </select>
    <a
      class="btn export-btn"
      :href="exportUrl"
      target="_blank"
      rel="noopener"
      aria-label="Выгрузить список пользователей в CSV"
      title="Выгрузить список в CSV"
    >
      <AppIcon name="download" :size="14" /> Экспорт CSV
    </a>
    <button
      class="btn"
      type="button"
      :disabled="importing"
      aria-label="Загрузить учётные записи из CSV"
      title="Загрузить список из CSV (колонки: login, displayName, email, role, capabilities)"
      @click="askImport"
    >
      <AppIcon name="upload" :size="14" /> {{ importing ? 'Загрузка…' : 'Импорт CSV' }}
    </button>
    <input
      ref="importInput"
      class="visually-hidden"
      type="file"
      accept=".csv,text/csv"
      aria-hidden="true"
      tabindex="-1"
      @change="onImportFile"
    >
    <span class="muted" style="font-size: 12.5px">записей: {{ summary.total }}</span>
    <button class="btn btn-primary" type="button" style="margin-left: auto" @click="openCreate">
      <AppIcon name="plus" :size="14" /> Новый пользователь
    </button>
  </div>

  <div class="users-summary">
    <span class="users-summary-item">
      <AppIcon name="users" :size="13" /> Всего: <strong>{{ summary.total }}</strong>
    </span>
    <span class="users-summary-item">
      <AppIcon name="shield" :size="13" /> Администраторов: <strong>{{ summary.admins }}</strong>
    </span>
    <span class="users-summary-item">
      <AppIcon name="team" :size="13" /> Руководителей: <strong>{{ summary.managers }}</strong>
    </span>
    <span class="users-summary-item">
      <AppIcon name="alert" :size="13" /> Отключено: <strong>{{ summary.disabled }}</strong>
    </span>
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
          <th style="width: 240px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="u in table.items" :key="u.id">
          <td><div class="avatar avatar-sm" :style="{ background: getAvatarColor(u.displayName) }">{{ getInitials(u.displayName) }}</div></td>
          <td style="font-weight: 600">
            {{ u.login }}
            <span v-if="isSelf(u)" class="tag" style="margin-left: 4px">это вы</span>
          </td>
          <td>{{ u.displayName }}</td>
          <td>
            <span class="badge" :class="u.role === 'admin' ? 'badge-medium' : 'badge-low'">
              {{ roleLabel(u.role) }}
            </span>
          </td>
          <td>
            <span v-for="c in u.capabilities" :key="c" class="tag" style="margin: 1px 3px 1px 0">{{ capLabel(c) }}</span>
            <span v-if="u.role === 'admin'" class="muted" style="font-size: 12px">все</span>
          </td>
          <td>
            <span class="badge" :class="u.isActive ? 'badge-success' : 'badge-urgent'">{{ u.isActive ? 'Активен' : 'Отключён' }}</span>
          </td>
          <td style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" title="История изменений" aria-label="История изменений" @click="openHistory(u)">
              <AppIcon name="history" :size="13" />
            </button>
            <button class="btn btn-sm" type="button" title="Редактировать" aria-label="Редактировать" @click="openEdit(u)">
              <AppIcon name="edit" :size="13" />
            </button>
            <button
              class="btn btn-sm"
              type="button"
              :disabled="grantingId === u.id"
              :title="grantingId === u.id ? 'Выдаём доступ…' : 'Выдать доступ (доменная учётная запись)'"
              :aria-label="grantingId === u.id ? 'Выдаём доступ…' : 'Выдать доступ'"
              @click="grantAccess(u)"
            >
              <AppIcon name="link" :size="13" />
            </button>
            <button
              class="btn btn-sm"
              type="button"
              :disabled="resettingId === u.id"
              :title="resettingId === u.id ? 'Сбрасываем пароль…' : 'Сбросить пароль'"
              :aria-label="resettingId === u.id ? 'Сбрасываем пароль…' : 'Сбросить пароль'"
              @click="askResetPassword(u)"
            >
              <AppIcon name="shield" :size="13" />
            </button>
            <button
              v-if="u.isActive"
              class="btn btn-sm"
              type="button"
              :disabled="isSelf(u)"
              :title="isSelf(u) ? SELF_HINT : 'Отключить учётную запись'"
              :aria-label="isSelf(u) ? `Отключить — ${SELF_HINT}` : 'Отключить учётную запись'"
              @click="askDisable(u)"
            >
              <AppIcon name="archive" :size="13" />
            </button>
            <button
              v-else
              class="btn btn-sm"
              type="button"
              title="Включить учётную запись"
              aria-label="Включить учётную запись"
              @click="enable(u)"
            >
              <AppIcon name="unarchive" :size="13" />
            </button>
            <button
              class="btn btn-sm btn-danger"
              type="button"
              :disabled="isSelf(u) || deleting"
              :title="isSelf(u) ? SELF_HINT : 'Удалить'"
              :aria-label="isSelf(u) ? `Удалить — ${SELF_HINT}` : 'Удалить'"
              @click="askDelete(u)"
            >
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <p class="users-hint muted">{{ SELF_HINT }} — снять роль администратора у себя тоже нельзя.</p>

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
    <div v-if="tempPassword" class="temp-password">
      <div class="temp-password-head">Временный пароль</div>
      <div class="temp-password-value">{{ tempPassword }}</div>
      <div class="temp-password-actions">
        <button class="btn btn-sm" type="button" :aria-label="copied ? 'Пароль скопирован' : 'Скопировать временный пароль'" @click="copyTempPassword">
          <AppIcon :name="copied ? 'check' : 'copy'" :size="13" /> {{ copied ? 'Скопировано' : 'Скопировать' }}
        </button>
        <span class="muted temp-password-note">Передайте пользователю и попросите сменить после входа</span>
      </div>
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
        <select id="u-role" v-model="form.role" class="select" :disabled="isSelfForm">
          <option value="user">Пользователь</option>
          <option value="manager">Руководитель (полномочия задаются ниже)</option>
          <option value="admin">Администратор (все полномочия)</option>
        </select>
        <span v-if="isSelfForm" class="muted field-hint">{{ SELF_HINT }}</span>
      </div>
      <div v-if="form.role === 'manager'" class="field">
        <label for="u-scope">Область видимости сотрудников</label>
        <select id="u-scope" v-model="form.visibilityScope" class="select">
          <option value="direct">Только прямые подчинённые</option>
          <option value="branch">Вся ветка подчинённых</option>
        </select>
        <span class="muted field-hint">Руководитель видит карточки сотрудников в выбранной области.</span>
      </div>
      <div v-if="form.role !== 'admin'" class="field">
        <label>Полномочия</label>
        <div style="display: flex; flex-direction: column; gap: 6px">
          <label v-for="c in capabilities" :key="c" style="display: flex; gap: 8px; align-items: center; font-size: 13px">
            <input type="checkbox" :checked="form.capabilities.includes(c)" @change="toggleCap(c)">
            {{ capLabel(c) }}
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
          <input v-model="form.isActive" type="checkbox" :disabled="isSelfForm"> Учётная запись активна
        </label>
        <span v-if="isSelfForm" class="muted field-hint">{{ SELF_HINT }}</span>
      </div>
      <div class="modal-actions">
        <button v-if="form.id" class="btn btn-ghost" type="button" @click="openHistory(form)">
          <AppIcon name="history" :size="14" /> История
        </button>
        <button class="btn" type="button" @click="editOpen = false">Закрыть</button>
        <button v-if="!tempPassword" class="btn btn-primary" type="submit" :disabled="saving">
          {{ saving ? (form.id ? 'Сохранение…' : 'Создание…') : (form.id ? 'Сохранить' : 'Создать') }}
        </button>
      </div>
    </form>
  </ModalBase>

  <EntityHistoryModal
    v-if="historyOpen && historyTarget"
    entity-type="user"
    :entity-id="historyTarget.id"
    :title="`История изменений: ${historyTarget.login || 'пользователь'}`"
    @close="historyOpen = false"
  />

  <ModalBase v-if="importReport" title="Отчёт импорта" @close="importReport = null">
    <p class="import-report-line">Файл: <strong>{{ importReport.fileName }}</strong></p>
    <p class="import-report-line">
      Создано: <strong>{{ importReport.created }}</strong>
      · пропущено (логин уже есть): <strong>{{ importReport.skipped }}</strong>
    </p>
    <div v-if="importReport.errors.length" class="import-errors">
      <div class="import-errors-head">Ошибки строк: {{ importReport.errors.length }}</div>
      <ul>
        <li v-for="(err, i) in importReport.errors" :key="i">
          Строка {{ err.row }}<template v-if="err.login"> · {{ err.login }}</template>: {{ err.message }}
        </li>
      </ul>
    </div>
    <div class="modal-actions">
      <button class="btn btn-primary" type="button" @click="importReport = null">Понятно</button>
    </div>
  </ModalBase>

  <ConfirmModal
    v-if="confirmAction"
    :title="confirmAction.title"
    :message="confirmAction.message"
    :confirm-text="confirmText"
    @confirm="onConfirm"
    @cancel="confirmAction = null"
  />
</template>

<style scoped>
/* Сводка по учётным записям: всего, администраторов, отключённых. */
.users-summary {
  display: flex;
  gap: 16px;
  flex-wrap: wrap;
  align-items: center;
  margin-bottom: 12px;
  font-size: 12.5px;
  color: var(--color-text-muted);
}
.users-summary-item { display: inline-flex; align-items: center; gap: 5px; }
.users-summary-item strong { color: var(--color-text); }

/* Пояснение про самозащиту — под таблицей. */
.users-hint { font-size: 12px; margin: 8px 0 0; }

/* Ссылка-экспорт: подчёркивание ссылки не нужно. */
.export-btn { text-decoration: none; }

/* Временный пароль: подсветка через переменные темы (светлая и тёмная). */
.temp-password {
  border: 1px solid var(--color-border);
  border-left: 3px solid var(--color-success);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
  margin-bottom: 16px;
  background: var(--color-group-bg);
}
.temp-password-head { font-weight: 600; margin-bottom: 4px; font-size: 13px; }
.temp-password-value {
  font-family: monospace;
  font-size: 16px;
  letter-spacing: 0.03em;
  overflow-wrap: anywhere;
}
.temp-password-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-top: 8px; }
.temp-password-note { font-size: 12px; }

.field-hint { font-size: 11.5px; }
.modal-actions { display: flex; gap: 8px; justify-content: flex-end; align-items: center; }

/* Скрытое поле выбора файла: кнопка «Импорт CSV» нажимает его программно. */
.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
  border: 0;
}

/* Отчёт импорта: итог и список ошибок по строкам файла. */
.import-report-line { margin: 0 0 8px; font-size: 13px; }
.import-errors { margin-top: 12px; font-size: 12.5px; }
.import-errors-head { font-weight: 600; margin-bottom: 4px; }
.import-errors ul { margin: 0; padding-left: 18px; }
</style>
