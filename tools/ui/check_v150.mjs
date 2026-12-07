// Проверка возможностей v1.5.0: корпоративные реестры, поиск, состояние системы.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v150.mjs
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

const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  if (m.type() === 'error' && !at.includes('favicon') && !m.text().includes('401') && !m.text().includes('403')) {
    errors.push(`console: ${m.text()}`)
  }
})
await login(page)

// --- Меню: секция «Справочники» ---
const sidebarText = (await page.locator('.sidebar').innerText()).replace(/\s+/g, ' ')
const registryItems = ['Контрагенты', 'Программное обеспечение', 'Инфраструктура', 'Контроль СМИ', 'Демо-стенды']
const missing = registryItems.filter((label) => !sidebarText.includes(label))
missing.length === 0
  ? ok('в меню есть секция «Справочники» со всеми пятью разделами')
  : fail(`в меню нет пунктов: ${missing.join(', ')}`)

// --- API: объёмы реестров после импорта ---
const totals = await page.evaluate(async () => {
  const out = {}
  for (const name of ['counterparties', 'software', 'infrastructure', 'media', 'stands']) {
    const res = await fetch(`/api/${name}?perPage=1`, { credentials: 'include' })
    const data = await res.json()
    out[name] = { status: res.status, total: data.total, facets: data.facets || null }
  }
  return out
})
const expected = { counterparties: 4000, software: 250, infrastructure: 30, media: 50, stands: 10 }
for (const [name, min] of Object.entries(expected)) {
  const t = totals[name]
  if (t.status === 200 && t.total >= min) ok(`${name}: ${t.total} записей`)
  else fail(`${name}: статус ${t.status}, записей ${t.total} (ожидали не меньше ${min})`)
}
totals.software.facets?.category?.length
  ? ok(`ПО: счётчики категорий (${totals.software.facets.category.length})`)
  : fail('ПО: нет счётчиков категорий')
totals.stands.facets?.status?.length
  ? ok(`стенды: счётчики статусов (${totals.stands.facets.status.length})`)
  : fail('стенды: нет счётчиков статусов')

