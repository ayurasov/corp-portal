/**
 * Общие форматтеры портала (паттерн todo-planner — src/utils/formatters.js).
 *
 * Раньше размер файла и даты форматировались в трёх компонентах раздельно —
 * расхождение в формате давалось заметить между реестрами. Здесь одна
 * реализация на весь портал.
 */

/** Дата в формате ru-RU без времени: 12.03.2026. */
export function formatDate(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('ru-RU')
}

/** Дата и время: 12.03.2026, 14:30. */
export function formatDateTime(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleString('ru-RU')
}

/** Размер файла: 1,4 МБ / 812 КБ. */
export function formatSize(bytes) {
  if (!bytes) return '—'
  if (bytes > 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} МБ`
  return `${Math.round(bytes / 1024)} КБ`
}

/**
 * Целое число без дробной части: 6, 96, 2120.
 * Характеристики сервера приходят числами (6 ядер, 96 ГБ, 2120 ГБ) —
 * дробная часть в реестре инфраструктуры не нужна.
 */
export function formatInteger(value) {
  if (value === null || value === undefined || value === '') return '—'
  const num = Number(value)
  if (!Number.isFinite(num)) return String(value)
  return String(Math.round(num))
}

/**
 * Русское склонение числительных: plural(1, 'минуту', 'минуты', 'минут')
 * вернёт «минуту», plural(2, ...) — «минуты», plural(5, ...) — «минут».
 */
function plural(count, one, few, many) {
  const mod100 = Math.abs(count) % 100
  const mod10 = Math.abs(count) % 10
  if (mod100 >= 11 && mod100 <= 14) return many
  if (mod10 === 1) return one
  if (mod10 >= 2 && mod10 <= 4) return few
  return many
}

/** Приводит значение к Date; пустое или некорректное — null. */
function toDate(value) {
  if (!value) return null
  const d = value instanceof Date ? value : new Date(value)
  return Number.isNaN(d.getTime()) ? null : d
}

/**
 * Относительная метка «давности» момента: «только что», «1 минуту назад»,
 * «2 часа назад», «5 дней назад». Для моментов старше недели возвращается
 * обычная дата. Пустое или некорректное значение — пустая строка.
 */
export function relativeTimeAgo(iso) {
  const d = toDate(iso)
  if (!d) return ''
  const diffMs = Date.now() - d.getTime()
  // Момент из будущего — «сейчас», чтобы не показывать отрицательный счётчик.
  if (diffMs < 0) return 'сейчас'
  const diffMin = Math.floor(diffMs / 60000)
  if (diffMin < 1) return 'только что'
  if (diffMin < 60) return `${diffMin} ${plural(diffMin, 'минуту', 'минуты', 'минут')} назад`
  const diffHours = Math.floor(diffMin / 60)
  if (diffHours < 24) return `${diffHours} ${plural(diffHours, 'час', 'часа', 'часов')} назад`
  const diffDays = Math.floor(diffHours / 24)
  if (diffDays < 7) return `${diffDays} ${plural(diffDays, 'день', 'дня', 'дней')} назад`
  return formatDate(iso)
}

/**
 * Относительная метка дня: «Сегодня», «Завтра», «Вчера», «Просрочено на 3 дня»
 * либо обычная дата. Второй аргумент — статус записи: для закрытых
 * («done»/«cancelled») показывается обычная дата без пометки просрочки.
 */
export function relativeDay(iso, status) {
  const d = toDate(iso)
  if (!d) return ''
  if (status === 'done' || status === 'cancelled') return formatDate(iso)
  const now = new Date()
  const dayStart = new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const diffDays = Math.round((dayStart - todayStart) / 86400000)
  if (diffDays === 0) return 'Сегодня'
  if (diffDays === 1) return 'Завтра'
  if (diffDays === -1) return 'Вчера'
  if (diffDays < 0) {
    const overdue = Math.abs(diffDays)
    return `Просрочено на ${overdue} ${plural(overdue, 'день', 'дня', 'дней')}`
  }
  return formatDate(iso)
}

/**
 * Обрезает текст до maxLength символов, добавляя многоточие. Нужна там, где
 * крупное поле показывается одной строкой (описания, комментарии).
 */
export function truncateText(text, maxLength = 80) {
  if (text === null || text === undefined || text === '') return ''
  const source = String(text)
  const limit = Number.isFinite(maxLength) && maxLength > 0 ? Math.floor(maxLength) : 80
  if (source.length <= limit) return source
  return `${source.slice(0, limit).trimEnd()}…`
}

/** Частые HTML-сущности — для разбора без DOMParser (node-окружение, тесты). */
const HTML_ENTITIES = {
  amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ',
  laquo: '«', raquo: '»', ndash: '–', mdash: '—', hellip: '…',
}

/** Символ по коду; при некорректном коде возвращается исходный фрагмент. */
function safeCodePoint(code, fallback) {
  if (!Number.isFinite(code) || code < 0 || code > 0x10ffff) return fallback
  try {
    return String.fromCodePoint(code)
  } catch {
    return fallback
  }
}

/** Декодирует HTML-сущности (цифровые и буквенные) в текст. */
function decodeEntities(text) {
  return text
    .replace(/&#x([0-9a-f]+);/gi, (m, code) => safeCodePoint(parseInt(code, 16), m))
    .replace(/&#(\d+);/g, (m, code) => safeCodePoint(Number(code), m))
    .replace(/&([a-z]+);/gi, (m, name) => HTML_ENTITIES[name.toLowerCase()] ?? m)
}

/**
 * Убирает HTML-теги, декодирует сущности и нормализует пробелы/переводы строк.
 * В браузере используется DOMParser: он создаёт инертный документ, поэтому
 * <img onerror> и подобное здесь не загружается и не выполняется. В
 * node-окружении (тесты) DOMParser недоступен — там теги вырезаются вручную.
 */
export function stripHtml(html) {
  if (!html) return ''
  const source = String(html)
  if (typeof DOMParser !== 'undefined') {
    const doc = new DOMParser().parseFromString(source, 'text/html')
    return (doc.body?.textContent || '').replace(/\s+/g, ' ').trim()
  }
  return decodeEntities(source.replace(/<[^>]*>/g, '')).replace(/\s+/g, ' ').trim()
}
