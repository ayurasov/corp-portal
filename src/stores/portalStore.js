import { defineStore } from 'pinia'

import { repo } from '../repositories'

export const usePortalStore = defineStore('portal', {
  state: () => ({
    announcements: [],
    employees: [],
    policies: [],
    duties: [],
    documents: [],
    documentCategories: [],
    directories: { departments: [], positions: [] },
    loading: false,
  }),
  actions: {
    async fetchAnnouncements() {
      const data = await repo.announcements()
      this.announcements = data.items
    },
    async createAnnouncement(payload) {
      await repo.createAnnouncement(payload)
      await this.fetchAnnouncements()
    },
    async updateAnnouncement(id, payload) {
      await repo.updateAnnouncement(id, payload)
      await this.fetchAnnouncements()
    },
    async deleteAnnouncement(id) {
      await repo.deleteAnnouncement(id)
      await this.fetchAnnouncements()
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
    async fetchDocuments(params = {}) {
      const data = await repo.documents(params)
      this.documents = data.items
    },
    async fetchDocumentCategories() {
      const data = await repo.documentCategories()
      this.documentCategories = data.items
    },
    async fetchDirectories() {
      this.directories = await repo.directories()
    },
  },
})
