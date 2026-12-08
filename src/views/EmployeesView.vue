<script setup>
/** Каталог сотрудников: карточки/таблица, поиск, фильтры (отдел, город, формат,
 * руководитель), настройки колонок. Сортировка и постраничная выдача — на сервере. */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import SearchMultiSelect from '../components/common/SearchMultiSelect.vue'
import UserMultiSelect from '../components/common/UserMultiSelect.vue'
import ViewModeToggle from '../components/common/ViewModeToggle.vue'
import ViewSettingsPanel from '../components/common/ViewSettingsPanel.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import SortTh from '../components/common/SortTh.vue'
import TablePagination from '../components/common/TablePagination.vue'
import { useRegistryTable } from '../composables/useRegistryTable'
import EmployeeAvatar from '../components/employees/EmployeeAvatar.vue'
import EmployeeEditModal from '../components/employees/EmployeeEditModal.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { usePreferencesStore } from '../stores/preferencesStore'
import { useToastStore } from '../stores/toastStore'
import { useUiStore } from '../stores/uiStore'
import { departmentOptions as buildDepartmentOptions, resolveDepartmentIds } from '../utils/departments'

const portal = usePortalStore()
const ui = useUiStore()
const auth = useAuthStore()
const toast = useToastStore()
const preferences = usePreferencesStore()
const route = useRoute()
const router = useRouter()

// Управление каталогом (org.manage): создание, изменение, скрытие, удаление
const editTarget = ref(null)   // null | {} | employee
const deleteTarget = ref(null)
const showHidden = ref(false)

const q = ref('')
/** Выбранные подразделения — идентификаторы (строкой), как их отдаёт сервер. */
const departments = ref([])
const location = ref('')
const workFormat = ref('')
const managerId = ref('')
const mode = ref(localStorage.getItem('cp.employeesMode') || 'cards')

const MODES = [
  { value: 'cards', label: 'Карточки', icon: 'grid' },
  { value: 'table', label: 'Таблица', icon: 'list' },
]

// --- Настройки вида таблицы (ViewSettingsPanel) ---
// Настройки хранятся в профиле (сервер + локальный кэш): панель настроек
// переносит их между устройствами, здесь — видимость колонок и плотность строк.
const DEFAULT_COLUMNS = [
  { key: 'position', label: 'Должность', visible: true },
  { key: 'department', label: 'Подразделение', visible: true },
  { key: 'manager', label: 'Руководитель', visible: true },
  { key: 'phoneExt', label: 'Вн. номер', visible: true },
  { key: 'email', label: 'Почта', visible: true },
  { key: 'workFormat', label: 'Формат', visible: true },
  { key: 'location', label: 'Город', visible: true },
]

/** Подписи берём из списка колонок, видимость — из настроек профиля. */
function mergeColumns(saved) {
  const list = Array.isArray(saved) ? saved : []
  return DEFAULT_COLUMNS.map((column) => {
    const found = list.find((c) => c.key === column.key)
    return { ...column, visible: found ? found.visible !== false : column.visible }
  })
}

const columns = computed(() => mergeColumns(preferences.employeesColumns))
const density = computed(() => preferences.density)
const settingsOpen = ref(false)

function saveColumns(next) {
  preferences.set('employeesColumns', next.map((c) => ({ key: c.key, visible: c.visible !== false })))
}

function saveSettings(next) {
  if (next?.density) preferences.set('density', next.density)
}

const visibleColumns = computed(() => columns.value.filter((c) => c.visible !== false))
const colVisible = (key) => visibleColumns.value.some((c) => c.key === key)

const FORMAT_LABELS = { office: 'Офис', hybrid: 'Гибрид', remote: 'Удалённо', unknown: 'Не указан' }

/**
 * Опции фильтра по подразделениям: значение — идентификатор отдела,
 * подпись — полный путь подразделения (path) или его название.
 */
const departmentOptions = computed(() => buildDepartmentOptions(portal.directories))

/** Руководители — те, у кого есть подчинённые. */
const managerOptions = computed(() =>
  portal.employeeDirectory.filter((u) => portal.employeeDirectory.some((x) => x.managerId === u.id)),
)

function onManagerPick(ids) {
  managerId.value = ids.length ? String(ids[ids.length - 1]) : ''
}

// Реестр: сортировка и постраничная выдача выполняются на сервере
const table = useRegistryTable({
  store: portal,
  key: 'employees',
  sortKey: 'fullName',
  buildParams: (state) => ({
    q: q.value.trim() || undefined,
    departmentIds: departments.value.length ? departments.value.join(',') : undefined,
    location: location.value || undefined,
    workFormat: workFormat.value || undefined,
    managerId: managerId.value || undefined,
    includeInactive: showHidden.value ? 1 : undefined,
    ...state,
  }),
})

