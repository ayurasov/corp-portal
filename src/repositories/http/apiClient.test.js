/**
 * HTTP-клиент: поведение CSRF (v1.7.1).
 *
 * Сервер с v1.7.1 проверяет токен по-настоящему, поэтому клиент обязан:
 * отправлять X-CSRF-Token в изменяющих запросах, не отправлять его в GET и
 * один раз обновлять токен с повтором запроса, если сервер ответил csrf_error.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { http, setCsrfToken } from './apiClient'

/** Ответ как у fetch: json() и код статуса. */
function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json' },
    json: async () => body,
  }
}

const csrfError = () => jsonResponse(400, { error: 'csrf_error', message: 'Недействительный CSRF-токен' })
const tokenResponse = (token) => jsonResponse(200, { csrfToken: token })

describe('HTTP-клиент: CSRF', () => {
  beforeEach(() => {
    // Клиент собирает URL от окна страницы — в node-окружении vitest его нет.
    globalThis.window = {
      location: { origin: 'http://localhost', pathname: '/duties', assign: vi.fn() },
    }
    setCsrfToken(null)
  })

  afterEach(() => {
    vi.restoreAllMocks()
    delete globalThis.fetch
  })

  it('отправляет X-CSRF-Token в изменяющих запросах', async () => {
    const fetchMock = vi.fn(async () => jsonResponse(200, { ok: true }))
    globalThis.fetch = fetchMock
    setCsrfToken('токен-1')

    await http.post('/duties', { title: 'Поручение' })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers['X-CSRF-Token']).toBe('токен-1')
  })

  it('не отправляет токен в GET', async () => {
    const fetchMock = vi.fn(async () => jsonResponse(200, { items: [] }))
    globalThis.fetch = fetchMock
    setCsrfToken('токен-1')

    await http.get('/duties')

    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers['X-CSRF-Token']).toBeUndefined()
  })

  it('обновляет токен и повторяет запрос при csrf_error', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(csrfError())
      .mockResolvedValueOnce(tokenResponse('свежий'))
      .mockResolvedValueOnce(jsonResponse(201, { id: 7 }))
    globalThis.fetch = fetchMock
    setCsrfToken('старый')

    const data = await http.post('/duties', { title: 'Поручение' })

    expect(data).toEqual({ id: 7 })
    expect(fetchMock).toHaveBeenCalledTimes(3)
    expect(String(fetchMock.mock.calls[1][0])).toContain('/api/auth/csrf')
    expect(fetchMock.mock.calls[2][1].headers['X-CSRF-Token']).toBe('свежий')
  })

  it('повторяет запрос не больше одного раза', async () => {
    const fetchMock = vi.fn(async (url) => (String(url).includes('/auth/csrf')
      ? tokenResponse('свежий')
      : csrfError()))
    globalThis.fetch = fetchMock

    await expect(http.post('/duties', {})).rejects.toThrow('Недействительный CSRF-токен')
    // исходный запрос + получение токена + один повтор
    expect(fetchMock).toHaveBeenCalledTimes(3)
  })

  it('не повторяет запрос, если токен получить не удалось', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(csrfError())
      .mockResolvedValueOnce(jsonResponse(500, { error: 'internal' }))
    globalThis.fetch = fetchMock

    await expect(http.post('/duties', {})).rejects.toThrow('Недействительный CSRF-токен')
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('повторяет загрузку файла со свежим токеном', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(csrfError())
      .mockResolvedValueOnce(tokenResponse('свежий'))
      .mockResolvedValueOnce(jsonResponse(201, { id: 3 }))
    globalThis.fetch = fetchMock
    setCsrfToken('старый')

    const data = await http.postForm('/documents', new FormData())

    expect(data).toEqual({ id: 3 })
    expect(fetchMock.mock.calls[2][1].headers['X-CSRF-Token']).toBe('свежий')
  })
})
