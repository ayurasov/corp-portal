import { describe, expect, it } from 'vitest'

import {
  ACTION_BADGES, ACTION_LABELS, MAX_TRANSFER_BYTES, SAMPLE_TRANSFER, TRANSFER_FORMAT,
  changeText, changeTexts, filterDepartments, formatDate, formatValue, periodText,
  readTransferFile, transferCounters,
} from './structureTransfer'

/** План-образец: подразделения трёх действий и назначения. */
const PLAN = {
  canApply: true,
  summary: {
    departments: 3, createDepartments: 1, updateDepartments: 1, unchangedDepartments: 1,
    addLeads: 2, updateLeads: 0, removeLeads: 1, addLines: 1, addActing: 1,
    skipLines: 2, skipActing: 0, applySettings: 0, missingInFile: 1, errors: 0, warnings: 1,
  },
  departments: [
    { path: 'Компания', action: 'unchanged', changes: {} },
    { path: 'Компания / Продажи', action: 'update', changes: { kind: ['department', 'служба'] } },
    { path: 'Компания / Служба персонала', action: 'create', changes: {} },
  ],
  leads: [{ path: 'Компания / Продажи', employeeName: 'Анна', action: 'add', isPrimary: true }],
  lines: [],
  acting: [],
  settings: { orgMaxDepth: 10, portal: 10, changed: false, applied: false },
  missingInFile: ['Компания / Разработка'],
  errors: [],
  warnings: ['Настройка глубины из файла не применяется'],
}

describe('подписи изменений', () => {
  it('известное поле: «Тип уровня: было → стало»', () => {
    expect(changeText('kind', ['department', 'служба'])).toBe('Тип уровня: department → служба')
  })

  it('пустые значения показываются прочерком', () => {
    expect(changeText('description', ['', 'Описание отдела'])).toBe('Описание: — → Описание отдела')
  })

  it('признак «первое лицо» показывается словами', () => {
    expect(changeText('reports_to_none', [false, true])).toBe('Первое лицо: нет → да')
  })

  it('неизвестное поле остаётся как есть', () => {
    expect(changeText('custom', ['x', 'y'])).toBe('custom: x → y')
  })

  it('все изменения подразделения собираются списком', () => {
    expect(changeTexts({ kind: ['a', 'b'], sort_order: [100, 7] })).toEqual([
      'Тип уровня: a → b',
      'Порядок: 100 → 7',
    ])
    expect(changeTexts(null)).toEqual([])
  })

  it('значение 0 не считается пустым', () => {
    expect(formatValue(0)).toBe('0')
    expect(formatValue(null)).toBe('—')
  })
})

describe('подписи действий', () => {
  it('у каждого действия есть подпись и бейдж', () => {
    expect(Object.keys(ACTION_LABELS).sort()).toEqual(['add', 'create', 'remove', 'unchanged', 'update'])
    for (const action of Object.keys(ACTION_LABELS)) {
      expect(ACTION_BADGES[action]).toBeTruthy()
    }
  })
})

describe('период', () => {
  it('дата из файла показывается по-русски', () => {
    expect(formatDate('2026-01-15T00:00:00')).toBe('15.01.2026')
    expect(formatDate(null)).toBe('')
  })

  it('обе границы: «с … по …»', () => {
    expect(periodText('2026-01-01T00:00:00', '2026-02-01T00:00:00')).toBe('с 01.01.2026 по 01.02.2026')
  })

  it('без конца: «с … бессрочно»', () => {
    expect(periodText('2026-01-01', null)).toBe('с 01.01.2026 бессрочно')
  })

  it('без границ: «бессрочно»', () => {
    expect(periodText(null, null)).toBe('бессрочно')
  })
})

describe('счётчики плана', () => {
  it('берут значения из сводки', () => {
    const counters = transferCounters(PLAN)
    const byKey = Object.fromEntries(counters.map((item) => [item.key, item.value]))
    expect(byKey.departments).toBe(3)
    expect(byKey.createDepartments).toBe(1)
    expect(byKey.updateDepartments).toBe(1)
    expect(byKey.unchangedDepartments).toBe(1)
    expect(byKey.addLeads).toBe(2)
    expect(byKey.removeLeads).toBe(1)
    expect(byKey.addLines).toBe(1)
    expect(byKey.addActing).toBe(1)
    expect(byKey.missingInFile).toBe(1)
    expect(byKey.errors).toBe(0)
  })

  it('пустой план даёт нули', () => {
    const counters = transferCounters(null)
    expect(counters).toHaveLength(10)
    expect(counters.every((item) => item.value === 0)).toBe(true)
  })
})

describe('отбор подразделений', () => {
  it('«все» возвращает все строки', () => {
    expect(filterDepartments(PLAN.departments, 'all')).toHaveLength(3)
    expect(filterDepartments(PLAN.departments)).toHaveLength(3)
  })

  it('«с изменениями» — новые и изменённые', () => {
    expect(filterDepartments(PLAN.departments, 'changed').map((r) => r.path))
      .toEqual(['Компания / Продажи', 'Компания / Служба персонала'])
  })

  it('«новые» — только новые', () => {
    expect(filterDepartments(PLAN.departments, 'create').map((r) => r.path))
      .toEqual(['Компания / Служба персонала'])
  })

  it('пустой список не ломает отбор', () => {
    expect(filterDepartments(null, 'changed')).toEqual([])
  })
})

describe('чтение файла', () => {
  it('файл читается как текст', async () => {
    const file = { size: 12, text: async () => '{"format":"x"}' }
    await expect(readTransferFile(file)).resolves.toBe('{"format":"x"}')
  })

  it('файл больше 5 МБ не читается', async () => {
    const file = { size: MAX_TRANSFER_BYTES + 1, text: async () => 'x' }
    await expect(readTransferFile(file)).rejects.toThrow('Файл больше 5 МБ')
  })

  it('без файла — понятная ошибка', async () => {
    await expect(readTransferFile(null)).rejects.toThrow('Файл не выбран')
  })
})

describe('пример файла', () => {
  it('пример — годный документ формата', () => {
    const payload = JSON.parse(SAMPLE_TRANSFER)
    expect(payload.format).toBe(TRANSFER_FORMAT)
    expect(payload.version).toBe(1)
    expect(payload.departments).toHaveLength(2)
    // название обязано совпадать с последним уровнем пути — как требует сервер
    for (const item of payload.departments) {
      expect(item.name).toBe(item.path.split(' / ').pop())
    }
  })
})
