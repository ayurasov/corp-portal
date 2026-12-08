/**
 * Пользовательские настройки портала: тема, плотность таблиц, размер страницы,
 * видимость колонок каталога сотрудников и свёрнутое меню.
 *
 * Источник истины — сервер (/api/preferences): настройки следуют за пользователем
 * и переносятся между устройствами. Локальный кэш (localStorage) нужен, чтобы
 * настройки применялись мгновенно (без мигания до ответа сервера) и оставались
 * доступны, если сервер недоступен — тогда портал работает на кэше или на
 * значениях по умолчанию.
 */
import { defineStore } from 'pinia'

import { API_MODE } from '../repositories'
import { http } from '../repositories/http/apiClient'
import { useAuthStore } from './authStore'
import { useToastStore } from './toastStore'

/** Ключ локального кэша настроек. */
const CACHE_KEY = 'cp.preferences'

/** Допустимые значения настроек. */
export const THEME_VALUES = ['light', 'dark', 'system']
export const DENSITY_VALUES = ['normal', 'compact']
export const PER_PAGE_VALUES = [25, 50, 100, 200]
/** Представления структуры компании (релиз 1.8.0, порция 4). */
export const STRUCTURE_VIEW_VALUES = ['tree', 'chart', 'people', 'table']
/** Ориентация оргсхемы. */
export const STRUCTURE_ORIENTATION_VALUES = ['vertical', 'horizontal']

/** Колонки каталога сотрудников по умолчанию (совпадают с представлением). */
export const DEFAULT_EMPLOYEE_COLUMNS = [
  { key: 'position', visible: true },
  { key: 'department', visible: true },
  { key: 'manager', visible: true },
  { key: 'phoneExt', visible: true },
  { key: 'email', visible: true },
  { key: 'workFormat', visible: true },
  { key: 'location', visible: true },
]

/** Значения по умолчанию — как в портале до перехода на хранение настроек на сервере. */
export const DEFAULT_PREFERENCES = {
  theme: 'light',
  density: 'normal',
  perPage: 50,
  employeesColumns: DEFAULT_EMPLOYEE_COLUMNS,
  sidebarCollapsed: false,
  // выбранное представление структуры и ориентация оргсхемы — за пользователем
  structureView: 'tree',
  structureOrientation: 'vertical',
}

/** Счётчик изменений по ключу: нужен, чтобы откатить только «свежее» значение. */
const revisions = new Map()

function bumpRevision(key) {
  const next = (revisions.get(key) || 0) + 1
  revisions.set(key, next)
  return next
}

/**
 * Приводит настройки к допустимому виду: неизвестные и «битые» значения
 * заменяются значениями по умолчанию, лишние ключи отбрасываются.
 */
export function normalizePreferences(raw) {
  const prefs = {
    ...DEFAULT_PREFERENCES,
    employeesColumns: DEFAULT_EMPLOYEE_COLUMNS.map((column) => ({ ...column })),
  }
  if (!raw || typeof raw !== 'object') return prefs
  if (THEME_VALUES.includes(raw.theme)) prefs.theme = raw.theme
  if (DENSITY_VALUES.includes(raw.density)) prefs.density = raw.density
  const perPage = Number(raw.perPage)
  if (PER_PAGE_VALUES.includes(perPage)) prefs.perPage = perPage
  if (typeof raw.sidebarCollapsed === 'boolean') prefs.sidebarCollapsed = raw.sidebarCollapsed
  if (STRUCTURE_VIEW_VALUES.includes(raw.structureView)) prefs.structureView = raw.structureView
  if (STRUCTURE_ORIENTATION_VALUES.includes(raw.structureOrientation)) {
    prefs.structureOrientation = raw.structureOrientation
  }
  if (Array.isArray(raw.employeesColumns)) {
    const columns = raw.employeesColumns
      .filter((column) => column && typeof column.key === 'string' && column.key)
      .map((column) => ({ key: column.key, visible: column.visible !== false }))
    if (columns.length) prefs.employeesColumns = columns
  }
  return prefs
}

/**
 * Приводит значение настройки к допустимому виду: числа — к числам,
 * строки — к одному из допустимых вариантов. Неверное значение не должно
 * попасть ни в кэш, ни в запрос на сервер.
 */
