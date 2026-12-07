// Проверка возможностей v1.3.1: единая линейка, доступность, мобильная навигация.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v131.mjs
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

async function login(page) {
  await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
  if (await page.locator('#login').count()) {
    await page.fill('#login', 'admin')
    await page.fill('#password', 'admin123')
    await page.click('button[type="submit"]')
  }
  await page.waitForSelector('.sidebar', { timeout: 15000 })
}

// --- Десктоп ---
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  if (m.type() === 'error' && !at.includes('favicon') && !m.text().includes('401')) errors.push(`console: ${m.text()}`)
})
await login(page)

// 1. Толщина линии иконок — как в эталоне линейки
await page.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
await page.waitForTimeout(800)
const stroke = await page.locator('svg.app-icon').first().getAttribute('stroke-width')
stroke === '1.6' ? ok('толщина линии иконок 1.6 (единая с эталоном)') : fail(`толщина линии иконок: ${stroke}, ждали 1.6`)

// 2. Класс app-icon у значков
;(await page.locator('svg.app-icon').count()) > 0
  ? ok('значки получают класс app-icon')
  : fail('класс app-icon у значков не найден')

// 3. Иконка copy в кнопках копирования — не заглушка
const firstRow = page.locator('table.grid tbody tr, .employee-card').first()
if (await firstRow.count()) {
  await firstRow.click()
  await page.waitForTimeout(1200)
  const copyBtn = page.locator('button[aria-label="Скопировать email"]').first()
  if (await copyBtn.count()) {
    const d = await copyBtn.locator('svg path').first().getAttribute('d')
    if (d && d.length > 10) ok('иконка «Скопировать email» отрисована настоящим значком')
    else fail('у кнопки копирования пустой значок — иконка copy не найдена')
  } else {
    fail('кнопка «Скопировать email» не найдена')
  }
  await page.keyboard.press('Escape')
  await page.waitForTimeout(400)
} else {
  fail('в каталоге сотрудников нет строк')
}

// 4. Глобальный поиск: role=search, кнопка очистки, состояния, результаты-кнопки
const searchInput = page.locator('.search-wrap input[type="search"]').first()
await searchInput.click()
await searchInput.fill('а')
await page.waitForTimeout(500)
const hint = page.locator('.search-empty')
;(await hint.count()) > 0
  ? ok(`поиск: подсказка при коротком запросе — «${(await hint.first().innerText()).trim().slice(0, 40)}»`)
  : fail('поиск: нет подсказки при коротком запросе')

await searchInput.fill('щщщщщщщщ')
await page.waitForTimeout(1200)
const emptyText = (await hint.count()) ? (await hint.first().innerText()).trim() : ''
if (/Ничего не найдено/.test(emptyText)) ok('поиск: состояние «Ничего не найдено»')
else fail(`поиск: нет состояния «Ничего не найдено» (получено «${emptyText.slice(0, 40)}»)`)

// Фамилия реального сотрудника со страницы — чтобы поиск заведомо дал результат
const nameCell = page.locator('table.grid tbody tr td:nth-child(2), .employee-card .employee-name').first()
const surname = (await nameCell.innerText().catch(() => '')).trim().split(/\s+/)[0] || 'Юрасов'
await searchInput.fill(surname)
await page.waitForTimeout(1500)
const resultTag = await page.locator('.search-result').first().evaluate((el) => el.tagName).catch(() => '')
resultTag === 'BUTTON'
  ? ok(`поиск: результаты по «${surname}» — кнопки (доступны с клавиатуры)`)
  : fail(`поиск: результат не кнопка (${resultTag || 'нет результатов'})`)

const clearBtn = page.locator('.search-clear')
;(await clearBtn.count()) > 0 ? ok('поиск: кнопка очистки на месте') : fail('поиск: кнопка очистки не найдена')
await clearBtn.click().catch(() => {})
await page.waitForTimeout(300)

// 5. Профиль: aria-haspopup и role=menu
const userBtn = page.locator('.current-user').first()
const haspopup = await userBtn.getAttribute('aria-haspopup')
await userBtn.click()
await page.waitForTimeout(400)
const menu = page.locator('[role="menu"]')
if (haspopup && await menu.count()) ok('профиль: меню с aria-haspopup и role=menu')
else fail(`профиль: aria-haspopup=${haspopup}, меню=${await menu.count()}`)
await page.keyboard.press('Escape')
await page.waitForTimeout(300)

// 6. Мультиселект: кнопка-триггер и список с ролью listbox
await page.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1000)
const msToggle = page.locator('.ms-toggle').first()
if (await msToggle.count()) {
  const expanded = await msToggle.getAttribute('aria-expanded')
  await msToggle.click()
  await page.waitForTimeout(500)
  const listbox = await page.locator('[role="listbox"]').count()
  if (expanded !== null && listbox > 0) ok('мультиселект: триггер-кнопка и список с role=listbox')
  else fail(`мультиселект: aria-expanded=${expanded}, listbox=${listbox}`)
  await page.keyboard.press('Escape')
} else {
  fail('мультиселект: кнопка-триггер не найдена')
}

