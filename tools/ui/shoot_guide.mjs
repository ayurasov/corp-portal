// Съёмка скриншотов разделов портала для онлайн-руководства (public/guide/).
// Скриншоты «живые» — с реального стенда и данными.
//
// Отбор по именам: CP_ONLY=sync- node tools/ui/shoot_guide.mjs снимет только
// снимки, чьё имя начинается с указанных префиксов (через запятую). Остальные
// снимки не трогаются — это удобно, когда меняется один раздел руководства.
import { chmodSync, mkdirSync } from 'node:fs'
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'

const BASE = 'http://192.168.2.129:4090'
const OUT = '/home/ayurasov/corp-portal/public/guide'
const ONLY = (process.env.CP_ONLY || '').split(',').map((s) => s.trim()).filter(Boolean)
mkdirSync(OUT, { recursive: true })

/** Пропустить снимок: задан отбор и имя ему не подходит. */
const skip = (name) => ONLY.length > 0 && !ONLY.some((prefix) => name.startsWith(prefix))

// Chromium создаёт файлы с правами 600 — веб-сервер в контейнере их не прочитает
// (nginx отдаёт 403). Поэтому права выставляем явно.
function save(file) {
  chmodSync(`${OUT}/${file}.png`, 0o644)
}

const browser = await chromium.launch({
  executablePath: '/home/ayurasov/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome',
  args: ['--no-sandbox'],
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1.5 })

await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
await page.fill('#login', 'admin')
await page.fill('#password', 'admin123')
await page.click('button[type="submit"]')
await page.waitForSelector('.sidebar', { timeout: 15000 })
await page.waitForTimeout(800)

async function shot(path, name, { wait = 900, before = null } = {}) {
  if (skip(name)) return
  await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(wait)
  if (before) await before()
  await page.screenshot({ path: `${OUT}/${name}.png` })
  save(name)
  console.log(`✓ ${name}`)
}

await shot('/home', 'home')
await shot('/employees', 'employees')
await shot('/structure', 'structure')
// Структура: оргсхема, схема «Люди» и таблица (v1.8.0, порция 4).
// Вид задаётся глубокой ссылкой, а схему вписываем в окно, чтобы она целиком
// поместилась на снимке.
const fitChart = async () => {
  const fit = page.locator('[data-testid="structure-fit"]')
  if (await fit.count()) {
    await fit.click()
    await page.waitForTimeout(1200)
  }
}
await shot('/structure?view=chart', 'structure-chart', { wait: 1800, before: fitChart })
// Схема «Люди» в полном масштабе с двумя уровнями — так карточки читаются
const compactPeople = async () => {
  const levels = page.locator('[data-testid="structure-levels"]')
  if (await levels.count()) {
    await levels.selectOption('2')
    await page.waitForTimeout(900)
  }
}
await shot('/structure?view=people', 'structure-people', { wait: 1800, before: compactPeople })
await shot('/structure?view=table', 'structure-table', { wait: 1500 })
await shot('/documents', 'documents')
await shot('/correspondence', 'correspondence')
await shot('/calendar', 'calendar')
await shot('/analytics', 'analytics', { wait: 1800 })

// поиск: раскрытый дропдаун с группами результатов
await page.goto(`${BASE}/`, { waitUntil: 'networkidle' })
await page.waitForTimeout(600)
const input = page.locator('input[placeholder*="Поиск"], input[placeholder*="поиск"]').first()
await input.click()
await input.fill('регламент')
await page.waitForTimeout(1500)
if (!skip('search')) {
  await page.screenshot({ path: `${OUT}/search.png` })
  save('search')
  console.log('✓ search')
}

// Корпоративные реестры (v1.5.0)
await shot('/counterparties', 'counterparties', { wait: 1500 })
await shot('/software', 'software', { wait: 1500 })
await shot('/infrastructure', 'infrastructure', { wait: 1500 })
await shot('/media', 'media', { wait: 1500 })
await shot('/stands', 'stands', { wait: 1500 })

