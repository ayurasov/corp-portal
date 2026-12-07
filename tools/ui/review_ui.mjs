// Живая ревизия нового UI на стенде: все страницы без ошибок, fullscreen
// модалок, «Что нового» в меню, руководство со скриншотами, предпросмотр
// файлов в положениях и корреспонденции.
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'

const BASE = 'http://192.168.2.129:4090'
const errors = []
let passed = 0
function ok(name) { passed++; console.log(`  ✓ ${name}`) }
function fail(name, detail) { errors.push(`${name}: ${detail}`); console.log(`  ✗ ${name} — ${detail}`) }

const browser = await chromium.launch({
  executablePath: '/home/ayurasov/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome',
  args: ['--no-sandbox'],
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  // 401 на /login до входа — штатный bootstrap неавторизованного
  if (m.type() === 'error' && !m.text().includes('favicon') && !m.text().includes('401')) {
    errors.push(`console: ${m.text()}`)
  }
})

await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
await page.fill('#login', 'admin')
await page.fill('#password', 'admin123')
await page.click('button[type="submit"]')
await page.waitForSelector('.sidebar', { timeout: 15000 })
ok('логин')

// 1. Все разделы открываются без ошибок
const pages = ['/', '/employees', '/structure', '/announcements', '/documents',
  '/correspondence', '/calendar', '/policies', '/duties', '/products',
  '/analytics', '/guide', '/admin']
