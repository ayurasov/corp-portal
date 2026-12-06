/**
 * Стартовая загрузка данных портала после входа (паттерн appData todo-planner):
 * оболочка приложения показывается только после appDataReady.
 */
import { defineStore } from 'pinia'

import { repo } from '../repositories'
import { useAuthStore } from './authStore'
import { usePortalStore } from './portalStore'

export const useAppDataStore = defineStore('appData', {
  state: () => ({
    ready: false,
    failed: false,
  }),
  actions: {
    async loadAppData() {
      const auth = useAuthStore()
      if (!auth.isAuthenticated) {
        this.ready = true
        return
      }
      this.failed = false
      const portal = usePortalStore()
      try {
        // последняя версия — для бейджа «новое» у «Что нового»
        try {
          const { repo } = await import('../repositories')
          const rel = await repo.releases()
          this.latestRelease = rel.latest || null
        } catch { /* раздел не критичен */ }
        await Promise.all([
          portal.fetchDirectories(),
          portal.fetchAnnouncements(),
          portal.fetchEmployees(),
        ])
      } catch (e) {
        if (e?.status !== 401) this.failed = true
      } finally {
        this.ready = true
      }
    },
    async retry() {
      this.ready = false
      await this.loadAppData()
    },
  },
})
