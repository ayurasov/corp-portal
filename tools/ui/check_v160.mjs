// Проверка возможностей v1.6.0: архив документов, закрепление и прочтение
// извещений, повторяемость календаря, массовые операции и выгрузка реестров,
// уведомления, визуальный редактор текста.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v160.mjs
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
  // 400 в консоли дают намеренные проверки отказа (неверное правило повтора,
  // неизвестный формат выгрузки, неверное время тихих часов) — их не считаем.
  const expected = ['favicon', '401', '403', '400']
  if (m.type() === 'error' && !expected.some((part) => at.includes(part) || m.text().includes(part))) {
    errors.push(`console: ${m.text()}`)
  }
})
await login(page)

// --- Документы: архив и описание ---
const docs = await api(page, '/documents?perPage=1')
const doc = docs.data?.items?.[0]
if (docs.status === 200 && doc && 'archived' in doc && 'description' in doc) {
  ok('документы: в списке есть поля archived и description')
} else {
  fail(`документы: неожиданный ответ ${docs.status} / ${JSON.stringify(doc)?.slice(0, 120)}`)
}
const archived = await api(page, '/documents?archived=1&perPage=1')
archived.status === 200 ? ok('документы: режим архива отдаёт 200') : fail(`документы: архив вернул ${archived.status}`)

// --- Извещения: закрепление и прочтение ---
const ann = await api(page, '/announcements?perPage=1')
const first = ann.data?.items?.[0]
if (ann.status === 200 && first && 'isPinned' in first && 'isRead' in first) {
  ok('извещения: в списке есть isPinned и isRead')
} else {
  fail(`извещения: неожиданный ответ ${ann.status} / ${JSON.stringify(first)?.slice(0, 120)}`)
}
const unread = await api(page, '/announcements/unread-count')
unread.status === 200 && typeof unread.data?.count === 'number'
  ? ok(`извещения: счётчик непрочитанных = ${unread.data.count}`)
  : fail(`извещения: счётчик непрочитанных вернул ${unread.status}`)

// --- Календарь: повторяемость ---
const today = new Date()
const iso = (d) => d.toISOString().slice(0, 10)
const month = iso(today).slice(0, 7)
const until = new Date(today.getTime() + 21 * 24 * 3600 * 1000)
const eventTitle = `Проверка v1.6.0 ${Date.now()}`
const created = await api(page, '/calendar', {
  method: 'POST',
  body: {
    title: eventTitle,
    description: 'еженедельная проверка',
    startsOn: iso(today),
    kind: 'event',
    recurrence: 'weekly',
    recurrenceUntil: iso(until),
  },
})
const eventId = created.data?.id
if (created.status === 201 && eventId) {
  ok('календарь: событие с еженедельным повтором создано')
  const monthData = await api(page, `/calendar?month=${month}`)
  const items = monthData.data?.items || monthData.data?.events || []
  const occurrences = items.filter((item) => item.title === eventTitle)
  occurrences.length >= 2
    ? ok(`календарь: в месяце ${occurrences.length} вхождений повтора`)
    : fail(`календарь: вхождений повтора — ${occurrences.length} (ожидали не меньше 2)`)
  const bad = await api(page, '/calendar', {
    method: 'POST',
    body: { title: 'Плохое правило', startsOn: iso(today), kind: 'event', recurrence: 'каждый час' },
  })
  bad.status === 400 ? ok('календарь: неизвестное правило повтора отклонено (400)') : fail(`календарь: неизвестное правило вернуло ${bad.status}`)
  const removed = await api(page, `/calendar/${eventId}`, { method: 'DELETE' })
  removed.status === 204 || removed.status === 200
    ? ok('календарь: серия удалена')
    : fail(`календарь: удаление вернуло ${removed.status}`)
} else {
  fail(`календарь: создание события вернуло ${created.status} — ${JSON.stringify(created.data)?.slice(0, 160)}`)
}

// --- Реестры: выгрузка и массовые операции ---
const csv = await api(page, '/software/export?format=csv')
csv.status === 200 && csv.type.includes('text/csv')
  ? ok('реестры: выгрузка CSV отдаёт text/csv')
  : fail(`реестры: CSV вернул ${csv.status} (${csv.type})`)
