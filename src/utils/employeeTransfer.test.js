import { describe, expect, it } from 'vitest'

import {
  ACTION_LABELS, CHOICE_LABELS, EMPLOYEES_FORMAT, PAGE_SIZE, SAMPLE_EMPLOYEES,
  buildDecisions, bulkDecisions, checkZipSize, decisionStats, employeeCounters,
  entrySubtitle, entryTitle, fieldDecision, filterEmployees, formatValue,
  isZipFile, visibleEmployees,
} from './employeeTransfer'

/**
 * Вспомогательные функции переноса сотрудников (релиз 1.8.0, порция 5б).
 * План приходит с сервера, поэтому здесь проверяем подписи, отбор записей и
 * сборку решений — всё, что можно проверить без браузера и без сервера.
 */

const FIELD = (name, extra = {}) => ({
  field: name,
  label: name,
  kind: 'text',
  current: 'было',
  incoming: 'стало',
  conflict: true,
  choices: ['current', 'incoming', 'custom'],
  choice: 'current',
  value: null,
  note: null,
  ...extra,
})

const ENTRY = (key, extra = {}) => ({
  key,
  line: 1,
  action: 'update',
  employeeId: 7,
  fullName: 'Петрова Анна',
  email: key,
  externalId: '101',
  fields: [FIELD('position')],
  errors: [],
  warnings: [],
  ...extra,
})

const PLAN = {
  summary: {
    employees: 3, create: 1, update: 1, unchanged: 1, conflicts: 2,
    newDepartments: 2, newPositions: 1, photos: 1, errors: 0, warnings: 1,
  },
  employees: [
    ENTRY('anna@example.test'),
    ENTRY('ivan@example.test', { action: 'create', fields: [FIELD('phone', { conflict: false })] }),
    ENTRY('petr@example.test', {
      action: 'unchanged', fields: [], fullName: '', email: '', externalId: '',
    }),
  ],
}

describe('подписи и значения', () => {
  it('значение поля показывается по-русски', () => {
    expect(formatValue(true)).toBe('да')
    expect(formatValue(false)).toBe('нет')
    expect(formatValue('')).toBe('—')
    expect(formatValue(null)).toBe('—')
    expect(formatValue(undefined)).toBe('—')
    expect(formatValue('Инженер')).toBe('Инженер')
    expect(formatValue(0)).toBe('0')
  })

  it('у действий и решений есть подписи', () => {
    expect(ACTION_LABELS.create).toBe('Новый')
    expect(ACTION_LABELS.error).toBe('Ошибка')
    expect(CHOICE_LABELS.current).toBe('Оставить')
    expect(CHOICE_LABELS.incoming).toBe('Из файла')
    expect(CHOICE_LABELS.custom).toBe('Своё')
  })

  it('пример файла — документ нужного формата', () => {
    const sample = JSON.parse(SAMPLE_EMPLOYEES)
    expect(sample.format).toBe(EMPLOYEES_FORMAT)
    expect(sample.version).toBe(1)
    expect(sample.employees[0].email).toBeTruthy()
    expect(sample.employees[0].department).toContain('/')
  })
})

describe('счётчики и отбор', () => {
  it('счётчики берутся из сводки плана', () => {
    const counters = employeeCounters(PLAN)
    const byKey = Object.fromEntries(counters.map((item) => [item.key, item.value]))
    expect(byKey.employees).toBe(3)
    expect(byKey.create).toBe(1)
    expect(byKey.conflicts).toBe(2)
    expect(byKey.newDepartments).toBe(2)
    expect(byKey.photos).toBe(1)
  })

  it('пустой план даёт нули', () => {
    const byKey = Object.fromEntries(employeeCounters(null).map((item) => [item.key, item.value]))
    expect(byKey.employees).toBe(0)
    expect(byKey.errors).toBe(0)
  })

  it('отбор записей по действию, расхождениям и ошибкам', () => {
    expect(filterEmployees(PLAN.employees, 'all')).toHaveLength(3)
    expect(filterEmployees(PLAN.employees, 'changed').map((e) => e.key))
      .toEqual(['anna@example.test', 'ivan@example.test'])
    expect(filterEmployees(PLAN.employees, 'conflicts').map((e) => e.key))
      .toEqual(['anna@example.test'])
    expect(filterEmployees([ENTRY('x@example.test', { errors: ['цикл'] })], 'errors'))
      .toHaveLength(1)
    expect(filterEmployees(null, 'all')).toEqual([])
  })

  it('заголовок записи: ФИО, затем email, затем строка', () => {
    expect(entryTitle(ENTRY('anna@example.test'))).toBe('Петрова Анна')
    expect(entryTitle({ email: 'anna@example.test', line: 4 })).toBe('anna@example.test')
    expect(entryTitle({ line: 4 })).toBe('Строка 4')
  })

  it('подпись записи собирает email, табельный номер и строку', () => {
    expect(entrySubtitle(ENTRY('anna@example.test')))
      .toBe('anna@example.test · таб. № 101 · строка 1')
    expect(entrySubtitle({})).toBe('')
  })

  it('показывает первые записи и сообщает, сколько осталось', () => {
    const entries = Array.from({ length: 250 }, (_, index) => ENTRY(`user${index}@example.test`))
    const first = visibleEmployees(entries)
    expect(first.items).toHaveLength(PAGE_SIZE)
    expect(first.shown).toBe(PAGE_SIZE)
    expect(first.total).toBe(250)
    expect(first.rest).toBe(150)
    const all = visibleEmployees(entries, 1000)
    expect(all.items).toHaveLength(250)
    expect(all.rest).toBe(0)
  })

  it('считает расхождения и принятые решения', () => {
    const plan = {
      employees: [
        ENTRY('a@example.test', {
          fields: [FIELD('position', { choice: 'incoming' }), FIELD('phone', { choice: 'custom' })],
        }),
      ],
    }
    expect(decisionStats(plan)).toEqual({ conflicts: 2, incoming: 1, custom: 1 })
    expect(decisionStats(null)).toEqual({ conflicts: 0, incoming: 0, custom: 0 })
  })
})

