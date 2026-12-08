/**
 * Единый HTTP-клиент corp-portal (паттерн todo-planner):
 * сессионные cookie (credentials: include), CSRF-заголовок X-CSRF-Token,
 * единая обработка 401/403 с форматом {"error": code, "message": text}.
 *
 * С v1.7.1 сервер проверяет CSRF по-настоящему: токен берётся до первого
 * изменяющего запроса, а при ответе csrf_error запрос повторяется один раз
 * со свежим токеном — введённая пользователем форма не теряется.
 */

import { buildApiUrl, resolveApiBaseUrl } from '../../config/apiBaseUrl'

const BASE_URL = resolveApiBaseUrl()

export class ApiError extends Error {
  constructor(message, status, payload) {
    super(message)
    this.status = status
    this.payload = payload
  }
}

export class AuthRequiredError extends ApiError {}
export class PermissionDeniedError extends ApiError {}

let csrfToken = null

export function setCsrfToken(token) {
  csrfToken = token
}

export function getCsrfToken() {
  return csrfToken
}

async function safeJson(res) {
  try {
    return await res.json()
  } catch {
    return null
  }
}

/**
 * Свежий CSRF-токен. Сырой fetch, а не http.get: иначе повтор при csrf_error
 * зациклился бы сам на себя.
 */
export async function refreshCsrfToken() {
  try {
    const url = new URL(buildApiUrl(BASE_URL, '/auth/csrf'), window.location.origin)
    const res = await fetch(url.toString(), { credentials: 'include' })
    if (!res.ok) return null
    const data = await safeJson(res)
    if (data?.csrfToken) {
      setCsrfToken(data.csrfToken)
      return data.csrfToken
    }
  } catch {
    /* сеть недоступна — вернём null, запрос получит понятную ошибку */
  }
  return null
}

/** Токен протух (сессия пересоздана, долгое бездействие) — обновить и повторить один раз. */
function isStaleCsrf(res, payload, method, retried) {
  return !retried && method !== 'GET' && res.status === 400 && payload?.error === 'csrf_error'
}

async function request(path, { method = 'GET', body, params, retried = false } = {}) {
  const url = new URL(buildApiUrl(BASE_URL, path), window.location.origin)
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null) url.searchParams.set(k, v)
    })
  }
  const headers = { 'Content-Type': 'application/json' }
  if (csrfToken && method !== 'GET') headers['X-CSRF-Token'] = csrfToken

  const res = await fetch(url.toString(), {
    method,
    headers,
    credentials: 'include',
    body: body ? JSON.stringify(body) : undefined,
  })

  const payload = await safeJson(res)
  if (isStaleCsrf(res, payload, method, retried) && await refreshCsrfToken()) {
    return request(path, { method, body, params, retried: true })
  }
  if (res.status === 401) {
    if (!path.startsWith('/auth/') && !window.location.pathname.startsWith('/login')) {
      window.location.assign('/login?session=expired')
    }
    throw new AuthRequiredError('Требуется авторизация', 401, payload)
  }
  if (res.status === 403) {
    throw new PermissionDeniedError('Недостаточно прав для этого действия', 403, payload)
  }
  if (!res.ok) {
    throw new ApiError(payload?.message || `HTTP ${res.status}`, res.status, payload)
  }
  if (res.status === 204) return null
  return payload
}

export const http = {
  get: (path, params) => request(path, { params }),
  post: (path, body) => request(path, { method: 'POST', body }),
  patch: (path, body) => request(path, { method: 'PATCH', body }),
  put: (path, body) => request(path, { method: 'PUT', body }),
  delete: (path) => request(path, { method: 'DELETE' }),
  postForm: (path, formData) => postForm(path, formData),
}

/** Multipart-загрузка файлов (Content-Type задаёт браузер). */
async function postForm(path, formData, retried = false) {
  const url = new URL(buildApiUrl(BASE_URL, path), window.location.origin)
  const headers = {}
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken
  const res = await fetch(url.toString(), {
    method: 'POST',
    headers,
    credentials: 'include',
    body: formData,
  })
  const payload = await safeJson(res)
  if (isStaleCsrf(res, payload, 'POST', retried) && await refreshCsrfToken()) {
    return postForm(path, formData, true)
  }
  if (!res.ok) {
    throw new ApiError(payload?.message || `HTTP ${res.status}`, res.status, payload)
  }
  return payload
}