const xlsx = await api(page, '/software/export?format=xlsx')
xlsx.status === 200 && xlsx.type.includes('spreadsheetml')
  ? ok('реестры: выгрузка XLSX отдаёт книгу Excel')
  : fail(`реестры: XLSX вернул ${xlsx.status} (${xlsx.type})`)
const badFormat = await api(page, '/software/export?format=pdf')
badFormat.status === 400 ? ok('реестры: неизвестный формат выгрузки отклонён (400)') : fail(`реестры: неизвестный формат вернул ${badFormat.status}`)

const testName = `Проверка v1.6.0 ${Date.now()}`
const createdRow = await api(page, '/software', { method: 'POST', body: { name: testName } })
const rowId = createdRow.data?.item?.id
if (createdRow.status === 201 && rowId) {
  const bulk = await api(page, '/software/bulk', { method: 'POST', body: { ids: [rowId], action: 'delete' } })
  bulk.status === 200 && bulk.data?.deleted === 1
    ? ok('реестры: массовое удаление удалило запись')
    : fail(`реестры: массовое удаление вернуло ${bulk.status} — ${JSON.stringify(bulk.data)?.slice(0, 120)}`)
  const empty = await api(page, '/software/bulk', { method: 'POST', body: { ids: [], action: 'delete' } })
  empty.status === 400 ? ok('реестры: пустой список id отклонён (400)') : fail(`реестры: пустой список вернул ${empty.status}`)
  const noStatus = await api(page, '/counterparties/bulk', { method: 'POST', body: { ids: [1], action: 'status', value: 'x' } })
  noStatus.status === 400
    ? ok('реестры: смена статуса у реестра без статуса отклонена (400)')
    : fail(`реестры: смена статуса у контрагентов вернула ${noStatus.status}`)
} else {
  fail(`реестры: создание тестовой записи вернуло ${createdRow.status}`)
}

// --- Уведомления: настройки ---
const settings = await api(page, '/notifications/settings')
const s = settings.data || {}
if (settings.status === 200 && s.types && s.quietHours && typeof s.reminderDays === 'number') {
  ok(`уведомления: настройки содержат типы, тихие часы и порог (${s.reminderDays} дн.)`)
} else {
  fail(`уведомления: неожиданные настройки ${settings.status} — ${JSON.stringify(s)?.slice(0, 160)}`)
}
const badTime = await api(page, '/notifications/settings', {
  method: 'PUT',
  body: { quietHours: { enabled: true, from: '25:00', to: '08:00' } },
})
badTime.status === 400 ? ok('уведомления: неверное время тихих часов отклонено (400)') : fail(`уведомления: неверное время вернуло ${badTime.status}`)

