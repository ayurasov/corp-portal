// Проверка возможностей v1.4.0: настройки пользователя, профиль, администрирование.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v140.mjs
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

const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  if (m.type() === 'error' && !at.includes('favicon') && !m.text().includes('401')) errors.push(`console: ${m.text()}`)
})
await login(page)

// --- Настройки пользователя ---
await page.goto(`${BASE}/settings`, { waitUntil: 'networkidle' })
await page.waitForTimeout(900)

const tabs = await page.locator('[role="tab"]').allInnerTexts()
const tabLabels = tabs.map((t) => t.trim())
;['Вид', 'Уведомления', 'О программе'].every((label) => tabLabels.includes(label))
  ? ok(`вкладки настроек: ${tabLabels.join(', ')}`)
  : fail(`вкладки настроек: ${tabLabels.join(', ')}`)

// Тема: переключение сохраняется на сервере и переживает перезагрузку
const patchStatuses = []
page.on('response', (res) => {
  if (res.url().includes('/api/preferences') && res.request().method() === 'PATCH') patchStatuses.push(res.status())
})
const themeBefore = await page.evaluate(() => document.documentElement.dataset.theme)
await page.locator('.segmented button', { hasText: 'Тёмная' }).first().click()
await page.waitForTimeout(1200)
const themeDark = await page.evaluate(() => document.documentElement.dataset.theme)
themeDark === 'dark' ? ok('тема переключилась на тёмную') : fail(`тема после переключения: ${themeDark}`)
patchStatuses.includes(200) ? ok('настройки сохранены на сервере (PATCH /api/preferences → 200)') : fail(`PATCH /api/preferences: ${patchStatuses.join(',') || 'нет ответа'}`)

await page.reload({ waitUntil: 'networkidle' })
await page.waitForTimeout(900)
const themeAfterReload = await page.evaluate(() => document.documentElement.dataset.theme)
themeAfterReload === 'dark' ? ok('тема сохранилась после перезагрузки') : fail(`тема после перезагрузки: ${themeAfterReload}`)

// Возвращаем тему как была — стенд не должен остаться в тёмной теме
await page.locator('.segmented button', { hasText: 'Светлая' }).first().click()
await page.waitForTimeout(1000)
const themeRestored = await page.evaluate(() => document.documentElement.dataset.theme)
themeRestored === (themeBefore || 'light') ? ok('тема возвращена к исходной') : fail(`тема после возврата: ${themeRestored}`)

// --- Профиль ---
await page.goto(`${BASE}/home`, { waitUntil: 'networkidle' })
await page.waitForTimeout(600)
await page.click('.current-user')
await page.waitForTimeout(400)
const profileItem = page.locator('button[aria-label="Открыть профиль"]')
if (await profileItem.count()) {
  await profileItem.click()
  await page.waitForTimeout(800)
  const dialog = page.locator('[role="dialog"][aria-label="Профиль"]')
  if (await dialog.count()) {
    const text = await dialog.innerText()
    if (/Роль/.test(text) && /Логин/.test(text)) ok('профиль открыт: есть роль и логин')
    else fail('профиль открыт, но нет строк «Роль»/«Логин»')
  } else {
    fail('окно профиля не открылось')
  }
  await page.keyboard.press('Escape')
  await page.waitForTimeout(400)
} else {
  fail('пункт «Профиль» в меню пользователя не найден')
}

// --- Администрирование: пользователи ---
await page.goto(`${BASE}/admin?tab=users`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)

const adminTabs = (await page.locator('.toolbar').first().locator('button').allInnerTexts()).map((t) => t.trim()).filter(Boolean)
;['Пользователи', 'Структура', 'Настройки', 'Интеграции', 'Аудит'].every((t) => adminTabs.includes(t))
  ? ok(`вкладки администрирования: ${adminTabs.join(', ')}`)
  : fail(`вкладки администрирования: ${adminTabs.join(', ')}`)