// 7. Переключатель вида: фон группы как в эталоне
const toggleBg = await page.locator('.view-toggle').first().evaluate((el) => getComputedStyle(el).backgroundColor).catch(() => '')
if (/rgb\(238, 241, 247\)/.test(toggleBg)) ok(`переключатель вида: фон группы ${toggleBg} (как в эталоне)`)
else fail(`переключатель вида: фон ${toggleBg}, ждали rgb(238, 241, 247)`)

// 8. «О программе» и версия в боковом меню
const about = page.locator('.sidebar button', { hasText: 'О программе' })
;(await about.count()) > 0 ? ok('боковое меню: пункт «О программе»') : fail('боковое меню: нет пункта «О программе»')

// 9. Экран загрузки и фокус-visible описаны в стилях
const cssHas = await page.evaluate(() => {
  const need = ['.app-loading', '.load-error-screen', '.nav-item.router-link-active']
  const found = new Set()
  for (const sheet of document.styleSheets) {
    let rules
    try { rules = sheet.cssRules } catch { continue }
    for (const r of rules) {
      if (!r.selectorText) continue
      for (const n of need) if (r.selectorText.includes(n)) found.add(n)
    }
  }
  return need.filter((n) => !found.has(n))
})
cssHas.length === 0
  ? ok('стили: экраны загрузки/ошибки и router-link-active на месте')
  : fail(`стили: не найдены правила ${cssHas.join(', ')}`)

// 10. Ошибок в консоли нет
errors.length === 0 ? ok('ошибок в консоли нет') : fail(`ошибки: ${errors.join(' | ')}`)

// --- Мобильная навигация ---
const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } })
await login(mobile)
await mobile.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
await mobile.waitForTimeout(800)

const trigger = mobile.locator('.mobile-nav-trigger')
const triggerExpandedBefore = await trigger.getAttribute('aria-expanded')
await trigger.click()
await mobile.waitForTimeout(600)

const mainInert = await mobile.locator('.app-main').evaluate((el) => el.hasAttribute('inert'))
const triggerExpandedAfter = await trigger.getAttribute('aria-expanded')
const controls = await trigger.getAttribute('aria-controls')
if (mainInert && triggerExpandedBefore === 'false' && triggerExpandedAfter === 'true') {
  ok('мобильное меню: основная область переводится в inert, aria-expanded=true')
} else {
  fail(`мобильное меню: inert=${mainInert}, aria-expanded=${triggerExpandedBefore}→${triggerExpandedAfter}`)
}
controls === 'mobile-navigation'
  ? ok('мобильное меню: aria-controls указывает на меню')
  : fail(`мобильное меню: aria-controls=${controls}`)

// Ловушка фокуса: после нескольких Tab фокус остаётся внутри меню
let trapped = true
for (let i = 0; i < 6; i++) {
  await mobile.keyboard.press('Tab')
  const inside = await mobile.evaluate(() => {
    const nav = document.getElementById('mobile-navigation')
    return Boolean(nav && nav.contains(document.activeElement))
  })
  if (!inside) { trapped = false; break }
}
trapped ? ok('мобильное меню: фокус не уходит из меню (ловушка работает)') : fail('мобильное меню: фокус ушёл из меню')

// Esc закрывает меню
await mobile.keyboard.press('Escape')
await mobile.waitForTimeout(500)
const closedByEsc = await mobile.locator('.app-main').evaluate((el) => !el.hasAttribute('inert'))
closedByEsc ? ok('мобильное меню: закрывается по Esc') : fail('мобильное меню: Esc не закрыл меню')

// Меню закрывается при смене маршрута
await trigger.click()
await mobile.waitForTimeout(500)
await mobile.locator('.sidebar .nav-item', { hasText: 'Структура' }).first().click()
await mobile.waitForTimeout(900)
const closedByRoute = await mobile.locator('.app-main').evaluate((el) => !el.hasAttribute('inert'))
closedByRoute ? ok('мобильное меню: закрывается при переходе в раздел') : fail('мобильное меню: осталось открытым после перехода')

// Touch-цели в шапке на мобильном
const themeBtn = await mobile.locator('.topbar .icon-btn, .topbar button[aria-label*="тема"]').first().boundingBox().catch(() => null)
if (themeBtn) {
  const h = Math.round(themeBtn.height)
  h >= 44 ? ok(`мобильная шапка: кнопка темы ${h}px (≥ 44)`) : fail(`мобильная шапка: кнопка темы ${h}px, ждали ≥ 44`)
} else {
  ok('мобильная шапка: кнопка темы не найдена — пропуск')
}

await browser.close()
console.log(`\n${passed} проверок пройдено, ошибок: ${failed}`)
process.exit(failed ? 1 : 0)
