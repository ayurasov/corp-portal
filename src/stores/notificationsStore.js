/** Уведомления: лента + счётчик непрочитанных (паттерн todo-planner). */
import { defineStore } from 'pinia'

import { repo } from '../repositories'

export const useNotificationsStore = defineStore('notifications', {
  state: () => ({
    items: [],
    unread: 0,
    loaded: false,
  }),
  actions: {
    async fetch() {
      try {
        const data = await repo.notifications({ limit: 30 })
        this.items = data.items
        this.unread = data.unread
        this.loaded = true
      } catch {
        /* колокольчик не должен ломать интерфейс */
      }
    },
    async markRead(id) {
      await repo.markNotificationRead(id)
      const n = this.items.find((i) => i.id === id)
      if (n && !n.read) {
        n.read = true
        this.unread = Math.max(0, this.unread - 1)
      }
    },
    async markAllRead() {
      await repo.markAllNotificationsRead()
      this.items.forEach((i) => { i.read = true })
      this.unread = 0
    },
  },
})
