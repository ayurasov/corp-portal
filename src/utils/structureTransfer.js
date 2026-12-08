/**
 * Перенос структуры компании между окружениями (релиз 1.8.0, порция 5а):
 * вспомогательные функции интерфейса.
 *
 * Файл ``podelu.org-structure`` разбирает сервер: сюда приходит готовый план
 * со счётчиками, подразделениями, назначениями руководителей, линиями и
 * замещениями. Здесь — чтение файла, подписи и отбор строк плана, чтобы их
 * можно было проверить тестами без браузера.
 */

/** Имя формата файла переноса — как на сервере. */
export const TRANSFER_FORMAT = 'podelu.org-structure'

/** Предельный размер файла — как на сервере (5 МБ). */
export const MAX_TRANSFER_BYTES = 5 * 1024 * 1024

/** Пример файла: по нему понятен состав документа. */
export const SAMPLE_TRANSFER = JSON.stringify({
  format: TRANSFER_FORMAT,
  version: 1,
  exportedAt: '2026-12-08T09:00:00Z',
  settings: { orgMaxDepth: 10 },
  departments: [
    {
      path: 'ООО «Компания»',
      name: 'ООО «Компания»',
      kind: 'company',
      sortOrder: 10,
      description: '',
      reportsToNone: true,
      leads: [],
    },
    {
      path: 'ООО «Компания» / Продажи',
      name: 'Продажи',
      kind: 'department',
      sortOrder: 100,
      description: '',
      reportsToNone: false,
      leads: [
        {
          employee: {
            externalId: '',
            email: 'sales@company.ru',
            login: '',
            fullName: 'Петрова Анна',
          },
          isPrimary: true,
        },
      ],
    },
  ],
  lines: [
    {
      employee: {
        externalId: '',
        email: 'manager@company.ru',
        login: '',
        fullName: 'Сидоров Пётр',
      },
      manager: {
        externalId: '',
        email: 'sales@company.ru',
        login: '',
        fullName: 'Петрова Анна',
      },
      startsAt: '2026-01-01T00:00:00',
      endsAt: null,
      comment: 'Ведение проекта',
    },
  ],
  acting: [],
}, null, 2)

/** Подписи действий плана. */
export const ACTION_LABELS = {
  create: 'Новое',
  update: 'Изменения',
  unchanged: 'Без изменений',
  add: 'Добавится',
  remove: 'Снимется',
}

/** Классы бейджей действий — из общих токенов портала. */
export const ACTION_BADGES = {
  create: 'badge-success',
  update: 'badge-medium',
  unchanged: 'badge-low',
  add: 'badge-success',
  remove: 'badge-urgent',
}

/** Подписи полей подразделения, которые перенос обновляет. */
export const FIELD_LABELS = {
  description: 'Описание',
  kind: 'Тип уровня',
  sort_order: 'Порядок',
  reports_to_none: 'Первое лицо',
}

/** Значение поля в читаемом виде: пустое — прочерк, признак — «да»/«нет». */
export function formatValue(value) {
  if (value === true) return 'да'
  if (value === false) return 'нет'
  if (value === '' || value === null || value === undefined) return '—'
  return String(value)
}

/**
 * Текст одного изменения подразделения: «Поле: было → стало».
 *
 * Изменения приходят словарём ``{поле: [было, стало]}``.
 */
export function changeText(field, pair) {
  const label = FIELD_LABELS[field] || field || ''
  return `${label}: ${formatValue(pair?.[0])} → ${formatValue(pair?.[1])}`
}

/** Все изменения подразделения — список строк. */
export function changeTexts(changes) {
  return Object.entries(changes || {}).map(([field, pair]) => changeText(field, pair))
}

/** Дата из файла в виде «ДД.ММ.ГГГГ»; нераспознанное значение — как есть. */
export function formatDate(value) {
  if (!value) return ''
  const text = String(value)
  const match = text.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (!match) return text
  return `${match[3]}.${match[2]}.${match[1]}`
}

/** Период в читаемом виде: «с … по …», «с … бессрочно», «бессрочно». */
export function periodText(startsAt, endsAt) {
  const start = formatDate(startsAt)
  const end = formatDate(endsAt)
  if (!start && !end) return 'бессрочно'
  if (start && end) return `с ${start} по ${end}`
  if (start) return `с ${start} бессрочно`
  return `по ${end}`
}

/** Счётчики плана для полосы чипов. */
export function transferCounters(plan) {
  const summary = plan?.summary || {}
  return [
    { key: 'departments', label: 'Подразделений в файле', value: summary.departments || 0 },
    { key: 'createDepartments', label: 'Новых', value: summary.createDepartments || 0 },
    { key: 'updateDepartments', label: 'С изменениями', value: summary.updateDepartments || 0 },
    { key: 'unchangedDepartments', label: 'Без изменений', value: summary.unchangedDepartments || 0 },
    { key: 'addLeads', label: 'Назначений добавится', value: summary.addLeads || 0 },
    { key: 'removeLeads', label: 'Назначений снимется', value: summary.removeLeads || 0 },
    { key: 'addLines', label: 'Линий добавится', value: summary.addLines || 0 },
    { key: 'addActing', label: 'Замещений добавится', value: summary.addActing || 0 },
    { key: 'missingInFile', label: 'Останется вне файла', value: summary.missingInFile || 0 },
    { key: 'errors', label: 'Ошибок', value: summary.errors || 0 },
  ]
}

/**
 * Отбор подразделений плана: ``all`` — все, ``changed`` — новые и с
 * изменениями, ``create`` — только новые.
 */
export function filterDepartments(rows, filter = 'all') {
  const items = rows || []
  if (filter === 'changed') {
    return items.filter((row) => row.action === 'create' || row.action === 'update')
  }
  if (filter === 'create') {
    return items.filter((row) => row.action === 'create')
  }
  return items
}

/**
 * Прочитать выбранный файл как текст UTF-8. Файл больше 5 МБ не читаем:
 * сервер всё равно отклонит такой текст, а лишняя память ни к чему.
 */
export async function readTransferFile(file) {
  if (!file) throw new Error('Файл не выбран')
  if (file.size > MAX_TRANSFER_BYTES) throw new Error('Файл больше 5 МБ')
  return file.text()
}
