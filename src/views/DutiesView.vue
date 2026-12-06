<script setup>
import { onMounted, ref, watch } from 'vue'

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
  <h1 class="page-title">Функциональные обязанности</h1>
  <p class="page-subtitle">Реестр обязанностей по отделам и ответственным должностям</p>

  <div class="toolbar">
    <input v-model="q" class="input" style="min-width: 260px" placeholder="Поиск…" />
    <select v-model="department" class="select">
      <option value="">Все отделы</option>
      <option v-for="d in portal.directories.departments" :key="d.id" :value="d.name">{{ d.name }}</option>
    </select>
  </div>

  <div class="panel" style="padding: 0">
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
          <td>{{ d.version }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="!portal.duties.length" class="empty">Ничего не найдено</p>
  </div>
</template>
