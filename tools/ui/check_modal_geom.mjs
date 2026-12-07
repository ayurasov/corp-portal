// Проверка: кнопки окна прижаты вправо; предпросмотр растёт по высоте
// при развороте на весь экран.
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'
const BASE = 'http://192.168.2.129:4090'
const browser = await chromium.launch({
  executablePath: '/home/ayurasov/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome',
  args: ['--no-sandbox'],
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
await page.goto(`${BASE}/login`, { waitUntil: 'networkidle' })
await page.fill('#login', 'admin'); await page.fill('#password', 'admin123')
await page.click('button[type="submit"]')
await page.waitForSelector('.sidebar', { timeout: 15000 })

// 1. Кнопки прижаты к правому краю шапки
await page.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
await page.waitForTimeout(600)
await page.locator('.employee-card, table.grid tbody tr').first().click()
await page.waitForSelector('.detail-modal')
const geom = await page.evaluate(() => {
  const modal = document.querySelector('.detail-modal').getBoundingClientRect()
  const actions = document.querySelector('.detail-modal .panel-header-actions').getBoundingClientRect()
  return { modalRight: modal.right, actionsRight: actions.right, modalLeft: modal.left, actionsLeft: actions.left }
})
const gap = geom.modalRight - geom.actionsRight
console.log(`шапка: правый край окна ${geom.modalRight.toFixed(0)}px, кнопок ${geom.actionsRight.toFixed(0)}px, зазор ${gap.toFixed(1)}px`)
console.log(gap >= -1 && gap <= 24 ? '✓ кнопки прижаты к правому краю' : '✗ кнопки не прижаты')
await page.keyboard.press('Escape')

// 2. Предпросмотр: высота iframe в обычном и развёрнутом виде
await page.goto(`${BASE}/documents`, { waitUntil: 'networkidle' })
await page.waitForTimeout(700)
await page.locator('button[title="Предпросмотр"]').first().click()
try {
  await page.waitForSelector('.detail-modal iframe', { timeout: 60000 })
} catch { console.log('✗ предпросмотр не открылся'); await browser.close(); process.exit(1) }
const normal = await page.evaluate(() => document.querySelector('.detail-modal iframe').getBoundingClientRect().height)
await page.locator('.detail-modal [aria-label="Развернуть на весь экран"]').click()
await page.waitForTimeout(400)
const full = await page.evaluate(() => document.querySelector('.detail-modal iframe').getBoundingClientRect().height)
const modalFull = await page.evaluate(() => document.querySelector('.detail-modal').getBoundingClientRect().height)
console.log(`iframe: обычный ${normal.toFixed(0)}px → развёрнутый ${full.toFixed(0)}px (окно ${modalFull.toFixed(0)}px, вьюпорт 900)`)
console.log(full > normal + 100 && Math.abs(modalFull - 900) < 4 ? '✓ предпросмотр растёт и по высоте' : '✗ высота не растёт')

// 3. Кнопки прижаты вправо и в развёрнутом окне
const geom2 = await page.evaluate(() => {
  const modal = document.querySelector('.detail-modal').getBoundingClientRect()
  const actions = document.querySelector('.detail-modal .panel-header-actions').getBoundingClientRect()
  return modal.right - actions.right
})
console.log(geom2 >= -1 && geom2 <= 24 ? '✓ в развёрнутом окне кнопки прижаты вправо' : `✗ зазор ${geom2}px`)

await browser.close()
