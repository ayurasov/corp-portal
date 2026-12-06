<script setup>
/** Каркас приложения (паттерн todo-planner): оболочка после готовности appData. */
import { watch } from 'vue'
import { useRoute } from 'vue-router'

import AppSidebar from './components/AppSidebar.vue'
import AppTopBar from './components/AppTopBar.vue'
import EmployeeDetailPanel from './components/employees/EmployeeDetailPanel.vue'
import PolicyDetailPanel from './components/policies/PolicyDetailPanel.vue'
import Lightbox from './components/common/Lightbox.vue'
import LocalToastViewport from './components/common/LocalToastViewport.vue'
import AppIcon from './components/common/AppIcon.vue'
import { useAppDataStore } from './stores/appData'
import { useAuthStore } from './stores/authStore'
import { useUiStore } from './stores/uiStore'

const auth = useAuthStore()
const appData = useAppDataStore()
const ui = useUiStore()
const route = useRoute()

watch(
  () => auth.isAuthenticated,
  (authenticated) => {
    if (authenticated) appData.loadAppData()
    else {
      appData.ready = true
      ui.closeEmployee()
      ui.closePolicy()
      ui.closeLightbox()
    }
  },
  { immediate: true },
)

// Глубокая ссылка на карточку сотрудника: /?employee=<id>
watch(
  () => route.query.employee,
  (id) => {
    if (id) {
      ui.openEmployee(Number(id))
      routerReplaceEmployee()
    }
  },
  { immediate: true },
)

function routerReplaceEmployee() {
  // параметр удаляем без перезагрузки
  const q = { ...route.query }
  delete q.employee
  history.replaceState(history.state, '', route.path + (Object.keys(q).length ? `?${new URLSearchParams(q)}` : ''))
}
</script>

<template>
  <RouterView v-if="route.name === 'login' || route.name === 'setup'" />

  <div v-else-if="!appData.ready" class="spinner-wrap">
    <AppIcon name="history" :size="18" /> Загрузка портала…
  </div>

  <div v-else-if="appData.failed" class="spinner-wrap" style="flex-direction: column; gap: 14px">
    <div class="card card-pad" style="max-width: 380px; text-align: center">
      <div style="font-weight: 600; margin-bottom: 6px">Не удаётся связаться с сервером</div>
      <div class="muted" style="font-size: 13px; margin-bottom: 12px">Проверьте подключение и попробуйте снова</div>
      <button class="btn btn-primary" type="button" @click="appData.retry()">Повторить</button>
    </div>
  </div>

  <div v-else class="app-shell">
    <AppSidebar />
    <div class="app-main">
      <AppTopBar />
      <main class="app-content scroll-thin">
        <RouterView />
      </main>
    </div>
  </div>

  <EmployeeDetailPanel v-if="ui.employeePanelId" :employee-id="ui.employeePanelId" />
  <PolicyDetailPanel v-if="ui.policyPanelId" :policy-id="ui.policyPanelId" />
  <Lightbox
    v-if="ui.lightbox"
    :src="ui.lightbox.src"
    :title="ui.lightbox.title"
    :download-name="ui.lightbox.downloadName"
    @close="ui.closeLightbox()"
  />
  <LocalToastViewport />
</template>
