// Проверка возможностей v1.7.0: живая синхронизация со старым порталом —
// журнал запусков, ручной запуск, конфликты, сверка списков, вкладка админки.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v170.mjs
//
// Скрипт обращается к стенду по HTTP и ничего не пишет в источник (bps-dc).
// Единственный ручной запуск, который он ставит в очередь, — «reconcile»:
// он лишь формирует отчёт сверки и данные портала не меняет.
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'

const BASE = process.env.CP_BASE || 'http://192.168.2.129:4090'
// Сколько ждать, пока воркер разберёт задание из очереди.
const WORKER_WAIT_MS = Number(process.env.CP_WORKER_WAIT_MS || 150000)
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

/** Запрос к API из страницы (сессия в cookie). */
const api = (page, path, options = {}) => page.evaluate(async ({ path, options }) => {
  const method = options.method || 'GET'
  const headers = {}
  if (options.body) headers['Content-Type'] = 'application/json'
  // С v1.7.1 сервер проверяет CSRF: перед изменяющим запросом берём токен.
  if (method !== 'GET') {
    const tokenRes = await fetch('/api/auth/csrf', { credentials: 'include' })
    const tokenData = await tokenRes.json().catch(() => null)
    if (tokenData?.csrfToken) headers['X-CSRF-Token'] = tokenData.csrfToken
  }
  const res = await fetch(`/api${path}`, {
    credentials: 'include',
    headers,
    method,
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  const text = await res.text()
  let data = null
  try { data = JSON.parse(text) } catch { data = text }
  return { status: res.status, type: res.headers.get('content-type') || '', data }
}, { path, options })

const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  // 400/403/404 в консоли дают намеренные проверки отказа — их не считаем.
  const expected = ['favicon', '401', '403', '400', '404']
  if (m.type() === 'error' && !expected.some((part) => at.includes(part) || m.text().includes(part))) {
    errors.push(`console: ${m.text()}`)
  }
})
await login(page)

// --- Источники синхронизации ---
const sources = await api(page, '/sync/sources')
if (sources.status === 200 && Array.isArray(sources.data?.items) && sources.data.items.length === 6) {
  ok(`источники: ${sources.data.items.length} источников в реестре`)
  const names = sources.data.items.map((item) => item.name).sort().join(',')
  const expectedNames = 'announcements,correspondence.incoming,correspondence.outgoing,duties,employees,policies'
  names === expectedNames
    ? ok('источники: состав совпадает с планом v1.7.0')
    : fail(`источники: неожиданный состав — ${names}`)
  const shape = sources.data.items.every((item) => item.name && item.title && item.entity
    && typeof item.rowLimit === 'number' && typeof item.enabled === 'boolean'
    && (item.lastRun === null || typeof item.lastRun === 'object'))
  shape ? ok('источники: у каждого есть название, сущность, лимит и последний запуск')
    : fail(`источники: не хватает полей — ${JSON.stringify(sources.data.items[0])?.slice(0, 200)}`)
  typeof sources.data.queued === 'number'
    ? ok(`источники: в очереди заданий ${sources.data.queued}`)
    : fail('источники: нет счётчика очереди queued')
} else {
  fail(`источники: неожиданный ответ ${sources.status} — ${JSON.stringify(sources.data)?.slice(0, 200)}`)
}

// --- Журнал запусков ---
const runs = await api(page, '/sync/runs?perPage=5')
if (runs.status === 200 && Array.isArray(runs.data?.items) && typeof runs.data.total === 'number') {
  ok(`журнал: всего запусков ${runs.data.total}, на странице ${runs.data.items.length}`)
  const meta = runs.data.page === 1 && runs.data.perPage === 5 && typeof runs.data.pages === 'number'
  meta ? ok('журнал: постраничный вывод отдаёт page/perPage/pages')
    : fail(`журнал: метаданные страницы неверны — ${JSON.stringify({ page: runs.data.page, perPage: runs.data.perPage, pages: runs.data.pages })}`)
  const filter = await api(page, '/sync/runs?source=reconcile&status=success&perPage=3')
  filter.status === 200 && Array.isArray(filter.data?.items)
    ? ok('журнал: фильтр по источнику и статусу работает')
    : fail(`журнал: фильтр вернул ${filter.status}`)
  const badPage = await api(page, '/sync/runs?perPage=100000')
  badPage.status === 200 && badPage.data?.perPage === 100
    ? ok('журнал: perPage ограничен сотней записей')
    : fail(`журнал: perPage не ограничен (${badPage.data?.perPage})`)
} else {
  fail(`журнал: неожиданный ответ ${runs.status} — ${JSON.stringify(runs.data)?.slice(0, 200)}`)
}
const missingRun = await api(page, '/sync/runs/99999999')
missingRun.status === 404
  ? ok('журнал: несуществующий запуск отдаёт 404')
  : fail(`журнал: несуществующий запуск вернул ${missingRun.status}`)

