import { defineStore } from 'pinia'

import { repo } from '../repositories'

export const usePortalStore = defineStore('portal', {
  state: () => ({
    announcements: [],
    employees: [],
    policies: [],
    duties: [],
    directories: { departments: [], positions: [] },
    loading: false,
  }),
  actions: {
    async fetchAnnouncements() {
      const data = await repo.announcements()
      this.announcements = data.items
    },
    async fetchEmployees(params = {}) {
      const data = await repo.employees(params)
      this.employees = data.items
    },
    async fetchPolicies(params = {}) {
      const data = await repo.policies(params)
      this.policies = data.items
    },
    async fetchDuties(params = {}) {
      const data = await repo.duties(params)
      this.duties = data.items
    },
    async fetchDirectories() {
      this.directories = await repo.directories()
    },
  },
})