/**
 * Фильтр по подразделениям из ссылки: ?departmentId= — по идентификатору,
 * старая ссылка ?department=<название> — по названию из справочника.
 */
function applyQueryDepartments() {
  departments.value = resolveDepartmentIds(route.query, portal.directories)
}

// глубокая ссылка ?departmentId=из структуры, старая ?department= по названию
onMounted(async () => {
  await portal.fetchDirectories()
  if (!portal.employeeDirectory.length) await portal.fetchEmployeeDirectory()
  applyQueryDepartments()
  if (route.query.manager) managerId.value = String(route.query.manager)
  await table.reload()
})
watch(() => route.query.departmentId, () => {
  applyQueryDepartments()
  table.reload()
})
watch(() => route.query.department, () => {
  applyQueryDepartments()
  table.reload()
})
watch(() => route.query.manager, (v) => {
  managerId.value = v ? String(v) : ''
  table.reload()
})
watch([q, departments, location, workFormat, managerId], () => {
  table.page = 1
  table.load()
})
watch(mode, (v) => localStorage.setItem('cp.employeesMode', v))
watch(showHidden, () => {
  table.page = 1
  table.load()
})

async function reload() {
  await table.reload()
}

async function toggleHidden(e) {
  try {
    await repo.updateEmployee(e.id, { isActive: !e.isActive })
    await reload()
    toast.push(e.isActive ? 'Сотрудник вернулся в каталог' : 'Сотрудник скрыт из каталога')
  } catch (err) {
    toast.push(err.payload?.message || 'Не удалось изменить видимость', 'error')
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  const name = deleteTarget.value.fullName
  deleteTarget.value = null
  try {
    await repo.deleteEmployee(id)
    await reload()
    toast.push(`«${name}» удалён`)
  } catch (err) {
    toast.push(err.payload?.message || 'Не удалось удалить', 'error')
  }
}

// карточки и таблица показывают текущую страницу реестра
const filtered = computed(() => table.items)

/**
 * Печатная форма карточки сотрудника — в новой вкладке: сама карточка
 * остаётся открытой, а форма печатается без оболочки портала.
 * Параметр autoprint=1 включает печать сразу после загрузки данных.
 */
function openPrintForm(employee) {
  const target = router.resolve({
    name: 'print-employee',
    params: { id: employee.id },
    query: { autoprint: '1' },
  })
  window.open(target.href, '_blank', 'noopener')
}

const formatTag = (value) => {
  if (!value || value === 'unknown') return null
  return FORMAT_LABELS[value] || value
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Сотрудники</h2>
      <div class="view-subtitle">Справочник организации: {{ table.total }} чел.</div>
    </div>
    <div style="display: flex; gap: 8px; align-items: center">
      <button v-if="auth.can('org.manage')" class="btn btn-primary" type="button" @click="editTarget = {}">
        <AppIcon name="plus" :size="14" /> Добавить
      </button>
      <a class="btn" href="/api/employees/export" download style="text-decoration: none">
        <AppIcon name="download" :size="14" /> CSV
      </a>
      <ViewModeToggle v-model="mode" :modes="MODES" />
    </div>
  </div>

  <div class="toolbar" style="flex-wrap: wrap">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 230px; padding-left: 30px" type="search" placeholder="Поиск по ФИО, почте, телефону…" />
    </div>
    <SearchMultiSelect v-model="departments" :options="departmentOptions" placeholder="Все подразделения" search-placeholder="Поиск подразделения…" />
    <select v-model="location" class="input" style="min-width: 150px" aria-label="Город">
      <option value="">Все города</option>
      <option v-for="l in portal.directories.locations || []" :key="l" :value="l">{{ l }}</option>
    </select>
    <select v-model="workFormat" class="input" style="min-width: 140px" aria-label="Формат работы">
      <option value="">Любой формат</option>
      <option v-for="f in portal.directories.workFormats || []" :key="f.value" :value="f.value">{{ f.label }} · {{ f.count }}</option>
    </select>
    <label class="grouping-toggle" title="Показать скрытых сотрудников">
      <input v-model="showHidden" type="checkbox">
      <span>Скрытые</span>
    </label>
    <span class="muted" style="font-size: 12.5px">показано {{ table.from }}–{{ table.to }} из {{ table.total }}</span>
  </div>

  <div class="toolbar" style="flex-wrap: wrap">
    <UserMultiSelect
      :model-value="managerId ? [managerId] : []"
      :users="managerOptions"
      placeholder="Фильтр по руководителю"
      empty-hint="Руководитель не выбран"
      @update:model-value="onManagerPick"
    />
    <span v-if="managerId" class="muted" style="font-size: 12.5px">
      Подчинённые: {{ table.total }}
      <button class="btn btn-sm btn-ghost" type="button" @click="managerId = ''">Сбросить</button>
    </span>
  </div>

  <EmptyState v-if="!filtered.length" icon="users" title="Никого не найдено" hint="Попробуйте изменить запрос или фильтры" />

  <template v-else-if="mode === 'cards'">
    <div class="cards">
      <div
        v-for="e in filtered"
        :key="e.id"
        class="card card-pad employee-card"
        role="button"
        tabindex="0"
        @click="ui.openEmployee(e.id)"
        @keydown.enter="ui.openEmployee(e.id)"
      >
        <EmployeeAvatar :full-name="e.fullName" :photo-url="e.photoUrl" />
        <div class="employee-card-body">
          <div class="employee-name">
            {{ e.fullName }}
            <span v-if="!e.isActive" class="tag" style="margin-left: 4px">скрыт</span>
          </div>
          <div class="employee-meta">{{ e.position || '—' }}</div>
          <div v-if="e.department" class="employee-meta">{{ e.department }}</div>
          <div v-if="e.managerName" class="employee-meta" style="display: flex; gap: 4px; align-items: center">
            <AppIcon name="user" :size="11" /> {{ e.managerName }}
          </div>
          <div class="employee-meta" style="display: flex; gap: 8px; margin-top: 4px; flex-wrap: wrap">
            <span v-if="e.phoneExt"><AppIcon name="phone" :size="11" /> вн. {{ e.phoneExt }}</span>
            <span v-if="formatTag(e.workFormat)" class="tag" style="font-size: 11px">{{ formatTag(e.workFormat) }}</span>
            <span v-if="e.location" class="muted" style="font-size: 11px">{{ e.location }}</span>
          </div>
          <div class="employee-card-actions" @click.stop @keydown.stop>
            <button class="btn btn-sm btn-ghost" type="button" title="Печатная форма" @click="openPrintForm(e)"><AppIcon name="file" :size="12" /></button>
            <template v-if="auth.can('org.manage')">
              <button class="btn btn-sm btn-ghost" type="button" title="Изменить" @click="editTarget = e"><AppIcon name="edit" :size="12" /></button>
              <button class="btn btn-sm btn-ghost" type="button" :title="e.isActive ? 'Скрыть из каталога' : 'Вернуть в каталог'" @click="toggleHidden(e)"><AppIcon :name="e.isActive ? 'moon' : 'sun'" :size="12" /></button>
              <button class="btn btn-sm btn-ghost" type="button" title="Удалить" @click="deleteTarget = e"><AppIcon name="trash" :size="12" /></button>
            </template>
          </div>
        </div>
      </div>
    </div>
  </template>

  <div v-else class="card" style="overflow-x: auto">
    <div class="table-tools">
      <button class="btn btn-sm btn-ghost" type="button" @click="settingsOpen = true">
        <AppIcon name="settings" :size="13" /> Колонки и вид
      </button>
    </div>
    <table class="grid" :class="{ 'grid-compact': density === 'compact' }">
      <thead>
        <tr>
          <th style="width: 44px"></th>
          <SortTh label="Сотрудник" :active="table.sortBy === 'fullName'" :dir="table.sortDir" @sort="table.toggleSort('fullName')" />
          <SortTh v-if="colVisible('position')" label="Должность" :active="table.sortBy === 'position'" :dir="table.sortDir" @sort="table.toggleSort('position')" />
          <SortTh v-if="colVisible('department')" label="Подразделение" :active="table.sortBy === 'department'" :dir="table.sortDir" @sort="table.toggleSort('department')" />
          <SortTh v-if="colVisible('manager')" label="Руководитель" :active="table.sortBy === 'manager'" :dir="table.sortDir" @sort="table.toggleSort('manager')" />
          <SortTh v-if="colVisible('phoneExt')" label="Вн. номер" :active="table.sortBy === 'phoneExt'" :dir="table.sortDir" @sort="table.toggleSort('phoneExt')" />
          <SortTh v-if="colVisible('email')" label="Почта" :active="table.sortBy === 'email'" :dir="table.sortDir" @sort="table.toggleSort('email')" />
          <SortTh v-if="colVisible('workFormat')" label="Формат" :active="table.sortBy === 'workFormat'" :dir="table.sortDir" @sort="table.toggleSort('workFormat')" />
          <SortTh v-if="colVisible('location')" label="Город" :active="table.sortBy === 'location'" :dir="table.sortDir" @sort="table.toggleSort('location')" />
          <th style="width: 148px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in table.items" :key="e.id" class="row-click" @click="ui.openEmployee(e.id)">
          <td><EmployeeAvatar :full-name="e.fullName" :photo-url="e.photoUrl" size="sm" /></td>
          <td style="font-weight: 600; white-space: nowrap">{{ e.fullName }}</td>
          <td v-if="colVisible('position')">{{ e.position || '—' }}</td>
          <td v-if="colVisible('department')">{{ e.department || '—' }}</td>
          <td v-if="colVisible('manager')">{{ e.managerName || '—' }}</td>
          <td v-if="colVisible('phoneExt')">{{ e.phoneExt || '—' }}</td>
          <td v-if="colVisible('email')" style="max-width: 200px; overflow: hidden; text-overflow: ellipsis">{{ e.email || '—' }}</td>
          <td v-if="colVisible('workFormat')"><span v-if="formatTag(e.workFormat)" class="tag" style="font-size: 11px">{{ formatTag(e.workFormat) }}</span><template v-else>—</template></td>
          <td v-if="colVisible('location')" class="muted">
            {{ e.location || '—' }}
            <span v-if="!e.isActive" class="tag" style="margin-left: 4px">скрыт</span>
          </td>
          <td @click.stop>
            <div style="display: flex; gap: 4px; justify-content: flex-end">
              <button class="btn btn-sm btn-ghost" type="button" title="Печатная форма" @click="openPrintForm(e)"><AppIcon name="file" :size="12" /></button>
              <template v-if="auth.can('org.manage')">
                <button class="btn btn-sm btn-ghost" type="button" title="Изменить" @click="editTarget = e"><AppIcon name="edit" :size="12" /></button>
                <button class="btn btn-sm btn-ghost" type="button" :title="e.isActive ? 'Скрыть из каталога' : 'Вернуть в каталог'" @click="toggleHidden(e)"><AppIcon :name="e.isActive ? 'moon' : 'sun'" :size="12" /></button>
                <button class="btn btn-sm btn-ghost" type="button" title="Удалить" @click="deleteTarget = e"><AppIcon name="trash" :size="12" /></button>
              </template>
            </div>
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
    label="Сотрудников"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <ModalBase v-if="settingsOpen" title="Колонки и вид таблицы" subtitle="Настройки сохраняются в профиле и действуют на всех устройствах" @close="settingsOpen = false">
    <ViewSettingsPanel
      :settings="{ density }"
      :options="{ density: { label: 'Плотность строк', type: 'segmented', choices: [
        { value: 'normal', label: 'Обычная' },
        { value: 'compact', label: 'Компактная' },
      ], note: 'Плотность строк сохраняется в профиле и действует на всех устройствах.' } }"
      :columns="columns"
      columns-note="Видимость колонок сохраняется в профиле и действует на всех устройствах."
      @update:settings="saveSettings"
      @update:columns="saveColumns"
    />
    <div style="display: flex; gap: 8px; justify-content: flex-end; margin-top: 16px">
      <button class="btn" type="button" @click="settingsOpen = false">Готово</button>
    </div>
  </ModalBase>

  <EmployeeEditModal
    v-if="editTarget"
    :employee="editTarget.id ? editTarget : null"
    @close="editTarget = null"
    @saved="reload"
  />

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить сотрудника?"
    :message="`«${deleteTarget.fullName}» будет удалён безвозвратно. Если сотрудник вернётся — придётся создать карточку заново. Возможно, лучше просто скрыть его из каталога.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />

  <datalist id="e-poss">
    <option v-for="p in portal.directories.positions" :key="p.id" :value="p.name" />
  </datalist>
</template>

<style scoped>
.table-tools {
  display: flex;
  justify-content: flex-end;
  padding: 6px 8px 0;
}
.grid-compact :deep(td),
.grid-compact :deep(th) { padding-top: 4px; padding-bottom: 4px; }
.grouping-toggle {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-text-muted);
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
}
.grouping-toggle input { accent-color: var(--color-primary); }
.employee-card-actions {
  display: flex;
  gap: 2px;
  margin-top: 6px;
  opacity: 0;
  transition: opacity 0.15s;
}
.employee-card:hover .employee-card-actions { opacity: 1; }
/* На сенсорных экранах наведения нет — кнопки действий (в т. ч. печать) видны сразу */
@media (hover: none) {
  .employee-card-actions { opacity: 1; }
}
</style>
