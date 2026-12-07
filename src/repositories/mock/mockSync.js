/**
 * Демо-данные журнала синхронизации для mock-режима (релиз 1.7.0).
 *
 * Задача mock-режима — показать вкладку «Синхронизация» в живом виде:
 * источники с последними запусками, журнал запусков с разными статусами,
 * неразрешённые конфликты с расхождениями по полям и отчёт сверки списков.
 * Данные обезличенные: реальных персональных данных нет.
 *
 * Контракт повторяет серверный (backend/app/sync/routes.py):
 *   источник  — {name, title, entity, direction, rowLimit, enabled, lastRun};
 *   запуск    — {id, source, trigger, status, requestedBy, createdAt, startedAt,
 *                finishedAt, fetched, created, updated, unchanged, conflicts,
 *                errors, message, details, changes};
 *   изменение — {id, runId, source, sourceId, entity, entityId, action, summary,
 *                fields, resolution, resolvedBy, resolvedAt, createdAt};
 *   сверка    — {generatedAt, runId, message, items}, где элемент: {source, title,
 *                listName, sourceTitle, sourceCount, sourceFetched, notInView,
 *                portalLinked, portalTotal, missing, extra, error?}.
 */

/** Источники синхронизации — как их описывает сервер. */
const SOURCES = [
  { name: 'correspondence.incoming', title: 'Корреспонденция (входящая)', entity: 'correspondence', direction: 'incoming', rowLimit: 1000, enabled: true },
  { name: 'correspondence.outgoing', title: 'Корреспонденция (исходящая)', entity: 'correspondence', direction: 'outgoing', rowLimit: 2000, enabled: true },
  { name: 'duties', title: 'Реестр функциональных обязанностей', entity: 'duty', rowLimit: 400, enabled: true },
  { name: 'policies', title: 'Свод положений внутренней политики', entity: 'policy', rowLimit: 300, enabled: true },
  { name: 'announcements', title: 'Извещения', entity: 'announcement', rowLimit: 100, enabled: true },
  { name: 'employees', title: 'Сотрудники', entity: 'employee', rowLimit: 1000, enabled: true },
]

