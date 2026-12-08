// Проверка возможностей v1.6.1: поиск по содержимому вложений и печатные формы
// (карточка сотрудника, реестр).
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v161.mjs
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

/** Загрузка файла в библиотеку: FormData с полем file. */
const upload = (page, { fileName, content, title, category }) => page.evaluate(async ({ fileName, content, title, category }) => {
  const form = new FormData()
  form.append('file', new Blob([content], { type: 'text/plain' }), fileName)
  form.append('title', title)
  if (category) form.append('category', category)
  // С v1.7.1 сервер проверяет CSRF: токен берём перед загрузкой.
  const tokenRes = await fetch('/api/auth/csrf', { credentials: 'include' })
  const tokenData = await tokenRes.json().catch(() => null)
  const res = await fetch('/api/documents', {
    method: 'POST',
    credentials: 'include',
    body: form,
    headers: tokenData?.csrfToken ? { 'X-CSRF-Token': tokenData.csrfToken } : {},
  })
  const text = await res.text()
  let data = null
  try { data = JSON.parse(text) } catch { data = text }
  return { status: res.status, data }
}, { fileName, content, title, category })

const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  // 400/403 в консоли дают намеренные проверки отказа — их не считаем.
  const expected = ['favicon', '401', '403', '400']
  if (m.type() === 'error' && !expected.some((part) => at.includes(part) || m.text().includes(part))) {
    errors.push(`console: ${m.text()}`)
  }
})
await login(page)

// --- Индекс текста документов ---
const indexBefore = await api(page, '/documents/text-index')
if (indexBefore.status === 200 && typeof indexBefore.data?.total === 'number' && indexBefore.data?.byStatus) {
  ok(`индекс текста: всего ${indexBefore.data.total}, проиндексировано ${indexBefore.data.indexed}`)
} else {
  fail(`индекс текста: неожиданный ответ ${indexBefore.status} — ${JSON.stringify(indexBefore.data)?.slice(0, 160)}`)
}

// --- Поиск по содержимому: загружаем документ с уникальным словом ---
const phrase = `спецслово${Date.now()}`
const uploaded = await upload(page, {
  fileName: `proverka-${Date.now()}.txt`,
  content: `Служебная проверка поиска по содержимому.\nКлючевое слово: ${phrase}.\nКонец документа.`,
  title: `Проверка v1.6.1 ${Date.now()}`,
  category: 'Проверки',
})
const docId = uploaded.data?.id
if (uploaded.status === 201 && docId) {
  ok('документы: тестовый файл загружен')
  const byContent = await api(page, `/documents?scope=content&q=${encodeURIComponent(phrase)}`)
  const items = byContent.data?.items || []
  const hit = items.find((item) => item.id === docId)
  if (byContent.status === 200 && hit) {
    ok('поиск: scope=content находит документ по слову из содержимого')
    if (Array.isArray(hit.matchedIn) && hit.matchedIn.includes('content')) ok('поиск: в ответе есть matchedIn: content')
    else fail(`поиск: matchedIn не содержит content (${JSON.stringify(hit.matchedIn)})`)
    if (typeof hit.snippet === 'string' && hit.snippet.toLowerCase().includes(phrase.toLowerCase())) {
      ok('поиск: фрагмент содержит найденное слово')
    } else {
      fail(`поиск: фрагмент без найденного слова (${JSON.stringify(hit.snippet)?.slice(0, 120)})`)
    }
  } else {
    fail(`поиск: scope=content вернул ${byContent.status}, записей ${items.length}`)
  }
  const byTitle = await api(page, `/documents?scope=title&q=${encodeURIComponent(phrase)}`)
  ;(byTitle.data?.items || []).length === 0
    ? ok('поиск: scope=title по слову из содержимого ничего не находит')
    : fail(`поиск: scope=title нашёл ${(byTitle.data?.items || []).length} записей`)
  const byAll = await api(page, `/documents?scope=all&q=${encodeURIComponent(phrase)}`)
  ;(byAll.data?.items || []).some((item) => item.id === docId)
    ? ok('поиск: scope=all находит документ по содержимому')
    : fail(`поиск: scope=all не нашёл документ (${byAll.status})`)
  const search = await api(page, `/search?q=${encodeURIComponent(phrase)}`)
  const files = search.data?.files || []
  const searchHit = files.find((item) => item.id === docId)
  if (searchHit) {
    ok('глобальный поиск: файл найден по содержимому')
    if (Array.isArray(searchHit.matchedIn) && searchHit.matchedIn.includes('content')) ok('глобальный поиск: matchedIn содержит content')
    else fail(`глобальный поиск: matchedIn без content (${JSON.stringify(searchHit.matchedIn)})`)
  } else {
    fail(`глобальный поиск: файл не найден (${search.status}, файлов ${files.length})`)
  }
  const indexAfter = await api(page, '/documents/text-index')
  const okBefore = Number(indexBefore.data?.byStatus?.ok || 0)
  const okAfter = Number(indexAfter.data?.byStatus?.ok || 0)
  okAfter > okBefore
    ? ok(`индекс текста: счётчик ok вырос (${okBefore} → ${okAfter})`)
    : fail(`индекс текста: счётчик ok не изменился (${okBefore} → ${okAfter})`)
} else {
  fail(`документы: загрузка тестового файла вернула ${uploaded.status} — ${JSON.stringify(uploaded.data)?.slice(0, 160)}`)
}

