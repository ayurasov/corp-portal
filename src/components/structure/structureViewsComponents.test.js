import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { describe, expect, it } from 'vitest'

import OrgChartBranch from './OrgChartBranch.vue'
import StructurePersonCard from './StructurePersonCard.vue'
import StructureUnitCard from './StructureUnitCard.vue'
import { peopleForest, unitForest } from '../../utils/structureViews'

/**
 * Рендер компонентов схемы на сервере (в проекте нет @vue/test-utils и
 * DOM-окружения): проверяем разметку карточек подразделения и сотрудника и
 * ветки схемы. Карточки получают узел леса, а не «сырой» ответ сервера.
 */

async function render(component, props) {
  const app = createSSRApp(component, props)
  return renderToString(app, {})
}

const ITEMS = [
  {
    id: 1,
    name: 'Служба персонала',
    kind: 'служба',
    directCount: 9,
    totalCount: 12,
    directReports: 3,
    staffWithoutLead: 2,
    lead: { id: 10, fullName: 'Каменских Ирина Львовна', position: 'Начальник отдела кадров' },
    leads: [
      { id: 10, employeeId: 10, fullName: 'Каменских Ирина Львовна', isPrimary: true },
      { id: 11, employeeId: 11, fullName: 'Соловьёва Мария Петровна', isPrimary: false },
    ],
    children: [
      { id: 2, name: 'Отдел кадров', kind: 'department', directCount: 3, totalCount: 3, children: [] },
    ],
  },
]

const PEOPLE = [
  { id: 10, fullName: 'Каменских Ирина Львовна', position: 'Начальник отдела кадров', departmentId: 1, managerResolvedId: null, functionalManagerIds: [] },
  { id: 11, fullName: 'Соловьёва Мария Петровна', position: 'Специалист по кадрам', departmentId: 1, managerResolvedId: 10, functionalManagerIds: [] },
  { id: 12, fullName: 'Гурьева Наталья Андреевна', position: 'Юрист', departmentId: null, managerResolvedId: null, functionalManagerIds: [10] },
]

describe('карточка подразделения', () => {
  it('показывает тип, название, руководителя и счётчики', async () => {
    const node = unitForest(ITEMS)[0]
    const html = await render(StructureUnitCard, { node })
    expect(html).toContain('Служба персонала')
    expect(html).toContain('служба')
    expect(html).toContain('Каменских Ирина Львовна')
    expect(html).toContain('Начальник отдела кадров')
    expect(html).toMatch(/<b[^>]*>9<\/b> в отделе/)
    expect(html).toContain('12 с вложенными')
    expect(html).toContain('3 прямых')
    expect(html).toContain('2 без руководителя')
    // второе назначение руководителя — припиской «+1»
    expect(html).toContain('+1')
    expect(html).toContain('1 подразделение')
  })

  it('метку «Вы здесь» и выделение показывает только по признакам', async () => {
    const node = unitForest(ITEMS)[0]
    const plain = await render(StructureUnitCard, { node })
    expect(plain).not.toContain('Вы здесь')
    expect(plain).not.toContain('unit-card--selected')

    const marked = await render(StructureUnitCard, { node, mine: true, selected: true })
    expect(marked).toContain('Вы здесь')
    expect(marked).toContain('unit-card--selected')
  })

  it('без руководителя и вложенных подразделений не рисует лишнего', async () => {
    const node = unitForest([{
      id: 5,
      name: 'Пустой отдел',
      kind: 'department',
      directCount: 0,
      totalCount: 0,
      lead: null,
      leads: [],
      children: [],
    }])[0]
    const html = await render(StructureUnitCard, { node })
    expect(html).toContain('Руководитель не назначен')
    expect(html).not.toContain('unit-card--path')
    expect(html).not.toContain('подразделение')
  })

  it('старый ответ сервера без новых полей не ломает карточку', async () => {
    const node = unitForest([{ id: 7, name: 'ЮрСлужба', children: [] }])[0]
    const html = await render(StructureUnitCard, { node })
    expect(html).toContain('ЮрСлужба')
    expect(html).toContain('Руководитель не назначен')
  })
})

