// Проверка возможностей v1.7.1: CSRF по-настоящему и гигиена интеграций.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v171.mjs
//
// Скрипт обращается к стенду по HTTP. Данные портала не портит: созданное
// извещение удаляется, выпущенный ключ отзывается (отзыв и проверяется).
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'

const BASE = process.env.CP_BASE || 'http://192.168.2.129:4090'
const browser = await chromium.launch({
  executablePath: '/home/ayurasov/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome',
  args: ['--no-sandbox'],
})

let passed = 0
let failed = 0
const ok = (m) => { passed++; console.log(`  ✓ ${m}`) }
const fail = (m) => { failed++; console.log(`  ✗ ${m}`) }

async function login(page, user = 'admin', password = 'admin123') {
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  if (await page.locator('#login').count()) {
    await page.fill('#login', user)
    await page.fill('#password', password)
    await page.click('button[type="submit"]')
  }
  await page.waitForSelector('.sidebar', { timeout: 15000 })
}

/** Запрос без CSRF-токена — так выглядел бы запрос с чужого сайта. */
const rawApi = (page, path, options = {}) => page.evaluate(async ({ path, options }) => {
  const headers = {}
  if (options.body) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api${path}`, {
    credentials: 'include',
    headers,
    method: options.method || 'GET',
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  const text = await res.text()
  let data = null
  try { data = JSON.parse(text) } catch { data = text }
  return { status: res.status, cache: res.headers.get('cache-control') || '', data }
}, { path, options })

/** Запрос с CSRF-токеном — так работает фронтенд. */
const api = (page, path, options = {}) => page.evaluate(async ({ path, options }) => {
  const method = options.method || 'GET'
  const headers = {}
  if (options.body) headers['Content-Type'] = 'application/json'
  if (method !== 'GET') {
    const tokenRes = await fetch('/api/auth/csrf', { credentials: 'include' })
    const tokenData = await tokenRes.json().catch(() => null)
    if (tokenData?.csrfToken) headers['X-CSRF-Token'] = tokenData.csrfToken
  }
  if (options.bearer) headers.Authorization = `Bearer ${options.bearer}`
  const res = await fetch(`/api${path}`, {
    credentials: 'include',
    headers,
    method,
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  const text = await res.text()
  let data = null
  try { data = JSON.parse(text) } catch { data = text }
  return { status: res.status, cache: res.headers.get('cache-control') || '', data }
}, { path, options })

const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  // 400/401/403 в консоли дают намеренные проверки отказа — их не считаем.
  const expected = ['favicon', '401', '403', '400', '404']
  if (m.type() === 'error' && !expected.some((part) => at.includes(part) || m.text().includes(part))) {
    errors.push(`console: ${m.text()}`)
  }
})
await login(page)

// --- CSRF: изменяющие запросы без токена отклоняются ---
const noToken = await rawApi(page, '/announcements', {
  method: 'POST',
  body: { title: 'Проверка v1.7.1', body: 'без токена' },
})
noToken.status === 400 && noToken.data?.error === 'csrf_error'
  ? ok('CSRF: создание извещения без токена отклонено (400 csrf_error)')
  : fail(`CSRF: без токена вернулось ${noToken.status} — ${JSON.stringify(noToken.data)?.slice(0, 160)}`)

const noTokenKeys = await rawApi(page, '/integrations/keys', {
  method: 'POST',
  body: { name: 'Проверка v1.7.1', app: 'todo-planner', scopes: ['org.read'] },
})
noTokenKeys.status === 400 && noTokenKeys.data?.error === 'csrf_error'
  ? ok('CSRF: выпуск ключа без токена отклонён (400 csrf_error)')
  : fail(`CSRF: выпуск ключа без токена вернул ${noTokenKeys.status}`)

const withToken = await api(page, '/announcements', {
  method: 'POST',
  body: { title: 'Проверка v1.7.1', body: 'с токеном' },
})
if (withToken.status === 201 && withToken.data?.id) {
  ok('CSRF: с токеном извещение создано')
  const removed = await api(page, `/announcements/${withToken.data.id}`, { method: 'DELETE' })
  removed.status === 204 || removed.status === 200
    ? ok('CSRF: удаление с токеном отработало')
    : fail(`CSRF: удаление вернуло ${removed.status}`)
} else {
  fail(`CSRF: с токеном вернулось ${withToken.status} — ${JSON.stringify(withToken.data)?.slice(0, 160)}`)
}

const getWithoutToken = await rawApi(page, '/system/health')
getWithoutToken.status === 200
  ? ok('CSRF: GET без токена проходит')
  : fail(`CSRF: GET без токена вернул ${getWithoutToken.status}`)

// --- Вход тоже защищён CSRF ---
const anon = await browser.newContext()
const anonPage = await anon.newPage()
await anonPage.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
const anonNoToken = await rawApi(anonPage, '/auth/login', {
  method: 'POST',
  body: { login: 'admin', password: 'admin123' },
})
anonNoToken.status === 400 && anonNoToken.data?.error === 'csrf_error'
  ? ok('CSRF: вход без токена отклонён (400 csrf_error)')
  : fail(`CSRF: вход без токена вернул ${anonNoToken.status}`)
const anonWithToken = await api(anonPage, '/auth/login', {
  method: 'POST',
  body: { login: 'admin', password: 'admin123' },
})
anonWithToken.status === 200
  ? ok('CSRF: вход с токеном, полученным до входа, проходит')
  : fail(`CSRF: вход с токеном вернул ${anonWithToken.status} — ${JSON.stringify(anonWithToken.data)?.slice(0, 160)}`)
await anon.close()

// --- Открытый API: без CSRF, без кэша, свой контракт ошибок ---
const pingNoKey = await rawApi(page, '/integrations/v1/ping')
pingNoKey.status === 401 && pingNoKey.data?.error === 'unauthorized'
  ? ok('v1: без ключа — 401 unauthorized')
  : fail(`v1: без ключа вернулось ${pingNoKey.status} — ${JSON.stringify(pingNoKey.data)?.slice(0, 160)}`)
pingNoKey.cache === 'no-store'
  ? ok('v1: ответы не кэшируются (Cache-Control: no-store)')
  : fail(`v1: Cache-Control = «${pingNoKey.cache}»`)

const issued = await api(page, '/integrations/keys', {
  method: 'POST',
  body: { name: 'Проверка v1.7.1', app: 'todo-planner', scopes: ['org.read'] },
})
const token = issued.data?.token
const keyId = issued.data?.key?.id
if (issued.status === 201 && token && keyId) {
  ok('v1: ключ со скоупом org.read выпущен')

  const ping = await api(page, '/integrations/v1/ping', { bearer: token })
  ping.status === 200 && ping.data?.app === 'todo-planner'
    ? ok('v1: ping по ключу отвечает')
    : fail(`v1: ping по ключу вернул ${ping.status} — ${JSON.stringify(ping.data)?.slice(0, 160)}`)

  const noScope = await api(page, '/integrations/v1/announcements', { bearer: token })
  noScope.status === 403 && noScope.data?.error === 'insufficient_scope' && noScope.data?.scope === 'news.read'
    ? ok('v1: нехватка скоупа названа явно (insufficient_scope, scope=news.read)')
    : fail(`v1: нехватка скоупа — ${noScope.status} ${JSON.stringify(noScope.data)?.slice(0, 160)}`)

  // отметка последнего использования пишется не чаще раза в минуту
  const keysBefore = await api(page, '/integrations/keys')
  const before = (keysBefore.data?.items || []).find((k) => k.id === keyId)?.lastUsedAt
  await api(page, '/integrations/v1/ping', { bearer: token })
  const keysAfter = await api(page, '/integrations/keys')
  const after = (keysAfter.data?.items || []).find((k) => k.id === keyId)?.lastUsedAt
  before && before === after
    ? ok('v1: last_used_at не переписывается на каждый запрос')
    : fail(`v1: last_used_at изменился за минуту — ${before} → ${after}`)

  const revoked = await api(page, `/integrations/keys/${keyId}/revoke`, { method: 'POST' })
  revoked.status === 204
    ? ok('v1: ключ отозван')
    : fail(`v1: отзыв ключа вернул ${revoked.status}`)
  const pingRevoked = await api(page, '/integrations/v1/ping', { bearer: token })
  pingRevoked.status === 403 && pingRevoked.data?.error === 'key_revoked'
    ? ok('v1: отозванный ключ отвечает 403 key_revoked')
    : fail(`v1: отозванный ключ вернул ${pingRevoked.status} — ${JSON.stringify(pingRevoked.data)?.slice(0, 160)}`)
} else {
  fail(`v1: выпуск ключа вернул ${issued.status} — ${JSON.stringify(issued.data)?.slice(0, 160)}`)
}

if (errors.length) {
  errors.forEach((e) => fail(`консоль: ${e}`))
} else {
  ok('консоль: ошибок страницы нет')
}

console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
await browser.close()
process.exit(failed ? 1 : 0)
