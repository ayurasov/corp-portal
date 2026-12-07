/** Состояние интерфейса: тема, сайдбар, мобильная навигация, модальные окна (паттерн uiStore todo-planner).
 *
 * Тема и свёрнутое меню берутся из preferencesStore: настройки хранятся в профиле
 * и переносятся между устройствами. Здесь остаётся только «действующее» значение
 * (режим «системная» разворачивается в light/dark) и применение темы к документу. */
import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

import { useAuthStore } from './authStore'
import { usePreferencesStore } from './preferencesStore'

/**
 * Тема операционной системы (prefers-color-scheme). Модульный ref: значение
 * нужно и вычислению действующей темы, и подписке на смену темы в системе.
 */
const systemTheme = ref('light')

let systemThemeBound = false
/** Следим за темой системы — режим «системная» реагирует на её смену. */
function bindSystemTheme() {
  if (systemThemeBound || typeof window === 'undefined' || !window.matchMedia) return
  systemThemeBound = true
  const media = window.matchMedia('(prefers-color-scheme: dark)')
  systemTheme.value = media.matches ? 'dark' : 'light'
  const onChange = (event) => { systemTheme.value = event.matches ? 'dark' : 'light' }
  if (typeof media.addEventListener === 'function') media.addEventListener('change', onChange)
  else if (typeof media.addListener === 'function') media.addListener(onChange)
}

/** Действующая тема: режим «системная» разворачивается в light/dark. */
function resolveTheme(preference) {
  if (preference === 'system') return systemTheme.value
  return preference === 'dark' ? 'dark' : 'light'
}

/** Применяем тему к документу; cp.theme читает main.js до монтирования (без вспышки). */
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme
  try {
    localStorage.setItem('cp.theme', theme)
  } catch {
    /* приватный режим браузера: тему применим, кэш — не обязателен */
  }
}

let preferencesSyncStarted = false
/** Настройки с сервера подтягиваются после входа (и при смене пользователя). */
function startPreferencesSync(preferences) {
  if (preferencesSyncStarted) return
  preferencesSyncStarted = true
  const auth = useAuthStore()
  watch(() => auth.isAuthenticated, (authenticated) => {
    if (authenticated) preferences.load()
  }, { immediate: true })
}

export const useUiStore = defineStore('ui', {
  state: () => {
    const preferences = usePreferencesStore()
    bindSystemTheme()
    // Тема из настроек применяется сразу и переключается, когда меняется профиль
    watch(() => preferences.theme, (value) => applyTheme(resolveTheme(value)), { immediate: true })
    watch(systemTheme, () => applyTheme(resolveTheme(preferences.theme)))
    startPreferencesSync(preferences)
    return {
      mobileNavigationOpen: false,
      employeePanelId: null,
      policyPanelId: null,
      lightbox: null, // { src, title, downloadName }
    }
  },
  getters: {
    /** Действующая тема ('light' | 'dark') — режим «системная» уже развёрнут. */
    theme: () => resolveTheme(usePreferencesStore().theme),
    /** Свёрнуто ли меню; в мобильном открытое меню всегда развёрнуто. */
    sidebarCollapsed: (state) => (
      state.mobileNavigationOpen ? false : Boolean(usePreferencesStore().sidebarCollapsed)
    ),
  },
  actions: {
    /** Тема из настроек: 'light' | 'dark' | 'system'. */
    setTheme(theme) {
      const next = theme === 'dark' ? 'dark' : theme === 'light' ? 'light' : 'system'
      return usePreferencesStore().set('theme', next)
    },
    /** Переключение светлой и тёмной темы (кнопка в шапке портала). */
    toggleTheme() {
      return this.setTheme(this.theme === 'dark' ? 'light' : 'dark')
    },
    /** Свёрнутое меню — настройка профиля (хранится на сервере). */
    toggleSidebar() {
      const preferences = usePreferencesStore()
      return preferences.set('sidebarCollapsed', !preferences.sidebarCollapsed)
    },
    /**
     * Открыть мобильное меню: сайдбар разворачивается на всю ширину,
     * чтобы пункты читались (эталон todo-planner).
     */
    openMobileNavigation() {
      this.mobileNavigationOpen = true
    },
    /** Закрыть мобильное меню: сайдбар возвращается к состоянию настройки. */
    closeMobileNavigation() {
      this.mobileNavigationOpen = false
    },
    toggleMobileNavigation() {
      if (this.mobileNavigationOpen) this.closeMobileNavigation()
      else this.openMobileNavigation()
    },
    /**
     * Прежний переключатель состояния (вызывается из AppTopBar.vue):
     * открытие и закрытие мобильного меню.
     */
    setMobileNavigation(open) {
      if (open) this.openMobileNavigation()
      else this.closeMobileNavigation()
    },
    openEmployee(id) {
      this.employeePanelId = id
    },
    closeEmployee() {
      this.employeePanelId = null
    },
    openPolicy(id) {
      this.policyPanelId = id
    },
    closePolicy() {
      this.policyPanelId = null
    },
    openLightbox(payload) {
      this.lightbox = payload
    },
    closeLightbox() {
      this.lightbox = null
    },
  },
})