export function coercePreference(key, value) {
  if (key === 'theme') return THEME_VALUES.includes(value) ? value : DEFAULT_PREFERENCES.theme
  if (key === 'density') return DENSITY_VALUES.includes(value) ? value : DEFAULT_PREFERENCES.density
  if (key === 'perPage') {
    const num = Number(value)
    return PER_PAGE_VALUES.includes(num) ? num : DEFAULT_PREFERENCES.perPage
  }
  if (key === 'sidebarCollapsed') return Boolean(value)
  if (key === 'structureView') {
    return STRUCTURE_VIEW_VALUES.includes(value) ? value : DEFAULT_PREFERENCES.structureView
  }
  if (key === 'structureOrientation') {
    return STRUCTURE_ORIENTATION_VALUES.includes(value)
      ? value
      : DEFAULT_PREFERENCES.structureOrientation
  }
  if (key === 'employeesColumns') return normalizePreferences({ employeesColumns: value }).employeesColumns
  return value
}

/** Кэш настроек этого браузера. */
function readCache() {
  try {
    const raw = localStorage.getItem(CACHE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    return parsed && typeof parsed === 'object' ? parsed : null
  } catch {
    return null
  }
}

/**
 * Старые настройки, разбросанные по localStorage (до перехода на сервер):
 * переносим их в кэш, чтобы выбор пользователя не потерялся.
 */
function readLegacy() {
  const legacy = {}
  const theme = localStorage.getItem('cp.theme')
  if (theme === 'dark' || theme === 'light') legacy.theme = theme
  const density = localStorage.getItem('cp.employeesDensity')
  if (DENSITY_VALUES.includes(density)) legacy.density = density
  if (localStorage.getItem('cp.sidebarCollapsed') === '1') legacy.sidebarCollapsed = true
  try {
    const columns = JSON.parse(localStorage.getItem('cp.employeesColumns') || 'null')
    if (Array.isArray(columns)) {
      legacy.employeesColumns = columns
        .filter((column) => column && typeof column.key === 'string' && column.key)
        .map((column) => ({ key: column.key, visible: column.visible !== false }))
    }
  } catch {
    /* повреждённый JSON игнорируем */
  }
  return legacy
}

export const usePreferencesStore = defineStore('preferences', {
  state: () => ({
    // Значения по умолчанию → кэш браузера → старые ключи localStorage
    ...normalizePreferences(readCache() ?? readLegacy()),
    loaded: false,
    loading: false,
    pending: 0,
    error: '',        // ошибка сохранения
    loadError: '',    // ошибка загрузки (работаем на кэше)
    lastSavedAt: 0,
  }),
  getters: {
    /** Идёт ли сохранение — для индикатора «Сохранение…». */
    saving: (state) => state.pending > 0,
    /** Размеры страницы, доступные в настройках. */
    perPageOptions: () => PER_PAGE_VALUES,
  },
  actions: {
    /**
     * Загрузка настроек с сервера. Ошибка сети не ломает приложение:
     * остаются кэш или значения по умолчанию, а в loadError — понятное сообщение.
     */
    async load() {
      if (this.loading) return
      this.loading = true
      try {
        // Настройки из ответа /api/auth/me применяем сразу — до ответа
        // отдельного запроса, чтобы интерфейс сразу соответствовал профилю.
        const auth = useAuthStore()
        const fromAuth = auth.user?.preferences
        if (fromAuth && typeof fromAuth === 'object') {
          this._apply(fromAuth)
          this._writeCache()
        }
        if (API_MODE === 'mock') {
          this.loaded = true
          return
        }
        const data = await http.get('/preferences')
        const server = data?.preferences
        if (server && typeof server === 'object') {
          // Сервер — источник истины: сохраняем слитый результат.
          this._apply(server)
          this._writeCache()
          this.loadError = ''
        }
        this.loaded = true
      } catch {
        // Сервер недоступен — портал работает на кэше (или значениях по умолчанию).
        this.loadError = 'Не удалось загрузить настройки с сервера — используются сохранённые значения'
        this.loaded = true
      } finally {
        this.loading = false
      }
    },

    /**
     * Изменение одной настройки: применяем мгновенно, сохраняем в кэш и
     * отправляем на сервер. При ошибке сети возвращаем прежнее значение.
     */
    set(key, value) {
      if (!Object.prototype.hasOwnProperty.call(DEFAULT_PREFERENCES, key)) {
        return Promise.resolve(false)
      }
      const next = coercePreference(key, value)
      const previous = this[key]
      if (previous === next) return Promise.resolve(true)
      this[key] = next
      this._writeCache()
      const revision = bumpRevision(key)
      return this._persist({ [key]: next }, () => {
        // Откат только если значение не менялось, пока шёл запрос к серверу.
        if (revisions.get(key) !== revision) return
        this[key] = previous
        this._writeCache()
      })
    },

    /** Изменение нескольких настроек одним запросом. */
    setMany(patch) {
      const previous = {}
      const payload = {}
      for (const [key, value] of Object.entries(patch || {})) {
        if (!Object.prototype.hasOwnProperty.call(DEFAULT_PREFERENCES, key)) continue
        const next = coercePreference(key, value)
        previous[key] = this[key]
        payload[key] = next
        this[key] = next
      }
      if (!Object.keys(payload).length) return Promise.resolve(true)
      this._writeCache()
      const marks = Object.fromEntries(Object.keys(payload).map((key) => [key, bumpRevision(key)]))
      return this._persist(payload, () => {
        for (const [key, value] of Object.entries(previous)) {
          if (revisions.get(key) !== marks[key]) continue
          this[key] = value
        }
        this._writeCache()
      })
    },

    /** Сброс всех настроек к значениям по умолчанию. */
    reset() {
      const values = normalizePreferences(DEFAULT_PREFERENCES)
      const patch = {}
      for (const key of Object.keys(DEFAULT_PREFERENCES)) {
        if (key === 'employeesColumns') patch[key] = values[key]
        else if (this[key] !== values[key]) patch[key] = values[key]
      }
      return this.setMany(patch)
    },

    /** Текущие значения настроек (без служебных полей состояния). */
    _current() {
      return {
        theme: this.theme,
        density: this.density,
        perPage: this.perPage,
        employeesColumns: this.employeesColumns,
        sidebarCollapsed: this.sidebarCollapsed,
        structureView: this.structureView,
        structureOrientation: this.structureOrientation,
      }
    },

    /**
     * Применяет настройки к состоянию. Значения из ответа сервера имеют
     * приоритет, отсутствующие ключи сохраняют текущие значения — так
     * частичный ответ не сбрасывает остальные настройки.
     */
    _apply(raw) {
      const values = normalizePreferences({ ...this._current(), ...(raw || {}) })
      this.theme = values.theme
      this.density = values.density
      this.perPage = values.perPage
      this.employeesColumns = values.employeesColumns
      this.sidebarCollapsed = values.sidebarCollapsed
      this.structureView = values.structureView
      this.structureOrientation = values.structureOrientation
    },

    /** Сохраняет настройки в локальный кэш (мгновенное применение). */
    _writeCache() {
      try {
        localStorage.setItem(CACHE_KEY, JSON.stringify({
          theme: this.theme,
          density: this.density,
          perPage: this.perPage,
          employeesColumns: this.employeesColumns,
          sidebarCollapsed: this.sidebarCollapsed,
          structureView: this.structureView,
          structureOrientation: this.structureOrientation,
        }))
      } catch {
        /* приватный режим браузера: кэш не обязателен */
      }
    },

    /**
     * Отправляет изменения на сервер (PATCH /api/preferences — слияние с
     * существующими настройками). При ошибке откатываем значение и сообщаем.
     */
    async _persist(patch, rollback) {
      this.pending += 1
      this.error = ''
      try {
        if (API_MODE !== 'mock') {
          const data = await http.patch('/preferences', { preferences: patch })
          const server = data?.preferences
          if (server && typeof server === 'object') {
            this._apply(server)
            this._writeCache()
          }
        }
        this.lastSavedAt = Date.now()
        return true
      } catch (err) {
        if (typeof rollback === 'function') rollback()
        this.error = err?.payload?.message || 'Не удалось сохранить настройки — проверьте соединение с сервером'
        useToastStore().push(this.error, 'error')
        return false
      } finally {
        this.pending -= 1
      }
    },
  },
})
