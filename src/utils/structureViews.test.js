import { describe, expect, it } from 'vitest'

import {
  ancestorsOf,
  clampZoom,
  expandedToLevel,
  forestDepth,
  indexForest,
  kindOptions,
  myUnitIds,
  peopleForest,
  pluralRu,
  revealInCollapsed,
  revealInExpanded,
  searchStructure,
  sortRows,
  unitForest,
  unitRows,
} from './structureViews'

/**
 * Представления структуры: лес подразделений и лес подчинения, путь к узлу,
 * раскрытие уровней, строки таблицы, сортировка, поиск и метка «Вы здесь».
 * Все функции чистые, поэтому проверяем их на небольшом снимке.
 */

/** Дерево подразделений в том виде, в каком его отдаёт снимок. */
const ITEMS = [
  {
    id: 1,
    name: 'Компания',
    kind: 'company',
    sortOrder: 100,
    directCount: 2,
    totalCount: 6,
    directReports: 0,
    staffWithoutLead: 0,
    lead: { id: 10, fullName: 'Директор', position: 'Генеральный директор' },
    leads: [{ id: 10, employeeId: 10, fullName: 'Директор', isPrimary: true }],
    children: [
      {
        id: 2,
        name: 'Служба',
        kind: 'служба',
        sortOrder: 100,
        directCount: 3,
        totalCount: 4,
        directReports: 2,
        staffWithoutLead: 1,
        lead: { id: 11, fullName: 'Начальник службы', position: 'Начальник' },
        leads: [{ id: 11, employeeId: 11, fullName: 'Начальник службы', isPrimary: true }],
        children: [
          {
            id: 3,
            name: 'Отдел',
            kind: 'department',
            sortOrder: 100,
            directCount: 1,
            totalCount: 1,
            directReports: 0,
            staffWithoutLead: 0,
            lead: null,
            leads: [],
            children: [],
          },
        ],
      },
    ],
  },
]

/** Люди снимка: руководитель уже вычислен сервером. */
const PEOPLE = [
  { id: 10, fullName: 'Директор', position: 'Генеральный директор', departmentId: 1, managerResolvedId: null, functionalManagerIds: [] },
  { id: 11, fullName: 'Начальник службы', position: 'Начальник', departmentId: 2, managerResolvedId: 10, functionalManagerIds: [] },
  { id: 12, fullName: 'Сотрудник отдела', position: 'Инженер', departmentId: 3, managerResolvedId: 11, functionalManagerIds: [] },
  { id: 13, fullName: 'Вне структуры', position: 'Консультант', departmentId: null, managerResolvedId: null, functionalManagerIds: [11] },
]

const FOREST = unitForest(ITEMS)
const ROWS = unitRows(FOREST)

describe('лес подразделений', () => {
  it('строит уровни и вложенность из дерева снимка', () => {
    expect(FOREST).toHaveLength(1)
    expect(FOREST[0].id).toBe(1)
    expect(FOREST[0].depth).toBe(0)
    expect(FOREST[0].children[0].id).toBe(2)
    expect(FOREST[0].children[0].depth).toBe(1)
    expect(FOREST[0].children[0].children[0].depth).toBe(2)
  })

  it('не дублирует узел, встречающийся второй раз', () => {
    const broken = [
      { id: 1, name: 'А', children: [{ id: 2, name: 'Б', children: [] }] },
      { id: 2, name: 'Б', children: [] },
    ]
    const forest = unitForest(broken)
    expect(forest.map((node) => node.id)).toEqual([1])
    expect(forest[0].children.map((node) => node.id)).toEqual([2])
  })

  it('пустой и битый ответ не ломает сборку', () => {
    expect(unitForest()).toEqual([])
    expect(unitForest([null, undefined, { name: 'без id' }])).toEqual([])
  })

  it('индекс и предки узла', () => {
    const index = indexForest(FOREST)
    expect(index.get(3).parentId).toBe(2)
    expect(ancestorsOf(index, 3)).toEqual([1, 2])
    expect(ancestorsOf(index, 1)).toEqual([])
    expect(ancestorsOf(index, 999)).toEqual([])
  })

  it('раскрытие до уровня', () => {
    expect([...expandedToLevel(FOREST, 1)]).toEqual([])
    expect([...expandedToLevel(FOREST, 2)]).toEqual([1])
    expect([...expandedToLevel(FOREST, null)].sort()).toEqual([1, 2])
  })

  it('глубина леса', () => {
    expect(forestDepth(FOREST)).toBe(3)
    expect(forestDepth([])).toBe(0)
  })
})