describe('карточка сотрудника', () => {
  it('показывает ФИО, должность, подразделение и счётчики', async () => {
    const chief = peopleForest(PEOPLE)[0]
    const html = await render(StructurePersonCard, { node: chief, unitName: 'Служба персонала' })
    expect(html).toContain('Каменских Ирина Львовна')
    expect(html).toContain('Начальник отдела кадров')
    expect(html).toContain('Служба персонала')
    // из двух прямых подчинённых один — функциональный
    expect(html).toContain('1 прямой + 1 функц.')
    expect(html).toContain('Подчинённые: 2')
    // ветка равна прямым подчинённым — «в ветке» не показываем
    expect(html).not.toContain('в ветке')
  })

  it('показывает подчинённых во всей ветке, если они есть', async () => {
    const forest = peopleForest([
      { id: 1, fullName: 'Руководитель', position: 'Директор', managerResolvedId: null },
      { id: 2, fullName: 'Начальник', position: 'Начальник отдела', managerResolvedId: 1 },
      { id: 3, fullName: 'Сотрудник', position: 'Инженер', managerResolvedId: 2 },
    ])
    const html = await render(StructurePersonCard, { node: forest[0] })
    expect(html).toContain('1 прямой')
    expect(html).toContain('2 в ветке')
  })

  it('метку «Вы» показывает только своему сотруднику', async () => {
    const chief = peopleForest(PEOPLE)[0]
    const html = await render(StructurePersonCard, { node: chief, me: true })
    expect(html).toContain('>Вы<')
    const other = await render(StructurePersonCard, { node: chief })
    expect(other).not.toContain('>Вы<')
  })

  it('функциональное подчинение помечается', async () => {
    const chief = peopleForest(PEOPLE)[0]
    const outsider = chief.children.find((node) => node.id === 12)
    expect(outsider.functional).toBe(true)
    const html = await render(StructurePersonCard, { node: outsider })
    expect(html).toContain('функционально')
  })

  it('сотрудник без подчинённых не показывает счётчики и кнопку', async () => {
    const chief = peopleForest(PEOPLE)[0]
    const leaf = chief.children.find((node) => node.id === 11)
    const html = await render(StructurePersonCard, { node: leaf })
    expect(html).toContain('Соловьёва Мария Петровна')
    expect(html).not.toContain('Подчинённые:')
    expect(html).not.toContain('прямых')
    // лист уже по ширине — на схеме их сотни
    expect(html).toContain('person-node--leaf')
  })

  it('узел с подчинёнными не помечается листом', async () => {
    const chief = peopleForest(PEOPLE)[0]
    const html = await render(StructurePersonCard, { node: chief })
    expect(html).not.toContain('person-node--leaf')
  })
})

describe('ветка схемы', () => {
  it('рисует карточку и вложенный уровень, если ветка раскрыта', async () => {
    const forest = unitForest(ITEMS)
    const html = await render(OrgChartBranch, {
      node: forest[0],
      expanded: new Set([1]),
      path: new Set([1, 2]),
    })
    expect(html).toContain('id="org-node-1"')
    expect(html).toContain('id="org-node-2"')
    expect(html).toContain('oc-node--path')
  })

  it('свёрнутая ветка не рисует дочерние узлы', async () => {
    const forest = unitForest(ITEMS)
    const html = await render(OrgChartBranch, {
      node: forest[0],
      expanded: new Set(),
      path: new Set(),
    })
    expect(html).toContain('id="org-node-1"')
    expect(html).not.toContain('id="org-node-2"')
  })

  it('листья собирает в столбик, а ветви оставляет в ряд', async () => {
    // Узел с двумя листьями и одной ветвью: раньше вся группа вставала в ряд
    // и схема разрасталась в ширину, теперь листья идут столбиком.
    const forest = peopleForest([
      { id: 1, fullName: 'Руководитель', managerResolvedId: null },
      { id: 2, fullName: 'Начальник', managerResolvedId: 1 },
      { id: 3, fullName: 'Инженер', managerResolvedId: 1 },
      { id: 4, fullName: 'Техник', managerResolvedId: 1 },
      { id: 5, fullName: 'Сотрудник', managerResolvedId: 2 },
    ])
    const html = await render(OrgChartBranch, {
      node: forest[0],
      expanded: new Set([1, 2]),
      path: new Set(),
      stackLeaves: true,
    })
    expect(html).toContain('oc-level--mixed')
    expect(html).toContain('oc-node--group')
    expect(html).toContain('oc-level--stack')
    // и ветвь, и листья на месте
    expect(html).toContain('id="org-node-2"')
    expect(html).toContain('id="org-node-3"')
    expect(html).toContain('id="org-node-4"')
    expect(html).toContain('id="org-node-5"')
  })

  it('группа только из листьев рисуется столбиком без обёрток', async () => {
    const forest = peopleForest([
      { id: 1, fullName: 'Руководитель', managerResolvedId: null },
      { id: 2, fullName: 'Инженер', managerResolvedId: 1 },
      { id: 3, fullName: 'Техник', managerResolvedId: 1 },
    ])
    const html = await render(OrgChartBranch, {
      node: forest[0],
      expanded: new Set([1]),
      path: new Set(),
      stackLeaves: true,
    })
    expect(html).toContain('oc-level--stack')
    expect(html).not.toContain('oc-level--mixed')
    expect(html).not.toContain('oc-node--group')
  })

  it('без компактной раскладки дети стоят в ряд', async () => {
    const forest = peopleForest([
      { id: 1, fullName: 'Руководитель', managerResolvedId: null },
      { id: 2, fullName: 'Начальник', managerResolvedId: 1 },
      { id: 3, fullName: 'Инженер', managerResolvedId: 1 },
      { id: 4, fullName: 'Сотрудник', managerResolvedId: 2 },
    ])
    const html = await render(OrgChartBranch, {
      node: forest[0],
      expanded: new Set([1, 2]),
      path: new Set(),
      stackLeaves: false,
    })
    expect(html).not.toContain('oc-level--mixed')
    expect(html).not.toContain('oc-level--stack')
    expect(html).toContain('id="org-node-2"')
    expect(html).toContain('id="org-node-3"')
  })
})
