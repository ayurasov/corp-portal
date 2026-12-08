/**
 * Периоды действия (линии функционального подчинения, замещения):
 * разбор дат, подпись периода и признак «действует сейчас».
 *
 * Даты приходят с сервера в ISO 8601 — либо «YYYY-MM-DD», либо полной
 * датой-временем. Дату без времени разбираем вручную: new Date('2026-01-10')
 * — это полночь UTC, и в часовых поясах восточнее UTC такой разбор сдвинул бы
 * дату на день назад.
 */

/** Разбор даты в локальной зоне: 'YYYY-MM-DD' — начало дня, полный ISO — как есть. */
export function parseLocalDate(value) {
  if (!value) return null
  const text = String(value)
  const day = text.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (day) {
    const date = new Date(Number(day[1]), Number(day[2]) - 1, Number(day[3]))
    return Number.isNaN(date.getTime()) ? null : date
  }
  const date = new Date(text)
  return Number.isNaN(date.getTime()) ? null : date
}

/** Дата в русском формате «10.01.2026»; некорректная дата — null. */
export function formatRuDate(value) {
  if (!value) return null
  const text = String(value)
  const day = text.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (day) return `${day[3]}.${day[2]}.${day[1]}`
  const date = new Date(text)
  if (Number.isNaN(date.getTime())) return null
  return date.toLocaleDateString('ru-RU')
}

/**
 * Подпись периода: «с 10.01.2026 по 20.01.2026», «с 10.01.2026»,
 * «по 20.01.2026» или «бессрочно», если границы не заданы.
 */
export function periodLabel(startsAt, endsAt) {
  const from = formatRuDate(startsAt)
  const to = formatRuDate(endsAt)
  if (from && to) return `с ${from} по ${to}`
  if (from) return `с ${from}`
  if (to) return `по ${to}`
  return 'бессрочно'
}

/**
 * Действует ли период сейчас: сегодня внутри [startsAt, endsAt].
 * Пустая граница — бессрочная сторона периода.
 */
export function isPeriodActive(startsAt, endsAt, now = new Date()) {
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const start = parseLocalDate(startsAt)
  const end = parseLocalDate(endsAt)
  if (start && start > today) return false
  if (end) {
    const lastDay = new Date(end.getFullYear(), end.getMonth(), end.getDate(), 23, 59, 59)
    if (lastDay < today) return false
  }
  return true
}

/** Пересекаются ли два периода (пустая граница — бессрочная сторона). */
export function periodsOverlap(aStart, aEnd, bStart, bEnd) {
  const startA = parseLocalDate(aStart)
  const endA = parseLocalDate(aEnd)
  const startB = parseLocalDate(bStart)
  const endB = parseLocalDate(bEnd)
  if (endA && startB && endA < startB) return false
  if (endB && startA && endB < startA) return false
  return true
}

/** Корректен ли период: дата окончания не раньше даты начала. */
export function isPeriodValid(startsAt, endsAt) {
  const start = parseLocalDate(startsAt)
  const end = parseLocalDate(endsAt)
  if (!start || !end) return true
  return end >= start
}
