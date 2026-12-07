import { defineStore } from 'pinia'

import { repo } from '../repositories'

/** Способы загрузки реестров: ключ → функция репозитория. */
const REGISTRY_LOADERS = {
  employees: (params) => repo.employees(params),
  policies: (params) => repo.policies(params),
  duties: (params) => repo.duties(params),
  documents: (params) => repo.documents(params),
}

const EMPTY_META = { total: 0, page: 1, perPage: 50, pages: 1 }

export const usePortalStore = defineStore('portal', {
  state: () => ({
    announcements: [],
    employees: [],
    employeeDirectory: [],
    policies: [],
    duties: [],
    documents: [],
    documentCategories: [],
    directories: { departments: [], positions: [] },
    /** Метаданные постраничной выдачи: ключ реестра → {total, page, perPage, pages} */
    registryMeta: {},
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
    /**
     * Загрузка реестра с сортировкой и постраничной выдачей.
     * Сортировка и разбиение на страницы выполняются на сервере.
     */
    async fetchRegistry(key, params = {}) {
      const loader = REGISTRY_LOADERS[key]
      if (!loader) return { items: [], total: 0, page: 1, perPage: params.perPage || 50, pages: 1 }
      const data = await loader(params)
      this[key] = data.items || []
      this.registryMeta[key] = {
        ...EMPTY_META,
        ...(data.total != null ? { total: data.total } : {}),
        ...(data.page != null ? { page: data.page } : {}),
        ...(data.perPage != null ? { perPage: data.perPage } : {}),
        ...(data.pages != null ? { pages: data.pages } : {}),
      }
      return data
    },
    async fetchEmployees(params = {}) {
      return this.fetchRegistry('employees', params)
    },
    async fetchPolicies(params = {}) {
      return this.fetchRegistry('policies', params)
    },
    async fetchDuties(params = {}) {
      return this.fetchRegistry('duties', params)
    },
    async fetchDocuments(params = {}) {
      return this.fetchRegistry('documents', params)
    },
    /**
     * Полный справочник сотрудников (без постраничной выдачи) — для главной
     * страницы и привязки сотрудника к учётной записи.
     */
    async fetchEmployeeDirectory() {
      const data = await repo.employeeDirectory()
      this.employeeDirectory = data.items || []
      return this.employeeDirectory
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
