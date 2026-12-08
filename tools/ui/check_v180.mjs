// Проверка возможностей v1.8.0 (порция 1): модель подразделений, назначения
// руководителей, правила циклов и глубины, снимок структуры, счётчики, аудит.
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v180.mjs
//
// Скрипт обращается к стенду по HTTP и убирает за собой: тестовый отдел
// удаляется, назначение руководителя снимается, настройка глубины возвращается.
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

/** Запрос к API из страницы (сессия в cookie, CSRF-токен для изменяющих). */
const api = (page, path, options = {}) => page.evaluate(async ({ path, options }) => {
  const method = options.method || 'GET'
  const headers = {}
  if (options.body) headers['Content-Type'] = 'application/json'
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
  return { status: res.status, data }
}, { path, options })

/** Все узлы дерева с глубиной. */
function flatten(items, depth = 1, acc = []) {
  for (const node of items || []) {
    acc.push({ node, depth })
    flatten(node.children, depth + 1, acc)
  }
  return acc
}

const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errors = []
page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
page.on('console', (m) => {
  const at = m.location()?.url || ''
  // 400/401/403/404/409 в консоли дают намеренные проверки отказа — их не считаем.
  const expected = ['favicon', '401', '403', '400', '404', '409']
  if (m.type() === 'error' && !expected.some((part) => at.includes(part) || m.text().includes(part))) {
    errors.push(`console: ${m.text()}`)
  }
})
await login(page)

// --- Снимок структуры: новые поля ---
const structure = await api(page, '/structure')
if (structure.status !== 200 || !Array.isArray(structure.data?.items)) {
  fail(`структура: неожиданный ответ ${structure.status} — ${JSON.stringify(structure.data)?.slice(0, 200)}`)
} else {
  const d = structure.data
  typeof d.version === 'number' && typeof d.maxDepth === 'number' && typeof d.depth === 'number'
    && typeof d.fingerprint === 'string'
    ? ok(`структура: снимок версии ${d.version}, отпечаток ${String(d.fingerprint).slice(0, 12)}…, глубина ${d.depth} при пределе ${d.maxDepth}`)
    : fail(`структура: нет version/depth/maxDepth/fingerprint — ${JSON.stringify({ version: d.version, depth: d.depth, fingerprint: d.fingerprint, maxDepth: d.maxDepth })}`)

  const all = flatten(d.items)
  const shape = all.every(({ node }) => typeof node.kind === 'string' && typeof node.sortOrder === 'number'
    && typeof node.reportsToNone === 'boolean' && Array.isArray(node.leads)
    && typeof node.directReports === 'number' && typeof node.staffWithoutLead === 'number'
    && typeof node.directCount === 'number' && typeof node.totalCount === 'number')
  shape ? ok(`структура: у всех ${all.length} узлов есть kind, sortOrder, reportsToNone, leads и новые счётчики`)
    : fail(`структура: у узла не хватает полей — ${JSON.stringify(all[0]?.node)?.slice(0, 260)}`)

  // сортировка по (sortOrder, name) на каждом уровне
  let sorted = true
  const checkLevel = (items) => {
    for (let i = 1; i < (items || []).length; i += 1) {
      const a = items[i - 1]
      const b = items[i]
      if (a.sortOrder > b.sortOrder || (a.sortOrder === b.sortOrder && a.name > b.name)) sorted = false
    }
    (items || []).forEach((n) => checkLevel(n.children))
  }
  checkLevel(d.items)
  sorted ? ok('структура: уровни отсортированы по порядку и имени')
    : fail('структура: порядок узлов нарушен')

  // totalCount = directCount + дети
  const totalsOk = all.every(({ node }) => {
    const children = (node.children || []).reduce((sum, c) => sum + (c.totalCount || 0), 0)
    return node.totalCount === node.directCount + children
  })
  totalsOk ? ok('структура: totalCount = штат отдела + штат вложенных')
    : fail('структура: totalCount не сходится с детьми')

  const leadsOk = all.every(({ node }) => {
    const primary = (node.leads || []).filter((l) => l.isPrimary)
    if (node.lead === null || node.lead === undefined) return (node.leads || []).length === 0
    return primary.length === 1 && primary[0].id === node.lead.id
  })
  leadsOk ? ok('структура: основной руководитель ровно один и совпадает с lead')
    : fail('структура: lead и leads расходятся')

  const reportsOk = all.every(({ node }) => Number.isInteger(node.directReports)
    && node.directReports >= 0 && Number.isInteger(node.staffWithoutLead)
    && node.staffWithoutLead >= 0 && node.staffWithoutLead <= node.directCount)
  reportsOk ? ok('структура: счётчики подчинённых и «без руководителя» — целые и неотрицательные')
    : fail('структура: счётчики подчинённых некорректны')
}

// --- Версия растёт после изменения; тип и порядок сохраняются ---
const created = await api(page, '/departments', {
  method: 'POST',
  body: { name: 'Проверка v1.8.0', description: 'проверочный отдел', kind: 'service', sortOrder: 50 },
})
const deptId = created.data?.id
if (created.status === 201 && deptId) {
  ok('подразделение: создано с типом уровня и порядком')
  const after = await api(page, '/structure')
  after.data?.version > structure.data.version
    ? ok(`структура: версия выросла ${structure.data.version} → ${after.data.version}`)
    : fail(`структура: версия не изменилась (${structure.data.version} → ${after.data?.version})`)
  const node = flatten(after.data.items).map((x) => x.node).find((n) => n.id === deptId)
  node && node.kind === 'service' && node.sortOrder === 50
    ? ok('подразделение: тип и порядок видны в снимке')
    : fail(`подразделение: в снимке ${JSON.stringify(node)?.slice(0, 200)}`)
} else {
  fail(`подразделение: создание вернуло ${created.status} — ${JSON.stringify(created.data)?.slice(0, 200)}`)
}