// --- Интерфейс библиотеки: область поиска ---
await page.goto(`${BASE}/documents`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const docsText = (await page.locator('.app-main').innerText()).replace(/\s+/g, ' ')
if (/Содержимое/i.test(docsText) && /Везде/i.test(docsText)) ok('документы: есть переключатель области поиска')
else fail('документы: нет переключателя области поиска («Содержимое» / «Везде»)')

if (docId) {
  const scopeButton = page.locator('button:has-text("Содержимое"), label:has-text("Содержимое"), [role="radio"]:has-text("Содержимое")').first()
  // поле поиска самой библиотеки: шапка портала тоже внутри .app-main
  const searchInput = page.locator('main.app-content input[type="search"]').first()
  if (await scopeButton.count() && await searchInput.count()) {
    await scopeButton.click()
    await searchInput.fill(phrase)
    await page.waitForTimeout(1500)
    const found = (await page.locator('main.app-content').innerText()).replace(/\s+/g, ' ')
    if (/найдено в содержимом/i.test(found)) {
      ok('документы: поиск по содержимому показывает найденный документ с пометкой')
    } else {
      fail(`документы: в списке нет пометки «найдено в содержимом» (${found.slice(0, 160)})`)
    }
  } else {
    fail(`документы: не найдены переключатель области (${await scopeButton.count()}) или поле поиска (${await searchInput.count()})`)
  }

  // --- Глобальный поиск в шапке ---
  const topSearch = page.locator('.topbar input').first()
  if (await topSearch.count()) {
    await topSearch.fill(phrase)
    await page.waitForTimeout(1500)
    const dropdown = page.locator('.search-dropdown').first()
    const dropdownText = (await dropdown.count() ? await dropdown.innerText() : '').replace(/\s+/g, ' ')
    if (/в содержимом/i.test(dropdownText)) ok('глобальный поиск: файл помечен «в содержимом»')
    else fail(`глобальный поиск: пометки «в содержимом» нет (${dropdownText.slice(0, 120)})`)
    await page.keyboard.press('Escape')
  } else {
    fail('глобальный поиск: поле поиска в шапке не найдено')
  }
}

// --- Печатная форма реестра: API ---
const printAll = await api(page, '/stands/print')
if (printAll.status === 200 && Array.isArray(printAll.data?.columns) && Array.isArray(printAll.data?.rows)) {
  ok(`печать реестра: /stands/print отдал ${printAll.data.rows.length} строк`)
  if (printAll.data.rows.length === printAll.data.total) ok('печать реестра: total совпадает с числом строк')
  else fail(`печать реестра: total ${printAll.data.total} ≠ строк ${printAll.data.rows.length}`)
  if (typeof printAll.data.title === 'string' && printAll.data.title) ok(`печать реестра: название «${printAll.data.title}»`)
  else fail('печать реестра: нет названия реестра')
} else {
  fail(`печать реестра: неожиданный ответ ${printAll.status} — ${JSON.stringify(printAll.data)?.slice(0, 160)}`)
}
const csv = await api(page, '/stands/export?format=csv')
// CSV пишется с переводом строки CRLF — «\r» в конце первой строки убираем.
const csvHeaders = String(csv.data || '').replace(/^\ufeff/, '').split('\n')[0].replace(/\r$/, '').split(';')
const printHeaders = (printAll.data?.columns || []).map((column) => column.header)
if (csvHeaders.length && csvHeaders.join(';') === printHeaders.join(';')) {
  ok('печать реестра: заголовки колонок совпадают с выгрузкой')
} else {
  fail(`печать реестра: заголовки отличаются — печать [${printHeaders.join(', ')}], выгрузка [${csvHeaders.join(', ')}]`)
}
const stands = await api(page, '/stands?perPage=2')
const standId = stands.data?.items?.[0]?.id
if (standId) {
  const printIds = await api(page, `/stands/print?ids=${standId}`)
  printIds.status === 200 && printIds.data?.total === 1
    ? ok('печать реестра: по ids печатаются только выбранные записи')
    : fail(`печать реестра: по ids вернул ${printIds.status}, записей ${printIds.data?.total}`)
} else {
  fail('печать реестра: не нашли запись стенда для проверки ids')
}
const printEmpty = await api(page, `/stands/print?q=${encodeURIComponent('несуществующаязапись')}`)
printEmpty.status === 200 && printEmpty.data?.total === 0 && (printEmpty.data?.rows || []).length === 0
  ? ok('печать реестра: пустой результат отдаётся без ошибки')
  : fail(`печать реестра: пустой результат вернул ${printEmpty.status}, записей ${printEmpty.data?.total}`)
const printBad = await api(page, '/stands/print?ids=abc')
printBad.status === 400 ? ok('печать реестра: некорректный ids отклонён (400)') : fail(`печать реестра: некорректный ids вернул ${printBad.status}`)
const infraPrint = await api(page, '/infrastructure/print')
infraPrint.status === 200
  ? ok('печать реестра: инфраструктура доступна с полномочием infra.view')
  : fail(`печать реестра: инфраструктура вернула ${infraPrint.status}`)

// --- Печатная форма реестра: интерфейс ---
await page.goto(`${BASE}/print/registry/stands`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const sheet = page.locator('.print-sheet').first()
if (await sheet.count()) {
  ok('печать реестра: лист отрендерен')
  ;(await page.locator('.sidebar, .topbar').count()) === 0
    ? ok('печать реестра: экран открыт без оболочки портала')
    : fail('печать реестра: на экране печати видна оболочка портала')
  const table = page.locator('.print-table').first()
  if (await table.count()) {
    const th = await table.locator('thead th').count()
    const tr = await table.locator('tbody tr').count()
    th === printHeaders.length
      ? ok(`печать реестра: в шапке ${th} колонок`)
      : fail(`печать реестра: колонок в шапке ${th}, ожидали ${printHeaders.length}`)
    tr > 0 ? ok(`печать реестра: в таблице ${tr} строк`) : fail('печать реестра: таблица пустая')
  } else {
    fail('печать реестра: таблица не найдена')
  }
  const toolbar = page.locator('.print-toolbar').first()
  if (await toolbar.count()) {
    const toolbarText = (await toolbar.innerText()).replace(/\s+/g, ' ')
    if (/Печать/i.test(toolbarText)) ok('печать реестра: на панели есть кнопка «Печать»')
    else fail(`печать реестра: на панели нет кнопки «Печать» (${toolbarText.slice(0, 80)})`)
    await page.emulateMedia({ media: 'print' })
    const hidden = await toolbar.evaluate((el) => getComputedStyle(el).display === 'none')
    hidden ? ok('печать реестра: панель действий скрыта на бумаге') : fail('печать реестра: панель действий попадает на бумагу')
    await page.emulateMedia({ media: 'screen' })
  } else {
    fail('печать реестра: панель действий не найдена')
  }
  const metaText = (await page.locator('.print-meta').first().count()
    ? await page.locator('.print-meta').first().innerText()
    : '').replace(/\s+/g, ' ')
  if (/Сформировано/i.test(metaText)) ok('печать реестра: есть подпись «Сформировано»')
  else fail(`печать реестра: подписи нет (${metaText.slice(0, 80)})`)
} else {
  fail('печать реестра: лист .print-sheet не найден')
}

// --- Печатная форма карточки сотрудника ---
const directory = await api(page, '/employees/directory')
const employee = directory.data?.items?.[0]
if (employee?.id) {
  await page.goto(`${BASE}/print/employee/${employee.id}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1500)
  const card = page.locator('.print-sheet').first()
  if (await card.count()) {
    ok('печать сотрудника: лист отрендерен')
    ;(await page.locator('.sidebar, .topbar').count()) === 0
      ? ok('печать сотрудника: экран открыт без оболочки портала')
      : fail('печать сотрудника: на экране печати видна оболочка портала')
    const cardText = (await card.innerText()).replace(/\s+/g, ' ')
    if (/Карточка сотрудника/i.test(cardText)) ok('печать сотрудника: заголовок формы на месте')
    else fail(`печать сотрудника: заголовка нет (${cardText.slice(0, 120)})`)
    cardText.includes(employee.fullName)
      ? ok('печать сотрудника: ФИО сотрудника на листе')
      : fail(`печать сотрудника: ФИО «${employee.fullName}» не найдено на листе`)
    const fields = await page.locator('.print-fields dt').count()
    fields >= 5 ? ok(`печать сотрудника: полей на листе ${fields}`) : fail(`печать сотрудника: полей всего ${fields}`)
    const cardToolbar = page.locator('.print-toolbar').first()
    if (await cardToolbar.count()) {
      await page.emulateMedia({ media: 'print' })
      const hidden = await cardToolbar.evaluate((el) => getComputedStyle(el).display === 'none')
      hidden ? ok('печать сотрудника: панель действий скрыта на бумаге') : fail('печать сотрудника: панель действий попадает на бумагу')
      await page.emulateMedia({ media: 'screen' })
    } else {
      fail('печать сотрудника: панель действий не найдена')
    }
  } else {
    fail('печать сотрудника: лист .print-sheet не найден')
  }

  // вход в печать из панели сотрудника
  await page.goto(`${BASE}/?employee=${employee.id}`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(2000)
  const bodyText = (await page.locator('body').innerText()).replace(/\s+/g, ' ')
  if (/Печат/i.test(bodyText)) ok('печать сотрудника: в карточке есть вход в печать')
  else fail('печать сотрудника: в карточке нет входа в печать')
} else {
  fail('печать сотрудника: справочник сотрудников пуст')
}

// --- Вход в печать из реестра ---
await page.goto(`${BASE}/software`, { waitUntil: 'networkidle' })
await page.waitForTimeout(1500)
const headerPrint = page.locator('.app-main button:has-text("Печат")').first()
await headerPrint.count() > 0
  ? ok('печать реестра: в шапке раздела есть кнопка «Печать»')
  : fail('печать реестра: в шапке раздела нет кнопки «Печать»')
const rowCheckbox = page.locator('td.pick-cell input[type="checkbox"]').first()
if (await rowCheckbox.count()) {
  await rowCheckbox.check()
  await page.waitForTimeout(600)
  const bar = page.locator('.bulk-bar').first()
  const barText = (await bar.count() ? await bar.innerText() : '').replace(/\s+/g, ' ')
  if (/Печат/i.test(barText)) ok('печать реестра: в панели выбранных есть «Печать»')
  else fail(`печать реестра: в панели выбранных нет «Печать» (${barText.slice(0, 80)})`)
} else {
  fail('печать реестра: в таблице нет чекбоксов выбора')
}

// --- Права: индекс текста и печать инфраструктуры ---
const guest = await browser.newPage({ viewport: { width: 1440, height: 900 } })
await login(guest, 'demo', 'demo123')
const guestIndex = await api(guest, '/documents/text-index')
guestIndex.status === 403
  ? ok('индекс текста: без полномочия documents.manage доступ закрыт (403)')
  : fail(`индекс текста: без полномочия вернул ${guestIndex.status}`)
const guestInfra = await api(guest, '/infrastructure/print')
guestInfra.status === 403
  ? ok('печать реестра: без infra.view инфраструктура не печатается (403)')
  : fail(`печать реестра: инфраструктура без полномочия вернула ${guestInfra.status}`)
await guest.close()

// --- Уборка: тестовый документ удаляем вместе с записью индекса ---
if (docId) {
  const removed = await api(page, `/documents/${docId}`, { method: 'DELETE' })
  if (removed.status === 200 || removed.status === 204) {
    ok('документы: тестовый файл удалён')
    const after = await api(page, `/documents?scope=content&q=${encodeURIComponent(phrase)}`)
    ;(after.data?.items || []).length === 0
      ? ok('поиск: после удаления файл не находится по содержимому')
      : fail(`поиск: после удаления найдено ${(after.data?.items || []).length} записей`)
  } else {
    fail(`документы: удаление тестового файла вернуло ${removed.status}`)
  }
}

// --- Ошибок в консоли нет ---
errors.length === 0 ? ok('ошибок в консоли нет') : fail(`ошибки: ${errors.join(' | ')}`)

await browser.close()
console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
process.exit(failed === 0 ? 0 : 1)