describe('строки таблицы подразделений', () => {
  it('несут путь от корня, уровень и счётчики ветки', () => {
    const byName = Object.fromEntries(ROWS.map((row) => [row.name, row]))
    expect(byName.Отдел.path).toBe('Компания / Служба / Отдел')
    expect(byName.Отдел.parentPath).toBe('Компания / Служба')
    expect(byName.Отдел.level).toBe(3)
    expect(byName.Служба.childCount).toBe(1)
    expect(byName.Служба.branchUnitCount).toBe(1)
    expect(byName.Компания.branchUnitCount).toBe(2)
    expect(byName.Служба.leadName).toBe('Начальник службы')
    expect(byName.Служба.leadPosition).toBe('Начальник')
    expect(byName.Отдел.leadName).toBe('')
    expect(byName.Служба.directReports).toBe(2)
    expect(byName.Служба.staffWithoutLead).toBe(1)
  })

  it('идут в порядке дерева и помнят его номер', () => {
    expect(ROWS.map((row) => row.name)).toEqual(['Компания', 'Служба', 'Отдел'])
    expect(ROWS.map((row) => row.treeOrder)).toEqual([0, 1, 2])
  })

  it('сортируются по пути, числам и строкам', () => {
    expect(sortRows(ROWS, 'path', 'desc').map((row) => row.name))
      .toEqual(['Отдел', 'Служба', 'Компания'])
    expect(sortRows(ROWS, 'directCount', 'desc').map((row) => row.name))
      .toEqual(['Служба', 'Компания', 'Отдел'])
    expect(sortRows(ROWS, 'kind', 'asc').map((row) => row.kind))
      .toEqual(['служба', 'company', 'department'])
  })

  it('при равных значениях сохраняют порядок дерева', () => {
    const rows = [
      { ...ROWS[1], treeOrder: 1, directCount: 5, name: 'Б' },
      { ...ROWS[2], treeOrder: 2, directCount: 5, name: 'А' },
    ]
    expect(sortRows(rows, 'directCount', 'desc').map((row) => row.name)).toEqual(['Б', 'А'])
  })

  it('типы уровней для фильтра считаются с количеством', () => {
    expect(kindOptions(ROWS)).toEqual([
      { value: 'служба', label: 'служба', count: 1 },
      { value: 'company', label: 'company', count: 1 },
      { value: 'department', label: 'department', count: 1 },
    ])
  })
})

describe('лес подчинения «Люди»', () => {
  it('строится по вычисленному руководителю и считает ветку', () => {
    const forest = peopleForest(PEOPLE)
    expect(forest).toHaveLength(1)
    const director = forest[0]
    expect(director.id).toBe(10)
    expect(director.directCount).toBe(1)
    expect(director.branchCount).toBe(3)
    const chief = director.children[0]
    expect(chief.id).toBe(11)
    expect(chief.directCount).toBe(2)
    expect(chief.branchCount).toBe(2)
  })

  it('сотрудник без линейного руководителя встаёт под функционального', () => {
    const chief = peopleForest(PEOPLE)[0].children[0]
    const outsider = chief.children.find((node) => node.id === 13)
    expect(outsider).toBeTruthy()
    expect(outsider.functional).toBe(true)
    expect(chief.functionalCount).toBe(1)
  })

  it('цикл в данных не прячет людей', () => {
    const cyclic = [
      { id: 1, fullName: 'А', managerResolvedId: 2 },
      { id: 2, fullName: 'Б', managerResolvedId: 1 },
      { id: 3, fullName: 'В', managerResolvedId: null },
    ]
    const ids = new Set()
    const walk = (nodes) => {
      for (const node of nodes) {
        ids.add(node.id)
        walk(node.children)
      }
    }
    walk(peopleForest(cyclic))
    expect([...ids].sort()).toEqual([1, 2, 3])
  })

  it('сам себе руководителем не становится', () => {
    const forest = peopleForest([{ id: 1, fullName: 'А', managerResolvedId: 1 }])
    expect(forest).toHaveLength(1)
    expect(forest[0].children).toEqual([])
  })

  it('неактивные сотрудники в схему не попадают', () => {
    const forest = peopleForest([
      { id: 1, fullName: 'А', managerResolvedId: null },
      { id: 2, fullName: 'Б', managerResolvedId: 1, isActive: false },
    ])
    expect(forest).toHaveLength(1)
    expect(forest[0].children).toEqual([])
  })

  it('руководители с большей командой идут первыми', () => {
    const forest = peopleForest([
      { id: 1, fullName: 'Малый', managerResolvedId: null },
      { id: 2, fullName: 'Большой', managerResolvedId: null },
      { id: 3, fullName: 'Подчинённый', managerResolvedId: 2 },
    ])
    expect(forest.map((node) => node.id)).toEqual([2, 1])
  })
})

