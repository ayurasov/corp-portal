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
