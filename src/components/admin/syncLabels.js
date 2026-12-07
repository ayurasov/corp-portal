/**
 * Русские подписи журнала синхронизации (релиз 1.7.0).
 *
 * Сервер отдаёт английские коды (статус запуска, действие изменения, сущность),
 * интерфейс показывает понятные русские подписи. Если сервер пришлёт код,
 * которого здесь нет, показываем его как есть — словари не должны ломать вкладку.
 */

/** Статусы запуска: подпись и цветовая метка. */
export const RUN_STATUS = {
  queued: { label: 'В очереди', badge: 'badge-low' },
  running: { label: 'Выполняется', badge: 'badge-medium' },
  success: { label: 'Успешно', badge: 'badge-success' },
  partial: { label: 'Частично', badge: 'badge-high' },
  failed: { label: 'Ошибка', badge: 'badge-urgent' },
}

/** Действия в журнале изменений. */
export const CHANGE_ACTION = {
  created: { label: 'Создано', badge: 'badge-success' },
  updated: { label: 'Обновлено', badge: 'badge-medium' },
  conflict: { label: 'Конфликт', badge: 'badge-high' },
  error: { label: 'Ошибка', badge: 'badge-urgent' },
  skipped: { label: 'Пропущено', badge: 'badge-low' },
}

/** Повод запуска: вручную из администрирования или по расписанию. */
export const TRIGGER_LABEL = {
  manual: 'Вручную',
  schedule: 'По расписанию',
}

/** Сущности портала, с которыми работает синхронизация. */
export const ENTITY_LABEL = {
  correspondence: 'Корреспонденция',
  duty: 'Обязанности',
  policy: 'Положения',
  announcement: 'Извещения',
  employee: 'Сотрудники',
}

/** Источники синхронизации — на случай, если сервер не прислал название. */
export const SOURCE_LABEL = {
  'correspondence.incoming': 'Корреспонденция (входящая)',
  'correspondence.outgoing': 'Корреспонденция (исходящая)',
  duties: 'Реестр функциональных обязанностей',
  policies: 'Свод положений внутренней политики',
  announcements: 'Извещения',
  employees: 'Сотрудники',
  all: 'Все источники',
  reconcile: 'Сверка списков',
}

/** Поля расхождений в конфликтах. */
export const FIELD_LABEL = {
  subject: 'Тема',
  title: 'Название',
  text: 'Текст',
  body: 'Содержание',
  number: 'Номер',
  deadline: 'Срок',
  dueDate: 'Срок исполнения',
  responsible: 'Ответственный',
  position: 'Должность',
  department: 'Подразделение',
  status: 'Статус',
  priority: 'Приоритет',
  phoneExt: 'Телефон',
  email: 'Email',
  address: 'Адрес',
  counterparty: 'Контрагент',
  category: 'Категория',
  description: 'Описание',
  comment: 'Комментарий',
}

/** Чем закончился конфликт. */
export const RESOLUTION_LABEL = {
  source: 'Взято из источника',
  portal: 'Оставлено портальное значение',
}

/** Подпись статуса запуска. */
export function statusLabel(status) {
  return RUN_STATUS[status]?.label || status || '—'
}

/** Цветовая метка статуса запуска. */
export function statusBadge(status) {
  return RUN_STATUS[status]?.badge || 'badge-low'
}

/** Подпись действия изменения. */
export function actionLabel(action) {
  return CHANGE_ACTION[action]?.label || action || '—'
}

/** Цветовая метка действия изменения. */
export function actionBadge(action) {
  return CHANGE_ACTION[action]?.badge || 'badge-low'
}

/** Подпись повода запуска. */
export function triggerLabel(trigger) {
  return TRIGGER_LABEL[trigger] || trigger || '—'
}

/** Подпись сущности портала. */
export function entityLabel(entity) {
  return ENTITY_LABEL[entity] || entity || '—'
}

/** Подпись источника синхронизации. */
export function sourceLabel(source) {
  return SOURCE_LABEL[source] || source || '—'
}

/** Подпись поля расхождения. */
export function fieldLabel(key) {
  return FIELD_LABEL[key] || key
}

/**
 * Значение поля расхождения: пустое — тире, список — через запятую,
 * да/нет — словами. Значения приходят с сервера как есть.
 */
export function fieldValue(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.length ? value.map(fieldValue).join(', ') : '—'
  if (typeof value === 'boolean') return value ? 'да' : 'нет'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

/** Подпись решения по конфликту. */
export function resolutionLabel(resolution) {
  return RESOLUTION_LABEL[resolution] || resolution || '—'
}
