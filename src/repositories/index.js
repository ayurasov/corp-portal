/**
 * Переключатель режима доступа к данным — как в todo-planner:
 *   VITE_API_MODE=mock — автономная UI-разработка без backend;
 *   VITE_API_MODE=http (по умолчанию) — Flask backend.
 */

import { http, refreshCsrfToken } from './http/apiClient'
import { buildApiUrl, resolveApiBaseUrl } from '../config/apiBaseUrl'
import { isPeriodActive, isPeriodValid, periodsOverlap } from '../utils/periods'
import {
  mockActing, mockAnnouncements, mockCounterparties, mockDepartmentPath, mockDirectories, mockDocuments,
  mockDuties, mockEmployees, mockInfrastructure, mockMedia, mockPolicies, mockReportingLines,
  mockSoftware, mockStands, mockStructure, mockUser,
} from './mock/mockData'
import {
  mockSyncConflicts, mockSyncReconcile, mockSyncRequestRun, mockSyncResolveConflict,
  mockSyncRun, mockSyncRuns, mockSyncSources,
} from './mock/mockSync'

const MODE = import.meta.env.VITE_API_MODE || 'http'

/** Обновить CSRF-токен (передаётся в X-CSRF-Token изменяющих запросов). */
async function refreshCsrf() {
  try {
    await refreshCsrfToken()
  } catch {
    /* не критично: клиент повторит запрос сам, если сервер ответит csrf_error */
  }
}

const delay = (ms = 120) => new Promise((resolve) => setTimeout(resolve, ms))

/**
 * Постраничная выдача для mock-режима — тот же контракт, что у сервера:
 * {items, total, page, perPage, pages}.
 */
function paginateMock(items, params = {}) {
  const perPage = Number(params.perPage) > 0 ? Number(params.perPage) : 50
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

/**
 * Ссылка на выгрузку списка пользователей в CSV с теми же фильтрами,
 * что применяются в таблице (q, role, status, department).
 * Собирается вручную, а не через http.get: ответ — файл, а не JSON.
 */
function buildUsersExportUrl(params = {}) {
  return buildCsvUrl('/users/export', params)
}

/** Ссылка на выгрузку журнала аудита в CSV (фильтр по действию). */
function buildAuditExportUrl(params = {}) {
  return buildCsvUrl('/users/audit/export', params)
}

/** Общая сборка ссылки на CSV-эндпоинт: пустые параметры не отправляем. */
function buildCsvUrl(path, params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') search.set(key, value)
  })
  const query = search.toString()
  const base = buildApiUrl(resolveApiBaseUrl(), path)
  return query ? `${base}?${query}` : base
}

/**
 * Рабочие копии данных реестров для mock-режима: правки, сделанные в разделе,
 * живут до перезагрузки страницы (в http-режиме запись уходит на сервер).
 */
const mockRegistry = {
  counterparties: mockCounterparties.map((item) => ({ ...item })),
  software: mockSoftware.map((item) => ({ ...item })),
  infrastructure: mockInfrastructure.map((item) => ({ ...item })),
  media: mockMedia.map((item) => ({ ...item })),
  stands: mockStands.map((item) => ({ ...item })),
}

/** Следующий свободный идентификатор записи в mock-реестре. */
function nextMockId(items) {
  return items.reduce((max, item) => Math.max(max, Number(item.id) || 0), 0) + 1
}

/**
 * Ошибка mock-режима в том же формате, что отдаёт сервер: {error, message}.
 * status — код ответа (например, 409 для конфликта), чтобы клиент реагировал
 * на конфликт так же, как на сервере.
 */
function mockError(code, message, status) {
  const error = new Error(message)
  error.payload = { error: code, message }
  if (status) error.status = status
  return error
}

/**
 * Рабочая копия структуры mock-режима: отделы и назначения руководителей
 * меняются в пределах сессии, как и остальные mock-реестры.
 */
const mockStructureState = {
  departments: mockStructure.departments.map((d) => ({ ...d })),
  leads: mockStructure.leads.map((l) => ({ ...l })),
}

/**
 * Есть ли у родителя отдел с таким названием — без учёта регистра, как на
 * сервере (релиз 1.8.0, порция 2в). Название уникально среди соседей, а не
 * во всей компании: одинаковые названия в разных ветках допустимы.
 */
function hasSiblingDepartmentName(name, parentId, excludeId = null) {
  const wanted = String(name || '').trim().toLowerCase()
  if (!wanted) return false
  const parent = parentId === null || parentId === undefined ? null : Number(parentId)
  return mockStructureState.departments.some((d) => (d.parentId ?? null) === parent
    && d.id !== excludeId
    && String(d.name || '').trim().toLowerCase() === wanted)
}

/**
 * Собрать дерево отделов mock-режима: сортировка по (sortOrder, name) на
 * каждом уровне — как на сервере; клиент это дерево не пересортировывает.
 */
function mockStructureTree() {
  const build = (parentId) => mockStructureState.departments
    .filter((d) => (d.parentId ?? null) === parentId)
    .sort((a, b) => (a.sortOrder - b.sortOrder) || a.name.localeCompare(b.name, 'ru'))
    .map((d) => {
      const children = build(d.id)
      const leads = mockStructureState.leads
        .filter((l) => l.departmentId === d.id)
        .map((l) => ({
          id: l.employeeId,
          employeeId: l.employeeId,
          fullName: l.fullName,
          position: l.position,
          isPrimary: l.isPrimary,
        }))
      const primary = leads.find((l) => l.isPrimary) || null
      return {
        id: d.id,
        name: d.name,
        description: d.description || '',
        kind: d.kind || 'department',
        sortOrder: d.sortOrder ?? 100,
        reportsToNone: !!d.reportsToNone,
        directCount: d.directCount || 0,
        totalCount: (d.directCount || 0) + children.reduce((sum, c) => sum + c.totalCount, 0),
        directReports: d.directReports || 0,
        staffWithoutLead: d.staffWithoutLead || 0,
        lead: primary
          ? { id: primary.id, fullName: primary.fullName, position: primary.position }
          : null,
        leads,
        children,
      }
    })
  return build(null)
}

/** Поиск подстроки по перечисленным полям записи. */
function matchMock(items, q, keys) {
  const query = String(q || '').trim().toLowerCase()
  if (!query) return items
  return items.filter((item) => keys.some((key) => String(item[key] ?? '').toLowerCase().includes(query)))
}

/** Сортировка mock-выборки по полю: направление asc | desc. */
function sortMock(items, key, dir = 'asc') {
  const sign = dir === 'desc' ? -1 : 1
  return [...items].sort((a, b) => {
    const left = a[key]
    const right = b[key]
    if (typeof left === 'number' && typeof right === 'number') return (left - right) * sign
    return String(left ?? '').localeCompare(String(right ?? ''), 'ru') * sign
  })
}

