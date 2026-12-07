<script setup>
/** Каталог сотрудников: карточки/таблица, поиск, фильтры (отдел, город, формат),
 * группировка по службам с переключателем и сворачиваемыми группами.
 * Сортировка и постраничная выдача — на сервере. */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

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
import { useToastStore } from '../stores/toastStore'
import { useUiStore } from '../stores/uiStore'

const portal = usePortalStore()
const ui = useUiStore()
const auth = useAuthStore()
const toast = useToastStore()
const route = useRoute()

// Управление каталогом (org.manage): создание, изменение, скрытие, удаление
const editTarget = ref(null)   // null | {} | employee
const deleteTarget = ref(null)
const showHidden = ref(false)

const q = ref('')
const departments = ref([])
const location = ref('')
const workFormat = ref('')
const managerId = ref('')
const mode = ref(localStorage.getItem('cp.employeesMode') || 'cards')
// группировка — явный переключатель, состояние запоминается (фаза UI-ревью)
const grouping = ref((localStorage.getItem('cp.employeesGrouping') ?? 'on') === 'on')
const collapsed = ref(new Set(JSON.parse(localStorage.getItem('cp.employeesCollapsed') || '[]')))

const MODES = [
  { value: 'cards', label: 'Карточки', icon: 'grid' },
  { value: 'table', label: 'Таблица', icon: 'list' },
]

// --- Настройки вида таблицы (ViewSettingsPanel) ---
// Состояние хранится в localStorage: панель настроек переносит настройки
// отображения между разделами, здесь — видимость колонок и плотность строк.
const DEFAULT_COLUMNS = [
  { key: 'position', label: 'Должность', visible: true },
  { key: 'department', label: 'Подразделение', visible: true },
  { key: 'manager', label: 'Руководитель', visible: true },
  { key: 'phoneExt', label: 'Вн. номер', visible: true },
  { key: 'email', label: 'Почта', visible: true },
  { key: 'workFormat', label: 'Формат', visible: true },
  { key: 'location', label: 'Город', visible: true },
]

function loadColumns() {
  try {
    const saved = JSON.parse(localStorage.getItem('cp.employeesColumns') || 'null')
    if (!Array.isArray(saved) || !saved.length) return DEFAULT_COLUMNS.map((c) => ({ ...c }))
    return DEFAULT_COLUMNS.map((column) => {
      const found = saved.find((c) => c.key === column.key)
      return { ...column, visible: found ? found.visible !== false : column.visible }
    })
  } catch {
    return DEFAULT_COLUMNS.map((c) => ({ ...c }))
  }
}

const columns = ref(loadColumns())
const density = ref(localStorage.getItem('cp.employeesDensity') || 'normal')
const settingsOpen = ref(false)

function saveColumns(next) {
  columns.value = next
  localStorage.setItem('cp.employeesColumns', JSON.stringify(next))
}

watch(density, (v) => localStorage.setItem('cp.employeesDensity', v))

const visibleColumns = computed(() => columns.value.filter((c) => c.visible !== false))
const colVisible = (key) => visibleColumns.value.some((c) => c.key === key)

const FORMAT_LABELS = { office: 'Офис', hybrid: 'Гибрид', remote: 'Удалённо', unknown: 'Не указан' }

const departmentOptions = computed(() =>
  portal.directories.departments.map((d) => ({ id: d.name, label: d.name })),
)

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
    departments: departments.value.length ? departments.value.join(',') : undefined,
    location: location.value || undefined,
    workFormat: workFormat.value || undefined,
    managerId: managerId.value || undefined,
    includeInactive: showHidden.value ? 1 : undefined,
    ...state,
  }),
})