describe('поиск по структуре', () => {
  it('находит подразделения и людей, начиная с запроса', () => {
    const results = searchStructure('отдел', ROWS, PEOPLE)
    expect(results[0]).toMatchObject({ type: 'unit', id: 3, title: 'Отдел' })
    expect(results[1]).toMatchObject({ type: 'person', id: 12, title: 'Сотрудник отдела' })
  })

  it('ищет людей по должности и подразделения по пути', () => {
    expect(searchStructure('инженер', ROWS, PEOPLE)[0])
      .toMatchObject({ type: 'person', id: 12, subtitle: 'Инженер' })
    expect(searchStructure('компания / служба', ROWS, PEOPLE)[0])
      .toMatchObject({ type: 'unit', id: 2 })
  })

  it('пустой запрос и отсутствие совпадений дают пустой список', () => {
    expect(searchStructure('', ROWS, PEOPLE)).toEqual([])
    expect(searchStructure('   ', ROWS, PEOPLE)).toEqual([])
    expect(searchStructure('нет такого', ROWS, PEOPLE)).toEqual([])
  })

  it('ограничивает число результатов', () => {
    const many = Array.from({ length: 30 }, (_, i) => ({
      id: i + 1, fullName: `Сотрудник ${i + 1}`, position: 'Инженер',
    }))
    expect(searchStructure('сотрудник', [], many, 5)).toHaveLength(5)
  })
})

describe('масштаб и склонение', () => {
  it('масштаб держится в границах', () => {
    expect(clampZoom(0.1)).toBe(0.3)
    expect(clampZoom(5)).toBe(1.6)
    expect(clampZoom(0.8)).toBe(0.8)
    expect(clampZoom('не число')).toBe(1)
  })

  it('склонение после числа', () => {
    const forms = ['подразделение', 'подразделения', 'подразделений']
    expect(pluralRu(1, forms)).toBe('подразделение')
    expect(pluralRu(2, forms)).toBe('подразделения')
    expect(pluralRu(5, forms)).toBe('подразделений')
    expect(pluralRu(11, forms)).toBe('подразделений')
    expect(pluralRu(21, forms)).toBe('подразделение')
    expect(pluralRu(0, forms)).toBe('подразделений')
  })
})

describe('метка «Вы здесь» и раскрытие пути', () => {
  it('свой отдел плюс подразделения, где сотрудник руководитель', () => {
    expect([...myUnitIds(ITEMS, 11, 3)].sort()).toEqual([2, 3])
    expect([...myUnitIds(ITEMS, 10, 1)]).toEqual([1])
  })

  it('без сотрудника остаётся только свой отдел', () => {
    expect([...myUnitIds(ITEMS, null, 3)]).toEqual([3])
    expect([...myUnitIds(ITEMS, null, null)]).toEqual([])
  })

  it('раскрытие пути в дереве убирает предков из свёрнутых', () => {
    const index = indexForest(FOREST)
    const collapsed = new Set([1, 2, 3])
    const next = revealInCollapsed(collapsed, index, 3)
    expect([...next]).toEqual([])
  })

  it('раскрытие пути на схеме добавляет предков в раскрытые', () => {
    const index = indexForest(FOREST)
    const next = revealInExpanded(new Set(), index, 3)
    expect([...next].sort()).toEqual([1, 2])
  })
})
