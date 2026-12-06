<script setup>
/** Каталог сотрудников: карточки/таблица, поиск, фильтры (отдел, город, формат),
 * группировка по службам с переключателем и сворачиваемыми группами. */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import SearchMultiSelect from '../components/common/SearchMultiSelect.vue'
import ViewModeToggle from '../components/common/ViewModeToggle.vue'
import EmployeeAvatar from '../components/employees/EmployeeAvatar.vue'
import { usePortalStore } from '../stores/portalStore'
import { useUiStore } from '../stores/uiStore'

const portal = usePortalStore()
const ui = useUiStore()
const route = useRoute()

const q = ref('')
const departments = ref([])
const location = ref('')
const workFormat = ref('')
const mode = ref(localStorage.getItem('cp.employeesMode') || 'cards')
// группировка — явный переключатель, состояние запоминается (фаза UI-ревью)
const grouping = ref((localStorage.getItem('cp.employeesGrouping') ?? 'on') === 'on')
const collapsed = ref(new Set(JSON.parse(localStorage.getItem('cp.employeesCollapsed') || '[]')))

const MODES = [
  { value: 'cards', label: 'Карточки', icon: 'grid' },
  { value: 'table', label: 'Таблица', icon: 'list' },
]

const FORMAT_LABELS = { office: 'Офис', hybrid: 'Гибрид', remote: 'Удалённо', unknown: 'Не указан' }

const departmentOptions = computed(() =>
  portal.directories.departments.map((d) => ({ id: d.name, label: d.name })),
)

// глубокая ссылка ?department=из карточки сотрудника
onMounted(async () => {
  await portal.fetchDirectories()
  if (route.query.department) departments.value = [String(route.query.department)]
  await reload()
})
watch(() => route.query.department, (v) => {
  if (v) departments.value = [String(v)]
  reload()
})
watch([q, departments, location, workFormat], reload)
watch(mode, (v) => localStorage.setItem('cp.employeesMode', v))
watch(grouping, (v) => {
  localStorage.setItem('cp.employeesGrouping', v ? 'on' : 'off')
  if (!v) collapsed.value.clear()
})

async function reload() {
  await portal.fetchEmployees({
    q: q.value.trim() || undefined,
    department: departments.value.length === 1 ? departments.value[0] : undefined,
    location: location.value || undefined,
    workFormat: workFormat.value || undefined,
  })
}

// при мультиселекте бэкенд фильтрует по одному отделу — остальные фильтруем локально
const filtered = computed(() =>
  departments.value.length > 1
    ? portal.employees.filter((e) => departments.value.includes(e.department))
    : portal.employees,
)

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
      <div class="view-subtitle">Справочник организации: {{ filtered.length }} чел.</div>
    </div>
    <div style="display: flex; gap: 8px; align-items: center">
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
    <span class="muted" style="font-size: 12.5px">показано {{ filtered.length }} из {{ portal.employees.length }}</span>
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
            <div class="employee-name">{{ e.fullName }}</div>
            <div class="employee-meta">{{ e.position || '—' }}</div>
            <div v-if="!dept && e.department" class="employee-meta">{{ e.department }}</div>
            <div class="employee-meta" style="display: flex; gap: 8px; margin-top: 4px; flex-wrap: wrap">
              <span v-if="e.phoneExt"><AppIcon name="phone" :size="11" /> вн. {{ e.phoneExt }}</span>
              <span v-if="formatTag(e.workFormat)" class="tag" style="font-size: 11px">{{ formatTag(e.workFormat) }}</span>
              <span v-if="e.location" class="muted" style="font-size: 11px">{{ e.location }}</span>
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
    <table class="grid">
      <thead>
        <tr>
          <th style="width: 44px"></th>
          <th>Сотрудник</th>
          <th>Должность</th>
          <th>Подразделение</th>
          <th>Вн. номер</th>
          <th>Почта</th>
          <th>Формат</th>
          <th>Город</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in filtered" :key="e.id" class="row-click" @click="ui.openEmployee(e.id)">
          <td><EmployeeAvatar :full-name="e.fullName" :photo-url="e.photoUrl" size="sm" /></td>
          <td style="font-weight: 600; white-space: nowrap">{{ e.fullName }}</td>
          <td>{{ e.position || '—' }}</td>
          <td>{{ e.department || '—' }}</td>
          <td>{{ e.phoneExt || '—' }}</td>
          <td style="max-width: 200px; overflow: hidden; text-overflow: ellipsis">{{ e.email || '—' }}</td>
          <td><span v-if="formatTag(e.workFormat)" class="tag" style="font-size: 11px">{{ formatTag(e.workFormat) }}</span><template v-else>—</template></td>
          <td class="muted">{{ e.location || '—' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<style scoped>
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
.group-title-click {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  user-select: none;
}
</style>
