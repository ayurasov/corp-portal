// Съёмка скриншотов разделов портала для онлайн-руководства (public/guide/).
// Скриншоты «живые» — с реального стенда и данными.
import { mkdirSync } from 'node:fs'
import { chromium } from '/home/ayurasov/vacation-planner/web/node_modules/playwright/index.mjs'

const BASE = 'http://192.168.2.129:4090'
const OUT = '/home/ayurasov/corp-portal/public/guide'
mkdirSync(OUT, { recursive: true })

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
  await page.goto(`${BASE}${path}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(wait)
  if (before) await before()
  await page.screenshot({ path: `${OUT}/${name}.png` })
  console.log(`✓ ${name}`)
}

await shot('/home', 'home')
await shot('/employees', 'employees')
await shot('/structure', 'structure')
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
await page.screenshot({ path: `${OUT}/search.png` })
console.log('✓ search')

await browser.close()
console.log('done')
