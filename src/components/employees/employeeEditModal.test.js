import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import EmployeeEditModal from './EmployeeEditModal.vue'
import { backdropClose } from '../../directives/backdropClose'
import { clickOutside } from '../../directives/clickOutside'
import { usePortalStore } from '../../stores/portalStore'

/**
 * Рендер окна правки сотрудника на сервере (в проекте нет @vue/test-utils
 * и DOM-окружения): проверяем, что подразделение выбирается списком по
 * идентификатору, а не вводится названием текстом.
 */
const DIRECTORIES = {
  departments: [
    { id: 1, name: 'Администрация', path: 'Администрация' },
    { id: 2, name: 'Отдел кадров', path: 'Администрация / Отдел кадров' },
  ],
  positions: [],
}

async function render(employee) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const portal = usePortalStore()
  portal.directories = DIRECTORIES
  const app = createSSRApp(EmployeeEditModal, { employee })
  app.use(pinia)
  app.directive('backdrop-close', backdropClose)
  app.directive('click-outside', clickOutside)
  const ctx = {}
  const html = await renderToString(app, ctx)
  const teleports = Object.values(ctx.teleports || {}).join('')
  return `${html}${teleports}`
}

/** Отмечена ли опция списка подразделений с указанной подписью. */
function isSelected(text, label) {
  const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`<option[^>]*selected[^>]*>${escaped}</option>`).test(text)
}

describe('подразделение в окне правки сотрудника', () => {
  it('выбирается списком, а не вводится названием', async () => {
    const text = await render({ id: 5, fullName: 'Иванов Иван Иванович', departmentId: 2 })
    expect(text).toContain('id="e-dept"')
    expect(text).toContain('— не выбрано —')
    expect(text).toContain('Администрация / Отдел кадров')
    // значения опций — идентификаторы подразделений
    expect(text).toContain('<option value="1"')
    expect(text).toContain('<option value="2"')
  })

  it('подразделение из ответа сервера отмечено в списке', async () => {
    const text = await render({ id: 5, fullName: 'Иванов Иван Иванович', departmentId: 2 })
    expect(isSelected(text, 'Администрация / Отдел кадров')).toBe(true)
    expect(isSelected(text, 'Администрация')).toBe(false)
  })

  it('старый ответ без идентификатора — подразделение ищется по названию', async () => {
    const text = await render({ id: 5, fullName: 'Иванов Иван Иванович', department: 'Отдел кадров' })
    expect(isSelected(text, 'Администрация / Отдел кадров')).toBe(true)
  })

  it('без подразделения выбрана пустая опция', async () => {
    const text = await render({ id: 5, fullName: 'Иванов Иван Иванович' })
    expect(isSelected(text, '— не выбрано —')).toBe(true)
    expect(isSelected(text, 'Администрация / Отдел кадров')).toBe(false)
  })
})