if (deptId) {
  // --- Руководители отдела ---
  const employees = await api(page, '/employees?perPage=5')
  const person = employees.data?.items?.[0]
  if (!person) {
    fail('руководители: не нашли сотрудника для назначения')
  } else {
    const empty = await api(page, `/departments/${deptId}/leads`)
    empty.status === 200 && Array.isArray(empty.data?.items) && empty.data.items.length === 0
      ? ok('руководители: у нового отдела назначений нет')
      : fail(`руководители: список назначений — ${empty.status} ${JSON.stringify(empty.data)?.slice(0, 160)}`)

    const assigned = await api(page, `/departments/${deptId}/leads`, {
      method: 'POST',
      body: { employeeId: person.id, isPrimary: true },
    })
    assigned.status === 201
      ? ok(`руководители: назначен ${person.fullName}`)
      : fail(`руководители: назначение вернуло ${assigned.status} — ${JSON.stringify(assigned.data)?.slice(0, 160)}`)

    const again = await api(page, `/departments/${deptId}/leads`, {
      method: 'POST',
      body: { employeeId: person.id, isPrimary: true },
    })
    again.status === 409
      ? ok('руководители: повторное назначение отклонено (409)')
      : fail(`руководители: повторное назначение вернуло ${again.status}`)

    const withLead = await api(page, '/structure')
    const node = flatten(withLead.data.items).map((x) => x.node).find((n) => n.id === deptId)
    node?.lead?.id === person.id && node.leads?.[0]?.isPrimary === true
      ? ok('руководители: назначение видно в снимке структуры')
      : fail(`руководители: в снимке ${JSON.stringify(node?.leads)?.slice(0, 200)}`)

    const removed = await api(page, `/departments/${deptId}/leads/${person.id}`, { method: 'DELETE' })
    removed.status === 204
      ? ok('руководители: назначение снято')
      : fail(`руководители: снятие вернуло ${removed.status}`)
  }

  // --- Цикл в дереве ---
  const self = await api(page, `/departments/${deptId}`, { method: 'PATCH', body: { parentId: deptId } })
  self.status === 409
    ? ok('правила: отдел нельзя вложить в себя (409)')
    : fail(`правила: вложение в себя вернуло ${self.status}`)

  // --- Глубина ---
  const flat = flatten(structure.data.items)
  const depth2 = flat.find((x) => x.depth === 2)?.node
  const settings = await api(page, '/settings')
  const prevDepth = settings.data?.settings?.org_max_depth
  const setSmall = await api(page, '/settings', { method: 'PATCH', body: { org_max_depth: 2 } })
  if (setSmall.status === 200 && depth2) {
    const tooDeep = await api(page, `/departments/${deptId}`, { method: 'PATCH', body: { parentId: depth2.id } })
    tooDeep.status === 409
      ? ok(`правила: превышение глубины отклонено (409, предел 2)`)
      : fail(`правила: превышение глубины вернуло ${tooDeep.status}`)
  } else {
    fail(`правила: не удалось поставить предел глубины — ${setSmall.status} ${JSON.stringify(setSmall.data)?.slice(0, 160)}`)
  }
  const restore = await api(page, '/settings', { method: 'PATCH', body: { org_max_depth: prevDepth || 10 } })
  restore.status === 200
    ? ok(`правила: предел глубины возвращён (${prevDepth || 10})`)
    : fail(`правила: не удалось вернуть предел глубины — ${restore.status}`)

  // --- Аудит структурных изменений ---
  const audit = await api(page, '/users/audit?entity=department&perPage=50')
  if (audit.status === 200 && Array.isArray(audit.data?.items)) {
    const onlyDept = audit.data.items.every((item) => item.entity === 'department')
    onlyDept ? ok(`аудит: фильтр по сущности отдаёт только подразделения (${audit.data.items.length})`)
      : fail('аудит: в выдаче есть события других сущностей')
    const actions = new Set(audit.data.items.map((item) => item.action))
    ;['department.created', 'department.lead_assigned', 'department.lead_removed']
      .every((a) => actions.has(a))
      ? ok('аудит: есть department.created, lead_assigned и lead_removed')
      : fail(`аудит: нет нужных событий — есть ${[...actions].join(', ')}`)
  } else {
    fail(`аудит: неожиданный ответ ${audit.status} — ${JSON.stringify(audit.data)?.slice(0, 200)}`)
  }

  // --- Уборка ---
  const deleted = await api(page, `/departments/${deptId}`, { method: 'DELETE' })
  deleted.status === 204
    ? ok('уборка: тестовый отдел удалён')
    : fail(`уборка: удаление отдела вернуло ${deleted.status}`)
}

// --- Цикл в подчинении ---
const staff = await api(page, '/employees?perPage=200')
const pair = (staff.data?.items || []).find((e) => e.managerId)
if (pair) {
  const cycle = await api(page, `/employees/${pair.managerId}`, {
    method: 'PATCH',
    body: { managerId: pair.id },
  })
  cycle.status === 409
    ? ok('правила: цикл в подчинении отклонён (409)')
    : fail(`правила: цикл в подчинении вернул ${cycle.status} — ${JSON.stringify(cycle.data)?.slice(0, 160)}`)
} else {
  fail('правила: не нашли сотрудника с руководителем для проверки цикла')
}

if (errors.length) {
  errors.forEach((e) => fail(`консоль: ${e}`))
} else {
  ok('консоль: ошибок страницы нет')
}

console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
await browser.close()
process.exit(failed ? 1 : 0)