// --- Ручной запуск: постановка в очередь ---
const badSource = await api(page, '/sync/runs', { method: 'POST', body: { source: 'нет-такого-источника' } })
badSource.status === 400
  ? ok('ручной запуск: неизвестный источник отклонён (400)')
  : fail(`ручной запуск: неизвестный источник вернул ${badSource.status}`)

const requested = await api(page, '/sync/runs', { method: 'POST', body: { source: 'reconcile' } })
let runId = null
if (requested.status === 201 && requested.data?.id) {
  runId = requested.data.id
  ok(`ручной запуск: задание поставлено в очередь (id ${runId})`)
  requested.data.status === 'queued'
    ? ok('ручной запуск: статус задания — queued')
    : fail(`ручной запуск: статус ${requested.data.status}, ожидали queued`)
  requested.data.trigger === 'manual' && requested.data.requestedBy
    ? ok(`ручной запуск: повод manual, запросил ${requested.data.requestedBy}`)
    : fail(`ручной запуск: повод ${requested.data.trigger}, запросил ${requested.data.requestedBy}`)
  const inQueue = await api(page, '/sync/sources')
  typeof inQueue.data?.queued === 'number' && inQueue.data.queued >= 1
    ? ok(`ручной запуск: счётчик очереди вырос до ${inQueue.data.queued}`)
    : fail(`ручной запуск: счётчик очереди ${inQueue.data?.queued}`)
} else {
  fail(`ручной запуск: ответ ${requested.status} — ${JSON.stringify(requested.data)?.slice(0, 200)}`)
}

// --- Воркер разбирает очередь ---
if (runId) {
  const deadline = Date.now() + WORKER_WAIT_MS
  let last = null
  while (Date.now() < deadline) {
    const poll = await api(page, `/sync/runs/${runId}`)
    if (poll.status === 200) {
      last = poll.data
      if (last.status !== 'queued' && last.status !== 'running') break
    }
    await page.waitForTimeout(5000)
  }
  if (!last) {
    fail('воркер: не удалось прочитать постановленный запуск')
  } else if (last.status === 'queued') {
    fail(`воркер: задание простояло в очереди ${Math.round(WORKER_WAIT_MS / 1000)} с и не было взято в работу`)
  } else if (last.status === 'running') {
    fail(`воркер: задание взято в работу, но не завершилось за ${Math.round(WORKER_WAIT_MS / 1000)} с`)
  } else {
    ok(`воркер: задание обработано, статус ${last.status}`)
    Array.isArray(last.changes)
      ? ok(`воркер: в запуске ${last.changes.length} записей об изменениях`)
      : fail('воркер: в запуске нет списка changes')
    if (last.status === 'failed') {
      console.log(`    причина: ${last.message || 'не указана'}`)
    }
    typeof last.finishedAt === 'string' && typeof last.startedAt === 'string'
      ? ok('воркер: у запуска заполнены время начала и окончания')
      : fail(`воркер: время запуска не заполнено (startedAt=${last.startedAt}, finishedAt=${last.finishedAt})`)
  }
}

