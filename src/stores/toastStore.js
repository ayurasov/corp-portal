/** Простые тосты-уведомления (по образцу LocalAlertViewport в todo-planner). */
import { defineStore } from 'pinia'

let nextId = 1

export const useToastStore = defineStore('toast', {
  state: () => ({ items: [] }),
  actions: {
    push(message, kind = 'success', timeout = 3200) {
      const id = nextId++
      this.items.push({ id, message, kind })
      setTimeout(() => this.dismiss(id), timeout)
    },
    dismiss(id) {
      this.items = this.items.filter((t) => t.id !== id)
    },
  },
})