/** Журнал запусков: от свежих к старым. */
const RUNS = [
  {
    id: 48, source: 'all', trigger: 'manual', status: 'queued', requestedBy: 'demo.admin',
    createdAt: '2026-12-07T09:12:00', startedAt: null, finishedAt: null,
    fetched: 0, created: 0, updated: 0, unchanged: 0, conflicts: 0, errors: 0,
    message: null, details: null,
    changes: [],
  },
  {
    id: 47, source: 'employees', trigger: 'schedule', status: 'running', requestedBy: null,
    createdAt: '2026-12-07T09:00:00', startedAt: '2026-12-07T09:00:12', finishedAt: null,
    fetched: 0, created: 0, updated: 0, unchanged: 0, conflicts: 0, errors: 0,
    message: 'Источник отвечает медленно — запуск ещё выполняется', details: null,
    changes: [],
  },
  {
    id: 46, source: 'correspondence.incoming', trigger: 'schedule', status: 'success', requestedBy: null,
    createdAt: '2026-12-07T06:15:00', startedAt: '2026-12-07T06:15:04', finishedAt: '2026-12-07T06:16:31',
    fetched: 240, created: 3, updated: 18, unchanged: 219, conflicts: 0, errors: 0,
    message: null, details: null,
    changes: [
      { id: 4601, runId: 46, source: 'correspondence.incoming', sourceId: 'SRC-1041', entity: 'correspondence', entityId: 118, action: 'created', summary: 'Письмо «О порядке проведения совещаний» добавлено', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-07T06:15:22' },
      { id: 4602, runId: 46, source: 'correspondence.incoming', sourceId: 'SRC-1039', entity: 'correspondence', entityId: 117, action: 'updated', summary: 'Уточнён срок исполнения письма', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-07T06:15:26' },
      { id: 4603, runId: 46, source: 'correspondence.incoming', sourceId: 'SRC-1038', entity: 'correspondence', entityId: null, action: 'skipped', summary: 'Запись без номера и даты — пропущена', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-07T06:15:31' },
      { id: 4604, runId: 46, source: 'correspondence.incoming', sourceId: 'SRC-1037', entity: 'correspondence', entityId: 116, action: 'updated', summary: 'Добавлен ответственный исполнитель', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-07T06:16:02' },
    ],
  },
  {
    id: 45, source: 'correspondence.outgoing', trigger: 'manual', status: 'partial', requestedBy: 'demo.admin',
    createdAt: '2026-12-06T17:40:00', startedAt: '2026-12-06T17:40:03', finishedAt: '2026-12-06T17:41:57',
    fetched: 128, created: 2, updated: 9, unchanged: 115, conflicts: 2, errors: 1,
    message: 'Две строки требуют решения человека, одна строка прочитана с ошибкой', details: null,
    changes: [
      { id: 4501, runId: 45, source: 'correspondence.outgoing', sourceId: 'SRC-2088', entity: 'correspondence', entityId: 121, action: 'conflict', summary: 'Расхождение в теме и сроке письма', fields: { subject: ['Письмо о поставке канцтоваров', 'Письмо о поставке канцтоваров (уточнение)'], deadline: ['01.12.2026', '03.12.2026'] }, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T17:41:10' },
      { id: 4502, runId: 45, source: 'correspondence.outgoing', sourceId: 'SRC-2077', entity: 'correspondence', entityId: 120, action: 'updated', summary: 'Обновлён контрагент письма', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T17:41:18' },
      { id: 4503, runId: 45, source: 'correspondence.outgoing', sourceId: 'SRC-2064', entity: 'correspondence', entityId: null, action: 'error', summary: 'Не удалось прочитать вложение письма', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T17:41:40' },
      { id: 4504, runId: 45, source: 'correspondence.outgoing', sourceId: 'SRC-2061', entity: 'correspondence', entityId: 119, action: 'created', summary: 'Письмо «О сверке расчётов за ноябрь» добавлено', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T17:41:52' },
    ],
  },
  {
    id: 44, source: 'duties', trigger: 'schedule', status: 'success', requestedBy: null,
    createdAt: '2026-12-06T06:05:00', startedAt: '2026-12-06T06:05:02', finishedAt: '2026-12-06T06:05:48',
    fetched: 96, created: 0, updated: 4, unchanged: 91, conflicts: 1, errors: 0,
    message: null, details: null,
    changes: [
      { id: 4401, runId: 44, source: 'duties', sourceId: 'SRC-3310', entity: 'duty', entityId: 27, action: 'conflict', summary: 'Расхождение в ответственном подразделении', fields: { responsible: ['Служба персонала', 'Юридическая служба'], period: ['2026 год', '2026–2027 годы'] }, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T06:05:33' },
      { id: 4402, runId: 44, source: 'duties', sourceId: 'SRC-3308', entity: 'duty', entityId: 26, action: 'updated', summary: 'Уточнён срок пересмотра обязанностей', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T06:05:38' },
    ],
  },
  {
    id: 43, source: 'policies', trigger: 'manual', status: 'failed', requestedBy: 'demo.admin',
    createdAt: '2026-12-05T15:20:00', startedAt: '2026-12-05T15:20:01', finishedAt: '2026-12-05T15:20:44',
    fetched: 0, created: 0, updated: 0, unchanged: 0, conflicts: 0, errors: 4,
    message: 'Источник недоступен: превышено время ожидания ответа', details: null,
    changes: [
      { id: 4301, runId: 43, source: 'policies', sourceId: 'SRC-1180', entity: 'policy', entityId: null, action: 'error', summary: 'Список положений не прочитан: тайм-аут', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-05T15:20:40' },
      { id: 4302, runId: 43, source: 'policies', sourceId: 'SRC-1181', entity: 'policy', entityId: null, action: 'error', summary: 'Список приложений не прочитан: тайм-аут', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-05T15:20:43' },
    ],
  },
  {
    id: 42, source: 'employees', trigger: 'manual', status: 'success', requestedBy: 'demo.admin',
    createdAt: '2026-12-04T11:30:00', startedAt: '2026-12-04T11:30:02', finishedAt: '2026-12-04T11:32:15',
    fetched: 58, created: 1, updated: 6, unchanged: 50, conflicts: 1, errors: 0,
    message: null, details: null,
    changes: [
      { id: 4201, runId: 42, source: 'employees', sourceId: 'SRC-7742', entity: 'employee', entityId: 12, action: 'conflict', summary: 'Расхождение в должности сотрудника', fields: { position: ['Специалист по кадрам', 'Ведущий специалист по кадрам'] }, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-04T11:31:40' },
      { id: 4202, runId: 42, source: 'employees', sourceId: 'SRC-7740', entity: 'employee', entityId: 11, action: 'updated', summary: 'Обновлён внутренний телефон', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-04T11:31:52' },
      { id: 4203, runId: 42, source: 'employees', sourceId: 'SRC-7739', entity: 'employee', entityId: 13, action: 'created', summary: 'Сотрудник добавлен в реестр', fields: null, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-04T11:32:08' },
    ],
  },
  {
    id: 41, source: 'reconcile', trigger: 'manual', status: 'success', requestedBy: 'demo.admin',
    createdAt: '2026-12-04T08:00:00', startedAt: '2026-12-04T08:00:01', finishedAt: '2026-12-04T08:05:19',
    fetched: 0, created: 0, updated: 0, unchanged: 0, conflicts: 0, errors: 1,
    message: 'Список сотрудников на источнике прочитан частично', details: null,
    changes: [],
  },
]

/** Конфликты: неразрешённые и один уже решённый. */
const CONFLICTS = [
  { id: 4501, runId: 45, source: 'correspondence.outgoing', sourceId: 'SRC-2088', entity: 'correspondence', entityId: 121, action: 'conflict', summary: 'Расхождение в теме и сроке письма', fields: { subject: ['Письмо о поставке канцтоваров', 'Письмо о поставке канцтоваров (уточнение)'], deadline: ['01.12.2026', '03.12.2026'] }, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T17:41:10' },
  { id: 4401, runId: 44, source: 'duties', sourceId: 'SRC-3310', entity: 'duty', entityId: 27, action: 'conflict', summary: 'Расхождение в ответственном подразделении', fields: { responsible: ['Служба персонала', 'Юридическая служба'], period: ['2026 год', '2026–2027 годы'] }, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-06T06:05:33' },
  { id: 4201, runId: 42, source: 'employees', sourceId: 'SRC-7742', entity: 'employee', entityId: 12, action: 'conflict', summary: 'Расхождение в должности сотрудника', fields: { position: ['Специалист по кадрам', 'Ведущий специалист по кадрам'] }, resolution: null, resolvedBy: null, resolvedAt: null, createdAt: '2026-12-04T11:31:40' },
  { id: 4101, runId: 39, source: 'policies', sourceId: 'SRC-1175', entity: 'policy', entityId: 4, action: 'conflict', summary: 'Расхождение в названии положения', fields: { title: ['Положение о корпоративном стиле', 'Положение о корпоративном стиле и дресс-коде'] }, resolution: 'portal', resolvedBy: 'demo.admin', resolvedAt: '2026-12-03T10:20:00', createdAt: '2026-12-03T09:50:00' },
]

/** Отчёт сверки списков — с расхождениями. */
const RECONCILE = {
  generatedAt: '2026-12-04T08:05:19',
  runId: 41,
  message: 'Сверка выполнена по пяти спискам источника',
  items: [
    { source: 'correspondence.incoming', title: 'Корреспонденция (входящая)', listName: '{3FE25E9D-5F29-4292-9F40-AE382716B5E6}', sourceTitle: 'Входящая корреспонденция', sourceCount: 240, sourceFetched: 240, notInView: 0, portalLinked: 236, portalTotal: 241, missing: 4, extra: 5 },
    { source: 'correspondence.outgoing', title: 'Корреспонденция (исходящая)', listName: '{87C635A6-8F5B-493E-AEFC-705704AAECD8}', sourceTitle: 'Исходящая корреспонденция', sourceCount: 128, sourceFetched: 128, notInView: 0, portalLinked: 127, portalTotal: 130, missing: 1, extra: 3 },
    { source: 'duties', title: 'Реестр функциональных обязанностей', listName: '{EB8E7410-EA90-4B75-B1FD-F5EAD1ED07AE}', sourceTitle: 'Функциональные обязанности', sourceCount: 96, sourceFetched: 96, notInView: 0, portalLinked: 94, portalTotal: 94, missing: 2, extra: 0 },
    // У свода положений выборка меньше списка: остальное — приложения и архив.
    { source: 'policies', title: 'Свод положений внутренней политики', listName: '{0F7F8A80-844A-4959-B1C9-9CD378CAD7F3}', sourceTitle: 'Свод положений', sourceCount: 141, sourceFetched: 125, notInView: 16, portalLinked: 125, portalTotal: 126, missing: 0, extra: 1 },
    { source: 'employees', title: 'Сотрудники', listName: '{6A0030DC-430D-4BCC-B700-426611D645D4}', sourceTitle: 'Сотрудники', sourceCount: 0, sourceFetched: null, notInView: 0, portalLinked: 0, portalTotal: 58, missing: 0, extra: 0, error: 'Список недоступен: источник вернул ошибку авторизации' },
  ],
}

/**
 * Рабочая копия демо-журнала: изменения в mock-режиме живут до перезагрузки
 * страницы (в http-режиме запись уходит на сервер).
 */
const state = {
  runs: RUNS.map((run) => ({ ...run, changes: run.changes.map((c) => ({ ...c })) })),
  conflicts: CONFLICTS.map((c) => ({ ...c })),
  reconcile: { ...RECONCILE, items: RECONCILE.items.map((i) => ({ ...i })) },
  nextRunId: 49,
}

/** Ошибка mock-режима в том же формате, что отдаёт сервер: {error, message}. */
function mockError(code, message) {
  const error = new Error(message)
  error.payload = { error: code, message }
  return error
}

/** Запуск в виде словаря для интерфейса (как journal.run_payload). */
function runPayload(run, withChanges = false) {
  const payload = { ...run }
  delete payload.changes
  if (withChanges) payload.changes = run.changes.map((c) => ({ ...c }))
  return payload
}

/** Постраничная выдача — тот же контракт, что у сервера. */
function paginate(items, params = {}) {
  const perPage = Number(params.perPage) > 0 ? Number(params.perPage) : 20
  const page = Number(params.page) > 0 ? Number(params.page) : 1
  const total = items.length
  const pages = Math.max(1, Math.ceil(total / perPage))
  const start = (page - 1) * perPage
  return {
    items: items.slice(start, start + perPage),
    total,
    page,
    perPage,
    pages,
  }
}

/** Последний завершённый запуск источника (как на сервере — по времени завершения). */
function lastRun(source) {
  return state.runs.find((run) => run.source === source && run.finishedAt) || null
}

/** Источники синхронизации с последним запуском и числом заданий в очереди. */
export function mockSyncSources() {
  return {
    items: SOURCES.map((s) => ({ ...s, lastRun: lastRun(s.name) })),
    queued: state.runs.filter((run) => run.status === 'queued').length,
  }
}

/** Журнал запусков: фильтры по источнику и статусу, постранично. */
export function mockSyncRuns(params = {}) {
  let items = state.runs
  if (params.source) items = items.filter((run) => run.source === params.source)
  if (params.status) items = items.filter((run) => run.status === params.status)
  const page = paginate(items, params)
  return { ...page, items: page.items.map((run) => runPayload(run)) }
}

/** Ручной запуск: в mock-режиме запись в очереди без воркера. */
export function mockSyncRequestRun(source) {
  const run = {
    id: state.nextRunId,
    source,
    trigger: 'manual',
    status: 'queued',
    requestedBy: 'demo.admin',
    createdAt: new Date().toISOString(),
    startedAt: null,
    finishedAt: null,
    fetched: 0,
    created: 0,
    updated: 0,
    unchanged: 0,
    conflicts: 0,
    errors: 0,
    message: null,
    details: null,
    changes: [],
  }
  state.nextRunId += 1
  state.runs.unshift(run)
  return runPayload(run)
}

/** Один запуск со списком изменений. */
export function mockSyncRun(id) {
  const run = state.runs.find((item) => Number(item.id) === Number(id))
  if (!run) throw mockError('not_found', 'Запуск не найден')
  return runPayload(run, true)
}

/** Конфликты: неразрешённые (по умолчанию), разрешённые или все. */
export function mockSyncConflicts(params = {}) {
  let items = state.conflicts.filter((c) => c.action === 'conflict')
  const resolved = String(params.resolved || '0').toLowerCase()
  if (resolved === '1' || resolved === 'true') items = items.filter((c) => c.resolution)
  else if (resolved !== 'all') items = items.filter((c) => !c.resolution)
  if (params.source) items = items.filter((c) => c.source === params.source)
  return paginate(items.map((c) => ({ ...c })), params)
}

/** Разрешение конфликта: помечаем решённым — конфликт уходит из неразрешённых. */
export function mockSyncResolveConflict(id, choice) {
  const conflict = state.conflicts.find((c) => Number(c.id) === Number(id))
  if (!conflict) throw mockError('not_found', 'Конфликт не найден')
  if (choice !== 'source' && choice !== 'portal') {
    throw mockError('invalid_request', 'Решение должно быть source или portal')
  }
  if (conflict.resolution) throw mockError('invalid_request', 'Конфликт уже разрешён')
  conflict.resolution = choice
  conflict.resolvedBy = 'demo.admin'
  conflict.resolvedAt = new Date().toISOString()
  return { ...conflict }
}

/** Последний отчёт сверки списков. */
export function mockSyncReconcile() {
  return { ...state.reconcile, items: state.reconcile.items.map((i) => ({ ...i })) }
}