const roleOptions = (await page.locator('select[aria-label="Фильтр по роли"] option').allInnerTexts()).map((t) => t.trim())
roleOptions.includes('Руководители') ? ok('фильтр ролей содержит «Руководители»') : fail(`фильтр ролей: ${roleOptions.join(', ')}`)

const summaryText = await page.locator('.users-summary').innerText()
if (/Руководителей/.test(summaryText) && /Администраторов/.test(summaryText)) {
  ok('сводка показывает администраторов и руководителей')
} else {
  fail(`сводка: ${summaryText.replace(/\s+/g, ' ')}`)
}

const exportHref = await page.locator('a[aria-label="Выгрузить список пользователей в CSV"]').getAttribute('href')
exportHref && exportHref.includes('/users/export') ? ok('экспорт списка ведёт на серверный CSV') : fail(`экспорт списка: ${exportHref}`)

;(await page.locator('button[aria-label="Загрузить учётные записи из CSV"]').count()) > 0
  ? ok('есть кнопка «Импорт CSV»')
  : fail('кнопка «Импорт CSV» не найдена')

// Форма правки: роль «Руководитель» и область видимости.
// Свою учётную запись править нельзя (самозащита) — берём чужую строку.
const editBtn = page.locator('table.grid tbody tr')
  .filter({ hasNotText: 'это вы' })
  .locator('button[aria-label="Редактировать"]')
  .first()
if (await editBtn.count()) {
  await editBtn.click()
  await page.waitForTimeout(700)
  const formRoles = (await page.locator('#u-role option').allInnerTexts()).map((t) => t.trim())
  formRoles.some((t) => /Руководитель/.test(t)) ? ok('в форме есть роль «Руководитель»') : fail(`роли в форме: ${formRoles.join(', ')}`)

  await page.selectOption('#u-role', 'manager')
  await page.waitForTimeout(400)
  const scope = page.locator('#u-scope')
  if (await scope.count()) {
    const scopeOptions = (await scope.locator('option').allInnerTexts()).map((t) => t.trim())
    scopeOptions.length === 2 ? ok(`область видимости: ${scopeOptions.join(' / ')}`) : fail(`область видимости: ${scopeOptions.join(', ')}`)
  } else {
    fail('поле области видимости не появилось для роли «Руководитель»')
  }
  await page.keyboard.press('Escape')
  await page.waitForTimeout(400)
} else {
  fail('кнопка «Редактировать» в списке пользователей не найдена')
}

// История изменений учётной записи
const historyBtn = page.locator('button[aria-label="История изменений"]').first()
if (await historyBtn.count()) {
  await historyBtn.click()
  await page.waitForTimeout(900)
  const historyDialog = page.locator('[role="dialog"]').filter({ hasText: 'История изменений' })
  ;(await historyDialog.count()) > 0 ? ok('окно истории изменений открывается') : fail('окно истории изменений не открылось')
  await page.keyboard.press('Escape')
  await page.waitForTimeout(400)
} else {
  fail('кнопка «История изменений» не найдена')
}

// --- Журнал аудита: серверный экспорт ---
await page.goto(`${BASE}/admin?tab=audit`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1200)
const auditHref = await page.locator('a[aria-label="Выгрузить журнал аудита в CSV"]').getAttribute('href')
auditHref && auditHref.includes('/users/audit/export')
  ? ok('экспорт журнала аудита ведёт на серверный CSV')
  : fail(`экспорт журнала: ${auditHref}`)

// --- Состояние системы ---
const health = await page.evaluate(async () => {
  const res = await fetch('/api/system/health', { credentials: 'include' })
  return { status: res.status, body: await res.json() }
})
health.status === 200 && health.body?.status === 'ok'
  ? ok('состояние системы: ok')
  : fail(`состояние системы: ${health.status} ${JSON.stringify(health.body?.status)}`)

// --- Ошибок в консоли нет ---
errors.length === 0 ? ok('ошибок в консоли нет') : fail(`ошибки: ${errors.join(' | ')}`)

await browser.close()
console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
process.exit(failed === 0 ? 0 : 1)
