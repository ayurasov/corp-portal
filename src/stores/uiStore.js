/** Состояние интерфейса: сайдбар, тема, мобильная навигация, модальные окна (паттерн uiStore todo-planner). */
import { defineStore } from 'pinia'

function initialTheme() {
  const saved = localStorage.getItem('cp.theme')
  if (saved === 'dark') return 'dark'
  return 'light'
}

function applyTheme(theme) {
  document.documentElement.dataset.theme = theme
}

export const useUiStore = defineStore('ui', {
  state: () => ({
    sidebarCollapsed: localStorage.getItem('cp.sidebarCollapsed') === '1',
    theme: initialTheme(),
    mobileNavigationOpen: false,
    employeePanelId: null,
    policyPanelId: null,
    lightbox: null, // { src, title, downloadName }
  }),
  actions: {
    setTheme(theme) {
      this.theme = theme
      localStorage.setItem('cp.theme', theme)
      applyTheme(theme)
    },
    toggleTheme() {
      this.setTheme(this.theme === 'dark' ? 'light' : 'dark')
    },
    toggleSidebar() {
      this.sidebarCollapsed = !this.sidebarCollapsed
      localStorage.setItem('cp.sidebarCollapsed', this.sidebarCollapsed ? '1' : '0')
    },
    setMobileNavigation(open) {
      this.mobileNavigationOpen = open
      document.body.classList.toggle('mobile-navigation-open', open)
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