// глубокая ссылка ?department=из карточки сотрудника, ?manager=из структуры
onMounted(async () => {
  await portal.fetchDirectories()
  if (!portal.employeeDirectory.length) await portal.fetchEmployeeDirectory()
  if (route.query.department) departments.value = [String(route.query.department)]
  if (route.query.manager) managerId.value = String(route.query.manager)
  await table.reload()
})
watch(() => route.query.department, (v) => {
  if (v) departments.value = [String(v)]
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
watch(grouping, (v) => {
  localStorage.setItem('cp.employeesGrouping', v ? 'on' : 'off')
  if (!v) collapsed.value.clear()
})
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

const groups = computed(() => {
  const map = new Map()
  for (const e of filtered.value) {
    const key = e.department || 'Без подразделения'
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(e)
  }
  return [...map.entries()].sort((a, b) => b[1].length - a[1].length)
})

function toggleGroup(dept) {
  const next = new Set(collapsed.value)
  if (next.has(dept)) next.delete(dept)
  else next.add(dept)
  collapsed.value = next
  localStorage.setItem('cp.employeesCollapsed', JSON.stringify([...next]))
}

const allCollapsed = computed(() =>
  grouping.value && groups.value.length > 0 && groups.value.every(([dept]) => collapsed.value.has(dept)))

function toggleAllGroups() {
  const next = allCollapsed.value
    ? new Set()
    : new Set(groups.value.map(([dept]) => dept))
  collapsed.value = next
  localStorage.setItem('cp.employeesCollapsed', JSON.stringify([...next]))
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
    <label class="grouping-toggle" title="Группировать карточки по службам">
      <input v-model="grouping" type="checkbox">
      <span>По службам</span>
    </label>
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
    <template v-for="[dept, list] in grouping ? groups : [['', filtered]]" :key="dept">
      <div v-if="dept" class="group-title group-title-click" role="button" tabindex="0"
           @click="toggleGroup(dept)" @keydown.enter="toggleGroup(dept)">
        <AppIcon :name="collapsed.has(dept) ? 'more' : 'more'" :size="14"
                 :style="{ transform: collapsed.has(dept) ? 'rotate(-90deg)' : 'rotate(90deg)', transition: 'transform .15s' }" />
        {{ dept }} <span class="tag">{{ list.length }}</span>
      </div>
      <div v-show="!collapsed.has(dept)" class="cards">
        <div
          v-for="e in list"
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
            <div v-if="!dept && e.department" class="employee-meta">{{ e.department }}</div>
            <div v-if="e.managerName" class="employee-meta" style="display: flex; gap: 4px; align-items: center">
              <AppIcon name="user" :size="11" /> {{ e.managerName }}
            </div>
            <div class="employee-meta" style="display: flex; gap: 8px; margin-top: 4px; flex-wrap: wrap">
              <span v-if="e.phoneExt"><AppIcon name="phone" :size="11" /> вн. {{ e.phoneExt }}</span>
              <span v-if="formatTag(e.workFormat)" class="tag" style="font-size: 11px">{{ formatTag(e.workFormat) }}</span>
              <span v-if="e.location" class="muted" style="font-size: 11px">{{ e.location }}</span>
            </div>
            <div v-if="auth.can('org.manage')" class="employee-card-actions" @click.stop>
              <button class="btn btn-sm btn-ghost" type="button" title="Изменить" @click="editTarget = e"><AppIcon name="edit" :size="12" /></button>
              <button class="btn btn-sm btn-ghost" type="button" :title="e.isActive ? 'Скрыть из каталога' : 'Вернуть в каталог'" @click="toggleHidden(e)"><AppIcon :name="e.isActive ? 'moon' : 'sun'" :size="12" /></button>
              <button class="btn btn-sm btn-ghost" type="button" title="Удалить" @click="deleteTarget = e"><AppIcon name="trash" :size="12" /></button>
            </div>
          </div>
        </div>
      </div>
    </template>
    <button v-if="grouping && groups.length > 1" class="btn btn-ghost btn-sm" type="button" style="margin-top: 10px" @click="toggleAllGroups">
      {{ allCollapsed ? 'Развернуть все' : 'Свернуть все' }}
    </button>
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
          <th v-if="auth.can('org.manage')" style="width: 120px"></th>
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
          <td v-if="auth.can('org.manage')" @click.stop>
            <div style="display: flex; gap: 4px; justify-content: flex-end">
              <button class="btn btn-sm btn-ghost" type="button" title="Изменить" @click="editTarget = e"><AppIcon name="edit" :size="12" /></button>
              <button class="btn btn-sm btn-ghost" type="button" :title="e.isActive ? 'Скрыть из каталога' : 'Вернуть в каталог'" @click="toggleHidden(e)"><AppIcon :name="e.isActive ? 'moon' : 'sun'" :size="12" /></button>
              <button class="btn btn-sm btn-ghost" type="button" title="Удалить" @click="deleteTarget = e"><AppIcon name="trash" :size="12" /></button>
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

  <ModalBase v-if="settingsOpen" title="Колонки и вид таблицы" subtitle="Настройки сохраняются в этом браузере" @close="settingsOpen = false">
    <ViewSettingsPanel
      :settings="{ density }"
      :options="{ density: { label: 'Плотность строк', type: 'segmented', choices: [
        { value: 'normal', label: 'Обычная' },
        { value: 'compact', label: 'Компактная' },
      ] } }"
      :columns="columns"
      @update:settings="density = $event.density"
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

  <datalist id="e-depts">
    <option v-for="d in portal.directories.departments" :key="d.id" :value="d.name" />
  </datalist>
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
.group-title-click {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  user-select: none;
}
</style>
