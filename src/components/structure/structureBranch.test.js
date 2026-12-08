import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { describe, expect, it } from 'vitest'

import StructureBranch from './StructureBranch.vue'
import { departmentNodePayload } from '../../utils/departments'

/**
 * Рендер ветки дерева структуры на сервере (в проекте нет @vue/test-utils
 * и DOM-окружения): проверяем разметку узла — счётчики, список руководителей
 * и метку типа уровня. Отсутствие новых полей в ответе сервера (старый
 * снимок структуры) не должно ломать компонент.
 */
async function render(node, collapsed = new Set()) {
  const app = createSSRApp(StructureBranch, { node, collapsed })
  const ctx = {}
  const html = await renderToString(app, ctx)
  return html
}

/** Узел с полным набором полей v1.8.0. */
const FULL_NODE = {
  id: 11,
  name: 'Аппарат президента',
  description: 'Общее руководство',
  kind: 'служба',
  sortOrder: 100,
  reportsToNone: true,
  directCount: 4,
  totalCount: 116,
  directReports: 3,
  staffWithoutLead: 2,
  lead: { id: 68, fullName: 'Иванов Иван Иванович', position: 'Президент' },
  leads: [
    { id: 68, fullName: 'Иванов Иван Иванович', position: 'Президент', isPrimary: true },
    { id: 69, fullName: 'Петров Пётр Петрович', position: 'Помощник', isPrimary: false },
  ],
  children: [],
}

describe('ветка дерева структуры', () => {
  it('показывает счётчики отдела с понятными подписями', async () => {
    const html = await render(FULL_NODE)
    expect(html).toContain('4 в отделе')
    expect(html).toContain('116 с вложенными')
    expect(html).toContain('3 прямых подчинённых')
    expect(html).toContain('2 без руководителя')
  })

  it('выводит список руководителей: основной первым и с пометкой', async () => {
    const html = await render(FULL_NODE)
    expect(html).toContain('Иванов Иван Иванович')
    expect(html).toContain('Петров Пётр Петрович')
    expect(html).toContain('основной')
    // основной идёт раньше остальных
    expect(html.indexOf('Иванов Иван Иванович')).toBeLessThan(html.indexOf('Петров Пётр Петрович'))
  })

  it('показывает метку типа уровня', async () => {
    const html = await render(FULL_NODE)
    expect(html).toContain('служба')
  })

  it('не показывает метку типа уровня для обычного отдела', async () => {
    const html = await render({ ...FULL_NODE, kind: 'department' })
    expect(html).not.toContain('structure-kind')
  })

  it('прямых подчинённых и сотрудников без руководителя не показывает, если их нет', async () => {
    const html = await render({ ...FULL_NODE, directReports: 0, staffWithoutLead: 0 })
    expect(html).not.toContain('прямых подчинённых')
    expect(html).not.toContain('без руководителя')
    expect(html).toContain('4 в отделе')
  })

  it('без назначений показывает, что руководитель не назначен', async () => {
    const html = await render({ ...FULL_NODE, lead: null, leads: [] })
    expect(html).toContain('Руководитель не назначен')
  })

  it('старый ответ сервера без новых полей не ломает компонент', async () => {
    const html = await render({
      id: 12,
      name: 'ЮрСлужба',
      description: '',
      directCount: 7,
      totalCount: 7,
      lead: { id: 70, fullName: 'Сидоров Сидор', position: 'Юрист' },
      children: [],
    })
    expect(html).toContain('ЮрСлужба')
    expect(html).toContain('Сидоров Сидор')
    expect(html).toContain('7 в отделе')
    expect(html).not.toContain('structure-kind')
    expect(html).not.toContain('Руководитель не назначен')
  })

  it('узел с вложенными отделами показывает кнопку свёртывания', async () => {
    const html = await render({
      ...FULL_NODE,
      children: [{
        id: 13,
        name: 'Отдел кадров',
        description: '',
        directCount: 2,
        totalCount: 2,
        lead: null,
        leads: [],
        children: [],
      }],
    })
    expect(html).toContain('Свернуть')
    expect(html).toContain('aria-expanded="true"')
  })

  it('событие open-department передаёт узел: идентификатор и название', () => {
    // Клик по узлу в каталог уводит по идентификатору подразделения,
    // поэтому событие несёт объект узла, а не одно название.
    expect(departmentNodePayload(FULL_NODE)).toEqual({ id: 11, name: 'Аппарат президента' })
  })

  it('вложенный узел тоже передаётся со своим идентификатором', () => {
    const child = { id: 13, name: 'Отдел кадров' }
    expect(departmentNodePayload(child)).toEqual({ id: 13, name: 'Отдел кадров' })
  })
})