// Массовые операции: выбраны две записи, над таблицей панель (v1.6.0)
await page.goto(`${BASE}/software`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const rowBoxes = page.locator('td.pick-cell input[type="checkbox"]')
if (await rowBoxes.count() >= 2) {
  await rowBoxes.nth(0).check()
  await rowBoxes.nth(1).check()
  await page.waitForTimeout(600)
}
if (!skip('bulk')) {
  await page.screenshot({ path: `${OUT}/bulk.png` })
  save('bulk')
  console.log('✓ bulk')
}

// Извещения: лента с закреплением и непрочитанными (v1.6.0)
await shot('/announcements', 'announcements', { wait: 1500 })

// Визуальный редактор текста: предпросмотр в окне нового извещения (v1.6.0)
await page.goto(`${BASE}/announcements`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const createButton = page.locator('button:has-text("Новое извещение"), button:has-text("Создать")').first()
if (await createButton.count()) {
  await createButton.click()
  await page.waitForTimeout(600)
  const editor = page.locator('.md-textarea').first()
  if (await editor.count()) {
    await editor.fill('## Порядок работы\n\n**Важно:** срок сдачи — до пятницы.\n\n- подготовить проект\n- согласовать с юристами\n\n> Напоминание придёт за день до срока.')
    await page.locator('button:has-text("Предпросмотр")').first().click()
    await page.waitForTimeout(500)
  }
}
if (!skip('editor')) {
  await page.screenshot({ path: `${OUT}/editor.png` })
  save('editor')
  console.log('✓ editor')
}
await page.keyboard.press('Escape')

// Настройки уведомлений: тихие часы и порог напоминаний (v1.6.0)
await page.goto(`${BASE}/settings`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1000)
const notifTab = page.locator('button:has-text("Уведомления"), [role="tab"]:has-text("Уведомления")').first()
if (await notifTab.count()) {
  await notifTab.click()
  await page.waitForTimeout(900)
}
if (!skip('notifications')) {
  await page.screenshot({ path: `${OUT}/notifications.png` })
  save('notifications')
  console.log('✓ notifications')
}

// Администрирование: вкладка пользователей (фильтры, сводка, экспорт/импорт)
await shot('/admin?tab=users', 'admin-users', { wait: 1500 })

// Администрирование: вкладка «Перенос» структуры (v1.8.0, порция 5а).
// Пример из файла только проверяется — ничего не применяется.
if (!skip('structure-transfer')) {
  await page.goto(`${BASE}/admin?tab=structure`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1500)
  const transferTab = page.locator('.view-toggle button:has-text("Перенос")').first()
  if (await transferTab.count()) {
    await transferTab.click()
    const panel = page.locator('.structure-transfer')
    await panel.locator('textarea').first().waitFor({ timeout: 10000 })
    await panel.locator('button:has-text("Вставить пример")').first().click()
    await panel.locator('button:has-text("Проверить")').first().click()
    await panel.locator('table.grid').first().waitFor({ timeout: 15000 }).catch(() => null)
    await page.waitForTimeout(600)
    await page.screenshot({ path: `${OUT}/structure-transfer.png` })
    save('structure-transfer')
    console.log('✓ structure-transfer')
  } else {
    console.log('✗ structure-transfer: вкладка «Перенос» не найдена')
  }
}

// Администрирование: вкладка «Перенос сотрудников» (v1.8.0, порция 5б).
// Пример из файла только проверяется — ничего не применяется.
if (!skip('employees-transfer')) {
  await page.goto(`${BASE}/admin?tab=structure`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1500)
  const employeesTab = page.locator('.view-toggle button:has-text("Перенос сотрудников")').first()
  if (await employeesTab.count()) {
    await employeesTab.click()
    const panel = page.locator('.employees-transfer')
    await panel.locator('textarea').first().waitFor({ timeout: 10000 })
    await panel.locator('button:has-text("Вставить пример")').first().click()
    await panel.locator('[data-testid="employees-transfer-check"]').click()
    await panel.locator('[data-testid="employees-transfer-plan"]').waitFor({ timeout: 15000 }).catch(() => null)
    await page.waitForTimeout(600)
    await page.screenshot({ path: `${OUT}/employees-transfer.png` })
    save('employees-transfer')
    console.log('✓ employees-transfer')
  } else {
    console.log('✗ employees-transfer: вкладка «Перенос сотрудников» не найдена')
  }
}

// Администрирование: состояние системы
await shot('/admin?tab=health', 'health', { wait: 1500 })

// Живая синхронизация со старым порталом (v1.7.0): четыре блока вкладки.
// Снимаем саму карточку блока, а не видимую область: нижний блок страницы
// прокрутить к верху нельзя (страница кончается), и снимок «Сверки» совпал бы
// со снимком «Конфликтов».
await page.goto(`${BASE}/admin?tab=sync`, { waitUntil: 'networkidle' })
await page.waitForTimeout(2500)
const blockShot = async (title, name) => {
  if (skip(name)) return
  const heading = page.locator('h3.sync-block-title', { hasText: title }).first()
  if (!(await heading.count())) {
    console.log(`✗ ${name}: блок «${title}» не найден`)
    return
  }
  // карточка блока — по точному классу: у шапки блока класс «sync-block-head»
  const card = heading.locator(
    'xpath=ancestor::div[contains(concat(" ", normalize-space(@class), " "), " sync-block ")][1]')
  await card.scrollIntoViewIfNeeded()
  await page.waitForTimeout(400)
  await card.screenshot({ path: `${OUT}/${name}.png` })
  save(name)
  console.log(`✓ ${name}`)
}
await blockShot('Источники', 'sync-sources')
await blockShot('Журнал', 'sync-journal')
await blockShot('Конфликты', 'sync-conflicts')
await blockShot('Сверка', 'sync-reconcile')

// Настройки пользователя: тема, плотность, размер страницы
await shot('/settings', 'settings', { wait: 1200 })

// Профиль: меню пользователя в шапке → «Профиль»
await page.goto(`${BASE}/home`, { waitUntil: 'networkidle' })
await page.waitForTimeout(600)
await page.click('.current-user')
await page.waitForTimeout(400)
await page.click('button[aria-label="Открыть профиль"]')
await page.waitForTimeout(900)
if (!skip('profile')) {
  await page.screenshot({ path: `${OUT}/profile.png` })
  save('profile')
  console.log('✓ profile')
}

// Поиск по содержимому вложений (v1.6.1): область «Содержимое» и фрагмент найденного
const candidates = ['регламент', 'приказ', 'договор', 'служба', 'отдел', 'порядок']
let contentQuery = ''
for (const q of candidates) {
  const found = await page.evaluate(async (query) => {
    const res = await fetch(`/api/documents?scope=content&perPage=3&q=${encodeURIComponent(query)}`, { credentials: 'include' })
    const data = await res.json().catch(() => null)
    return (data?.items || []).some((item) => item.snippet)
  }, q)
  if (found) {
    contentQuery = q
    break
  }
}
await page.goto(`${BASE}/documents`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
if (contentQuery) {
  const scope = page.locator('button:has-text("Содержимое"), label:has-text("Содержимое"), [role="radio"]:has-text("Содержимое")').first()
  if (await scope.count()) await scope.click()
  // поле поиска самой библиотеки: шапка портала тоже внутри .app-main
  const searchInput = page.locator('main.app-content input[type="search"]').first()
  if (await searchInput.count()) {
    await searchInput.fill(contentQuery)
    await page.waitForTimeout(1500)
  }
}
if (!skip('content-search')) {
  await page.screenshot({ path: `${OUT}/content-search.png` })
  save('content-search')
  console.log(`✓ content-search${contentQuery ? ` (запрос: ${contentQuery})` : ' (подходящий запрос не найден)'}`)
}

// Печатная форма карточки сотрудника (v1.6.1)
const employeeId = await page.evaluate(async () => {
  const res = await fetch('/api/employees/directory', { credentials: 'include' })
  const data = await res.json().catch(() => null)
  return data?.items?.[0]?.id || null
})
if (employeeId) {
  await shot(`/print/employee/${employeeId}`, 'print-employee', { wait: 1800 })
} else {
  console.log('✗ print-employee: справочник сотрудников пуст')
}

// Печатная форма реестра (v1.6.1): весь отфильтрованный список
await shot('/print/registry/stands', 'print-registry', { wait: 1800 })

await browser.close()
console.log('done')
