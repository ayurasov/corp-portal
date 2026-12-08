/**
 * Перенос сотрудников между окружениями (релиз 1.8.0, порция 5б):
 * вспомогательные функции интерфейса.
 *
 * Файл ``podelu.employees`` разбирает сервер: сюда приходит готовый план со
 * счётчиками, записями сотрудников и полями, где нужно принять решение.
 * Здесь — чтение файла, подписи, отбор записей и сборка решений, чтобы их
 * можно было проверить тестами без браузера.
 */

/** Имя формата файла переноса — как на сервере. */
export const EMPLOYEES_FORMAT = 'podelu.employees'

/** Предельный размер текста файла — как на сервере (5 МБ). */
export const MAX_TEXT_BYTES = 5 * 1024 * 1024

/** Предельный размер архива с фотографиями — как на сервере (200 МБ). */
export const MAX_ZIP_BYTES = 200 * 1024 * 1024

/** Сколько записей плана показываем за раз: план бывает на тысячи строк. */
export const PAGE_SIZE = 100

/** Пример файла: по нему понятен состав документа. */
export const SAMPLE_EMPLOYEES = JSON.stringify({
  format: EMPLOYEES_FORMAT,
  version: 1,
  exportedAt: '2026-12-08T09:00:00Z',
  employees: [
    {
      email: 'anna.petrova@company.ru',
      externalId: '101',
      fullName: 'Петрова Анна Сергеевна',
      phone: '+7 900 000-00-01',
      phoneExt: '101',
      telegram: '@anna',
      birthDate: '1990-05-01',
      workMode: 'Пн–Пт',
      location: 'Москва',
      isActive: true,
      position: 'Ведущий инженер',
      department: 'ООО «Компания» / Продажи',
      manager: 'director@company.ru',
    },
  ],
}, null, 2)

/** Подписи действий плана. */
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

/** Подписи решений по полю. */
export const CHOICE_LABELS = {
  current: 'Оставить',
  incoming: 'Из файла',
  custom: 'Своё',
}

/** Значение поля в читаемом виде: пустое — прочерк, признак — «да»/«нет». */
export function formatValue(value) {
  if (value === true) return 'да'
  if (value === false) return 'нет'
  if (value === '' || value === null || value === undefined) return '—'
  return String(value)
}

/** Счётчики плана для полосы чипов. */
export function employeeCounters(plan) {
  const summary = plan?.summary || {}
  return [
    { key: 'employees', label: 'Сотрудников в файле', value: summary.employees || 0 },
    { key: 'create', label: 'Новых', value: summary.create || 0 },
    { key: 'update', label: 'С изменениями', value: summary.update || 0 },
    { key: 'unchanged', label: 'Без изменений', value: summary.unchanged || 0 },
    { key: 'conflicts', label: 'Расхождений', value: summary.conflicts || 0 },
    { key: 'newDepartments', label: 'Новых подразделений', value: summary.newDepartments || 0 },
    { key: 'newPositions', label: 'Новых должностей', value: summary.newPositions || 0 },
    { key: 'photos', label: 'Фото запишется', value: summary.photos || 0 },
    { key: 'errors', label: 'Ошибок', value: summary.errors || 0 },
  ]
}

/**
 * Отбор записей плана: ``all`` — все, ``changed`` — новые и с изменениями,
 * ``conflicts`` — где есть расхождения, ``errors`` — с ошибками.
 */
export function filterEmployees(entries, filter = 'all') {
  const items = entries || []
  if (filter === 'changed') {
    return items.filter((entry) => entry.action === 'create' || entry.action === 'update')
  }
  if (filter === 'conflicts') {
    return items.filter((entry) => (entry.fields || []).some((field) => field.conflict))
  }
  if (filter === 'errors') {
    return items.filter((entry) => (entry.errors || []).length)
  }
  return items
}

/** Заголовок записи: ФИО, а если его нет — email или номер строки файла. */
export function entryTitle(entry) {
  if (entry?.fullName) return entry.fullName
  if (entry?.email) return entry.email
  return `Строка ${entry?.line ?? '—'}`
}