// --- Контрагенты ---
await page.goto(`${BASE}/counterparties`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const cpHeaders = (await page.locator('table.grid thead th').allInnerTexts()).join(' | ')
if (/Название/.test(cpHeaders) && /Телефон/.test(cpHeaders) && /почта/i.test(cpHeaders)) {
  ok(`контрагенты: колонки «${cpHeaders.replace(/\s+/g, ' ').trim()}»`)
} else {
  fail(`контрагенты: колонки «${cpHeaders.replace(/\s+/g, ' ').trim()}»`)
}
;(await page.locator('.pagination').count()) > 0 ? ok('контрагенты: есть пагинация') : fail('контрагенты: нет пагинации')

// Поиск по названию сужает выдачу. С v1.6.0 первая ячейка строки — чекбокс
// выбора, поэтому название берём из следующей ячейки.
const hasPickColumn = (await page.locator('table.grid tbody tr td.pick-cell').count()) > 0
const nameCell = page.locator('table.grid tbody tr td').nth(hasPickColumn ? 1 : 0)
const firstName = (await nameCell.innerText()).trim()
if (firstName) {
  const searchInput = page.locator('input[type="search"], input[placeholder*="оиск"]').first()
  if (await searchInput.count()) {
    await searchInput.fill(firstName.slice(0, 12))
    await page.waitForTimeout(1200)
    const rows = await page.locator('table.grid tbody tr').count()
    rows >= 1 ? ok(`контрагенты: поиск «${firstName.slice(0, 12)}» нашёл ${rows} строк`) : fail('контрагенты: поиск ничего не нашёл')
  } else {
    fail('контрагенты: нет поля поиска')
  }
} else {
  fail('контрагенты: пустая таблица')
}

// --- Программное обеспечение ---
await page.goto(`${BASE}/software`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const swHeaders = (await page.locator('table.grid thead th').allInnerTexts()).join(' | ')
if (/Название/.test(swHeaders) && /Категория/.test(swHeaders) && /Статус/.test(swHeaders)) {
  ok('ПО: колонки название/категория/статус')
} else {
  fail(`ПО: колонки «${swHeaders.replace(/\s+/g, ' ').trim()}»`)
}

// --- Инфраструктура ---
await page.goto(`${BASE}/infrastructure`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const infraHeaders = (await page.locator('table.grid thead th').allInnerTexts()).join(' | ')
if (/CPU/.test(infraHeaders) && /RAM/.test(infraHeaders) && /SSD/.test(infraHeaders)) {
  ok('инфраструктура: колонки CPU/RAM/SSD')
} else {
  fail(`инфраструктура: колонки «${infraHeaders.replace(/\s+/g, ' ').trim()}»`)
}

// --- Контроль СМИ ---
await page.goto(`${BASE}/media`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const externalLinks = await page.locator('table.grid tbody a[href^="http"]').count()
externalLinks > 0 ? ok(`СМИ: внешних ссылок в таблице — ${externalLinks}`) : fail('СМИ: нет ссылок на публикации')

// --- Демо-стенды ---
await page.goto(`${BASE}/stands`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const standsHeaders = (await page.locator('table.grid thead th').allInnerTexts()).join(' | ')
if (/Продукт/.test(standsHeaders) && /Статус/.test(standsHeaders)) {
  ok('стенды: колонки продукт/статус')
} else {
  fail(`стенды: колонки «${standsHeaders.replace(/\s+/g, ' ').trim()}»`)
}

// --- Глобальный поиск по реестрам ---
await page.goto(`${BASE}/home`, { waitUntil: 'networkidle' })
await page.waitForTimeout(600)
const search = page.locator('input[placeholder*="оиск"]').first()
await search.click()
await search.fill('ООО')
await page.waitForTimeout(2500)
// Подписи групп в выпадающем списке выводятся в верхнем регистре через CSS,
// поэтому сравниваем без учёта регистра.
const dropdown = (await page.locator('.search-dropdown').innerText()).replace(/\s+/g, ' ')
if (/контрагенты/i.test(dropdown)) ok('глобальный поиск: есть группа «Контрагенты»')
else fail('глобальный поиск: группа «Контрагенты» не найдена')

// --- Состояние системы ---
await page.goto(`${BASE}/admin?tab=health`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const healthText = (await page.locator('.app-main').innerText()).replace(/\s+/g, ' ')
if (/исправно/.test(healthText)) ok('вкладка «Состояние»: статус «исправно»')
else fail('вкладка «Состояние»: статус не найден')
if (/База данных/.test(healthText) && /Миграции/.test(healthText)) ok('вкладка «Состояние»: показаны проверки')
else fail('вкладка «Состояние»: проверки не показаны')

// --- Права: инфраструктура скрыта без полномочия ---
const guest = await browser.newPage({ viewport: { width: 1440, height: 900 } })
await login(guest, 'demo', 'demo123')
const guestSidebar = (await guest.locator('.sidebar').innerText()).replace(/\s+/g, ' ')
if (!guestSidebar.includes('Инфраструктура')) ok('без полномочия пункт «Инфраструктура» скрыт')
else fail('пункт «Инфраструктура» виден без полномочия infra.view')
const guestStatus = await guest.evaluate(async () => {
  const res = await fetch('/api/infrastructure?perPage=1', { credentials: 'include' })
  return res.status
})
guestStatus === 403 ? ok('без полномочия /api/infrastructure отвечает 403') : fail(`/api/infrastructure без полномочия: ${guestStatus}`)
await guest.close()

// --- Ошибок в консоли нет ---
errors.length === 0 ? ok('ошибок в консоли нет') : fail(`ошибки: ${errors.join(' | ')}`)

await browser.close()
console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
process.exit(failed === 0 ? 0 : 1)