for (const p of pages) {
  await page.goto(`${BASE}${p}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(500)
  const sidebar = await page.locator('.sidebar').count()
  sidebar === 1 ? ok(`страница ${p}`) : fail(`страница ${p}`, `sidebar=${sidebar}`)
}
ok('все 13 страниц без pageerror')

// 2. «Что нового»: кнопка внизу меню, модалка с героем версии
const wnBtn = page.locator('.whats-new-btn')
;(await wnBtn.count()) === 1 ? ok('кнопка «Что нового» внизу меню') : fail('«Что нового»', 'кнопка не найдена')
await wnBtn.click()
await page.waitForSelector('.wn-hero', { timeout: 8000 })
ok('модалка «Что нового» открылась, герой с версией')
;(await page.locator('.wn-hero-version').textContent()).trim().startsWith('1.') ? ok('версия в герое') : fail('герой', 'нет версии')
await page.keyboard.press('Escape')
await page.waitForTimeout(300)
;(await page.locator('.wn-hero').count()) === 0 ? ok('«Что нового» закрылась по Esc') : fail('«Что нового»', 'не закрылась по Esc')

// 3. Fullscreen модалки: карточка сотрудника
await page.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
await page.locator('.employee-card, table.grid tbody tr').first().click()
await page.waitForSelector('.detail-modal', { timeout: 8000 })
ok('карточка сотрудника открылась')
const expandBtn = page.locator('.detail-modal [aria-label="Развернуть на весь экран"]')
;(await expandBtn.count()) === 1 ? ok('кнопка fullscreen в шапке') : fail('fullscreen', 'кнопка не найдена')
await expandBtn.click()
await page.waitForTimeout(300)
let box = await page.locator('.detail-modal').boundingBox()
box.width > 1400 ? ok('модалка развернулась на весь экран') : fail('fullscreen', `width=${box.width}`)
await page.locator('.detail-modal [aria-label="Вернуть обычный размер"]').click()
await page.waitForTimeout(300)
box = await page.locator('.detail-modal').boundingBox()
box.width < 1000 ? ok('модалка вернулась в обычный размер') : fail('fullscreen', `width=${box.width}`)
// горячая клавиша F
await page.keyboard.press('f')
await page.waitForTimeout(200)
box = await page.locator('.detail-modal').boundingBox()
box.width > 1400 ? ok('клавиша F разворачивает') : fail('fullscreen-F', `width=${box.width}`)
await page.keyboard.press('Escape')
await page.waitForTimeout(300)
;(await page.locator('.detail-modal').count()) === 0 ? ok('карточка закрылась по Esc') : fail('карточка', 'не закрылась')

// 4. Руководство: markdown-рендер, скриншоты, переход по ссылке
await page.goto(`${BASE}/guide`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
const figs = await page.locator('figure.rt-figure img').count()
figs >= 1 ? ok(`руководство: скриншотов в статье ${figs}`) : fail('руководство', 'нет скриншотов')
const brokenShots = await page.evaluate(async () => {
  const imgs = [...document.querySelectorAll('figure.rt-figure img')]
  return imgs.filter((i) => !i.complete || i.naturalWidth === 0).length
})
brokenShots === 0 ? ok('все скриншоты загрузились') : fail('руководство', `битых картинок: ${brokenShots}`)
;(await page.locator('.guide-body h3, .guide-body h4').count()) >= 1 ? ok('заголовки в статье рендерятся') : fail('руководство', 'нет заголовков markdown')
// переход по ссылке из статьи: первая ссылка «каталог» ведёт в статью
// про сотрудников — активная статья должна смениться без перезагрузки
await page.locator('.guide-body a[data-spa-link]').first().click()
await page.waitForTimeout(500)
const articleTitle = (await page.locator('.guide-article h3').first().textContent()).trim()
articleTitle === 'Сотрудники' ? ok('переход по ссылке статьи (статья сменилась)') : fail('руководство-ссылка', `статья: ${articleTitle}`)

// 5. Внутренняя политика: карточка положения → предпросмотр файла
await page.goto(`${BASE}/policies`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
await page.locator('table.grid tbody tr, .policy-row').first().click()
await page.waitForSelector('.detail-modal', { timeout: 8000 })
ok('карточка положения открылась')
await page.waitForTimeout(900) // файлы подтягиваются
const openBtns = page.locator('.detail-modal button[title="Предпросмотр"]')
const n = await openBtns.count()
if (n >= 1) {
  await openBtns.first().click()
  // первая конвертация Office→PDF в контейнере может занять десятки секунд
  try {
    await page.waitForSelector('.detail-modal iframe', { timeout: 60000 })
    ok('предпросмотр файла положения открылся (pdf готов)')
  } catch {
    fail('предпросмотр', 'iframe не появился за 60 с')
  }
  await page.keyboard.press('Escape')
  await page.waitForTimeout(300)
} else {
  console.log('  ⚠ у первого положения нет предпросматриваемых файлов — пропуск')
}

// 6. Корреспонденция: запись → вложение
await page.goto(`${BASE}/correspondence`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
await page.locator('table.grid tbody tr').first().click()
await page.waitForSelector('.detail-modal', { timeout: 8000 })
await page.waitForTimeout(600)
const attOpen = page.locator('.detail-modal button[title="Открыть"]')
if ((await attOpen.count()) >= 1) {
  await attOpen.first().click()
  try {
    await page.waitForSelector('.detail-modal iframe, .detail-modal img', { timeout: 60000 })
    ok('предпросмотр вложения корреспонденции')
  } catch {
    fail('вложение', 'контент не появился за 60 с')
  }
  await page.keyboard.press('Escape')
  await page.waitForTimeout(200)
  await page.keyboard.press('Escape')
  await page.waitForTimeout(200)
} else {
  console.log('  ⚠ у первой записи нет вложений с предпросмотром — пропуск')
}

// 7. Свернутое меню: точка «нового» у «Что нового»
await page.goto(`${BASE}/`, { waitUntil: 'networkidle' })
await page.evaluate(() => localStorage.setItem('cp.seenRelease', ''))
await page.reload({ waitUntil: 'networkidle' })
await page.waitForTimeout(500)
const badge = await page.locator('.whats-new-btn .nav-badge').count()
badge === 1 ? ok('бейдж «новое» у кнопки «Что нового»') : fail('бейдж', `count=${badge}`)

await browser.close()
console.log(`\n${passed} проверок пройдено, ошибок: ${errors.length}`)
if (errors.length) { console.log('ОШИБКИ:'); errors.forEach((e) => console.log('  ' + e)); process.exit(1) }
