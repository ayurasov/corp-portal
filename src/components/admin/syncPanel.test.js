import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import SyncPanel from './SyncPanel.vue'
import { useAuthStore } from '../../stores/authStore'

/**
 * Рендер вкладки «Синхронизация» на сервере (в проекте нет @vue/test-utils
 * и DOM-окружения): проверяем, что шаблон собирается и нужные блоки на месте.
 * Данные приходят из репозитория при монтировании — в SSR onMounted не
 * выполняется, поэтому проверяем каркас вкладки.
 */
async function render(user) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore()
  auth.user = user
  const app = createSSRApp(SyncPanel)
  app.use(pinia)
  const ctx = {}
  const html = await renderToString(app, ctx)
  return html
}

const ADMIN = { id: 1, login: 'admin', role: 'admin', capabilities: [] }
const GUEST = { id: 2, login: 'guest', role: 'user', capabilities: [] }

describe('вкладка «Синхронизация»', () => {
  it('показывает четыре блока: источники, журнал, конфликты и сверку', async () => {
    const html = await render(ADMIN)
    expect(html).toContain('Источники')
    expect(html).toContain('Журнал запусков')
    expect(html).toContain('Конфликты')
    expect(html).toContain('Сверка списков')
  })

  it('содержит кнопки запуска источников, запуска всех и сверки', async () => {
    const html = await render(ADMIN)
    expect(html).toContain('Запустить все')
    expect(html).toContain('Запустить')
    expect(html).toContain('Обновить всё')
  })

  it('объясняет, что запуск ставится в очередь воркера', async () => {
    const html = await render(ADMIN)
    expect(html).toContain('в очередь')
  })

  it('без полномочия «Интеграции» показывает отказ', async () => {
    const html = await render(GUEST)
    expect(html).toContain('Недостаточно прав')
    expect(html).not.toContain('Запустить все')
  })
})
