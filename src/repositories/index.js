/**
 * Переключатель режима доступа к данным — как в todo-planner:
 *   VITE_API_MODE=mock — автономная UI-разработка без backend;
 *   VITE_API_MODE=http (по умолчанию) — Flask backend.
 */

import { http } from './http/apiClient'
import {
  mockAnnouncements, mockDirectories, mockDuties, mockEmployees, mockPolicies, mockUser,
} from './mock/mockData'

const MODE = import.meta.env.VITE_API_MODE || 'http'

const delay = (ms = 120) => new Promise((resolve) => setTimeout(resolve, ms))

const mockRepo = {
  async login() {
    await delay()
    return { user: mockUser }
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
  async employees(params = {}) {
    await delay()
    let items = mockEmployees
    if (params.department) items = items.filter((e) => e.department === params.department)
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((e) => e.fullName.toLowerCase().includes(q))
    }
    return { items }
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
    return { items }
  },
  async duties(params = {}) {
    await delay()
    let items = mockDuties
    if (params.department) items = items.filter((d) => d.department === params.department)
    if (params.q) {
      const q = params.q.toLowerCase()
      items = items.filter((d) => d.title.toLowerCase().includes(q))
    }
    return { items }
  },
  async directories() {
    await delay()
    return mockDirectories
  },
}

const httpRepo = {
  login: (login, password) => http.post('/auth/login', { login, password }),
  logout: () => http.post('/auth/logout'),
  me: () => http.get('/auth/me'),
  announcements: (params) => http.get('/announcements', params),
  employees: (params) => http.get('/employees', params),
  policies: (params) => http.get('/policies', params),
  duties: (params) => http.get('/duties', params),
  directories: () => http.get('/directories'),
}

export const repo = MODE === 'mock' ? mockRepo : httpRepo
export const API_MODE = MODE
