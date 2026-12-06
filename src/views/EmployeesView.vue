<script setup>
import { onMounted, ref, watch } from 'vue'

import EmployeeAvatar from '../components/EmployeeAvatar.vue'
import { usePortalStore } from '../stores/portalStore'

const portal = usePortalStore()
const q = ref('')
const department = ref('')

onMounted(async () => {
  await Promise.all([portal.fetchDirectories(), portal.fetchEmployees()])
})

watch([q, department], () => {
  portal.fetchEmployees({ q: q.value || undefined, department: department.value || undefined })
})
</script>

<template>
  <h1 class="page-title">Сотрудники</h1>
  <p class="page-subtitle">Справочник организации: отделы, должности, внутренние номера</p>

  <div class="toolbar">
    <input v-model="q" class="input" style="min-width: 260px" placeholder="Поиск по ФИО…" />
    <select v-model="department" class="select">
      <option value="">Все отделы</option>
      <option v-for="d in portal.directories.departments" :key="d.id" :value="d.name">{{ d.name }}</option>
    </select>
  </div>

  <p v-if="!portal.employees.length" class="empty">Никого не найдено</p>

  <div class="cards">
    <div v-for="e in portal.employees" :key="e.id" class="panel" style="margin: 0">
      <div class="employee-card">
        <EmployeeAvatar :full-name="e.fullName" :photo-url="e.photoUrl" />
        <div class="employee-card-body">
          <div class="employee-name">{{ e.fullName }}</div>
          <div class="employee-meta">{{ e.position }} · {{ e.department }}</div>
          <div v-if="e.phoneExt || e.workMode" class="employee-meta">
            <template v-if="e.phoneExt">вн. {{ e.phoneExt }}<template v-if="e.workMode"> · </template></template>{{ e.workMode }}
          </div>
          <div v-if="e.email" class="employee-meta">{{ e.email }}</div>
          <div v-if="e.phone" class="employee-meta">{{ e.phone }}</div>
          <div v-if="e.telegram" class="employee-meta">TG: {{ e.telegram }}</div>
        </div>
      </div>
    </div>
  </div>
</template>
