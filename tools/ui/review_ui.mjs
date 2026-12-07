// Живая ревизия нового UI на стенде: все страницы без ошибок, fullscreen
// модалок, «Что нового» в меню, руководство со скриншотами, предпросмотр
// файлов в положениях и корреспонденции.
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'

// Стенд по умолчанию; REVIEW_BASE — локальная сборка (npm run preview)
const BASE = process.env.REVIEW_BASE || 'http://192.168.2.129:4090'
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
  // 401 на /login до входа и favicon — штатные сообщения
  const at = m.location()?.url || ''
  if (m.type() === 'error' && !at.includes('favicon') && !m.text().includes('favicon') && !m.text().includes('401')) {
    errors.push(`console: ${m.text()}`)
  }
})

await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
// на локальной сборке (VITE_API_MODE=mock) сессия уже есть — форма входа не показывается
if (await page.locator('#login').count()) {
  await page.fill('#login', 'admin')
  await page.fill('#password', 'admin123')
  await page.click('button[type="submit"]')
}
await page.waitForSelector('.sidebar', { timeout: 15000 })
ok('логин')

// 1. Все разделы открываются без ошибок
const pages = ['/home', '/employees', '/structure', '/announcements', '/documents',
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

// 4. Руководство: статья из markdown, скриншоты, поиск по разделам,
// переход по оглавлению, ссылки на разделы портала, PDF/DOCX
await page.goto(`${BASE}/guide`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
const h1 = await page.locator('.guide-body h1').count()
const h2 = await page.locator('.guide-body h2').count()
const h3 = await page.locator('.guide-body h3').count()
h1 >= 1 && h2 >= 1 ? ok(`руководство: статья отрендерена (h1=${h1}, h2=${h2}, h3=${h3})`) : fail('руководство', 'нет заголовков markdown')
const tocItems = await page.locator('.guide-nav-item').count()
tocItems >= 5 ? ok(`руководство: оглавление (пунктов ${tocItems})`) : fail('руководство-оглавление', `пунктов=${tocItems}`)
const figs = await page.locator('figure.rt-figure img').count()
figs >= 1 ? ok(`руководство: скриншотов в статье ${figs}`) : fail('руководство', 'нет скриншотов')
// ленивые картинки подгружаются прокруткой статьи
await page.evaluate(async () => {
  const box = document.querySelector('.app-content') || document.scrollingElement
  const step = Math.max(200, Math.floor(box.clientHeight * 0.8))
  for (let y = 0; y < box.scrollHeight; y += step) {
    box.scrollTop = y
    await new Promise((r) => setTimeout(r, 120))
  }
  box.scrollTop = 0
})
await page.waitForTimeout(700)
const shots = await page.evaluate(() => {
  const imgs = [...document.querySelectorAll('figure.rt-figure img')]
  return {
    broken: imgs.filter((i) => i.complete && i.naturalWidth === 0).length,
    pending: imgs.filter((i) => !i.complete).length,
  }
})
shots.broken === 0 && shots.pending === 0
  ? ok('все скриншоты загрузились')
  : fail('руководство', `битых: ${shots.broken}, не загружено: ${shots.pending}`)
// клик по рисунку — полноэкранный просмотр
await page.locator('figure.rt-figure img').first().click()
await page.waitForSelector('.viewer-overlay', { timeout: 5000 })
ok('клик по скриншоту открыл полноэкранный просмотр')
await page.keyboard.press('Escape')
await page.waitForTimeout(300)
// PDF и DOCX руководства доступны
const pdfLink = page.locator('a[href="/guide/guide.pdf"]')
const docxLink = page.locator('a[href="/guide/guide.docx"]')
;(await pdfLink.count()) >= 1 ? ok('ссылка на PDF руководства есть') : fail('руководство-pdf', 'ссылка не найдена')
;(await docxLink.count()) >= 1 ? ok('ссылка на DOCX руководства есть') : fail('руководство-docx', 'ссылка не найдена')
const pdfHead = await page.request.get(`${BASE}/guide/guide.pdf`)
pdfHead.ok() ? ok('PDF руководства отдаётся сервером') : fail('руководство-pdf', `статус ${pdfHead.status()}`)
// поиск по разделам: находит раздел и подсвечивает его в оглавлении
await page.fill('.guide-search input', 'корреспонденц')
await page.waitForTimeout(400)
const found = await page.locator('.guide-nav-item').count()
const matched = await page.locator('.guide-nav-item.match').count()
found >= 1 && matched >= 1
  ? ok(`поиск по руководству: найдено разделов ${found}, подсвечено ${matched}`)
  : fail('руководство-поиск', `найдено=${found}, подсвечено=${matched}`)
await page.fill('.guide-search input', '')
await page.waitForTimeout(300)
// переход по номеру раздела в оглавлении: третий пункт — к разделу «Навигация»
await page.locator('.guide-nav-item').nth(2).click()
await page.waitForTimeout(600)
const hash = page.url().split('#')[1] || ''
const tocActive = await page.locator('.guide-nav-item.active').count()
hash && tocActive === 1
  ? ok(`переход по оглавлению: якорь #${decodeURIComponent(hash)}, пункт подсвечен`)
  : fail('руководство-оглавление-переход', `hash=${hash}, active=${tocActive}`)
// переход по ссылке статьи в раздел портала — без перезагрузки страницы
await page.evaluate(() => { window.__spaMarker = 'ok' })
await page.locator('.guide-body a[data-spa-link]').first().click()
await page.waitForTimeout(700)
const spaKept = await page.evaluate(() => window.__spaMarker === 'ok')
const urlAfter = page.url()
spaKept && urlAfter.includes('/employees')
  ? ok('переход по ссылке статьи в раздел портала без перезагрузки')
  : fail('руководство-ссылка', `url=${urlAfter}, spa=${spaKept}`)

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

// 8. Пагинация: общее число, размер страницы, выбор конкретной страницы
await page.goto(`${BASE}/correspondence`, { waitUntil: 'networkidle' })
await page.waitForTimeout(900)
const pagInfo = (await page.locator('.pagination-info').first().textContent()).replace(/\s+/g, ' ').trim()
const RE_TOTAL = /из \d+$/
RE_TOTAL.test(pagInfo) ? ok(`пагинация: «${pagInfo}»`) : fail('пагинация', pagInfo)
const numBtns = await page.locator('.page-number').count()
numBtns >= 3 ? ok(`пагинация: номера страниц (кнопок ${numBtns})`) : fail('номера страниц', `кнопок=${numBtns}`)
// переход к конкретной странице кнопкой
await page.locator('.page-number', { hasText: /^3$/ }).first().click()
await page.waitForTimeout(900)
const activeAfterClick = (await page.locator('.page-number.active').first().textContent()).trim()
activeAfterClick === '3' ? ok('пагинация: клик по номеру страницы') : fail('клик по номеру', `active=${activeAfterClick}`)
// переход к конкретной странице вводом (страница 2 есть при любом размере страницы)
await page.locator('.page-jump-input').first().fill('2')
await page.keyboard.press('Enter')
await page.waitForTimeout(1000)
const activeAfterJump = (await page.locator('.page-number.active').first().textContent()).trim()
activeAfterJump === '2' ? ok('пагинация: переход к странице вводом') : fail('переход вводом', `active=${activeAfterJump}`)
// размер страницы
await page.locator('.page-size-select').first().selectOption('100')
await page.waitForTimeout(1000)
const sizeInfo = (await page.locator('.pagination-info').first().textContent()).replace(/\s+/g, ' ').trim()
const RE_RANGE = /1–100 из \d+/
RE_RANGE.test(sizeInfo) ? ok(`пагинация: размер страницы 100 («${sizeInfo}»)`) : fail('размер страницы', sizeInfo)
// на последней странице «Вперёд» заблокирована
const lastBtn = page.locator('.page-number').last()
await lastBtn.click()
await page.waitForTimeout(1000)
const fwdDisabled = await page.locator('.pagination-nav .btn', { hasText: 'Вперёд' }).first().isDisabled()
fwdDisabled ? ok('пагинация: на последней странице «Вперёд» заблокирована') : fail('Вперёд', 'кнопка активна')

// Возвращаем размер страницы по умолчанию: выбор сохраняется в профиле,
// иначе следующий прогон увидит другое число страниц.
await page.locator('.page-size-select').first().selectOption('50')
await page.waitForTimeout(900)

await browser.close()
console.log(`\n${passed} проверок пройдено, ошибок: ${errors.length}`)
if (errors.length) { console.log('ОШИБКИ:'); errors.forEach((e) => console.log('  ' + e)); process.exit(1) }
