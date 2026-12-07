/**
 * Переключатель режима доступа к данным — как в todo-planner:
 *   VITE_API_MODE=mock — автономная UI-разработка без backend;
 *   VITE_API_MODE=http (по умолчанию) — Flask backend.
 */

import { http, setCsrfToken } from './http/apiClient'
import { buildApiUrl, resolveApiBaseUrl } from '../config/apiBaseUrl'
import {
  mockAnnouncements, mockDirectories, mockDocuments, mockDuties, mockEmployees, mockPolicies, mockUser,
} from './mock/mockData'

const MODE = import.meta.env.VITE_API_MODE || 'http'

/** Обновить CSRF-токен после входа (передаётся в X-CSRF-Token). */
async function refreshCsrf() {
  try {
    const data = await http.get('/auth/csrf')
    if (data?.csrfToken) setCsrfToken(data.csrfToken)
  } catch {
    /* не критично для GET-запросов */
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
    return { items: [], positions: 0 }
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
  async employees(params = {}) {
    await delay()
    let items = mockEmployees
    if (params.department) items = items.filter((e) => e.department === params.department)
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
  async duties(params = {}) {
    await delay()
    let items = mockDuties
    if (params.department) items = items.filter((d) => d.department === params.department)
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((d) => d.title.toLowerCase().includes(q))
    }
    return paginateMock(items, params)
  },
  async directories() {
    await delay()
    return mockDirectories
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
    const data = await http.post('/auth/login', { login, password })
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
  releases: () => http.get('/releases'),
  setupStatus: () => http.get('/setup/status'),
  runSetup: (payload) => http.post('/setup/wizard', payload),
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
  directories: () => http.get('/directories'),
  documents: (params) => http.get('/documents', params),
  documentCategories: () => http.get('/documents/categories'),
  updateDocument: (id, payload) => http.patch(`/documents/${id}`, payload),
  deleteDocument: (id) => http.delete(`/documents/${id}`),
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
  /** История изменений сущности: {items, total, page, perPage, pages}. */
  entityHistory: (entityType, entityId, params) => http.get(`/history/entity/${entityType}/${entityId}`, params),
  createDepartment: (payload) => http.post('/departments', payload),
  updateDepartment: (id, payload) => http.patch(`/departments/${id}`, payload),
  deleteDepartment: (id) => http.delete(`/departments/${id}`),
  createPosition: (payload) => http.post('/positions', payload),
  deletePosition: (id) => http.delete(`/positions/${id}`),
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