// --- Отчёт сверки списков ---
const reconcile = await api(page, '/sync/reconcile')
if (reconcile.status === 200 && Array.isArray(reconcile.data?.items)) {
  if (reconcile.data.items.length === 0) {
    reconcile.data.message
      ? ok(`сверка: отчёта ещё нет — «${reconcile.data.message}»`)
      : fail('сверка: список пуст и нет поясняющего сообщения')
  } else {
    ok(`сверка: в отчёте ${reconcile.data.items.length} списков`)
    const shape = reconcile.data.items.every((item) => typeof item.source === 'string'
      && typeof item.sourceCount === 'number' && typeof item.portalLinked === 'number'
      && typeof item.portalTotal === 'number')
    shape ? ok('сверка: у каждого списка есть счётчики источника и портала')
      : fail(`сверка: не хватает счётчиков — ${JSON.stringify(reconcile.data.items[0])?.slice(0, 220)}`)
    typeof reconcile.data.generatedAt === 'string'
      ? ok(`сверка: отчёт сформирован ${reconcile.data.generatedAt}`)
      : fail('сверка: нет времени формирования отчёта')
    const broken = reconcile.data.items.filter((item) => item.error)
    broken.length === 0
      ? ok('сверка: все списки прочитаны без ошибок')
      : fail(`сверка: ${broken.length} списков с ошибкой — ${broken.map((i) => `${i.source}: ${i.error}`).join('; ').slice(0, 200)}`)
    const duties = reconcile.data.items.find((item) => item.source === 'duties')
    if (duties) {
      console.log(`    обязанности: в источнике ${duties.sourceCount}, связано в портале ${duties.portalLinked}, всего ${duties.portalTotal}`)
      duties.sourceCount > 0 ? ok('сверка: счётчик источника по обязанностям непустой') : fail('сверка: счётчик источника по обязанностям пуст')
    } else {
      fail('сверка: в отчёте нет списка обязанностей')
    }
  }
} else {
  fail(`сверка: неожиданный ответ ${reconcile.status} — ${JSON.stringify(reconcile.data)?.slice(0, 200)}`)
}

// --- Конфликты ---
const conflicts = await api(page, '/sync/conflicts?perPage=20')
if (conflicts.status === 200 && Array.isArray(conflicts.data?.items) && typeof conflicts.data.total === 'number') {
  ok(`конфликты: неразрешённых ${conflicts.data.total}`)
  const all = await api(page, '/sync/conflicts?resolved=all&perPage=20')
  all.status === 200 && all.data.total >= conflicts.data.total
    ? ok(`конфликты: фильтр «все» отдаёт ${all.data.total} записей`)
    : fail(`конфликты: фильтр «все» вернул ${all.status} / ${all.data?.total}`)
  const first = conflicts.data.items[0]
  if (first) {
    const shape = first.action === 'conflict' && first.fields && typeof first.fields === 'object'
      && Object.values(first.fields).every((pair) => Array.isArray(pair) && pair.length === 2)
    shape ? ok('конфликты: в записи есть поля с парой «портал / источник»')
      : fail(`конфликты: неверная форма полей — ${JSON.stringify(first.fields)?.slice(0, 200)}`)
    // Разрешаем в пользу портала: значение портала не меняется, конфликт закрывается.
    const resolved = await api(page, `/sync/conflicts/${first.id}/resolve`, { method: 'POST', body: { choice: 'portal' } })
    resolved.status === 200 && resolved.data?.resolution === 'portal' && resolved.data?.resolvedBy
      ? ok(`конфликты: разрешён в пользу портала (${resolved.data.resolvedBy})`)
      : fail(`конфликты: разрешение вернуло ${resolved.status} — ${JSON.stringify(resolved.data)?.slice(0, 200)}`)
    const again = await api(page, `/sync/conflicts/${first.id}/resolve`, { method: 'POST', body: { choice: 'source' } })
    again.status === 400
      ? ok('конфликты: повторное разрешение отклонено (400)')
      : fail(`конфликты: повторное разрешение вернуло ${again.status}`)
    const after = await api(page, '/sync/conflicts?perPage=20')
    after.data?.total === conflicts.data.total - 1
      ? ok('конфликты: после разрешения список неразрешённых уменьшился')
      : fail(`конфликты: было ${conflicts.data.total}, стало ${after.data?.total}`)
  } else {
    console.log('    неразрешённых конфликтов нет — положительная проверка разрешения пропущена')
  }
} else {
  fail(`конфликты: неожиданный ответ ${conflicts.status} — ${JSON.stringify(conflicts.data)?.slice(0, 200)}`)
}
const badChoice = await api(page, '/sync/conflicts/99999999/resolve', { method: 'POST', body: { choice: 'source' } })
badChoice.status === 404
  ? ok('конфликты: несуществующий конфликт отдаёт 404')
  : fail(`конфликты: несуществующий конфликт вернул ${badChoice.status}`)

