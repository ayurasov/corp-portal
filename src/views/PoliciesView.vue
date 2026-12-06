<script setup>
import { onMounted, ref, watch } from 'vue'

import StatusBadge from '../components/StatusBadge.vue'
import { usePortalStore } from '../stores/portalStore'

const portal = usePortalStore()
const q = ref('')
const actionStatus = ref('')
const docType = ref('')

const docTypes = ['Положение', 'Регламент', 'Процедура', 'Информационная запись']

onMounted(() => portal.fetchPolicies())

watch([q, actionStatus, docType], () => {
  portal.fetchPolicies({
    q: q.value || undefined,
    actionStatus: actionStatus.value || undefined,
    docType: docType.value || undefined,
  })
})
</script>

<template>
  <h1 class="page-title">Внутренняя политика</h1>
  <p class="page-subtitle">Свод положений: статус действия и утверждения, фокус-группы, ответственные</p>

  <div class="toolbar">
    <input v-model="q" class="input" style="min-width: 260px" placeholder="Поиск по названию…" />
    <select v-model="actionStatus" class="select">
      <option value="">Любой статус</option>
      <option>ДЕЙСТВУЕТ</option>
      <option>НЕ ДЕЙСТВУЕТ</option>
    </select>
    <select v-model="docType" class="select">
      <option value="">Все типы</option>
      <option v-for="t in docTypes" :key="t">{{ t }}</option>
    </select>
  </div>

  <div class="panel" style="padding: 0">
    <table class="grid">
      <thead>
        <tr>
          <th>№</th>
          <th>Тип</th>
          <th>Название</th>
          <th>Статус</th>
          <th>Ответственный</th>
          <th>Версия</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in portal.policies" :key="p.id">
          <td>{{ p.number }}</td>
          <td>{{ p.docType }}</td>
          <td>
            <div style="font-weight: 600">{{ p.title }}</div>
            <div class="muted" style="font-size: 13px">{{ p.section }} · {{ p.focusGroups.join(', ') }}</div>
          </td>
          <td><StatusBadge :action-status="p.actionStatus" :approval-status="p.approvalStatus" /></td>
          <td>{{ p.responsible }}</td>
          <td>{{ p.version }}</td>
        </tr>
      </tbody>
    </table>
    <p v-if="!portal.policies.length" class="empty">Ничего не найдено</p>
  </div>
</template>