// --- Документы: интерфейс ---
await page.goto(`${BASE}/documents`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const mainText = (await page.locator('.app-main').innerText()).replace(/\s+/g, ' ')
;/Архив/.test(mainText) ? ok('документы: есть переключатель «Архив»') : fail('документы: нет переключателя «Архив»')
;(await page.locator('.documents-drop').count()) > 0 ? ok('документы: есть зона для перетаскивания файлов') : fail('документы: нет зоны сброса')

// --- Извещения: редактор текста ---
await page.goto(`${BASE}/announcements`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const annText = (await page.locator('.app-main').innerText()).replace(/\s+/g, ' ')
if (/Непрочитанные/.test(annText)) ok('извещения: есть фильтр «Непрочитанные»')
else fail('извещения: нет фильтра «Непрочитанные»')
if (/Прочитать все/.test(annText)) ok('извещения: есть кнопка «Прочитать все»')
else fail('извещения: нет кнопки «Прочитать все»')

const newButton = page.locator('button:has-text("Новое извещение"), button:has-text("Создать")').first()
if (await newButton.count()) {
  await newButton.click()
  await page.waitForTimeout(600)
  const toolbar = page.locator('[role="toolbar"]').first()
  if (await toolbar.count()) {
    ok('редактор: панель форматирования на месте')
    const textarea = page.locator('.md-textarea').first()
    await textarea.fill('Привет')
    await textarea.click()
    await page.locator('.md-textarea').first().evaluate((el) => el.setSelectionRange(0, 6))
    await toolbar.locator('button[title^="Жирный"]').click()
    await page.waitForTimeout(300)
    const value = await page.locator('.md-textarea').first().inputValue()
    value.includes('**') ? ok(`редактор: кнопка «Жирный» вставила разметку (${value})`) : fail(`редактор: разметка не вставлена (${value})`)
    await page.locator('button:has-text("Предпросмотр")').first().click()
    await page.waitForTimeout(400)
    const preview = await page.locator('.md-preview').first().innerHTML()
    preview.includes('<strong>') ? ok('редактор: предпросмотр показывает жирный текст') : fail('редактор: предпросмотр не отрисовал разметку')
  } else {
    fail('редактор: панель форматирования не найдена')
  }
  await page.keyboard.press('Escape')
  await page.waitForTimeout(300)
} else {
  fail('извещения: не найдена кнопка создания извещения')
}

// --- Реестры: выбор строк и панель операций ---
await page.goto(`${BASE}/software`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const rowCheckbox = page.locator('td.pick-cell input[type="checkbox"]').first()
if (await rowCheckbox.count()) {
  await rowCheckbox.check()
  await page.waitForTimeout(500)
  const bar = page.locator('.bulk-bar').first()
  if (await bar.count()) {
    const barText = (await bar.innerText()).replace(/\s+/g, ' ')
    if (/Выбрано 1/.test(barText)) ok('реестры: панель показывает «Выбрано 1»')
    else fail(`реестры: панель показывает «${barText.slice(0, 80)}»`)
    if (/Выгрузить CSV/.test(barText) && /Выгрузить XLSX/.test(barText)) ok('реестры: в панели есть выгрузка CSV и XLSX')
    else fail('реестры: в панели нет кнопок выгрузки')
    if (/Сменить статус/.test(barText)) ok('реестры: в панели есть смена статуса')
    else fail('реестры: в панели нет смены статуса')
  } else {
    fail('реестры: панель массовых операций не появилась')
  }
} else {
  fail('реестры: в таблице нет чекбоксов выбора')
}

// --- Календарь: форма повтора ---
await page.goto(`${BASE}/calendar`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const dayCell = page.locator('.cal-cell').nth(10)
if (await dayCell.count()) {
  await dayCell.click()
  await page.waitForTimeout(600)
  const select = page.locator('select#ev-rec')
  if (await select.count()) {
    const options = (await select.locator('option').allInnerTexts()).join(', ')
    if (/каждый день|каждую неделю|каждый месяц/i.test(options)) ok(`календарь: в форме есть варианты повтора (${options})`)
    else fail(`календарь: варианты повтора не найдены (${options})`)
  } else {
    fail('календарь: в форме создания нет поля «Повторять»')
  }
  await page.keyboard.press('Escape')
} else {
  fail('календарь: не найдены ячейки сетки')
}

// --- Уведомления: форма настроек ---
await page.goto(`${BASE}/settings`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const notifTab = page.locator('[role="tab"]:has-text("Уведомления"), button:has-text("Уведомления")').first()
if (await notifTab.count()) {
  await notifTab.click()
  await page.waitForTimeout(900)
}
const settingsText = (await page.locator('.app-main').innerText()).replace(/\s+/g, ' ')
// Заголовки групп формы выводятся в верхнем регистре через CSS — сравниваем без учёта регистра.
if (/тихие часы/i.test(settingsText)) ok('уведомления: на вкладке настроек есть «Тихие часы»')
else fail('уведомления: на вкладке настроек нет «Тихих часов»')
if (/напоминаний/i.test(settingsText)) ok('уведомления: есть порог напоминаний')
else fail('уведомления: нет порога напоминаний')

// --- Права: документы по полномочию documents.manage ---
const guest = await browser.newPage({ viewport: { width: 1440, height: 900 } })
await login(guest, 'demo', 'demo123')
const guestUpload = await api(guest, '/documents', { method: 'POST', body: { title: 'нет прав' } })
guestUpload.status === 403
  ? ok('документы: без полномочия documents.manage загрузка отклонена (403)')
  : fail(`документы: загрузка без полномочия вернула ${guestUpload.status}`)
const guestBulk = await api(guest, '/software/bulk', { method: 'POST', body: { ids: [1], action: 'delete' } })
guestBulk.status === 403
  ? ok('реестры: без полномочия registries.manage массовая операция отклонена (403)')
  : fail(`реестры: массовая операция без полномочия вернула ${guestBulk.status}`)
await guest.close()

// --- Ошибок в консоли нет ---
errors.length === 0 ? ok('ошибок в консоли нет') : fail(`ошибки: ${errors.join(' | ')}`)

await browser.close()
console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
process.exit(failed === 0 ? 0 : 1)