// --- Уведомления: тип sync.changed в каталоге ---
const settings = await api(page, '/notifications/settings')
const catalogue = Array.isArray(settings.data?.catalogue) ? settings.data.catalogue : []
const syncType = catalogue.find((item) => item.type === 'sync.changed')
if (syncType) {
  ok(`уведомления: тип «${syncType.label}» есть в каталоге`)
  settings.data?.types?.['sync.changed'] === true
    ? ok('уведомления: тип sync.changed включён по умолчанию')
    : fail(`уведомления: тип sync.changed выключен (${settings.data?.types?.['sync.changed']})`)
} else {
  fail(`уведомления: типа sync.changed нет в каталоге (${catalogue.map((i) => i.type).join(', ')})`)
}

// --- Аудит: ручной запуск попал в журнал ---
const audit = await api(page, '/users/audit?action=sync.requested&perPage=5')
if (audit.status === 200 && Array.isArray(audit.data?.items)) {
  audit.data.items.length > 0
    ? ok(`аудит: запись sync.requested есть (${audit.data.items[0].action}, ${audit.data.items[0].actorLogin})`)
    : fail('аудит: записи sync.requested нет')
} else {
  fail(`аудит: неожиданный ответ ${audit.status}`)
}

// --- Вкладка администрирования «Синхронизация» ---
await page.goto(`${BASE}/admin?tab=sync`, { waitUntil: 'networkidle' })
await page.waitForTimeout(2500)
const adminText = (await page.locator('.app-main').innerText()).replace(/\s+/g, ' ')
if (/Синхронизация/i.test(adminText)) ok('вкладка: «Синхронизация» есть в администрировании')
else fail(`вкладка: «Синхронизация» не найдена (${adminText.slice(0, 200)})`)

const blocks = ['Источник', 'Журнал', 'Конфликт', 'Сверк']
const missing = blocks.filter((word) => !new RegExp(word, 'i').test(adminText))
missing.length === 0
  ? ok('вкладка: есть блоки источников, журнала, конфликтов и сверки')
  : fail(`вкладка: не найдены блоки — ${missing.join(', ')}`)

const runAll = page.locator('.app-main button:has-text("Запустить все")').first()
const runAllCount = await runAll.count()
if (runAllCount) ok('вкладка: есть кнопка «Запустить все»')
else console.log('    кнопки «Запустить все» нет — возможно, у вкладки другое название кнопки')

const perSource = page.locator('.app-main button:has-text("Запустить")')
const perSourceCount = await perSource.count()
perSourceCount >= 2
  ? ok(`вкладка: кнопок запуска на странице ${perSourceCount}`)
  : fail(`вкладка: кнопок запуска всего ${perSourceCount}`)

// --- Права: без полномочия integrations.manage журнал закрыт ---
const guest = await browser.newPage({ viewport: { width: 1440, height: 900 } })
await login(guest, 'demo', 'demo123')
const denied = []
for (const path of ['/sync/sources', '/sync/runs', '/sync/conflicts', '/sync/reconcile']) {
  const res = await api(guest, path)
  if (res.status !== 403) denied.push(`${path} → ${res.status}`)
}
const guestRun = await api(guest, '/sync/runs', { method: 'POST', body: { source: 'reconcile' } })
if (guestRun.status !== 403) denied.push(`POST /sync/runs → ${guestRun.status}`)
denied.length === 0
  ? ok('права: без полномочия «Интеграции» все маршруты синхронизации закрыты (403)')
  : fail(`права: доступ не закрыт — ${denied.join(', ')}`)

// Раздел администрирования закрыт по полномочию: пользователя без прав
// роутер уводит на главную, поэтому панели вкладок там может не быть вовсе.
// Проверяем сам факт отсутствия вкладки, а не её наличие в списке.
await guest.goto(`${BASE}/admin?tab=sync`, { waitUntil: 'networkidle' })
await guest.waitForTimeout(2000)
const guestTab = guest.locator('.app-main button:has-text("Синхронизация")')
if (await guestTab.count() === 0) {
  ok('права: вкладка «Синхронизация» скрыта без полномочия «Интеграции»')
} else {
  fail('права: вкладка «Синхронизация» видна без полномочия «Интеграции»')
}
await guest.close()

// --- Ошибки страницы ---
errors.length === 0 ? ok('страница: ошибок в консоли нет') : fail(`страница: ошибки — ${errors.slice(0, 5).join(' | ')}`)

await browser.close()
console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
process.exit(failed === 0 ? 0 : 1)
