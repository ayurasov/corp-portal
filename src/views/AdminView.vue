<script setup>
/** Администрирование: пользователи, настройки, структура (по полномочиям). */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import UsersTab from '../components/admin/UsersTab.vue'
import SettingsTab from '../components/admin/SettingsTab.vue'
import StructureTab from '../components/admin/StructureTab.vue'
import IntegrationsTab from '../components/admin/IntegrationsTab.vue'
import AuditTab from '../components/admin/AuditTab.vue'
import { useAuthStore } from '../stores/authStore'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const tabs = computed(() => [
  { id: 'users', label: 'Пользователи', icon: 'users', capability: 'users.manage' },
  { id: 'structure', label: 'Структура', icon: 'building', capability: 'org.manage' },
  { id: 'settings', label: 'Настройки', icon: 'settings', capability: 'settings.manage' },
  { id: 'integrations', label: 'Интеграции', icon: 'link', capability: 'integrations.manage' },
  ...(auth.isAdmin ? [{ id: 'audit', label: 'Аудит', icon: 'history', capability: null }] : []),
].filter((t) => t.capability === null || auth.can(t.capability)))

const active = ref(tabs.value[0]?.id || 'users')

onMounted(() => {
  const requested = route.query.tab
  if (requested && tabs.value.some((t) => t.id === requested)) active.value = requested
})
function select(id) {
  active.value = id
  router.replace({ query: { tab: id } })
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Администрирование</h2>
      <div class="view-subtitle">Пользователи, структура и настройки портала</div>
    </div>
  </div>

  <div class="toolbar" style="border-bottom: 1px solid var(--color-border); margin-bottom: 16px">
    <button
      v-for="t in tabs"
      :key="t.id"
      class="btn"
      :class="{ 'btn-primary': active === t.id }"
      type="button"
      @click="select(t.id)"
    >
      <AppIcon :name="t.icon" :size="14" /> {{ t.label }}
    </button>
  </div>

  <UsersTab v-if="active === 'users'" />
  <StructureTab v-else-if="active === 'structure'" />
  <SettingsTab v-else-if="active === 'settings'" />
  <IntegrationsTab v-else-if="active === 'integrations'" />
  <AuditTab v-else-if="active === 'audit'" />
</template>
