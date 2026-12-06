/** Состояние интерфейса: сайдбар, мобильная навигация, модальные окна (паттерн uiStore todo-planner). */
import { defineStore } from 'pinia'

export const useUiStore = defineStore('ui', {
  state: () => ({
    sidebarCollapsed: localStorage.getItem('cp.sidebarCollapsed') === '1',
    mobileNavigationOpen: false,
    employeePanelId: null,
    policyPanelId: null,
    lightbox: null, // { src, title, downloadName }
  }),
  actions: {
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