/** Счётчики значений поля для быстрых фильтров: [{value, count}]. */
function facetMock(items, key) {
  const counts = new Map()
  for (const item of items) {
    const value = item[key]
    if (value === undefined || value === null || value === '') continue
    counts.set(value, (counts.get(value) || 0) + 1)
  }
  return [...counts.entries()]
    .map(([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count || String(a.value).localeCompare(String(b.value), 'ru'))
}

/** Список значений из параметра запроса: «1,2» или «1» → ['1', '2']. */
function splitMockList(value) {
  if (value === undefined || value === null || value === '') return []
  return String(value).split(',').map((part) => part.trim()).filter(Boolean)
}

/**
 * Рабочая копия линий подчинения и замещений mock-режима: правки из карточки
 * сотрудника живут до перезагрузки страницы, как и остальные mock-реестры.
 */
const mockOrgLinksState = {
  reportingLines: mockReportingLines.map((line) => ({ ...line })),
  acting: mockActing.map((record) => ({ ...record })),
}

/**
 * Руководитель сотрудника по правилам структуры (mock-режим).
 *
 * Правило то же, что на сервере: основной руководитель своего отдела →
 * ближайший предок с руководителем → обрыв на отделе с признаком
 * «никому не подчиняется». Явного руководителя у демо-сотрудников нет.
 */
function mockResolvedManager(employee) {
  const byId = new Map(mockStructureState.departments.map((d) => [d.id, d]))
  const primaryOf = (departmentId) => mockStructureState.leads
    .find((lead) => lead.departmentId === departmentId && lead.isPrimary)?.employeeId ?? null
  let departmentId = employee.departmentId ?? null
  const visited = new Set()
  while (departmentId !== null && departmentId !== undefined && !visited.has(departmentId)) {
    visited.add(departmentId)
    const lead = primaryOf(departmentId)
    if (lead !== null && lead !== employee.id) return lead
    const department = byId.get(departmentId)
    if (!department || department.reportsToNone) return null
    departmentId = department.parentId ?? null
  }
  return null
}

/**
 * Люди для представлений структуры (mock-режим): подразделение, вычисленный
 * руководитель, действующие функциональные линии и счётчики подчинённых.
 * Формат — тот же, что у `people` в ответе `GET /api/structure`.
 */
function mockStructurePeople() {
  const activeLines = mockOrgLinksState.reportingLines
    .filter((line) => isPeriodActive(line.startsAt, line.endsAt))
  const resolved = new Map(mockEmployees.map((employee) => [employee.id, mockResolvedManager(employee)]))
  const reports = new Map()
  for (const managerId of resolved.values()) {
    if (managerId === null || managerId === undefined) continue
    reports.set(managerId, (reports.get(managerId) || 0) + 1)
  }
  return [...mockEmployees]
    .sort((a, b) => a.fullName.localeCompare(b.fullName, 'ru'))
    .map((employee) => ({
      id: employee.id,
      fullName: employee.fullName,
      position: employee.position || null,
      departmentId: employee.departmentId ?? null,
      managerId: null,
      managerResolvedId: resolved.get(employee.id) ?? null,
      functionalManagerIds: activeLines
        .filter((line) => line.employeeId === employee.id)
        .map((line) => line.managerId),
      directReports: reports.get(employee.id) || 0,
      functionalReports: activeLines.filter((line) => line.managerId === employee.id).length,
      photoUrl: employee.photoUrl || null,
    }))
}


/**
 * Ссылка на сотрудника в файле переноса (mock-режим): табельного номера у
 * демо-сотрудников нет, поэтому остаются email и ФИО.
 */
function mockTransferRef(employeeId) {
  const employee = mockEmployees.find((item) => item.id === Number(employeeId))
  if (!employee) return {}
  return {
    externalId: '',
    email: (employee.email || '').toLowerCase(),
    login: '',
    fullName: employee.fullName,
  }
}

/**
 * Документ `podelu.org-structure` из данных mock-режима — чтобы выгрузка и
 * загрузка переноса работали без сервера.
 */
function mockTransferDocument() {
  const departments = mockStructureState.departments
  return {
    format: 'podelu.org-structure',
    version: 1,
    exportedAt: new Date().toISOString().replace(/\.\d+Z$/, 'Z'),
    source: {
      departments: departments.length,
      employees: mockEmployees.length,
      structureVersion: mockStructure.version,
      fingerprint: mockStructure.fingerprint,
    },
    settings: { orgMaxDepth: mockStructure.maxDepth ?? 10 },
    departments: departments.map((d) => ({
      path: mockDepartmentPath(departments, d),
      name: d.name,
      description: d.description || '',
      kind: d.kind || 'department',
      sortOrder: d.sortOrder ?? 100,
      reportsToNone: !!d.reportsToNone,
      leads: mockStructureState.leads
        .filter((lead) => lead.departmentId === d.id)
        .map((lead) => ({
          employee: mockTransferRef(lead.employeeId),
          isPrimary: !!lead.isPrimary,
        })),
    })),
    lines: mockOrgLinksState.reportingLines.map((line) => ({
      employee: mockTransferRef(line.employeeId),
      manager: mockTransferRef(line.managerId),
      startsAt: line.startsAt || null,
      endsAt: line.endsAt || null,
      comment: line.comment || '',
    })),
    acting: mockOrgLinksState.acting.map((record) => ({
      acting: mockTransferRef(record.actingEmployeeId),
      for: mockTransferRef(record.forEmployeeId),
      startsAt: record.startsAt || null,
      endsAt: record.endsAt || null,
      comment: record.comment || '',
    })),
  }
}

/** План переноса для mock-режима: те же поля, что у сервера. */
function mockTransferPlan() {
  return {
    source: 'podelu.org-structure',
    canApply: true,
    summary: {
      departments: 2, createDepartments: 1, updateDepartments: 1, unchangedDepartments: 0,
      addLeads: 1, updateLeads: 0, removeLeads: 0, addLines: 1, addActing: 0,
      skipLines: 0, skipActing: 0, applySettings: 0, missingInFile: 1, errors: 0, warnings: 1,
    },
    departments: [
      {
        path: 'Администрация / Служба персонала',
        parentPath: 'Администрация',
        name: 'Служба персонала',
        action: 'update',
        changes: { kind: ['служба', 'департамент'] },
        kind: 'департамент',
        sortOrder: 200,
        reportsToNone: false,
        leads: [],
      },
      {
        path: 'Администрация / Служба персонала / Отдел кадров',
        parentPath: 'Администрация / Служба персонала',
        name: 'Отдел кадров',
        action: 'create',
        changes: {},
        kind: 'отдел',
        sortOrder: 100,
        reportsToNone: false,
        leads: [],
      },
    ],
    leads: [
      {
        path: 'Администрация / Служба персонала',
        employeeId: 2,
        employeeName: 'Каменских Ирина Львовна',
        action: 'add',
        isPrimary: true,
      },
    ],
    lines: [
      {
        employeeId: 6,
        employeeName: 'Лебедев Максим Игоревич',
        managerId: 5,
        managerName: 'Юрасов Александр В. (демо)',
        action: 'add',
        startsAt: '2026-01-01T00:00:00',
        endsAt: null,
        comment: 'Ведение релиза',
      },
    ],
    acting: [],
    settings: { orgMaxDepth: 10, portal: 10, changed: false, applied: false },
    missingInFile: ['ФинСлужба'],
    errors: [],
    warnings: ['Настройка глубины из файла не применяется: флаг «применить настройки» не передан'],
  }
}

/**
 * Документ `podelu.employees` из данных mock-режима — чтобы выгрузка и
 * загрузка переноса сотрудников работали без сервера.
 */
function mockEmployeesTransferDocument() {
  const departments = mockStructureState.departments
  return {
    format: 'podelu.employees',
    version: 1,
    exportedAt: new Date().toISOString().replace(/\.\d+Z$/, 'Z'),
    source: { employees: mockEmployees.length },
    employees: mockEmployees.map((e) => ({
      email: (e.email || '').toLowerCase(),
      externalId: e.sourceId || '',
      fullName: e.fullName || '',
      phone: e.phone || '',
      phoneExt: e.phoneExt || '',
      telegram: e.telegram || '',
      birthDate: e.birthDate || '',
      workMode: e.workMode || '',
      location: e.location || '',
      isActive: e.isActive !== false,
      position: e.position || '',
      department: e.departmentId ? mockDepartmentPath(departments, e.departmentId) : '',
      manager: '',
    })),
  }
}

/** План переноса сотрудников для mock-режима: те же поля, что у сервера. */
function mockEmployeesTransferPlan() {
  const field = (name, extra = {}) => ({
    field: name,
    label: name === 'position' ? 'Должность' : 'Телефон',
    kind: 'text',
    current: name === 'position' ? 'Инженер' : '',
    incoming: name === 'position' ? 'Ведущий инженер' : '+7 900 000-00-01',
    conflict: name === 'position',
    choices: name === 'position' ? ['current', 'incoming', 'custom'] : ['incoming'],
    choice: name === 'position' ? 'current' : 'incoming',
    value: null,
    note: null,
    ...extra,
  })
  return {
    source: 'podelu.employees',
    canApply: true,
    summary: {
      employees: 2, create: 1, update: 1, unchanged: 0, conflicts: 1,
      newDepartments: 1, newPositions: 1, photos: 0, errors: 0, warnings: 1,
    },
    employees: [
      {
        key: 'anna.petrova@company.ru',
        line: 1,
        action: 'update',
        employeeId: 2,
        fullName: 'Каменских Ирина Львовна',
        email: 'anna.petrova@company.ru',
        externalId: '101',
        fields: [field('position'), field('phone')],
        errors: [],
        warnings: [],
      },
      {
        key: 'petr.sidorov@company.ru',
        line: 2,
        action: 'create',
        employeeId: null,
        fullName: 'Сидоров Пётр Иванович',
        email: 'petr.sidorov@company.ru',
        externalId: '102',
        fields: [field('position', { conflict: false, choices: ['incoming'], choice: 'incoming' })],
        errors: [],
        warnings: ['Руководитель «director@company.ru» не найден — назначение пропущено'],
      },
    ],
    departments: [
      { key: -1, parent_key: null, name: 'Продажи', path: 'Продажи', kind: 'department', sort_order: 110 },
    ],
    positions: [{ key: -1, name: 'Ведущий инженер' }],
    errors: [],
    warnings: [],
  }
}

/**
 * Блоки карточки сотрудника в mock-режиме: функциональные руководители,
 * счётчик активных функциональных подчинённых и замещения (обе стороны).
 */
function mockOrgLinksForEmployee(employeeId) {
  const id = Number(employeeId)
  const lines = mockOrgLinksState.reportingLines
  const functionalManagers = lines
    .filter((line) => line.employeeId === id)
    .map((line) => {
      const manager = mockEmployees.find((e) => e.id === line.managerId)
      return {
        id: line.managerId,
        fullName: line.managerName,
        position: manager?.position || '',
        startsAt: line.startsAt || null,
        endsAt: line.endsAt || null,
        comment: line.comment || '',
        active: isPeriodActive(line.startsAt, line.endsAt),
        lineId: line.id,
      }
    })
  const functionalReports = lines
    .filter((line) => line.managerId === id && isPeriodActive(line.startsAt, line.endsAt)).length
  const actingFor = mockOrgLinksState.acting
    .filter((record) => record.actingEmployeeId === id)
    .map((record) => {
      const target = mockEmployees.find((e) => e.id === record.forEmployeeId)
      return {
        id: record.id,
        employeeId: record.forEmployeeId,
        fullName: record.forName,
        position: target?.position || '',
        startsAt: record.startsAt || null,
        endsAt: record.endsAt || null,
        comment: record.comment || '',
        active: isPeriodActive(record.startsAt, record.endsAt),
      }
    })
  const actingBy = mockOrgLinksState.acting
    .filter((record) => record.forEmployeeId === id)
    .map((record) => {
      const acting = mockEmployees.find((e) => e.id === record.actingEmployeeId)
      return {
        id: record.id,
        employeeId: record.actingEmployeeId,
        fullName: record.actingName,
        position: acting?.position || '',
        startsAt: record.startsAt || null,
        endsAt: record.endsAt || null,
        comment: record.comment || '',
        active: isPeriodActive(record.startsAt, record.endsAt),
      }
    })
  return { functionalManagers, functionalReports, actingFor, actingBy }
}

/**
 * Сборка mock-репозитория — видна вне mock-режима, чтобы её проверять тестами.
 */
const mockRepo = {
  async login() {
    await delay()
    return { user: mockUser }
  },
  refreshCsrf() {
    return Promise.resolve()
  },
  async logout() {
    return null
  },
  async me() {
    return { user: mockUser }
  },
  async announcements() {
    await delay()
    return { items: mockAnnouncements }
  },
  async uploadCorrespondenceAttachment() { await delay(); return { id: 1 } },
  async deleteCorrespondenceAttachment() { await delay(); return null },
  async createEmployee() { await delay(); return { id: 1 } },
  async updateEmployee() { await delay(); return null },
  async deleteEmployee() { await delay(); return null },
  async setupStatus() {
    await delay()
    return { configured: true, orgName: 'Компания', ldapEnabled: false, ldapLoginHint: '' }
  },
  async runSetup() {
    await delay()
    return { message: 'setup_completed' }
  },
  async releases() {
    await delay()
    return { items: [], latest: null }
  },
  async structure() {
    await delay()
    return {
      items: mockStructureTree(),
      positions: mockDirectories.positions.length,
      people: mockStructurePeople(),
      version: mockStructure.version,
      fingerprint: mockStructure.fingerprint,
      depth: mockStructure.depth,
      maxDepth: mockStructure.maxDepth,
    }
  },
  /** Ссылка на выгрузку подразделений в CSV (представление «Таблица»). */
  structureExportUrl: (params = {}) => buildCsvUrl('/structure/export', params),
  /**
   * Ссылка на файл переноса структуры (mock-режим): документ собирается из
   * демо-данных и отдаётся как data-URL — сервера в этом режиме нет.
   */
  structureTransferExportUrl: () => {
    const text = JSON.stringify(mockTransferDocument(), null, 2)
    return `data:application/json;charset=utf-8,${encodeURIComponent(text)}`
  },
  /**
   * Загрузка файла переноса структуры (mock-режим): данные не меняются,
   * возвращается образец плана — чтобы интерфейс можно было собрать без
   * сервера. Ошибки плана в mock-режиме не воспроизводятся.
   */
  async importStructureTransfer(payload = {}) {
    await delay()
    return { applied: !!payload.apply, ...mockTransferPlan() }
  },
  /**
   * Ссылка на выгрузку сотрудников (mock-режим): документ собирается из
   * демо-данных и отдаётся как data-URL — сервера в этом режиме нет.
   */
  employeesTransferExportUrl: (format = 'json') => {
    const text = JSON.stringify(mockEmployeesTransferDocument(), null, 2)
    if (format === 'csv') {
      const rows = ['Email;Табельный номер;ФИО;Телефон;Вн. номер;Telegram;Дата рождения;'
        + 'Режим работы;Город;Активен;Должность;Подразделение;Руководитель']
      for (const e of mockEmployeesTransferDocument().employees) {
        rows.push([
          e.email, e.externalId, e.fullName, e.phone, e.phoneExt, e.telegram, e.birthDate,
          e.workMode, e.location, e.isActive ? 'да' : 'нет', e.position, e.department, e.manager,
        ].join(';'))
      }
      return `data:text/csv;charset=utf-8,${encodeURIComponent(rows.join('\n'))}`
    }
    return `data:application/json;charset=utf-8,${encodeURIComponent(text)}`
  },
  /**
   * Загрузка файла переноса сотрудников (mock-режим): данные не меняются,
   * возвращается образец плана — чтобы интерфейс можно было собрать без
   * сервера. Ошибки плана в mock-режиме не воспроизводятся.
   */
  async importEmployeesTransfer(payload = {}) {
    await delay()
    return { applied: !!payload.apply, ...mockEmployeesTransferPlan() }
  },
  /** Загрузка архива с фотографиями (mock-режим): тот же образец плана. */
  async importEmployeesTransferFile(file, options = {}) {
    await delay()
    return { applied: !!options.apply, ...mockEmployeesTransferPlan() }
  },
  /** Назначения руководителей отдела (mock-режим). */
  async departmentLeads(deptId) {
    await delay()
    const items = mockStructureState.leads
      .filter((l) => l.departmentId === Number(deptId))
      .map((l) => ({ ...l, createdAt: l.createdAt || null }))
    return { items }
  },
  /** Назначить руководителя отдела (mock-режим). */
  async assignDepartmentLead(deptId, payload = {}) {
    await delay()
    const employeeId = Number(payload.employeeId)
    if (!employeeId) throw mockError('invalid_request', 'Сотрудник не указан')
    const existing = mockStructureState.leads
      .find((l) => l.departmentId === Number(deptId) && l.employeeId === employeeId)
    if (existing) {
      throw mockError('invalid_request', 'Этот сотрудник уже назначен руководителем отдела', 409)
    }
    const employee = mockEmployees.find((e) => e.id === employeeId)
    if (!employee) throw mockError('not_found', 'Сотрудник не найден', 404)
    const isPrimary = !!payload.isPrimary
    if (isPrimary) {
      for (const l of mockStructureState.leads) {
        if (l.departmentId === Number(deptId)) l.isPrimary = false
      }
    }
    const item = {
      id: nextMockId(mockStructureState.leads),
      departmentId: Number(deptId),
      employeeId,
      fullName: employee.fullName,
      position: employee.position,
      isPrimary,
      createdAt: new Date().toISOString(),
    }
    mockStructureState.leads.push(item)
    return { id: item.id, employeeId, isPrimary }
  },
  /** Снять назначение руководителя отдела (mock-режим). */
  async removeDepartmentLead(deptId, employeeId) {
    await delay()
    const index = mockStructureState.leads.findIndex(
      (l) => l.departmentId === Number(deptId) && l.employeeId === Number(employeeId),
    )
    if (index < 0) throw mockError('not_found', 'Назначение не найдено')
    mockStructureState.leads.splice(index, 1)
    return null
  },
  /** Создать отдел (mock-режим) — принимает поля v1.8.0. */
  async createDepartment(payload = {}) {
    await delay()
    const name = String(payload.name || '').trim()
    if (!name) throw mockError('invalid_request', 'Название отдела обязательно')
    const parentId = payload.parentId ?? null
    // название уникально среди соседей — внутри родителя, без учёта регистра
    if (hasSiblingDepartmentName(name, parentId)) {
      throw mockError('invalid_request',
        'В этом подразделении уже есть отдел с таким названием', 409)
    }
    const item = {
      id: nextMockId(mockStructureState.departments),
      name,
      description: String(payload.description || ''),
      kind: String(payload.kind || 'department').slice(0, 32),
      sortOrder: Number(payload.sortOrder ?? 100),
      parentId,
      reportsToNone: !!payload.reportsToNone,
      directCount: 0,
      totalCount: 0,
      directReports: 0,
      staffWithoutLead: 0,
    }
    mockStructureState.departments.push(item)
    return { id: item.id, name: item.name }
  },
  /** Изменить отдел (mock-режим) — принимает поля v1.8.0. */
  async updateDepartment(id, payload = {}) {
    await delay()
    const item = mockStructureState.departments.find((d) => d.id === Number(id))
    if (!item) throw mockError('not_found', 'Отдел не найден')
    // значения сначала вычисляются и проверяются, и только потом присваиваются
    let name = item.name
    if (payload.name != null) {
      name = String(payload.name).trim()
      if (!name) throw mockError('invalid_request', 'Название не может быть пустым')
    }
    const parentId = payload.parentId !== undefined ? (payload.parentId ?? null) : (item.parentId ?? null)
    // уникальность проверяется и при переименовании, и при переносе
    if (hasSiblingDepartmentName(name, parentId, item.id)) {
      throw mockError('invalid_request',
        'В этом подразделении уже есть отдел с таким названием', 409)
    }
    if (payload.name != null) item.name = name
    if (payload.description != null) item.description = String(payload.description)
    if (payload.kind != null) item.kind = String(payload.kind).slice(0, 32)
    if (payload.sortOrder != null) item.sortOrder = Number(payload.sortOrder)
    if (payload.parentId !== undefined) item.parentId = parentId
    if (payload.reportsToNone !== undefined) item.reportsToNone = !!payload.reportsToNone
    return { id: item.id }
  },
  /** Удалить отдел (mock-режим). */
  async deleteDepartment(id) {
    await delay()
    const index = mockStructureState.departments.findIndex((d) => d.id === Number(id))
    if (index < 0) throw mockError('not_found', 'Отдел не найден')
    mockStructureState.departments.splice(index, 1)
    return null
  },
  async dashboard() {
    await delay()
    const byDepartment = {}
    const workModes = {}
    for (const e of mockEmployees) {
      byDepartment[e.department] = (byDepartment[e.department] || 0) + 1
      const mode = e.workMode || 'не указан'
      workModes[mode] = (workModes[mode] || 0) + 1
    }
    const documents = {}
    for (const p of mockPolicies) {
      documents[p.docType] = documents[p.docType] || {}
      documents[p.docType][p.actionStatus] = (documents[p.docType][p.actionStatus] || 0) + 1
    }
    const months = []
    const now = new Date()
    for (let back = 11; back >= 0; back -= 1) {
      const d = new Date(now.getFullYear(), now.getMonth() - back, 1)
      months.push(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`)
    }
    const series = Object.fromEntries(months.map((m) => [m, { incoming: 0, outgoing: 0 }]))
    for (let i = 0; i < months.length; i += 1) {
      series[months[i]].incoming = 8 + ((i * 7) % 23)
      series[months[i]].outgoing = 5 + ((i * 5) % 17)
    }
    return {
      generatedAt: now.toISOString(),
      people: { total: mockEmployees.length, byDepartment, workModes, locations: {} },
      documents,
      correspondence: { months, series },
      calendar: { vacationsNext30: 3, holidaysNext30: 1 },
      announcements30d: mockAnnouncements.length,
    }
  },
  async search(q) {
    await delay()
    const norm = (v) => (v === null || v === undefined ? '' : String(v)).toLowerCase()
    const query = norm(String(q || '').trim())
    if (query.length < 2) return { employees: [], documents: [], announcements: [], correspondence: [] }
    const has = (...vals) => vals.some((v) => norm(v).includes(query))
    return {
      employees: mockEmployees.filter((e) => has(e.fullName, e.department, e.position, e.email)).slice(0, 5)
        .map((e) => ({ id: e.id, fullName: e.fullName, position: e.position, department: e.department, photoUrl: e.photoUrl || null })),
      policies: mockPolicies.filter((p) => has(p.title, p.number, p.section)).slice(0, 5)
        .map((p) => ({ id: p.id, title: p.title, docType: p.docType, number: p.number, actionStatus: p.actionStatus })),
      files: [],
      duties: mockDuties.filter((d) => has(d.title, d.description)).slice(0, 5)
        .map((d) => ({ id: d.id, title: d.title, department: d.department })),
      announcements: mockAnnouncements.filter((a) => has(a.title, a.body)).slice(0, 5)
        .map((a) => ({ id: a.id, title: a.title, publishedAt: a.publishedAt })),
      correspondence: [],
      events: [],
    }
  },
  /**
   * Сотрудники: фильтр по подразделению понимает идентификатор
   * (departmentId — одно значение, departmentIds — список через запятую)
   * и название (department, departments — как раньше).
   */
  async employees(params = {}) {
    await delay()
    let items = mockEmployees
    const ids = splitMockList(params.departmentIds ?? params.departmentId)
    if (ids.length) items = items.filter((e) => ids.includes(String(e.departmentId)))
    const names = splitMockList(params.departments ?? params.department)
    if (names.length) items = items.filter((e) => names.includes(e.department))
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((e) => e.fullName.toLowerCase().includes(q))
    }
    return paginateMock(items, params)
  },
  async employeeDirectory() {
    await delay()
    return { items: mockEmployees, total: mockEmployees.length }
  },
  /** Карточка сотрудника — в mock-режиме из того же набора, что и каталог. */
  async employee(id) {
    await delay()
    const item = mockEmployees.find((employee) => String(employee.id) === String(id))
    if (!item) {
      const error = new Error('Сотрудник не найден')
      error.status = 404
      throw error
    }
    return { ...item, isActive: true, ...mockOrgLinksForEmployee(item.id) }
  },
  /**
   * Линии функционального подчинения: {items}. Параметр employeeId —
   * сотрудник, который в линии подчинённым (поле employeeId в ответе).
   */
  async reportingLines(params = {}) {
    await delay()
    let items = mockOrgLinksState.reportingLines
    if (params.employeeId) {
      const id = Number(params.employeeId)
      items = items.filter((line) => line.employeeId === id)
    }
    return {
      items: items.map((line) => ({
        ...line,
        active: isPeriodActive(line.startsAt, line.endsAt),
      })),
    }
  },
  /** Создать линию подчинения: {employeeId, managerId, startsAt?, endsAt?, comment?} → 201. */
  async createReportingLine(payload = {}) {
    await delay()
    const employeeId = Number(payload.employeeId)
    const managerId = Number(payload.managerId)
    if (!employeeId || !managerId) throw mockError('invalid_request', 'Сотрудник не указан', 400)
    const employee = mockEmployees.find((e) => e.id === employeeId)
    const manager = mockEmployees.find((e) => e.id === managerId)
    if (!employee || !manager) throw mockError('invalid_request', 'Сотрудник не найден', 400)
    if (employeeId === managerId) {
      throw mockError('invalid_request', 'Нельзя назначить сотрудника руководителем самого себя', 400)
    }
    const duplicate = mockOrgLinksState.reportingLines
      .find((line) => line.employeeId === employeeId && line.managerId === managerId)
    if (duplicate) throw mockError('invalid_request', 'Такая линия подчинения уже есть', 409)
    const startsAt = payload.startsAt || null
    const endsAt = payload.endsAt || null
    if (!isPeriodValid(startsAt, endsAt)) {
      throw mockError('invalid_request', 'Дата окончания раньше даты начала', 400)
    }
    const item = {
      id: nextMockId(mockOrgLinksState.reportingLines),
      employeeId,
      employeeName: employee.fullName,
      managerId,
      managerName: manager.fullName,
      kind: 'functional',
      startsAt,
      endsAt,
      comment: String(payload.comment || ''),
      createdAt: new Date().toISOString(),
    }
    mockOrgLinksState.reportingLines.push(item)
    return { id: item.id, employeeId, managerId }
  },
  /** Снять линию подчинения → 204. */
  async deleteReportingLine(id) {
    await delay()
    const index = mockOrgLinksState.reportingLines.findIndex((line) => line.id === Number(id))
    if (index < 0) throw mockError('not_found', 'Линия подчинения не найдена', 404)
    mockOrgLinksState.reportingLines.splice(index, 1)
    return null
  },
  /**
   * Замещения: {items}. Параметр employeeId — сотрудник, который в паре
   * замещающим или замещаемым (в ответе это actingEmployeeId и forEmployeeId).
   */
  async acting(params = {}) {
    await delay()
    let items = mockOrgLinksState.acting
    if (params.employeeId) {
      const id = Number(params.employeeId)
      items = items.filter((record) => record.actingEmployeeId === id || record.forEmployeeId === id)
    }
    return {
      items: items.map((record) => ({
        ...record,
        active: isPeriodActive(record.startsAt, record.endsAt),
      })),
    }
  },
  /** Создать замещение: {actingEmployeeId, forEmployeeId, startsAt, endsAt?, comment?} → 201. */
  async createActing(payload = {}) {
    await delay()
    const actingEmployeeId = Number(payload.actingEmployeeId)
    const forEmployeeId = Number(payload.forEmployeeId)
    if (!actingEmployeeId || !forEmployeeId) throw mockError('invalid_request', 'Сотрудник не указан', 400)
    const actingEmployee = mockEmployees.find((e) => e.id === actingEmployeeId)
    const forEmployee = mockEmployees.find((e) => e.id === forEmployeeId)
    if (!actingEmployee || !forEmployee) throw mockError('invalid_request', 'Сотрудник не найден', 400)
    if (actingEmployeeId === forEmployeeId) {
      throw mockError('invalid_request', 'Сотрудник не может замещать самого себя', 400)
    }
    if (!payload.startsAt) throw mockError('invalid_request', 'Дата начала замещения обязательна', 400)
    const startsAt = payload.startsAt
    const endsAt = payload.endsAt || null
    if (!isPeriodValid(startsAt, endsAt)) {
      throw mockError('invalid_request', 'Дата окончания раньше даты начала', 400)
    }
    const overlapping = mockOrgLinksState.acting.find((record) =>
      record.actingEmployeeId === actingEmployeeId
      && record.forEmployeeId === forEmployeeId
      && periodsOverlap(record.startsAt, record.endsAt, startsAt, endsAt))
    if (overlapping) {
      throw mockError('invalid_request', 'Период замещения пересекается с существующим', 409)
    }
    const item = {
      id: nextMockId(mockOrgLinksState.acting),
      actingEmployeeId,
      actingName: actingEmployee.fullName,
      forEmployeeId,
      forName: forEmployee.fullName,
      startsAt,
      endsAt,
      comment: String(payload.comment || ''),
      createdAt: new Date().toISOString(),
    }
    mockOrgLinksState.acting.push(item)
    return { id: item.id, actingEmployeeId, forEmployeeId }
  },
  /** Снять замещение → 204. */
  async deleteActing(id) {
    await delay()
    const index = mockOrgLinksState.acting.findIndex((record) => record.id === Number(id))
    if (index < 0) throw mockError('not_found', 'Замещение не найдено', 404)
    mockOrgLinksState.acting.splice(index, 1)
    return null
  },
  async policies(params = {}) {
    await delay()
    let items = mockPolicies
    if (params.actionStatus) items = items.filter((p) => p.actionStatus === params.actionStatus)
    if (params.docType) items = items.filter((p) => p.docType === params.docType)
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((p) => p.title.toLowerCase().includes(q))
    }
    return paginateMock(items, params)
  },
  async policyFacets() {
    await delay()
    const count = (list, key) => list.reduce((acc, item) => {
      acc[item[key]] = (acc[item[key]] || 0) + 1
      return acc
    }, {})
    const statuses = count(mockPolicies, 'actionStatus')
    const types = count(mockPolicies, 'docType')
    const toList = (obj) => Object.entries(obj)
      .map(([value, n]) => ({ value, count: n }))
      .sort((a, b) => b.count - a.count)
    return { actionStatus: toList(statuses), docType: toList(types) }
  },
  /**
   * Обязанности: фильтр по подразделению понимает идентификатор
   * (departmentId) и название (department — как раньше).
   */
  async duties(params = {}) {
    await delay()
    let items = mockDuties
    const ids = splitMockList(params.departmentIds ?? params.departmentId)
    if (ids.length) items = items.filter((d) => ids.includes(String(d.departmentId)))
    const names = splitMockList(params.departments ?? params.department)
    if (names.length) items = items.filter((d) => names.includes(d.department))
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((d) => d.title.toLowerCase().includes(q))
    }
    return paginateMock(items, params)
  },
  /* Реестры компании (v1.5.0): контрагенты, ПО, инфраструктура, СМИ, стенды. */
  async counterparties(params = {}) {
    await delay()
    let items = matchMock(mockRegistry.counterparties, params.q, ['name', 'contactPerson', 'phone', 'email'])
    // hasContacts=1 — только записи с телефоном или почтой
    if (params.hasContacts) items = items.filter((c) => c.phone || c.email)
    return paginateMock(sortMock(items, params.sort || 'name', params.dir), params)
  },
  async createCounterparty(payload = {}) {
    await delay()
    const item = {
      id: nextMockId(mockRegistry.counterparties),
      sourceId: null,
      createdAt: new Date().toISOString(),
      ...payload,
    }
    mockRegistry.counterparties.unshift(item)
    return { item }
  },
  async updateCounterparty(id, payload = {}) {
    await delay()
    const item = mockRegistry.counterparties.find((c) => c.id === id)
    if (!item) throw mockError('not_found', 'Контрагент не найден')
    Object.assign(item, payload)
    return { item }
  },
  async deleteCounterparty(id) {
    await delay()
    mockRegistry.counterparties = mockRegistry.counterparties.filter((c) => c.id !== id)
    return { ok: true }
  },
  async software(params = {}) {
    await delay()
    const base = matchMock(mockRegistry.software, params.q, ['name', 'category', 'status', 'technology', 'notes', 'title'])
    let items = base
    if (params.category) items = items.filter((s) => s.category === params.category)
    if (params.status) items = items.filter((s) => s.status === params.status)
    const facets = {
      category: facetMock(params.status ? base.filter((s) => s.status === params.status) : base, 'category'),
      status: facetMock(params.category ? base.filter((s) => s.category === params.category) : base, 'status'),
    }
    return { ...paginateMock(sortMock(items, params.sort || 'name', params.dir), params), facets }
  },
  async createSoftware(payload = {}) {
    await delay()
    const item = {
      id: nextMockId(mockRegistry.software),
      sourceId: null,
      createdAt: new Date().toISOString(),
      ...payload,
    }
    mockRegistry.software.unshift(item)
    return { item }
  },
  async updateSoftware(id, payload = {}) {
    await delay()
    const item = mockRegistry.software.find((s) => s.id === id)
    if (!item) throw mockError('not_found', 'Запись ПО не найдена')
    Object.assign(item, payload)
    return { item }
  },
  async deleteSoftware(id) {
    await delay()
    mockRegistry.software = mockRegistry.software.filter((s) => s.id !== id)
    return { ok: true }
  },
  async infrastructure(params = {}) {
    await delay()
    const base = matchMock(mockRegistry.infrastructure, params.q,
      ['internalIp', 'externalIp', 'purpose', 'platform', 'project', 'comment', 'config'])
    let items = base
    if (params.purpose) items = items.filter((i) => i.purpose === params.purpose)
    if (params.platform) items = items.filter((i) => i.platform === params.platform)
    const facets = {
      purpose: facetMock(params.platform ? base.filter((i) => i.platform === params.platform) : base, 'purpose'),
      platform: facetMock(params.purpose ? base.filter((i) => i.purpose === params.purpose) : base, 'platform'),
    }
    return { ...paginateMock(sortMock(items, params.sort || 'internalIp', params.dir), params), facets }
  },
  async createInfrastructure(payload = {}) {
    await delay()
    const item = {
      id: nextMockId(mockRegistry.infrastructure),
      sourceId: null,
      createdAt: new Date().toISOString(),
      ...payload,
    }
    mockRegistry.infrastructure.unshift(item)
    return { item }
  },
  async updateInfrastructure(id, payload = {}) {
    await delay()
    const item = mockRegistry.infrastructure.find((i) => i.id === id)
    if (!item) throw mockError('not_found', 'Сервер не найден')
    Object.assign(item, payload)
    return { item }
  },
  async deleteInfrastructure(id) {
    await delay()
    mockRegistry.infrastructure = mockRegistry.infrastructure.filter((i) => i.id !== id)
    return { ok: true }
  },
  async media(params = {}) {
    await delay()
    let items = matchMock(mockRegistry.media, params.q, ['title', 'source', 'comment'])
    // from/to — даты в формате ISO; граница дня включительная
    if (params.from) items = items.filter((m) => m.publishedAt && m.publishedAt >= params.from)
    if (params.to) items = items.filter((m) => m.publishedAt && m.publishedAt <= `${params.to}T23:59:59`)
    return paginateMock(sortMock(items, params.sort || 'publishedAt', params.dir || 'desc'), params)
  },
  async createMedia(payload = {}) {
    await delay()
    const item = {
      id: nextMockId(mockRegistry.media),
      sourceId: null,
      createdAt: new Date().toISOString(),
      ...payload,
    }
    mockRegistry.media.unshift(item)
    return { item }
  },
  async updateMedia(id, payload = {}) {
    await delay()
    const item = mockRegistry.media.find((m) => m.id === id)
    if (!item) throw mockError('not_found', 'Публикация не найдена')
    Object.assign(item, payload)
    return { item }
  },
  async deleteMedia(id) {
    await delay()
    mockRegistry.media = mockRegistry.media.filter((m) => m.id !== id)
    return { ok: true }
  },
  async stands(params = {}) {
    await delay()
    const base = matchMock(mockRegistry.stands, params.q, ['product', 'status', 'contact'])
    let items = base
    if (params.status) items = items.filter((s) => s.status === params.status)
    const facets = { status: facetMock(base, 'status') }
    return { ...paginateMock(sortMock(items, params.sort || 'product', params.dir), params), facets }
  },
  async createStand(payload = {}) {
    await delay()
    const item = {
      id: nextMockId(mockRegistry.stands),
      sourceId: null,
      createdAt: new Date().toISOString(),
      ...payload,
    }
    mockRegistry.stands.unshift(item)
    return { item }
  },
  async updateStand(id, payload = {}) {
    await delay()
    const item = mockRegistry.stands.find((s) => s.id === id)
    if (!item) throw mockError('not_found', 'Стенд не найден')
    Object.assign(item, payload)
    return { item }
  },
  async deleteStand(id) {
    await delay()
    mockRegistry.stands = mockRegistry.stands.filter((s) => s.id !== id)
    return { ok: true }
  },
  async directories() {
    await delay()
    return {
      ...mockDirectories,
      // Отделы — из рабочей копии структуры: правки из админки видны сразу.
      departments: mockStructureState.departments.map((d) => ({
        id: d.id, name: d.name, description: d.description, parentId: d.parentId ?? null,
        kind: d.kind, sortOrder: d.sortOrder, reportsToNone: !!d.reportsToNone,
        path: mockDepartmentPath(mockStructureState.departments, d),
      })),
    }
  },
  async documents(params = {}) {
    await delay()
    let items = mockDocuments
    if (params.category) items = items.filter((d) => d.category === params.category)
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((d) => d.title.toLowerCase().includes(q))
    }
    return paginateMock(items, params)
  },
  async documentCategories() {
    await delay()
    return { items: [...new Set(mockDocuments.map((d) => d.category).filter(Boolean))] }
  },
  createAnnouncement() {
    return Promise.reject(new Error('В mock-режиме редактирование недоступно'))
  },
  // --- v1.6.0: в mock-режиме операции без эффекта, но с корректным ответом ---
  /** Архив документа — в mock-режиме без изменений. */
  async archiveDocument() {
    await delay()
    return { ok: true }
  },
  /** Возврат из архива — в mock-режиме без изменений. */
  async restoreDocument() {
    await delay()
    return { ok: true }
  },
  /** Отметка прочтения извещения — в mock-режиме без изменений. */
  async markAnnouncementRead() {
    await delay()
    return { ok: true }
  },
  /** Отметка «прочитать все» — в mock-режиме без изменений. */
  async markAllAnnouncementsRead() {
    await delay()
    return { ok: true }
  },
  /** Счётчик непрочитанных извещений — в mock-режиме ноль. */
  async announcementsUnreadCount() {
    await delay()
    return { count: 0 }
  },
  /** Массовая операция реестра — в mock-режиме ничего не меняет. */
  async bulkRegistry() {
    await delay()
    return { updated: 0, deleted: 0 }
  },
  /** Ссылка на выгрузку реестра (в mock-режиме ведёт на тот же адрес API). */
  registryExportUrl: (name, params) => buildCsvUrl(`/${name}/export`, params),
  /** Состояние индекса текста документов — в mock-режиме всё проиндексировано. */
  async documentTextIndex() {
    await delay()
    return { total: mockDocuments.length, indexed: mockDocuments.length, byStatus: { ok: mockDocuments.length } }
  },
  /** Источники синхронизации — в mock-режиме демонстрационный набор. */
  async syncSources() {
    await delay()
    return mockSyncSources()
  },
  /** Журнал запусков — в mock-режиме демонстрационная выборка. */
  async syncRuns(params = {}) {
    await delay()
    return mockSyncRuns(params)
  },
  /** Ручной запуск — в mock-режиме запись в очереди без воркера. */
  async syncRequestRun(source) {
    await delay()
    return mockSyncRequestRun(source)
  },
  /** Один запуск — в mock-режиме запись демо-журнала со списком изменений. */
  async syncRun(id) {
    await delay()
    return mockSyncRun(id)
  },
  /** Конфликты — в mock-режиме демонстрационные расхождения. */
  async syncConflicts(params = {}) {
    await delay()
    return mockSyncConflicts(params)
  },
  /** Разрешение конфликта — в mock-режиме конфликт помечается решённым. */
  async syncResolveConflict(id, choice) {
    await delay()
    return mockSyncResolveConflict(id, choice)
  },
  /** Отчёт сверки списков — в mock-режиме демонстрационный отчёт. */
  async syncReconcile() {
    await delay()
    return mockSyncReconcile()
  },
  /** Печатная форма реестра — в mock-режиме тот же набор, что и в списке. */
  async registryPrint(name, params = {}) {
    await delay()
    const registry = mockRegistry[name] || []
    const ids = params.ids ? String(params.ids).split(',').map(Number) : null
    const items = ids ? registry.filter((item) => ids.includes(item.id)) : registry
    const columns = Object.keys(items[0] || {})
      .filter((key) => key !== 'id')
      .map((key) => ({ header: key, key }))
    return {
      title: name,
      generatedAt: new Date().toISOString(),
      filters: { q: params.q || '' },
      columns,
      rows: items.map((item) => columns.map((column) => item[column.key] ?? '')),
      total: items.length,
    }
  },
  /** «Выдать доступ» без пароля (доменная учётная запись) — в mock-режиме без эффекта. */
  async grantUserAccess() {
    await delay()
    return { ok: true }
  },
  /** Импорт учётных записей из CSV — в mock-режиме отчёт без изменений. */
  async importUsers() {
    await delay()
    return { created: 0, skipped: 0, errors: [] }
  },
  /**
   * Импорт структуры из CSV (mock-режим): данные не меняются, возвращается
   * образец плана — чтобы интерфейс можно было собрать без сервера.
   * Ошибки плана в mock-режиме не воспроизводятся: их проверяет стенд.
   */
  async importStructure(payload = {}) {
    await delay()
    const plan = {
      source: 'csv',
      canApply: true,
      summary: {
        rows: 3, createDepartments: 1, createPositions: 1, createEmployees: 0,
        updateEmployees: 1, unchanged: 2, assignLeads: 1, errors: 0,
      },
      departments: [
        { path: 'ООО «Компания» / Продажи', name: 'Продажи', kind: 'department', sortOrder: 100 },
      ],
      positions: [{ name: 'Начальник отдела' }],
      rows: [
        {
          line: 2, employeeId: 1, name: 'Иванов Иван', email: 'ceo@company.ru',
          externalId: '', login: '', department: 'ООО «Компания»',
          position: 'Генеральный директор', manager: '', managerExplicit: false,
          isHead: true, action: 'unchanged', changes: [], errors: [],
        },
        {
          line: 3, employeeId: 5, name: 'Петрова Анна', email: 'sales@company.ru',
          externalId: '', login: '', department: 'ООО «Компания» / Продажи',
          position: 'Начальник отдела', manager: 'Иванов Иван', managerExplicit: false,
          isHead: true, action: 'update',
          changes: [
            { field: 'department', old: 'Администрация', new: 'ООО «Компания» / Продажи' },
            { field: 'head', old: '', new: 'Петрова Анна' },
          ],
          errors: [],
        },
        {
          line: 4, employeeId: 6, name: 'Сидоров Пётр', email: 'manager@company.ru',
          externalId: '', login: '', department: 'ООО «Компания» / Продажи',
          position: 'Менеджер', manager: 'Петрова Анна', managerExplicit: false,
          isHead: false, action: 'unchanged', changes: [], errors: [],
        },
      ],
      cycles: [],
      errors: [],
    }
    return { applied: !!payload.apply, ...plan }
  },
  /** История изменений сущности — в mock-режиме пустая лента с корректной пагинацией. */
  async entityHistory(_entityType, _entityId, params = {}) {
    await delay()
    const perPage = Number(params.perPage) > 0 ? Number(params.perPage) : 20
    return { items: [], total: 0, page: 1, perPage, pages: 1 }
  },
  /** Ссылка на CSV-выгрузку списка пользователей (те же фильтры, что и в таблице). */
  usersExportUrl: (params) => buildUsersExportUrl(params),
  /** Ссылка на CSV-выгрузку журнала аудита (фильтр по действию). */
  auditExportUrl: (params) => buildAuditExportUrl(params),
  /** Состояние системы — в mock-режиме все проверки успешны. */
  async systemHealth() {
    await delay()
    return {
      status: 'ok',
      version: '1.8.0',
      checks: [
        { name: 'database', ok: true, detail: 'База данных отвечает' },
        { name: 'database_response_time', ok: true, detail: '0 мс (порог 1000 мс)' },
        { name: 'migrations', ok: true, detail: 'Версия схемы: актуальная' },
        { name: 'tables', ok: true, detail: 'Все обязательные таблицы на месте' },
        { name: 'disk_space', ok: true, detail: 'Свободно достаточно (порог 1 ГБ)' },
      ],
    }
  },
  async settingsPublic() {
    await delay()
    return { orgName: 'Компания' }
  },
  async loginHint() {
    return { loginHint: '' }
  },
}

const httpRepo = {
  login: async (login, password) => {
    // Токен нужен до POST: сервер проверяет CSRF и на входе (v1.7.1).
    await refreshCsrf()
    const data = await http.post('/auth/login', { login, password })
    // Вход очищает сессию вместе с токеном — берём новый.
    await refreshCsrf()
    return data
  },
  logout: () => http.post('/auth/logout'),
  me: () => http.get('/auth/me'),
  loginHint: () => http.get('/auth/login-hint'),
  refreshCsrf,
  announcements: (params) => http.get('/announcements', params),
  createAnnouncement: (payload) => http.post('/announcements', payload),
  updateAnnouncement: (id, payload) => http.patch(`/announcements/${id}`, payload),
  deleteAnnouncement: (id) => http.delete(`/announcements/${id}`),
  employees: (params) => http.get('/employees', params),
  employeeDirectory: () => http.get('/employees/directory'),
  employee: (id) => http.get(`/employees/${id}`),
  search: (q) => http.get('/search', { q }),
  createEmployee: (payload) => http.post('/employees', payload),
  updateEmployee: (id, payload) => http.patch(`/employees/${id}`, payload),
  deleteEmployee: (id) => http.delete(`/employees/${id}`),
  dashboard: () => http.get('/dashboard'),
  structure: () => http.get('/structure'),
  structureExportUrl: (params = {}) => buildCsvUrl('/structure/export', params),
  releases: () => http.get('/releases'),
  setupStatus: () => http.get('/setup/status'),
  runSetup: async (payload) => {
    // Мастер первого запуска — тоже изменяющий запрос: токен берём заранее.
    await refreshCsrf()
    return http.post('/setup/wizard', payload)
  },
  policies: (params) => http.get('/policies', params),
  policyFacets: () => http.get('/policies/facets'),
  policy: (id) => http.get(`/policies/${id}`),
  createPolicy: (payload) => http.post('/policies', payload),
  updatePolicy: (id, payload) => http.patch(`/policies/${id}`, payload),
  deletePolicy: (id) => http.delete(`/policies/${id}`),
  duties: (params) => http.get('/duties', params),
  createDuty: (payload) => http.post('/duties', payload),
  updateDuty: (id, payload) => http.patch(`/duties/${id}`, payload),
  deleteDuty: (id) => http.delete(`/duties/${id}`),
  /* Реестры компании (v1.5.0): контрагенты, ПО, инфраструктура, СМИ, стенды. */
  counterparties: (params) => http.get('/counterparties', params),
  createCounterparty: (payload) => http.post('/counterparties', payload),
  updateCounterparty: (id, payload) => http.patch(`/counterparties/${id}`, payload),
  deleteCounterparty: (id) => http.delete(`/counterparties/${id}`),
  software: (params) => http.get('/software', params),
  createSoftware: (payload) => http.post('/software', payload),
  updateSoftware: (id, payload) => http.patch(`/software/${id}`, payload),
  deleteSoftware: (id) => http.delete(`/software/${id}`),
  infrastructure: (params) => http.get('/infrastructure', params),
  createInfrastructure: (payload) => http.post('/infrastructure', payload),
  updateInfrastructure: (id, payload) => http.patch(`/infrastructure/${id}`, payload),
  deleteInfrastructure: (id) => http.delete(`/infrastructure/${id}`),
  media: (params) => http.get('/media', params),
  createMedia: (payload) => http.post('/media', payload),
  updateMedia: (id, payload) => http.patch(`/media/${id}`, payload),
  deleteMedia: (id) => http.delete(`/media/${id}`),
  stands: (params) => http.get('/stands', params),
  createStand: (payload) => http.post('/stands', payload),
  updateStand: (id, payload) => http.patch(`/stands/${id}`, payload),
  deleteStand: (id) => http.delete(`/stands/${id}`),
  directories: () => http.get('/directories'),
  documents: (params) => http.get('/documents', params),
  documentCategories: () => http.get('/documents/categories'),
  updateDocument: (id, payload) => http.patch(`/documents/${id}`, payload),
  deleteDocument: (id) => http.delete(`/documents/${id}`),
  // --- v1.6.0: архив документов, прочтение извещений, массовые операции реестров ---
  /** Документ уходит в архив: скрывается из списка, но не удаляется. */
  archiveDocument: (id) => http.post(`/documents/${id}/archive`),
  /** Возврат документа из архива в основной список. */
  restoreDocument: (id) => http.post(`/documents/${id}/restore`),
  /** Отметка «прочитано» у извещения — для текущего пользователя. */
  markAnnouncementRead: (id) => http.post(`/announcements/${id}/read`),
  /** Отметить прочитанными все извещения сразу. */
  markAllAnnouncementsRead: () => http.post('/announcements/read-all'),
  /** Счётчик непрочитанных извещений: {count}. */
  announcementsUnreadCount: () => http.get('/announcements/unread-count'),
  /** Массовая операция реестра: {ids, action: 'delete' | 'status', value}. */
  bulkRegistry: (name, payload) => http.post(`/${name}/bulk`, payload),
  /** Ссылка на выгрузку реестра: format=csv|xlsx, ids и те же фильтры, что в таблице. */
  registryExportUrl: (name, params) => buildCsvUrl(`/${name}/export`, params),
  /** Состояние индекса текста документов: {total, indexed, byStatus, lastIndexedAt}. */
  documentTextIndex: () => http.get('/documents/text-index'),
  /** Печатная форма реестра: те же фильтры, что в выгрузке, и ids выбранных строк. */
  registryPrint: (name, params) => http.get(`/${name}/print`, params),
  // --- v1.7.0: журнал живой синхронизации (доступ по полномочию integrations.manage) ---
  /** Источники синхронизации и последний запуск по каждому. */
  syncSources: () => http.get('/sync/sources'),
  /** Журнал запусков: {source, status, page, perPage}. */
  syncRuns: (params) => http.get('/sync/runs', params),
  /** Ручной запуск: постановка задания в очередь воркера. */
  syncRequestRun: (source) => http.post('/sync/runs', { source }),
  /** Один запуск со списком изменений. */
  syncRun: (id) => http.get(`/sync/runs/${id}`),
  /** Конфликты: {resolved: '0' | '1' | 'all', source, page, perPage}. */
  syncConflicts: (params) => http.get('/sync/conflicts', params),
  /** Разрешение конфликта: choice = 'source' | 'portal'. */
  syncResolveConflict: (id, choice) => http.post(`/sync/conflicts/${id}/resolve`, { choice }),
  /** Последний отчёт сверки списков источника. */
  syncReconcile: () => http.get('/sync/reconcile'),
  correspondenceRecord: (id) => http.get(`/correspondence/${id}`),
  updateCorrespondence: (id, payload) => http.patch(`/correspondence/${id}`, payload),
  updateCalendarEvent: (id, payload) => http.patch(`/calendar/${id}`, payload),
  settingsPublic: () => http.get('/settings/public'),
  changePassword: (payload) => http.post('/auth/change-password', payload),
  auditEvents: (params) => http.get('/users/audit', params),
  settings: () => http.get('/settings'),
  updateSettings: (patch) => http.patch('/settings', patch),
  users: (params) => http.get('/users', params),
  createUser: (payload) => http.post('/users', payload),
  updateUser: (id, payload) => http.patch(`/users/${id}`, payload),
  resetUserPassword: (id) => http.post(`/users/${id}/reset-password`),
  deleteUser: (id) => http.delete(`/users/${id}`),
  /** «Выдать доступ» без пароля: пользователь входит по доменной учётной записи. */
  grantUserAccess: (id, payload = {}) => http.post(`/users/${id}/grant-access`, payload),
  /** Ссылка на CSV-выгрузку списка пользователей с теми же фильтрами. */
  usersExportUrl: (params) => buildUsersExportUrl(params),
  /** Ссылка на CSV-выгрузку журнала аудита (фильтр по действию). */
  auditExportUrl: (params) => buildAuditExportUrl(params),
  /** Загрузка учётных записей из CSV: {content} или файл. Отчёт {created, skipped, errors}. */
  importUsers: (payload) => http.post('/users/import', payload),
  /**
   * Импорт структуры из CSV в два шага: {content, createMissing, apply}.
   * apply=false — план (счётчики, новые подразделения, строки); apply=true —
   * применение одной транзакцией; при ошибках сервер отвечает 409 с тем же
   * планом в payload.
   */
  importStructure: (payload) => http.post('/structure/import', payload),
  /**
   * Перенос структуры между окружениями в два шага: {content,
   * skipMissingEmployees, replaceLeads, applySettings, apply}. apply=false —
   * план; apply=true — применение одной транзакцией; при ошибках сервер
   * отвечает 409 с тем же планом в payload.
   */
  importStructureTransfer: (payload) => http.post('/structure/transfer/import', payload),
  /** Ссылка на выгрузку файла переноса структуры (podelu.org-structure). */
  structureTransferExportUrl: () => buildCsvUrl('/structure/transfer/export'),
  /**
   * Перенос сотрудников между окружениями в два шага: {content, decisions,
   * overwritePortalEdits, apply}. apply=false — план; apply=true — применение
   * одной транзакцией; при ошибках сервер отвечает 409 с тем же планом в
   * payload.
   */
  importEmployeesTransfer: (payload) => http.post('/employees/transfer/import', payload),
  /**
   * Тот же перенос файлом: JSON, CSV или ZIP-архив с фотографиями. Решения
   * передаются полем `decisions` строкой JSON.
   */
  importEmployeesTransferFile: (file, options = {}) => {
    const form = new FormData()
    form.append('file', file)
    form.append('apply', options.apply ? 'true' : 'false')
    form.append('overwritePortalEdits', options.overwritePortalEdits ? 'true' : 'false')
    if (options.decisions && Object.keys(options.decisions).length) {
      form.append('decisions', JSON.stringify(options.decisions))
    }
    return http.postForm('/employees/transfer/import', form)
  },
  /** Ссылка на выгрузку сотрудников: json, csv или zip с фотографиями. */
  employeesTransferExportUrl: (format = 'json') => buildCsvUrl('/employees/transfer/export', { format }),
  /** Состояние системы: проверки базы данных, миграций, таблиц и диска. */
  systemHealth: () => http.get('/system/health'),
  /** История изменений сущности: {items, total, page, perPage, pages}. */
  entityHistory: (entityType, entityId, params) => http.get(`/history/entity/${entityType}/${entityId}`, params),
  createDepartment: (payload) => http.post('/departments', payload),
  updateDepartment: (id, payload) => http.patch(`/departments/${id}`, payload),
  deleteDepartment: (id) => http.delete(`/departments/${id}`),
  // --- v1.8.0: назначения руководителей отдела ---
  /** Назначения руководителей отдела: [{id, employeeId, fullName, position, isPrimary, createdAt}]. */
  departmentLeads: (deptId) => http.get(`/departments/${deptId}/leads`),
  /** Назначить руководителя: {employeeId, isPrimary} → 201. */
  assignDepartmentLead: (deptId, payload) => http.post(`/departments/${deptId}/leads`, payload),
  /** Снять назначение руководителя → 204. */
  removeDepartmentLead: (deptId, employeeId) => http.delete(`/departments/${deptId}/leads/${employeeId}`),
  createPosition: (payload) => http.post('/positions', payload),
  deletePosition: (id) => http.delete(`/positions/${id}`),
  // --- Функциональное подчинение и замещения ---
  /** Линии подчинения: {items}; параметр employeeId — подчинённый. */
  reportingLines: (params) => http.get('/reporting-lines', params),
  /** Создать линию подчинения: {employeeId, managerId, startsAt?, endsAt?, comment?} → 201. */
  createReportingLine: (payload) => http.post('/reporting-lines', payload),
  /** Снять линию подчинения → 204. */
  deleteReportingLine: (id) => http.delete(`/reporting-lines/${id}`),
  /** Замещения: {items}; параметр employeeId — участник пары. */
  acting: (params) => http.get('/acting', params),
  /** Создать замещение: {actingEmployeeId, forEmployeeId, startsAt, endsAt?, comment?} → 201. */
  createActing: (payload) => http.post('/acting', payload),
  /** Снять замещение → 204. */
  deleteActing: (id) => http.delete(`/acting/${id}`),
  correspondence: (params) => http.get('/correspondence', params),
  nextCorrespondenceNumber: (direction) => http.get('/correspondence/next-number', { direction }),
  uploadCorrespondenceAttachment: (id, fd) => http.postForm(`/correspondence/${id}/attachments`, fd),
  deleteCorrespondenceAttachment: (fileId) => http.delete(`/correspondence/attachments/${fileId}`),
  createCorrespondence: (payload) => http.post('/correspondence', payload),
  deleteCorrespondence: (id) => http.delete(`/correspondence/${id}`),
  calendarEvents: (month) => http.get('/calendar', { month }),
  createCalendarEvent: (payload) => http.post('/calendar', payload),
  deleteCalendarEvent: (id) => http.delete(`/calendar/${id}`),
  notifications: (params) => http.get('/notifications', params),
  markNotificationRead: (id) => http.patch(`/notifications/${id}`),
  markAllNotificationsRead: () => http.post('/notifications/mark-all-read'),
  notificationSettings: () => http.get('/notifications/settings'),
  updateNotificationSettings: (payload) => http.put('/notifications/settings', payload),
  products: () => http.get('/integrations/products'),
  createProduct: (payload) => http.post('/integrations/products', payload),
  updateProduct: (id, payload) => http.patch(`/integrations/products/${id}`, payload),
  deleteProduct: (id) => http.delete(`/integrations/products/${id}`),
  integrationKeys: () => http.get('/integrations/keys'),
  createIntegrationKey: (payload) => http.post('/integrations/keys', payload),
  revokeIntegrationKey: (id) => http.post(`/integrations/keys/${id}/revoke`),
  reissueIntegrationKey: (id) => http.post(`/integrations/keys/${id}/reissue`),
}

export const repo = MODE === 'mock' ? mockRepo : httpRepo
export const API_MODE = MODE
// mock-репозиторий доступен и вне mock-режима — чтобы его проверять тестами
export { mockRepo }
