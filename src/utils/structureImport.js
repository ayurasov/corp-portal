/**
 * Импорт структуры компании из CSV (релиз 1.8.0, порция 3): вспомогательные
 * функции интерфейса.
 *
 * Разбирает файл и составляет план сервер: сюда приходит готовый план со
 * счётчиками, списком новых подразделений и строками. Здесь — только чтение
 * файла, подписи и отбор строк плана, чтобы их можно было проверить тестами
 * без браузера.
 */

/** Пример файла: по нему понятен набор столбцов. */
export const SAMPLE_CSV = [
  'email;ФИО;Подразделение;Должность;Руководитель;Руководит',
  'ceo@company.ru;Иванов Иван;ООО «Компания»;Генеральный директор;;да',
  'sales@company.ru;Петрова Анна;ООО «Компания» / Продажи;Начальник отдела;ceo@company.ru;да',
  'manager@company.ru;Сидоров Пётр;ООО «Компания» / Продажи;Менеджер;sales@company.ru;',
].join('\n')

/** Предельный размер файла — как на сервере (5 МБ). */
export const MAX_IMPORT_BYTES = 5 * 1024 * 1024

/** Подписи действий строк плана. */
export const ACTION_LABELS = {
  create: 'Новый',
  update: 'Изменения',
  unchanged: 'Без изменений',
  error: 'Ошибка',
}

/** Классы бейджей действий — из общих токенов портала. */
export const ACTION_BADGES = {
  create: 'badge-success',
  update: 'badge-medium',
  unchanged: 'badge-low',
  error: 'badge-urgent',
}

/** Подписи полей в списке изменений. */
export const FIELD_LABELS = {
  department: 'Подразделение',
  position: 'Должность',
  name: 'ФИО',
  manager: 'Руководитель',
  head: 'Руководитель отдела',
  externalId: 'Табельный номер',
}

/**
 * Текст одного изменения: «Поле: было → стало». Пустое значение показывается
 * прочерком, чтобы «руководитель: — → Петрова Анна» читалось однозначно.
 */
export function changeText(change) {
  const label = FIELD_LABELS[change?.field] || change?.field || ''
  const oldValue = change?.old ? String(change.old) : '—'
  const newValue = change?.new ? String(change.new) : '—'
  return `${label}: ${oldValue} → ${newValue}`
}

/**
 * Отбор строк плана: `all` — все, `changed` — новые и с изменениями,
 * `errors` — строки с ошибками.
 */
export function filterPlanRows(rows, filter = 'all') {
  const items = rows || []
  if (filter === 'changed') {
    return items.filter((row) => row.action === 'create' || row.action === 'update')
  }
  if (filter === 'errors') {
    return items.filter((row) => row.action === 'error' || (row.errors || []).length > 0)
  }
  return items
}

/** Счётчики плана для полосы чипов. */
export function planCounters(plan) {
  const summary = plan?.summary || {}
  return [
    { key: 'rows', label: 'Строк', value: summary.rows || 0 },
    { key: 'createDepartments', label: 'Новых подразделений', value: summary.createDepartments || 0 },
    { key: 'createPositions', label: 'Новых должностей', value: summary.createPositions || 0 },
    { key: 'createEmployees', label: 'Новых сотрудников', value: summary.createEmployees || 0 },
    { key: 'updateEmployees', label: 'С изменениями', value: summary.updateEmployees || 0 },
    { key: 'unchanged', label: 'Без изменений', value: summary.unchanged || 0 },
    { key: 'assignLeads', label: 'Назначений руководителей', value: summary.assignLeads || 0 },
    { key: 'errors', label: 'Ошибок', value: summary.errors || 0 },
  ]
}

/** Ошибки уровня плана (не привязанные к строке) — список сообщений. */
export function planErrors(plan) {
  return (plan?.errors || [])
    .map((item) => (item?.line ? `Строка ${item.line}: ${item.message}` : item?.message || ''))
    .filter(Boolean)
}

/**
 * Прочитать выбранный файл как текст UTF-8. Файл больше 5 МБ не читаем:
 * сервер всё равно отклонит такой текст, а лишняя память ни к чему.
 */
export async function readCsvFile(file) {
  if (!file) throw new Error('Файл не выбран')
  if (file.size > MAX_IMPORT_BYTES) throw new Error('Файл больше 5 МБ')
  return file.text()
}