/** Подпись записи: email и табельный номер, если они есть. */
export function entrySubtitle(entry) {
  const parts = []
  if (entry?.email) parts.push(entry.email)
  if (entry?.externalId) parts.push(`таб. № ${entry.externalId}`)
  if (entry?.line) parts.push(`строка ${entry.line}`)
  return parts.join(' · ')
}

/** Сколько записей показано и сколько всего — для кнопки «Показать ещё». */
export function visibleEmployees(entries, limit = PAGE_SIZE) {
  const items = entries || []
  const size = Math.max(0, Number(limit) || 0)
  return {
    items: items.slice(0, size),
    shown: Math.min(size, items.length),
    total: items.length,
    rest: Math.max(0, items.length - size),
  }
}

/** Сколько полей плана ждут решения: расхождений всего и решённых «из файла». */
export function decisionStats(plan) {
  let conflicts = 0
  let incoming = 0
  let custom = 0
  for (const entry of plan?.employees || []) {
    for (const field of entry.fields || []) {
      if (field.conflict) conflicts += 1
      if (field.choice === 'incoming') incoming += 1
      if (field.choice === 'custom') custom += 1
    }
  }
  return { conflicts, incoming, custom }
}

/**
 * Решения администратора в виде, который ждёт сервер:
 * ``{ключ записи: {fields: {поле: {choice, value}}}}``.
 *
 * Пустые значения выбрасываем: незаполненное «своё» значение сервер отклонит,
 * а молча подставлять его нельзя.
 */
export function buildDecisions(state) {
  const result = {}
  for (const [key, entry] of Object.entries(state || {})) {
    const fields = {}
    for (const [field, decision] of Object.entries(entry?.fields || {})) {
      const choice = decision?.choice
      if (!choice) continue
      if (choice === 'custom') {
        const value = decision?.value
        if (value === undefined || value === null || String(value).trim() === '') continue
        fields[field] = { choice, value }
      } else {
        fields[field] = { choice }
      }
    }
    if (Object.keys(fields).length) result[key] = { fields }
  }
  return result
}

/**
 * Массовое решение по всем полям плана: ``current`` — оставить всё,
 * ``incoming`` — взять всё из файла.
 *
 * Решение ставится только там, где оно доступно: у записи, правленной в
 * портале, «из файла» недоступно без флага, и массовая кнопка его не ставит.
 * Прежние решения в полях, которых выбор не касается, сохраняются.
 */
export function bulkDecisions(plan, choice, state = {}) {
  const next = { ...state }
  for (const entry of plan?.employees || []) {
    const key = entry.key
    const fields = { ...(next[key]?.fields || {}) }
    let touched = false
    for (const field of entry.fields || []) {
      if (!(field.choices || []).includes(choice)) continue
      const previous = fields[field.field]
      fields[field.field] = choice === 'custom'
        ? { choice, value: previous?.value ?? '' }
        : { choice }
      touched = true
    }
    if (touched) next[key] = { fields }
  }
  return next
}

/** Решение по одному полю: ``{choice, value}`` с сохранением прежнего значения. */
export function fieldDecision(state, key, field, choice, value) {
  const next = { ...state }
  const entry = { ...(next[key]?.fields || {}) }
  const previous = entry[field] || {}
  entry[field] = { choice, value: value === undefined ? (previous.value ?? '') : value }
  next[key] = { fields: entry }
  return next
}

/** ZIP-архив узнаём по расширению имени файла. */
export function isZipFile(file) {
  return !!file && /\.zip$/i.test(String(file.name || ''))
}

/**
 * Прочитать выбранный файл как текст UTF-8. Файл больше 5 МБ не читаем:
 * сервер всё равно отклонит такой текст, а лишняя память ни к чему.
 */
export async function readTextFile(file) {
  if (!file) throw new Error('Файл не выбран')
  if (file.size > MAX_TEXT_BYTES) throw new Error('Файл больше 5 МБ')
  return file.text()
}

/** Проверить размер архива до отправки: сервер отклонит всё, что больше 200 МБ. */
export function checkZipSize(file) {
  if (!file) throw new Error('Файл не выбран')
  if (file.size > MAX_ZIP_BYTES) throw new Error('Архив больше 200 МБ')
  return file
}
