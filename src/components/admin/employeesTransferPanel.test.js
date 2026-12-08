import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import EmployeesTransferPanel from './EmployeesTransferPanel.vue'

/**
 * Рендер панели переноса сотрудников на сервере (в проекте нет
 * @vue/test-utils и DOM-окружения): проверяем каркас — выгрузку в трёх
 * форматах, поле файла, флаг и кнопки. План приходит с сервера по кнопке,
 * в SSR его нет.
 */
async function render() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const app = createSSRApp(EmployeesTransferPanel)
  app.use(pinia)
  return renderToString(app, {})
}

describe('панель переноса сотрудников', () => {
  it('содержит выгрузку, поле файла и кнопки проверки и применения', async () => {
    const html = await render()
    expect(html).toContain('Выгрузка')
    expect(html).toContain('Проверить')
    expect(html).toContain('Применить')
    expect(html).toContain('Вставить пример')
    expect(html).toContain('Загрузить файл')
  })

  it('предлагает выгрузку в трёх форматах', async () => {
    const html = await render()
    expect(html).toContain('data-testid="employees-transfer-export-json"')
    expect(html).toContain('data-testid="employees-transfer-export-csv"')
    expect(html).toContain('data-testid="employees-transfer-export-zip"')
    expect(html).toContain('/employees/transfer/export')
    expect(html).toContain('ZIP с фото')
  })

  it('объясняет правила сопоставления', async () => {
    const html = await render()
    expect(html).toContain('podelu.employees')
    expect(html).toContain('по email')
    expect(html).toContain('табельному номеру')
    expect(html).toContain('учётные записи не создаются')
  })

  it('предлагает флаг правленых в портале записей', async () => {
    const html = await render()
    expect(html).toContain('Разрешить файлу затирать записи')
  })

  it('без плана таблицы полей нет', async () => {
    const html = await render()
    expect(html).not.toContain('В портале')
    expect(html).not.toContain('employees-transfer-plan')
    expect(html).not.toContain('Оставить всё')
  })
})
