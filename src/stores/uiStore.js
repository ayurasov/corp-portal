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
    // Состояние свёрнутого сайдбара до открытия мобильного меню: пока меню
    // открыто, сайдбар развёрнут, после закрытия возвращаем прежнее состояние
    desktopSidebarCollapsedBeforeMobile: null,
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
    /**
     * Открыть мобильное меню: сайдбар разворачивается на всю ширину,
     * чтобы пункты читались (эталон todo-planner).
     */
    openMobileNavigation() {
      if (this.mobileNavigationOpen) return
      this.desktopSidebarCollapsedBeforeMobile = this.sidebarCollapsed
      this.sidebarCollapsed = false
      this.mobileNavigationOpen = true
    },
    /** Закрыть мобильное меню и вернуть прежнее состояние свёрнутого сайдбара */
    closeMobileNavigation() {
      if (!this.mobileNavigationOpen) return
      this.mobileNavigationOpen = false
      if (this.desktopSidebarCollapsedBeforeMobile !== null) {
        this.sidebarCollapsed = this.desktopSidebarCollapsedBeforeMobile
      }
      this.desktopSidebarCollapsedBeforeMobile = null
    },
    toggleMobileNavigation() {
      if (this.mobileNavigationOpen) this.closeMobileNavigation()
      else this.openMobileNavigation()
    },
    /**
     * Прежний переключатель состояния (вызывается из AppTopBar.vue):
     * открытие и закрытие теперь с восстановлением сайдбара.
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
