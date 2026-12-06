<script setup>
/** Реестр функциональных обязанностей: поиск, фильтр отдела,
 * раскрываемая строка с полным описанием (UI-ревью: «нельзя посмотреть»). */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import { useTableSort } from '../utils/tableSort'
import EmptyState from '../components/common/EmptyState.vue'
import StatusBadge from '../components/StatusBadge.vue'
import { usePortalStore } from '../stores/portalStore'

const portal = usePortalStore()
const q = ref('')
const department = ref('')
const expanded = ref(null) // id раскрытой строки

onMounted(async () => {
  await Promise.all([portal.fetchDirectories(), portal.fetchDuties()])
})
watch([q, department], () => {
  portal.fetchDuties({ q: q.value || undefined, department: department.value || undefined })
  expanded.value = null
})

function toggle(id) {
  expanded.value = expanded.value === id ? null : id
}

// сортировка реестра по клику на заголовок
const { sortBy, sortDir, toggle: toggleSort, apply } = useTableSort('title')
const sortedDuties = computed(() => apply(portal.duties, {
  title: (d) => d.title,
  department: (d) => d.department,
  responsiblePosition: (d) => d.responsiblePosition,
  status: (d) => d.status,
  version: (d) => d.version,
}))
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Функциональные обязанности</h2>
      <div class="view-subtitle">Реестр обязанностей по отделам и ответственным должностям</div>
    </div>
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
    <span class="muted" style="font-size: 12.5px">{{ portal.duties.length }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <th style="width: 30px"></th>
          <SortTh label="Обязанность" :active="sortBy === 'title'" :dir="sortDir" @sort="toggle('title')" />
          <SortTh label="Отдел" :active="sortBy === 'department'" :dir="sortDir" @sort="toggle('department')" />
          <SortTh label="Ответственный" :active="sortBy === 'responsiblePosition'" :dir="sortDir" @sort="toggle('responsiblePosition')" />
          <SortTh label="Статус" :active="sortBy === 'status'" :dir="sortDir" @sort="toggle('status')" />
          <SortTh label="Версия" :active="sortBy === 'version'" :dir="sortDir" @sort="toggle('version')" />
        </tr>
      </thead>
      <tbody>
        <template v-for="d in sortedDuties" :key="d.id">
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
          </tr>
          <tr v-if="expanded === d.id">
            <td></td>
            <td colspan="5">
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
    <EmptyState v-if="!portal.duties.length" icon="list" title="Ничего не найдено" hint="Измените фильтры" />
  </div>
</template>

<style scoped>
.duty-detail { padding: 10px 0 14px; }
.duty-text { white-space: pre-wrap; line-height: 1.55; font-size: 13.5px; max-width: 900px; }
</style>
