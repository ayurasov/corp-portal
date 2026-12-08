import { describe, expect, it } from 'vitest'

import {
  departmentLabel,
  departmentNodePayload,
  departmentOptions,
  findDepartmentsByName,
  resolveDepartmentIds,
  resolveEmployeeDepartmentId,
} from './departments'

/**
 * Справочник подразделений: у двух отделов совпадает название (они в разных
 * ветках структуры) — так проверяется разбор старой ссылки по названию.
 */
const DIRECTORIES = {
  departments: [
    { id: 1, name: 'Администрация', path: 'Администрация' },
    { id: 2, name: 'Отдел кадров', path: 'Администрация / Отдел кадров' },
    { id: 3, name: 'ФинСлужба', path: 'ФинСлужба' },
    { id: 4, name: 'Отдел кадров', path: 'ЮрСлужба / Отдел кадров' },
    { id: 5, name: 'Без пути' },
  ],
}

describe('подпись подразделения', () => {
  it('берёт полный путь, если сервер его прислал', () => {
    expect(departmentLabel({ id: 2, name: 'Отдел кадров', path: 'Администрация / Отдел кадров' }))
      .toBe('Администрация / Отдел кадров')
  })

  it('без пути берёт название', () => {
    expect(departmentLabel({ id: 5, name: 'Без пути' })).toBe('Без пути')
  })

  it('для пустого подразделения подпись пустая', () => {
    expect(departmentLabel(null)).toBe('')
  })
})

describe('опции выбора подразделения', () => {
  it('значение — идентификатор строкой, подпись — путь', () => {
    const options = departmentOptions(DIRECTORIES)
    expect(options[1]).toEqual({ id: '2', label: 'Администрация / Отдел кадров' })
  })

  it('без пути подпись — название', () => {
    const options = departmentOptions(DIRECTORIES)
    expect(options[4]).toEqual({ id: '5', label: 'Без пути' })
  })

  it('пустой справочник даёт пустой список', () => {
    expect(departmentOptions({ departments: [] })).toEqual([])
    expect(departmentOptions(null)).toEqual([])
  })
})

describe('отделы по названию', () => {
  it('находит все отделы с таким названием', () => {
    expect(findDepartmentsByName(DIRECTORIES, 'Отдел кадров').map((d) => d.id)).toEqual([2, 4])
  })

  it('название нечувствительно к регистру и лишним пробелам', () => {
    expect(findDepartmentsByName(DIRECTORIES, '  финслужба ').map((d) => d.id)).toEqual([3])
  })

  it('неизвестное название не даёт отделов', () => {
    expect(findDepartmentsByName(DIRECTORIES, 'Нет такого')).toEqual([])
  })
})

describe('разбор ссылки на каталог', () => {
  it('по идентификатору подразделения', () => {
    expect(resolveDepartmentIds({ departmentId: '3' }, DIRECTORIES)).toEqual(['3'])
  })

  it('по списку идентификаторов', () => {
    expect(resolveDepartmentIds({ departmentId: '3,4' }, DIRECTORIES)).toEqual(['3', '4'])
  })

  it('старая ссылка по названию — все отделы с таким названием', () => {
    expect(resolveDepartmentIds({ department: 'отдел кадров' }, DIRECTORIES)).toEqual(['2', '4'])
  })

  it('идентификатор важнее названия', () => {
    expect(resolveDepartmentIds({ departmentId: '3', department: 'Отдел кадров' }, DIRECTORIES)).toEqual(['3'])
  })

  it('без параметров фильтр пустой', () => {
    expect(resolveDepartmentIds({}, DIRECTORIES)).toEqual([])
  })
})

describe('подразделение сотрудника', () => {
  it('берётся из ответа сервера', () => {
    expect(resolveEmployeeDepartmentId({ departmentId: 4, department: 'Отдел кадров' }, DIRECTORIES)).toBe(4)
  })

  it('старый ответ без идентификатора — ищем по названию', () => {
    expect(resolveEmployeeDepartmentId({ department: 'ФинСлужба' }, DIRECTORIES)).toBe(3)
  })

  it('без подразделения — пусто', () => {
    expect(resolveEmployeeDepartmentId({ fullName: 'Иванов' }, DIRECTORIES)).toBeNull()
  })
})

describe('данные узла структуры', () => {
  it('для перехода в каталог: идентификатор и название', () => {
    expect(departmentNodePayload({ id: 11, name: 'Аппарат президента' }))
      .toEqual({ id: 11, name: 'Аппарат президента' })
  })

  it('для узла без названия подставляем пустую строку', () => {
    expect(departmentNodePayload({ id: 12 })).toEqual({ id: 12, name: '' })
  })
})
