<script setup>
import { onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import StatusBadge from '../components/StatusBadge.vue'
import { usePortalStore } from '../stores/portalStore'

const portal = usePortalStore()
const q = ref('')
const department = ref('')

onMounted(async () => {
  await Promise.all([portal.fetchDirectories(), portal.fetchDuties()])
})
watch([q, department], () => {
  portal.fetchDuties({ q: q.value || undefined, department: department.value || undefined })
})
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
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <th>Обязанность</th>
          <th>Отдел</th>
          <th>Ответственный</th>
          <th>Статус</th>
          <th>Версия</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="d in portal.duties" :key="d.id">
          <td style="font-weight: 600">{{ d.title }}</td>
          <td>{{ d.department }}</td>
          <td>{{ d.responsiblePosition }}</td>
          <td><StatusBadge :action-status="d.status" /></td>
          <td class="muted">{{ d.version }}</td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="!portal.duties.length" icon="list" title="Ничего не найдено" hint="Измените фильтры" />
  </div>
</template>
