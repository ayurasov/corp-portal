/** Настройки приложения: runtime org name и модули (админ — редактирование). */
import { defineStore } from 'pinia'

import { repo } from '../repositories'

export const useSettingsStore = defineStore('settings', {
  state: () => ({
    orgName: null, // до загрузки — fallback из VITE_ORG_NAME
    settings: null,
  }),
  actions: {
    async loadPublic() {
      try {
        const data = await repo.settingsPublic()
        if (data?.orgName) this.orgName = data.orgName
      } catch {
        /* экран входа работает и без этого */
      }
    },
    async load() {
      this.settings = await repo.settings()
    },
    async save(patch) {
      this.settings = await repo.updateSettings(patch)
      if (patch.orgName) this.orgName = patch.orgName
      return this.settings
    },
  },
})
