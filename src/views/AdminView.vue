<script setup>
/** Администрирование: пользователи, настройки, структура (по полномочиям). */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import UsersTab from '../components/admin/UsersTab.vue'
import SettingsTab from '../components/admin/SettingsTab.vue'
import StructureTab from '../components/admin/StructureTab.vue'
import IntegrationsTab from '../components/admin/IntegrationsTab.vue'
import SyncPanel from '../components/admin/SyncPanel.vue'
import AuditTab from '../components/admin/AuditTab.vue'
import HealthTab from '../components/admin/HealthTab.vue'
import { useAuthStore } from '../stores/authStore'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

/** Вкладки видны только при наличии соответствующего полномочия.
 * Журнал аудита — по полномочию audit.view, а не только по роли администратора. */
const tabs = computed(() => [
  { id: 'users', label: 'Пользователи', icon: 'users', capability: 'users.manage' },
  { id: 'structure', label: 'Структура', icon: 'building', capability: 'org.manage' },
  { id: 'settings', label: 'Настройки', icon: 'settings', capability: 'settings.manage' },
  { id: 'integrations', label: 'Интеграции', icon: 'link', capability: 'integrations.manage' },
  { id: 'sync', label: 'Синхронизация', icon: 'repeat', capability: 'integrations.manage' },
  { id: 'audit', label: 'Аудит', icon: 'history', capability: 'audit.view' },
  { id: 'health', label: 'Состояние', icon: 'info', capability: 'health.view' },
].filter((t) => auth.can(t.capability)))

const active = ref(tabs.value[0]?.id || 'users')

onMounted(() => {
  const requested = route.query.tab
  if (requested && tabs.value.some((t) => t.id === requested)) active.value = requested
})

/** Если полномочие на активную вкладку исчезло — возвращаемся на доступную. */
watch(tabs, (list) => {
  if (!list.some((t) => t.id === active.value)) active.value = list[0]?.id || ''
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
      :aria-current="active === t.id ? 'page' : undefined"
      @click="select(t.id)"
    >
      <AppIcon :name="t.icon" :size="14" /> {{ t.label }}
    </button>
  </div>

  <UsersTab v-if="active === 'users'" />
  <StructureTab v-else-if="active === 'structure'" />
  <SettingsTab v-else-if="active === 'settings'" />
  <IntegrationsTab v-else-if="active === 'integrations'" />
  <SyncPanel v-else-if="active === 'sync'" />
  <AuditTab v-else-if="active === 'audit'" />
  <HealthTab v-else-if="active === 'health'" />
</template>
