<script setup>
/** Каркас приложения (паттерн todo-planner): оболочка после готовности appData. */
import { computed, nextTick, onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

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
const router = useRouter()

// Публичные экраны (вход, мастер настройки) — без оболочки портала
const isPublicScreen = computed(() => route.meta?.public === true)
// Экраны печати (v1.6.1) — тоже без оболочки: на лист не должны попасть меню и шапка
const isPrintScreen = computed(() => route.meta?.print === true)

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
  async (id) => {
    if (!id) return
    ui.openEmployee(Number(id))
    // параметр убираем без перезагрузки — через роутер, чтобы не терять
    // состояние навигации (эталон todo-planner)
    const query = { ...route.query }
    delete query.employee
    try {
      await router.replace({ query })
    } catch {
      /* переход мог быть прерван другим навигационным действием */
    }
  },
  { immediate: true },
)

// --- Мобильная навигация: доступность (эталон todo-planner) ---

// Фокус, который был до открытия меню — вернём на него после закрытия
let lastFocusedElement = null

/** Фокусируемые элементы выдвижного меню (видимые) */
function mobileNavigationFocusableElements() {
  const navigation = document.getElementById('mobile-navigation')
  if (!navigation) return []
  return [...navigation.querySelectorAll('a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
    .filter((element) => element.getClientRects().length > 0)
}

/** Кнопка открытия меню живёт в AppTopBar.vue — находим её по классу */
function mobileNavigationTrigger() {
  return document.querySelector('.mobile-nav-trigger')
}

/**
 * Ловушка фокуса внутри выдвижного меню: Tab и Shift+Tab не выводят
 * фокус за его пределы, Esc закрывает меню.
 */
function handleGlobalKeydown(event) {
  if (!ui.mobileNavigationOpen) return
  if (event.key === 'Escape') {
    event.preventDefault()
    ui.closeMobileNavigation()
    return
  }
  if (event.key !== 'Tab') return
  const navigation = document.getElementById('mobile-navigation')
  const focusable = mobileNavigationFocusableElements()
  if (!navigation || !focusable.length) {
    event.preventDefault()
    navigation?.focus()
    return
  }
  const first = focusable[0]
  const last = focusable[focusable.length - 1]
  const focusIsOutside = !navigation.contains(document.activeElement)
  if (event.shiftKey && (document.activeElement === first || focusIsOutside)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && (document.activeElement === last || focusIsOutside)) {
    event.preventDefault()
    first.focus()
  }
}

// Меню закрывается при смене маршрута
watch(
  () => route.fullPath,
  () => {
    if (ui.mobileNavigationOpen) ui.closeMobileNavigation()
  },
)

// Класс на body — фон под выдвижным меню не скроллится
watch(
  () => ui.mobileNavigationOpen,
  async (isOpen, wasOpen) => {
    document.body.classList.toggle('mobile-navigation-open', isOpen)
    if (isOpen) {
      lastFocusedElement = document.activeElement
      await nextTick()
      mobileNavigationFocusableElements()[0]?.focus()
    } else if (wasOpen) {
      await nextTick()
      const focusTarget = lastFocusedElement?.isConnected ? lastFocusedElement : mobileNavigationTrigger()
      focusTarget?.focus()
      lastFocusedElement = null
    }
  },
)

onMounted(() => window.addEventListener('keydown', handleGlobalKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', handleGlobalKeydown)
  document.body.classList.remove('mobile-navigation-open')
})
</script>

<template>
  <RouterView v-if="isPublicScreen || isPrintScreen" />

  <div v-else-if="!appData.ready" class="app-loading" role="status" aria-live="polite">
    <AppIcon name="history" :size="18" /> Загрузка портала…
  </div>

  <div v-else-if="appData.failed" class="load-error-screen">
    <div class="card load-error-card">
      <h2>Не удаётся связаться с сервером</h2>
      <p class="muted">Проверьте подключение и попробуйте снова</p>
      <button class="btn btn-primary" type="button" @click="appData.retry()">Повторить</button>
    </div>
  </div>

  <div v-else class="app-shell">
    <!-- Выдвижное меню: id нужен ловушке фокуса и aria-controls кнопки меню -->
    <AppSidebar id="mobile-navigation" aria-label="Основная навигация" tabindex="-1" />
    <!-- Пока меню открыто, основная область недоступна для фокуса и скринридера -->
    <div
      class="app-main"
      :inert="ui.mobileNavigationOpen"
      :aria-hidden="ui.mobileNavigationOpen ? 'true' : undefined"
    >
      <AppTopBar />
      <main class="app-content scroll-thin">
        <RouterView />
      </main>
    </div>
    <!-- Затемнение под меню: закрывает его по клику мимо меню -->
    <button
      v-if="ui.mobileNavigationOpen"
      class="mobile-nav-backdrop"
      type="button"
      tabindex="-1"
      aria-label="Закрыть основную навигацию"
      @click="ui.closeMobileNavigation()"
    />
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
