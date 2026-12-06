<script setup>
/** Каталог сотрудников: карточки/таблица, поиск, мультиселект отделов, группировка. */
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
const mode = ref(localStorage.getItem('cp.employeesMode') || 'cards')

const MODES = [
  { value: 'cards', label: 'Карточки', icon: 'grid' },
  { value: 'table', label: 'Таблица', icon: 'list' },
]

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
watch([q, departments], reload)
watch(mode, (v) => localStorage.setItem('cp.employeesMode', v))

async function reload() {
  await portal.fetchEmployees({
    q: q.value.trim() || undefined,
    department: departments.value.length === 1 ? departments.value[0] : undefined,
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
const showGroups = computed(() => !q.value.trim() && departments.value.length === 0)
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Сотрудники</h2>
      <div class="view-subtitle">Справочник организации: {{ portal.employees.length }} чел.</div>
    </div>
    <div style="display: flex; gap: 8px; align-items: center">
      <a class="btn" href="/api/employees/export" download style="text-decoration: none">
        <AppIcon name="download" :size="14" /> CSV
      </a>
      <ViewModeToggle v-model="mode" :modes="MODES" />
    </div>
  </div>

  <div class="toolbar">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" placeholder="Поиск по ФИО…" />
    </div>
    <SearchMultiSelect v-model="departments" :options="departmentOptions" placeholder="Все подразделения" search-placeholder="Поиск подразделения…" />
    <span class="muted" style="font-size: 12.5px">показано {{ filtered.length }} из {{ portal.employees.length }}</span>
  </div>

  <EmptyState v-if="!filtered.length" icon="users" title="Никого не найдено" hint="Попробуйте изменить запрос или фильтры" />

  <template v-else-if="mode === 'cards'">
    <template v-for="[dept, list] in showGroups ? groups : [['', filtered]]" :key="dept">
      <div v-if="dept" class="group-title">
        {{ dept }} <span class="tag">{{ list.length }}</span>
      </div>
      <div class="cards">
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
              <span v-if="e.workMode"><AppIcon name="clock" :size="11" /> {{ e.workMode }}</span>
            </div>
          </div>
        </div>
      </div>
    </template>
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
          <th>Режим</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in filtered" :key="e.id" class="row-click" @click="ui.openEmployee(e.id)">
          <td><EmployeeAvatar :full-name="e.fullName" :photo-url="e.photoUrl" size="sm" /></td>
          <td style="font-weight: 600; white-space: nowrap">{{ e.fullName }}</td>
          <td>{{ e.position || '—' }}</td>
          <td>{{ e.department || '—' }}</td>
          <td>{{ e.phoneExt || '—' }}</td>
          <td style="max-width: 220px; overflow: hidden; text-overflow: ellipsis">{{ e.email || '—' }}</td>
          <td class="muted">{{ e.workMode || '—' }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
