<script setup>
import { onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import StatusBadge from '../components/StatusBadge.vue'
import { usePortalStore } from '../stores/portalStore'
import { useUiStore } from '../stores/uiStore'

const portal = usePortalStore()
const ui = useUiStore()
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
  <div class="view-header">
    <div>
      <h2>Внутренняя политика</h2>
      <div class="view-subtitle">Свод положений: статусы, фокус-группы, ответственные</div>
    </div>
  </div>

  <div class="toolbar">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" placeholder="Поиск по названию…">
    </div>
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

  <div class="card" style="padding: 0; overflow-x: auto">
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
        <tr v-for="p in portal.policies" :key="p.id" class="row-click" @click="ui.openPolicy(p.id)">
          <td class="muted">{{ p.number }}</td>
          <td><span class="tag">{{ p.docType }}</span></td>
          <td>
            <div style="font-weight: 600">{{ p.title }}</div>
            <div class="muted" style="font-size: 12px; margin-top: 1px">{{ p.section }}<template v-if="p.focusGroups.length"> · {{ p.focusGroups.join(', ') }}</template></div>
          </td>
          <td><StatusBadge :action-status="p.actionStatus" :approval-status="p.approvalStatus" /></td>
          <td>{{ p.responsible }}</td>
          <td class="muted">{{ p.version }}</td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="!portal.policies.length" icon="clipboard" title="Ничего не найдено" hint="Измените фильтры" />
  </div>
</template>
