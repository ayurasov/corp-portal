import { describe, expect, it } from 'vitest'

import {
  ACTION_LABELS, MAX_IMPORT_BYTES, SAMPLE_CSV, changeText, filterPlanRows,
  planCounters, planErrors, readCsvFile,
} from './structureImport'

/** План-образец: строки всех четырёх действий. */
const PLAN = {
  summary: {
    rows: 4, createDepartments: 2, createPositions: 1, createEmployees: 1,
    updateEmployees: 1, unchanged: 1, assignLeads: 2, errors: 1,
  },
  rows: [
    { line: 2, action: 'create', changes: [], errors: [] },
    { line: 3, action: 'update', changes: [{ field: 'department', old: 'А', new: 'Б' }], errors: [] },
    { line: 4, action: 'unchanged', changes: [], errors: [] },
    { line: 5, action: 'error', changes: [], errors: ['не указано подразделение'] },
  ],
  errors: [
    { line: null, message: 'Глубина структуры превысит предел 10: после импорта она станет 12' },
    { line: 7, message: 'повтор сотрудника' },
  ],
}

describe('подписи изменений', () => {
  it('известное поле: «Подразделение: было → стало»', () => {
    expect(changeText({ field: 'department', old: 'Администрация', new: 'Продажи' }))
      .toBe('Подразделение: Администрация → Продажи')
  })

  it('пустые значения показываются прочерком', () => {
    expect(changeText({ field: 'manager', old: '', new: 'Петрова Анна' }))
      .toBe('Руководитель: — → Петрова Анна')
    expect(changeText({ field: 'head', old: 'Иванов Иван', new: '' }))
      .toBe('Руководитель отдела: Иванов Иван → —')
  })

  it('неизвестное поле остаётся как есть', () => {
    expect(changeText({ field: 'custom', old: 'x', new: 'y' })).toBe('custom: x → y')
  })

  it('у каждого действия есть подпись', () => {
    expect(Object.keys(ACTION_LABELS).sort()).toEqual(['create', 'error', 'unchanged', 'update'])
  })
})

describe('отбор строк плана', () => {
  it('«все» возвращает все строки', () => {
    expect(filterPlanRows(PLAN.rows, 'all')).toHaveLength(4)
    expect(filterPlanRows(PLAN.rows)).toHaveLength(4)
  })

  it('«с изменениями» — новые и изменённые', () => {
    expect(filterPlanRows(PLAN.rows, 'changed').map((r) => r.line)).toEqual([2, 3])
  })

  it('«с ошибками» — строки с ошибками', () => {
    expect(filterPlanRows(PLAN.rows, 'errors').map((r) => r.line)).toEqual([5])
  })

  it('строка с ошибками не теряется, даже если действие не error', () => {
    const rows = [{ line: 9, action: 'update', errors: ['руководитель не найден'] }]
    expect(filterPlanRows(rows, 'errors')).toHaveLength(1)
  })

  it('пустой план не падает', () => {
    expect(filterPlanRows(undefined, 'errors')).toEqual([])
  })
})

describe('счётчики плана', () => {
  it('берут значения из summary', () => {
    const counters = planCounters(PLAN)
    const byKey = Object.fromEntries(counters.map((c) => [c.key, c.value]))
    expect(byKey.rows).toBe(4)
    expect(byKey.createDepartments).toBe(2)
    expect(byKey.errors).toBe(1)
    expect(counters.map((c) => c.label)).toContain('Новых подразделений')
  })

  it('без плана все счётчики нулевые', () => {
    expect(planCounters(null).every((c) => c.value === 0)).toBe(true)
  })
})

describe('ошибки уровня плана', () => {
  it('сообщение без строки и со строкой', () => {
    const messages = planErrors(PLAN)
    expect(messages[0]).toContain('Глубина структуры')
    expect(messages[1]).toBe('Строка 7: повтор сотрудника')
  })

  it('без ошибок — пустой список', () => {
    expect(planErrors({ errors: [] })).toEqual([])
    expect(planErrors(null)).toEqual([])
  })
})

describe('пример файла', () => {
  it('содержит обязательные столбцы и три строки данных', () => {
    const lines = SAMPLE_CSV.split('\n')
    expect(lines).toHaveLength(4)
    expect(lines[0]).toContain('email')
    expect(lines[0]).toContain('Подразделение')
    expect(lines[0]).toContain('Руководитель')
    expect(lines[1]).toContain(';')
  })
})

describe('чтение файла', () => {
  it('без файла — понятная ошибка', async () => {
    await expect(readCsvFile(null)).rejects.toThrow('Файл не выбран')
  })

  it('файл больше 5 МБ не читается', async () => {
    const big = { size: MAX_IMPORT_BYTES + 1, text: async () => 'x' }
    await expect(readCsvFile(big)).rejects.toThrow('Файл больше 5 МБ')
  })

  it('небольшой файл читается как текст', async () => {
    const small = { size: 12, text: async () => 'email;ФИО' }
    await expect(readCsvFile(small)).resolves.toBe('email;ФИО')
  })
})
