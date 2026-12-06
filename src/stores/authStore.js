import { defineStore } from 'pinia'

import { repo } from '../repositories'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null,
    loaded: false,
  }),
  getters: {
    isAuthenticated: (state) => state.user !== null,
    isAdmin: (state) => state.user?.role === 'admin',
  },
  actions: {
    async bootstrap() {
      try {
        const data = await repo.me()
        this.user = data.user
        if (this.user && repo.refreshCsrf) await repo.refreshCsrf()
      } catch {
        this.user = null
      } finally {
        this.loaded = true
      }
    },
    async login(login, password) {
      const data = await repo.login(login, password)
      this.user = data.user
    },
    async logout() {
      try {
        await repo.logout()
      } finally {
        this.user = null
      }
    },
  },
})
