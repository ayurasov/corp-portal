import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import StructureTransferPanel from './StructureTransferPanel.vue'

/**
 * Рендер панели переноса структуры на сервере (в проекте нет @vue/test-utils и
 * DOM-окружения): проверяем каркас — выгрузку, поле файла, флаги и кнопки.
 * План приходит с сервера по кнопке, в SSR его нет.
 */
async function render() {
  const pinia = createPinia()
  setActivePinia(pinia)
  const app = createSSRApp(StructureTransferPanel)
  app.use(pinia)
  return renderToString(app, {})
}

describe('панель переноса структуры', () => {
  it('содержит выгрузку, поле файла и кнопки проверки и применения', async () => {
    const html = await render()
    expect(html).toContain('Выгрузить файл')
    expect(html).toContain('Проверить')
    expect(html).toContain('Применить')
    expect(html).toContain('Вставить пример')
    expect(html).toContain('Загрузить файл')
  })

  it('ссылка выгрузки ведёт на файл переноса', async () => {
    const html = await render()
    expect(html).toContain('data-testid="transfer-export"')
    expect(html).toContain('/structure/transfer/export')
  })

  it('объясняет правила сопоставления', async () => {
    const html = await render()
    expect(html).toContain('podelu.org-structure')
    expect(html).toContain('по пути от корня')
    expect(html).toContain('не удаляются')
  })

  it('предлагает три флага переноса', async () => {
    const html = await render()
    expect(html).toContain('Пропускать назначения, если сотрудник не найден')
    expect(html).toContain('Снимать руководителей, которых нет в файле')
    expect(html).toContain('Применить настройку глубины из файла')
  })

  it('без плана таблицы подразделений нет', async () => {
    const html = await render()
    expect(html).not.toContain('Что изменится')
    expect(html).not.toContain('Останется в портале вне файла')
  })
})