describe('решения', () => {
  it('решения собираются в формат сервера', () => {
    const state = {
      'anna@example.test': {
        fields: {
          position: { choice: 'incoming' },
          phone: { choice: 'custom', value: '+7 900 000-00-00' },
        },
      },
    }
    expect(buildDecisions(state)).toEqual({
      'anna@example.test': {
        fields: {
          position: { choice: 'incoming' },
          phone: { choice: 'custom', value: '+7 900 000-00-00' },
        },
      },
    })
  })

  it('незаполненное «своё» значение не отправляется', () => {
    const state = {
      'anna@example.test': {
        fields: {
          position: { choice: 'custom', value: '   ' },
          phone: { choice: 'custom', value: '' },
          email: { choice: 'current' },
        },
      },
      'ivan@example.test': { fields: { position: { choice: 'custom', value: null } } },
    }
    expect(buildDecisions(state)).toEqual({
      'anna@example.test': { fields: { email: { choice: 'current' } } },
    })
  })

  it('пустое состояние даёт пустой словарь', () => {
    expect(buildDecisions(null)).toEqual({})
    expect(buildDecisions({})).toEqual({})
  })

  it('массовое решение «из файла» ставится только там, где доступно', () => {
    const plan = {
      employees: [
        ENTRY('anna@example.test', {
          fields: [FIELD('position'), FIELD('phone', { choices: ['current', 'custom'] })],
        }),
      ],
    }
    const next = bulkDecisions(plan, 'incoming')
    expect(next['anna@example.test'].fields.position).toEqual({ choice: 'incoming' })
    // у поля, правленного в портале, «из файла» недоступно — решение не ставится
    expect(next['anna@example.test'].fields.phone).toBeUndefined()
  })

  it('массовое решение «оставить» возвращает поля к системе', () => {
    const state = { 'anna@example.test': { fields: { position: { choice: 'incoming' } } } }
    const next = bulkDecisions(PLAN, 'current', state)
    expect(next['anna@example.test'].fields.position).toEqual({ choice: 'current' })
  })

  it('массовое решение не трогает поля, которых выбор не касается', () => {
    const state = { 'petr@example.test': { fields: { email: { choice: 'custom', value: 'x@example.test' } } } }
    const next = bulkDecisions(PLAN, 'incoming', state)
    expect(next['petr@example.test'].fields.email).toEqual({ choice: 'custom', value: 'x@example.test' })
  })

  it('решение по одному полю сохраняет прежнее значение', () => {
    let state = fieldDecision({}, 'anna@example.test', 'position', 'custom', 'Главный инженер')
    expect(state['anna@example.test'].fields.position)
      .toEqual({ choice: 'custom', value: 'Главный инженер' })
    state = fieldDecision(state, 'anna@example.test', 'position', 'incoming')
    expect(state['anna@example.test'].fields.position)
      .toEqual({ choice: 'incoming', value: 'Главный инженер' })
  })
})

describe('файл', () => {
  it('архив узнаётся по расширению', () => {
    expect(isZipFile({ name: 'employees.zip' })).toBe(true)
    expect(isZipFile({ name: 'EMPLOYEES.ZIP' })).toBe(true)
    expect(isZipFile({ name: 'employees.json' })).toBe(false)
    expect(isZipFile(null)).toBe(false)
  })

  it('архив больше 200 МБ не отправляется', () => {
    expect(() => checkZipSize(null)).toThrow('Файл не выбран')
    expect(() => checkZipSize({ size: 201 * 1024 * 1024 })).toThrow('больше 200 МБ')
    const small = { size: 1024 }
    expect(checkZipSize(small)).toBe(small)
  })
})
