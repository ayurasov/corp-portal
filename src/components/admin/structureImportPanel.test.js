import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import StructureImportPanel from './StructureImportPanel.vue'

/**
 * Рендер панели импорта структуры на сервере (в проекте нет @vue/test-utils и
 * DOM-окружения): проверяем каркас — поле файла, кнопки и подсказку по
 * столбцам. План приходит с сервера по кнопке, в SSR его нет.
 */
async function render() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const app = createSSRApp(StructureImportPanel)
  app.use(pinia)
  return renderToString(app, {})
}

describe('панель импорта структуры', () => {
  it('содержит поле файла, кнопки проверки и применения', async () => {
    const html = await render()
    expect(html).toContain('Проверить')
    expect(html).toContain('Применить')
    expect(html).toContain('Вставить пример')
    expect(html).toContain('Загрузить файл')
  })

  it('объясняет, какие столбцы нужны и что будет создано', async () => {
    const html = await render()
    expect(html).toContain('табельный номер')
    expect(html).toContain('Разделитель')
    expect(html).toContain('существующие не')
  })

  it('предлагает создавать недостающих сотрудников', async () => {
    const html = await render()
    expect(html).toContain('Создавать сотрудников, которых нет в системе')
  })

  it('без плана таблицы строк нет', async () => {
    const html = await render()
    expect(html).not.toContain('Что изменится')
  })
})
