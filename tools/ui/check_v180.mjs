// Проверка возможностей v1.8.0: порция 1 (модель подразделений, назначения
// руководителей, правила циклов и глубины, снимок структуры, счётчики, аудит),
// порция 2а (сквозной переход на department_id: фильтры, справочник с путём,
// обязанности, пользователи, переходы в интерфейсе), порция 2б (функциональное
// подчинение и замещения), порция 2в (уникальность названия подразделения
// среди соседей), порция 3 (импорт структуры из CSV: план → применение) и
// порция 4 (четыре представления структуры, поиск с раскрытием пути, выгрузка
// подразделений в CSV, сохранение выбранного вида за пользователем), порция 5а
// (перенос структуры между окружениями файлом podelu.org-structure: выгрузка,
// план, применение, повторная загрузка, вкладка «Перенос») и порция 5б
// (перенос сотрудников файлом podelu.employees: выгрузка в трёх форматах, план,
// решения по расхождениям, применение, повторная загрузка, вкладка «Перенос
// сотрудников»).
// Запуск: tools/ui/run_limited.sh node tools/ui/check_v180.mjs
//
// Скрипт обращается к стенду по HTTP и убирает за собой: тестовый отдел
// удаляется, назначение руководителя снимается, настройка глубины возвращается,
// линии подчинения и замещения удаляются, проверочные подразделения и
// импортированные сотрудники убираются, настройки представления возвращаются
// к значениям по умолчанию, подразделения и связи переноса удаляются, сотрудник,
// подразделения и должности переноса сотрудников убираются.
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

// Вид структуры по умолчанию — дерево: интерфейсные проверки ждут именно его,
// а сохранённый за пользователем вид мог остаться от прошлого прогона.
await api(page, '/preferences', {
  method: 'PATCH',
  body: { preferences: { structureView: 'tree', structureOrientation: 'vertical' } },
})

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

// --- Порция 2а: сквозной переход на department_id ---
const dirs = await api(page, '/directories')
const departments = dirs.data?.departments || []
const deptById = new Map(departments.map((d) => [d.id, d]))
if (dirs.status !== 200 || !departments.length) {
  fail(`справочник: неожиданный ответ ${dirs.status}`)
} else {
  departments.every((d) => typeof d.path === 'string' && d.path.length > 0)
    ? ok(`справочник: у всех ${departments.length} подразделений есть path`)
    : fail('справочник: у подразделения нет path')
  const nested = departments.find((d) => d.parentId)
  const parentName = nested ? deptById.get(nested.parentId)?.name : null
  if (nested && parentName && nested.path.includes(parentName)) {
    ok(`справочник: путь вложенного подразделения включает родителя («${nested.path}»)`)
  } else {
    fail(`справочник: путь вложенного подразделения не содержит родителя — ${JSON.stringify(nested)?.slice(0, 200)}`)
  }
}

// подразделение со штатом — на нём проверяем фильтры по идентификатору
const staffed = flatten(structure.data?.items).map((x) => x.node).find((n) => n.directCount > 0)
if (!staffed) {
  fail('каталог: не нашли подразделение со штатом для проверки фильтров')
} else {
  const lower = staffed.name.toLowerCase()
  const single = await api(page, `/employees?departmentId=${staffed.id}&perPage=200`)
  const items = single.data?.items || []
  const foreign = items.filter((e) => e.departmentId !== staffed.id).length
  single.status === 200 && items.length > 0 && foreign === 0
    ? ok(`каталог: departmentId отдаёт только сотрудников отдела (${items.length})`)
    : fail(`каталог: departmentId — ${single.status}, записей ${items.length}, чужих ${foreign}`)

  items.every((e) => e.departmentId === staffed.id || e.departmentId === null)
    ? ok('каталог: в карточке сотрудника есть departmentId')
    : fail('каталог: в карточке сотрудника нет departmentId')

  const multi = await api(page, `/employees?departmentIds=${staffed.id}&perPage=200`)
  ;(multi.data?.items || []).length === items.length
    ? ok('каталог: departmentIds из одного отдела совпадает с departmentId')
    : fail(`каталог: departmentIds — записей ${(multi.data?.items || []).length} вместо ${items.length}`)

  const byName = await api(page, `/employees?department=${encodeURIComponent(staffed.name)}&perPage=200`)
  const nameItems = byName.data?.items || []
  byName.status === 200 && nameItems.length === items.length
    && nameItems.every((e) => (e.department || '').toLowerCase() === lower)
    ? ok('каталог: фильтр по названию работает по-прежнему')
    : fail(`каталог: фильтр по названию — ${byName.status}, записей ${nameItems.length} вместо ${items.length}`)

  const duties = await api(page, `/duties?departmentId=${staffed.id}&perPage=100`)
  const dutyItems = duties.data?.items || []
  duties.status === 200 && dutyItems.every((d) => (d.department || '').toLowerCase() === lower)
    ? ok(`обязанности: departmentId отдаёт обязанности отдела (${dutyItems.length})`)
    : fail(`обязанности: departmentId — ${duties.status}, записей ${dutyItems.length}`)

  const users = await api(page, `/users?departmentId=${staffed.id}&perPage=200`)
  const userItems = users.data?.items || []
  users.status === 200 && userItems.every((u) => !u.department || u.department.toLowerCase() === lower)
    ? ok(`пользователи: departmentId отдаёт учётные записи отдела (${userItems.length})`)
    : fail(`пользователи: departmentId — ${users.status}, записей ${userItems.length}`)

  // --- Интерфейс: переход из дерева по идентификатору ---
  await page.goto(`${BASE}/structure`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.structure-row', { timeout: 15000 })
  await page.locator('.structure-row .structure-title').first().click()
  await page.waitForFunction(() => location.pathname === '/employees', null, { timeout: 15000 })
  page.url().includes('departmentId=')
    ? ok('интерфейс: клик по узлу структуры ведёт в каталог с departmentId')
    : fail(`интерфейс: адрес перехода — ${page.url()}`)

  // старая глубокая ссылка по названию должна продолжать работать
  await page.goto(`${BASE}/employees?department=${encodeURIComponent(staffed.name)}`, { waitUntil: 'networkidle' })
  await page.waitForSelector('.view-subtitle', { timeout: 15000 })
  const subtitle = (await page.locator('.view-subtitle').first().innerText()) || ''
  const shown = Number((subtitle.match(/(\d+)\s*чел/) || [])[1])
  shown === items.length
    ? ok(`интерфейс: старая ссылка ?department= по-прежнему фильтрует (${shown} чел.)`)
    : fail(`интерфейс: старая ссылка показала ${shown} чел. вместо ${items.length}`)
}

// --- Интерфейс: выбор подразделения в карточке сотрудника — по идентификатору ---
await page.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
await page.waitForSelector('.view-header', { timeout: 15000 })
const addButton = page.locator('.view-header button:has-text("Добавить")')
if (await addButton.count()) {
  await addButton.first().click()
  const select = page.locator('.field:has(label:text-is("Подразделение")) select')
  await select.first().waitFor({ timeout: 10000 }).catch(() => null)
  const optionCount = await select.count() ? await select.first().locator('option').count() : 0
  const firstLabel = optionCount > 1 ? await select.first().locator('option').nth(1).innerText() : ''
  optionCount > 1 && firstLabel.trim().length > 0
    ? ok(`интерфейс: в карточке сотрудника отдел выбирается из списка (${optionCount - 1} вариантов)`)
    : fail(`интерфейс: в карточке сотрудника нет выбора отдела — вариантов ${optionCount}`)
  await page.keyboard.press('Escape').catch(() => null)
} else {
  fail('интерфейс: не нашли кнопку «Добавить» в каталоге сотрудников')
}

// --- Порция 2б: функциональное подчинение и замещения ---
const people = staff.data?.items || []
const iso = (shiftDays) => new Date(Date.now() + shiftDays * 86400000).toISOString().slice(0, 10)
const existingLines = (await api(page, '/reporting-lines?perPage=500')).data?.items || []
const existingActing = (await api(page, '/acting?perPage=500')).data?.items || []
const hasLine = (a, b) => existingLines.some((l) => l.employeeId === a && l.managerId === b)
const hasActing = (a, b) => existingActing.some((x) => x.actingEmployeeId === a && x.forEmployeeId === b)

/** Пара сотрудников, между которыми линия не создаст ни цикла, ни дубликата. */
function pickPair() {
  for (const e of people) {
    if (!e.managerId) continue
    const m = people.find((x) => x.id !== e.id && x.id !== e.managerId && x.managerId !== e.id
      && !hasLine(e.id, x.id) && !hasLine(x.id, e.id) && !hasActing(e.id, x.id) && !hasActing(x.id, e.id))
    if (m) return { sub: e, func: m }
  }
  return null
}

const linePair = pickPair()
if (!linePair) {
  fail('подчинение: не нашли пару сотрудников для проверки')
} else {
  const { sub, func } = linePair
  const created = await api(page, '/reporting-lines', {
    method: 'POST',
    body: { employeeId: sub.id, managerId: func.id, startsAt: iso(-1), endsAt: iso(10), comment: 'проверка v1.8.0' },
  })
  const lineId = created.data?.id
  created.status === 201 && lineId && created.data.active === true && created.data.managerId === func.id
    ? ok(`подчинение: линия создана (${sub.fullName} → ${func.fullName}), период активен`)
    : fail(`подчинение: создание вернуло ${created.status} — ${JSON.stringify(created.data)?.slice(0, 200)}`)

  const duplicate = await api(page, '/reporting-lines', {
    method: 'POST', body: { employeeId: sub.id, managerId: func.id },
  })
  duplicate.status === 409
    ? ok('подчинение: повторная линия отклонена (409)')
    : fail(`подчинение: повторная линия вернула ${duplicate.status}`)

  const selfLine = await api(page, '/reporting-lines', {
    method: 'POST', body: { employeeId: sub.id, managerId: sub.id },
  })
  selfLine.status === 400
    ? ok('подчинение: подчинение самому себе отклонено (400)')
    : fail(`подчинение: сам себе вернул ${selfLine.status}`)

  const directLine = await api(page, '/reporting-lines', {
    method: 'POST', body: { employeeId: sub.id, managerId: sub.managerId },
  })
  directLine.status === 400
    ? ok('подчинение: непосредственный руководитель отклонён (400)')
    : fail(`подчинение: непосредственный руководитель вернул ${directLine.status}`)

  const reverse = await api(page, '/reporting-lines', {
    method: 'POST', body: { employeeId: func.id, managerId: sub.id },
  })
  reverse.status === 409
    ? ok('подчинение: встречная линия отклонена как цикл (409)')
    : fail(`подчинение: встречная линия вернула ${reverse.status}`)

  const third = people.find((x) => x.id !== sub.id && x.id !== func.id && x.id !== sub.managerId
    && !hasLine(sub.id, x.id) && !hasLine(x.id, sub.id))
  if (third) {
    const badPeriod = await api(page, '/reporting-lines', {
      method: 'POST',
      body: { employeeId: sub.id, managerId: third.id, startsAt: iso(5), endsAt: iso(1) },
    })
    badPeriod.status === 400
      ? ok('подчинение: окончание раньше начала отклонено (400)')
      : fail(`подчинение: неверный период вернул ${badPeriod.status}`)
  } else {
    fail('подчинение: не нашли третьего сотрудника для проверки периода')
  }

  const list = await api(page, `/reporting-lines?employeeId=${sub.id}`)
  list.status === 200 && (list.data?.items || []).some((l) => l.id === lineId)
    ? ok('подчинение: линия видна в списке сотрудника')
    : fail(`подчинение: в списке нет созданной линии — ${list.status}`)

  const card = await api(page, `/employees/${sub.id}`)
  const managers = card.data?.functionalManagers || []
  card.status === 200 && managers.some((m) => m.id === func.id && m.active === true)
    && typeof card.data?.functionalReports === 'number'
    && Array.isArray(card.data?.actingFor) && Array.isArray(card.data?.actingBy)
    ? ok('карточка: functionalManagers, functionalReports, actingFor и actingBy на месте')
    : fail(`карточка: нет нужных полей — ${JSON.stringify(card.data)?.slice(0, 240)}`)

  const managerCard = await api(page, `/employees/${func.id}`)
  managerCard.data?.functionalReports >= 1
    ? ok('карточка: у функционального руководителя виден счётчик подчинённых')
    : fail(`карточка: functionalReports = ${managerCard.data?.functionalReports}`)

  // --- Интерфейс: блок функциональных руководителей в карточке сотрудника ---
  await page.goto(`${BASE}/employees`, { waitUntil: 'networkidle' })
  const search = page.locator('main.app-content input[type="search"]').first()
  await search.fill(sub.fullName)
  const row = page.locator('.employee-card, tr.row-click').filter({ hasText: sub.fullName }).first()
  await row.waitFor({ timeout: 15000 }).catch(() => null)
  if (await row.count()) {
    await row.click()
    await page.waitForSelector('.detail-modal', { timeout: 15000 })
    const modalText = (await page.locator('.detail-modal').innerText()) || ''
    // заголовки блоков на экране набраны в верхнем регистре — сравниваем без учёта регистра
    const hasBlock = await page.locator('.detail-modal .org-links').count()
    hasBlock > 0 && modalText.toLowerCase().includes('функциональные руководители')
      && modalText.includes(func.fullName)
      ? ok('интерфейс: в карточке сотрудника виден функциональный руководитель')
      : fail(`интерфейс: в карточке нет блока подчинения — ${modalText.slice(0, 200)}`)
    await page.keyboard.press('Escape').catch(() => null)
  } else {
    fail(`интерфейс: не нашли сотрудника «${sub.fullName}» в каталоге`)
  }

  // --- Замещения ---
  const actingPair = pickPair()
  if (!actingPair) {
    fail('замещение: не нашли пару сотрудников для проверки')
  } else {
    const { sub: acting, func: holder } = actingPair
    const createdActing = await api(page, '/acting', {
      method: 'POST',
      body: {
        actingEmployeeId: acting.id, forEmployeeId: holder.id,
        startsAt: iso(-1), endsAt: iso(5), comment: 'отпуск',
      },
    })
    const actingId = createdActing.data?.id
    createdActing.status === 201 && actingId && createdActing.data.active === true
      ? ok(`замещение: создано (${acting.fullName} замещает ${holder.fullName})`)
      : fail(`замещение: создание вернуло ${createdActing.status} — ${JSON.stringify(createdActing.data)?.slice(0, 200)}`)

    const selfActing = await api(page, '/acting', {
      method: 'POST',
      body: { actingEmployeeId: acting.id, forEmployeeId: acting.id, startsAt: iso(0) },
    })
    selfActing.status === 400
      ? ok('замещение: сам себя замещать нельзя (400)')
      : fail(`замещение: сам себе вернул ${selfActing.status}`)

    const badPeriod = await api(page, '/acting', {
      method: 'POST',
      body: {
        actingEmployeeId: acting.id, forEmployeeId: holder.id,
        startsAt: iso(5), endsAt: iso(1),
      },
    })
    badPeriod.status === 400
      ? ok('замещение: окончание раньше начала отклонено (400)')
      : fail(`замещение: неверный период вернул ${badPeriod.status}`)

    const overlap = await api(page, '/acting', {
      method: 'POST',
      body: {
        actingEmployeeId: acting.id, forEmployeeId: holder.id,
        startsAt: iso(-1), endsAt: iso(2),
      },
    })
    overlap.status === 409
      ? ok('замещение: пересекающийся период той же пары отклонён (409)')
      : fail(`замещение: пересечение вернуло ${overlap.status}`)

    const actingList = await api(page, '/acting?perPage=500')
    actingList.status === 200 && (actingList.data?.items || []).some((x) => x.id === actingId)
      ? ok('замещение: запись видна в списке')
      : fail(`замещение: в списке нет созданной записи — ${actingList.status}`)

    const actingCard = await api(page, `/employees/${acting.id}`)
    ;(actingCard.data?.actingFor || []).some((x) => x.employeeId === holder.id && x.active === true)
      ? ok('карточка: у замещающего видно, кого он замещает')
      : fail(`карточка: actingFor пуст — ${JSON.stringify(actingCard.data?.actingFor)?.slice(0, 200)}`)

    const holderCard = await api(page, `/employees/${holder.id}`)
    ;(holderCard.data?.actingBy || []).some((x) => x.employeeId === acting.id && x.active === true)
      ? ok('карточка: у замещаемого видно, кто его замещает')
      : fail(`карточка: actingBy пуст — ${JSON.stringify(holderCard.data?.actingBy)?.slice(0, 200)}`)

    const removedActing = await api(page, `/acting/${actingId}`, { method: 'DELETE' })
    removedActing.status === 204
      ? ok('замещение: запись снята')
      : fail(`замещение: снятие вернуло ${removedActing.status}`)
  }

  const removedLine = lineId
    ? await api(page, `/reporting-lines/${lineId}`, { method: 'DELETE' })
    : { status: 0 }
  removedLine.status === 204
    ? ok('подчинение: линия снята')
    : fail(`подчинение: снятие вернуло ${removedLine.status}`)

  // --- Аудит линий и замещений ---
  const auditEmployee = await api(page, '/users/audit?entity=employee&perPage=100')
  if (auditEmployee.status === 200 && Array.isArray(auditEmployee.data?.items)) {
    const actions = new Set(auditEmployee.data.items.map((item) => item.action))
    const wanted = ['employee.functional_manager_added', 'employee.functional_manager_removed',
      'employee.acting_assigned', 'employee.acting_removed']
    const missing = wanted.filter((a) => !actions.has(a))
    missing.length === 0
      ? ok('аудит: есть события линий подчинения и замещений')
      : fail(`аудит: нет событий — ${missing.join(', ')}`)
  } else {
    fail(`аудит: неожиданный ответ ${auditEmployee.status}`)
  }
}

// --- Порция 2в: уникальность названия среди соседей ---
const mark = Date.now().toString(36)
const twinName = `Отдел-тёзка ${mark}`
const madeDeptIds = []
/** Создать подразделение; успешные идентификаторы запоминаются для уборки. */
async function makeDept(name, parentId) {
  const body = { name }
  if (parentId !== undefined) body.parentId = parentId
  const res = await api(page, '/departments', { method: 'POST', body })
  if (res.status === 201 && res.data?.id) madeDeptIds.push(res.data.id)
  return res
}

const parentA = await makeDept(`Проверка 2в — родитель А ${mark}`)
const parentB = await makeDept(`Проверка 2в — родитель Б ${mark}`)
if (parentA.status !== 201 || parentB.status !== 201) {
  fail(`тёзки: не удалось создать родителей — ${parentA.status} / ${parentB.status}`)
} else {
  const twinA = await makeDept(twinName, parentA.data.id)
  const twinB = await makeDept(twinName, parentB.data.id)
  twinA.status === 201 && twinB.status === 201 && twinA.data.id !== twinB.data.id
    ? ok('тёзки: одинаковые названия в разных родителях допустимы')
    : fail(`тёзки: в разных родителях — ${twinA.status} / ${twinB.status}`)

  const sameParent = await api(page, '/departments', {
    method: 'POST', body: { name: twinName, parentId: parentA.data.id },
  })
  sameParent.status === 409
    ? ok('тёзки: одноимённый сосед отклонён (409)')
    : fail(`тёзки: одноимённый сосед вернул ${sameParent.status}`)

  const otherCase = await api(page, '/departments', {
    method: 'POST', body: { name: twinName.toUpperCase(), parentId: parentA.data.id },
  })
  otherCase.status === 409
    ? ok('тёзки: название сравнивается без учёта регистра (409)')
    : fail(`тёзки: другой регистр вернул ${otherCase.status}`)

  const rootName = `Корневой тёзка ${mark}`
  const rootFirst = await makeDept(rootName)
  const rootSecond = await api(page, '/departments', { method: 'POST', body: { name: rootName } })
  rootFirst.status === 201 && rootSecond.status === 409
    ? ok('тёзки: два корневых подразделения с одинаковым названием отклонены (409)')
    : fail(`тёзки: корневые — ${rootFirst.status} / ${rootSecond.status}`)

  if (twinA.status === 201 && twinB.status === 201) {
    const neighbour = await makeDept(`Сосед ${mark}`, parentA.data.id)
    if (neighbour.status === 201) {
      const rename = await api(page, `/departments/${neighbour.data.id}`, {
        method: 'PATCH', body: { name: twinName },
      })
      rename.status === 409
        ? ok('тёзки: переименование в имя соседа отклонено (409)')
        : fail(`тёзки: переименование вернуло ${rename.status}`)
    } else {
      fail(`тёзки: не удалось создать соседа — ${neighbour.status}`)
    }

    const move = await api(page, `/departments/${twinB.data.id}`, {
      method: 'PATCH', body: { parentId: parentA.data.id },
    })
    move.status === 409
      ? ok('тёзки: перенос к одноимённому соседу отклонён (409)')
      : fail(`тёзки: перенос к тёзке вернул ${move.status}`)

    const freeMove = await api(page, `/departments/${twinB.data.id}`, {
      method: 'PATCH', body: { parentId: null },
    })
    freeMove.status === 204
      ? ok('тёзки: перенос туда, где имя свободно, проходит')
      : fail(`тёзки: перенос на свободное место вернул ${freeMove.status}`)

    const dirsTwin = await api(page, '/directories')
    const paths = new Map((dirsTwin.data?.departments || []).map((d) => [d.id, d.path]))
    const pathA = paths.get(twinA.data.id)
    const pathB = paths.get(twinB.data.id)
    pathA && pathB && pathA !== pathB && pathA.endsWith(twinName)
      ? ok(`тёзки: справочник различает одноимённые отделы путём («${pathA}» / «${pathB}»)`)
      : fail(`тёзки: пути не различаются — ${pathA} / ${pathB}`)
  }

  // --- Уборка: сначала вложенные, затем родители ---
  let cleanupFailed = 0
  for (const id of [...madeDeptIds].reverse()) {
    const removed = await api(page, `/departments/${id}`, { method: 'DELETE' })
    if (removed.status !== 204) cleanupFailed += 1
  }
  cleanupFailed === 0
    ? ok(`уборка: проверочные подразделения удалены (${madeDeptIds.length})`)
    : fail(`уборка: не удалось удалить подразделений — ${cleanupFailed}`)
}

// --- Порция 3: импорт структуры из CSV «план → применение» ---
const mark3 = Date.now().toString(36)
const importRoot = `Импорт ${mark3}`
const importChild = `Отдел импорта ${mark3}`
const headEmail = `import-head-${mark3}@example.local`
const staffEmail = `import-staff-${mark3}@example.local`
const dirsBefore = await api(page, '/directories')
const structBefore = await api(page, '/structure')
const deptCountBefore = (dirsBefore.data?.departments || []).length

const csvGood = [
  'email;ФИО;Подразделение;Руководитель;Руководит',
  `${headEmail};Руководитель импорта;${importRoot};;да`,
  `${staffEmail};Сотрудник импорта;${importRoot} / ${importChild};${headEmail};`,
].join('\n')
const csvBad = [
  'email;ФИО;Подразделение;Руководитель;Руководит',
  `${headEmail};Руководитель импорта;${importRoot};;да`,
  `${staffEmail};Сотрудник импорта;;nobody-${mark3}@example.local;`,
].join('\n')

const badFormat = await api(page, '/structure/import', {
  method: 'POST', body: { content: 'email;ФИО\nx@example.local;Тест' },
})
badFormat.status === 400
  ? ok('импорт: файл без столбца подразделения отклонён (400)')
  : fail(`импорт: файл без столбца подразделения вернул ${badFormat.status}`)

const plan = await api(page, '/structure/import', {
  method: 'POST', body: { content: csvGood, createMissing: true, apply: false },
})
const summary = plan.data?.summary || {}
plan.status === 200 && plan.data?.applied === false && plan.data?.canApply === true
  && summary.createDepartments === 2 && summary.createEmployees === 2 && summary.assignLeads === 1
  && (plan.data?.rows || []).length === 2 && (plan.data?.rows || []).every((r) => r.action === 'create')
  ? ok(`импорт: план посчитан без записи (подразделений +${summary.createDepartments}, сотрудников +${summary.createEmployees})`)
  : fail(`импорт: план — ${plan.status} ${JSON.stringify(plan.data?.summary)}`)

const dirsAfterPlan = await api(page, '/directories')
const deptCountAfterPlan = (dirsAfterPlan.data?.departments || []).length
deptCountAfterPlan === deptCountBefore
  ? ok('импорт: план ничего не записал в базу')
  : fail(`импорт: после плана подразделений ${deptCountAfterPlan} вместо ${deptCountBefore}`)

const planBad = await api(page, '/structure/import', {
  method: 'POST', body: { content: csvBad, createMissing: true, apply: false },
})
const badRows = (planBad.data?.rows || []).filter((r) => r.action === 'error')
planBad.status === 200 && planBad.data?.canApply === false && badRows.length >= 1
  && (planBad.data?.summary?.errors || 0) >= 1
  ? ok(`импорт: план с ошибками не допускает применения (ошибок ${planBad.data?.summary?.errors})`)
  : fail(`импорт: план с ошибками — ${planBad.status} ${JSON.stringify(planBad.data?.summary)}`)

const applyBad = await api(page, '/structure/import', {
  method: 'POST', body: { content: csvBad, createMissing: true, apply: true },
})
const dirsAfterBad = await api(page, '/directories')
applyBad.status === 409 && applyBad.data?.error === 'import_has_errors'
  && (dirsAfterBad.data?.departments || []).length === deptCountBefore
  ? ok('импорт: применение с ошибками отклонено (409) и ничего не изменило')
  : fail(`импорт: применение с ошибками — ${applyBad.status}, подразделений ${(dirsAfterBad.data?.departments || []).length}`)

const applied = await api(page, '/structure/import', {
  method: 'POST', body: { content: csvGood, createMissing: true, apply: true },
})
applied.status === 200 && applied.data?.applied === true
  ? ok('импорт: план применён одной транзакцией')
  : fail(`импорт: применение вернуло ${applied.status} — ${JSON.stringify(applied.data)?.slice(0, 200)}`)

// --- что именно получилось ---
const structAfter = await api(page, '/structure')
const importedFlat = flatten(structAfter.data?.items)
const importedNodes = importedFlat.map((x) => x.node)
const rootNode = importedNodes.find((n) => n.name === importRoot)
const childNode = importedNodes.find((n) => n.name === importChild)
// в снимке вложенность задаётся через children — поля parentId у узла нет
const nested = rootNode && childNode && (rootNode.children || []).some((c) => c.id === childNode.id)
nested
  ? ok(`импорт: подразделения созданы по пути («${importRoot}» → «${importChild}»)`)
  : fail(`импорт: в снимке нет вложенности — ${JSON.stringify({ root: rootNode?.id, child: childNode?.id })}`)

rootNode?.leads?.length === 1 && rootNode.leads[0].isPrimary === true
  ? ok('импорт: руководитель подразделения назначен основным')
  : fail(`импорт: назначений руководителя ${rootNode?.leads?.length}`)

childNode?.directCount === 1 && rootNode?.directCount === 1
  ? ok('импорт: сотрудники распределены по подразделениям')
  : fail(`импорт: штат подразделений ${rootNode?.directCount} / ${childNode?.directCount}`)

structAfter.data?.version > structBefore.data?.version
  ? ok(`импорт: версия структуры выросла ${structBefore.data?.version} → ${structAfter.data?.version}`)
  : fail(`импорт: версия структуры не изменилась (${structBefore.data?.version} → ${structAfter.data?.version})`)

const auditImport = await api(page, '/users/audit?entity=structure&perPage=20')
;(auditImport.data?.items || []).some((item) => item.action === 'structure.imported')
  ? ok('импорт: в аудите есть событие structure.imported')
  : fail('импорт: в аудите нет события structure.imported')

// --- Уборка: сотрудники, затем подразделения (сначала вложенные) ---
let importCleanupFailed = 0
for (const email of [staffEmail, headEmail]) {
  const found = await api(page, `/employees?q=${encodeURIComponent(email)}&perPage=10`)
  for (const person of found.data?.items || []) {
    const removed = await api(page, `/employees/${person.id}`, { method: 'DELETE' })
    if (removed.status !== 204) importCleanupFailed += 1
  }
}
const dirsCleanup = await api(page, '/directories')
const leftovers = (dirsCleanup.data?.departments || [])
  .filter((d) => d.path === importRoot || d.path.startsWith(`${importRoot} /`))
  .sort((a, b) => b.path.length - a.path.length)
for (const department of leftovers) {
  const removed = await api(page, `/departments/${department.id}`, { method: 'DELETE' })
  if (removed.status !== 204) importCleanupFailed += 1
}
const dirsFinal = await api(page, '/directories')
importCleanupFailed === 0 && (dirsFinal.data?.departments || []).length === deptCountBefore
  ? ok('уборка: импортированные сотрудники и подразделения удалены')
  : fail(`уборка: не удалено ${importCleanupFailed}, подразделений ${(dirsFinal.data?.departments || []).length} вместо ${deptCountBefore}`)

// --- Интерфейс: вкладка «Импорт CSV» в администрировании ---
// Пример из файла только проверяется (план), ничего не применяется.
await page.goto(`${BASE}/admin?tab=structure`, { waitUntil: 'networkidle' })
const importTab = page.locator('.view-toggle button:has-text("Импорт CSV")')
if (await importTab.count()) {
  await importTab.first().click()
  const panel = page.locator('.structure-import')
  await panel.locator('textarea').first().waitFor({ timeout: 10000 })
  await panel.locator('button:has-text("Вставить пример")').first().click()
  await panel.locator('button:has-text("Проверить")').first().click()
  await panel.locator('table.grid').first().waitFor({ timeout: 15000 }).catch(() => null)
  const planRows = await panel.locator('table.grid tbody tr').count()
  const applyDisabled = await panel.locator('button:has-text("Применить")').first().isDisabled()
  const panelText = (await panel.innerText()) || ''
  planRows >= 3 && panelText.includes('Новых подразделений') && applyDisabled
    ? ok(`интерфейс: план показан в таблице (${planRows} строк), «Применить» заблокирована при ошибках`)
    : fail(`интерфейс: план не показан — строк ${planRows}, «Применить» заблокирована: ${applyDisabled}`)
} else {
  fail('интерфейс: вкладка «Импорт CSV» не найдена')
}

// --- Порция 4: четыре представления структуры и поиск ---
// API: люди в снимке, вычисленный руководитель, функциональные линии, выгрузка CSV.
const viewStructure = await api(page, '/structure')
const viewPeople = viewStructure.data?.people || []
const peopleShape = viewPeople.length > 0 && viewPeople.every((person) => typeof person.id === 'number'
  && typeof person.fullName === 'string' && 'departmentId' in person && 'managerId' in person
  && 'managerResolvedId' in person && Array.isArray(person.functionalManagerIds)
  && typeof person.directReports === 'number' && typeof person.functionalReports === 'number'
  && 'photoUrl' in person)
peopleShape
  ? ok(`представления: в снимке ${viewPeople.length} сотрудников с вычисленным руководителем`)
  : fail(`представления: у сотрудников не хватает полей — ${JSON.stringify(viewPeople[0])?.slice(0, 260)}`)

// счётчик прямых подчинённых сходится с тем, кто на кого указывает
const byId = new Map(viewPeople.map((person) => [person.id, person]))
const reportsCount = new Map()
for (const person of viewPeople) {
  const managerId = person.managerResolvedId
  if (managerId === null || managerId === undefined) continue
  reportsCount.set(managerId, (reportsCount.get(managerId) || 0) + 1)
}
const dangling = viewPeople.filter((person) => person.managerResolvedId !== null
  && !byId.has(person.managerResolvedId))
const countsMatch = viewPeople.every((person) => (reportsCount.get(person.id) || 0) === person.directReports)
dangling.length === 0 && countsMatch
  ? ok('представления: руководители сотрудников существуют, счётчики прямых подчинённых сходятся')
  : fail(`представления: висячих руководителей ${dangling.length}, счётчики совпадают: ${countsMatch}`)

// функциональная линия попадает в снимок и уходит вместе с удалением
const staffList = await api(page, '/employees?perPage=50')
const candidates = (staffList.data?.items || []).filter((e) => e.id && e.managerId !== undefined)
let viewsLine = null
for (const a of candidates) {
  for (const b of candidates) {
    if (a.id === b.id) continue
    if (a.managerId === b.id || b.managerId === a.id) continue
    viewsLine = { employeeId: a.id, managerId: b.id }
    break
  }
  if (viewsLine) break
}
if (!viewsLine) {
  fail('представления: не нашли двух сотрудников для функциональной линии')
} else {
  const versionBefore = viewStructure.data?.version
  const created = await api(page, '/reporting-lines', { method: 'POST', body: viewsLine })
  const afterCreate = await api(page, '/structure')
  const worker = (afterCreate.data?.people || []).find((p) => p.id === viewsLine.employeeId)
  const boss = (afterCreate.data?.people || []).find((p) => p.id === viewsLine.managerId)
  created.status === 201 && worker?.functionalManagerIds?.includes(viewsLine.managerId)
    && boss?.functionalReports >= 1 && afterCreate.data?.version !== versionBefore
    ? ok('представления: функциональная линия появилась в людях, версия структуры выросла')
    : fail(`представления: линия — ${created.status}, у сотрудника ${JSON.stringify(worker?.functionalManagerIds)}, версия ${versionBefore} → ${afterCreate.data?.version}`)
  if (created.status === 201) {
    const removed = await api(page, `/reporting-lines/${created.data?.id}`, { method: 'DELETE' })
    const afterRemove = await api(page, '/structure')
    const workerAfter = (afterRemove.data?.people || []).find((p) => p.id === viewsLine.employeeId)
    removed.status === 204 && !(workerAfter?.functionalManagerIds || []).includes(viewsLine.managerId)
      ? ok('представления: снятая линия исчезла из снимка')
      : fail(`представления: снятие линии — ${removed.status}, осталось ${JSON.stringify(workerAfter?.functionalManagerIds)}`)
  }
}

// выгрузка подразделений в CSV
const csv = await page.evaluate(async () => {
  const res = await fetch('/api/structure/export', { credentials: 'include' })
  const buffer = new Uint8Array(await res.arrayBuffer())
  return {
    status: res.status,
    type: res.headers.get('content-type') || '',
    disposition: res.headers.get('content-disposition') || '',
    bom: buffer[0] === 0xef && buffer[1] === 0xbb && buffer[2] === 0xbf,
    text: new TextDecoder('utf-8').decode(buffer),
  }
})
const csvLines = csv.text.split(/\r?\n/).filter((line) => line.trim())
const departmentsTotal = flatten(viewStructure.data?.items).length
csv.status === 200 && csv.type.includes('text/csv') && csv.disposition.includes('structure.csv')
  && csv.bom && csvLines[0].startsWith('Путь;Название;Тип;Уровень')
  && csvLines.length - 1 === departmentsTotal
  ? ok(`представления: выгрузка CSV — ${csvLines.length - 1} строк, BOM и заголовки на месте`)
  : fail(`представления: выгрузка — ${csv.status} ${csv.type}, строк ${csvLines.length - 1} вместо ${departmentsTotal}, BOM: ${csv.bom}`)

const kinds = [...new Set(flatten(viewStructure.data?.items).map((x) => x.node.kind))]
const kindForFilter = kinds.find((kind) => kind !== 'department') || kinds[0]
const csvKind = await page.evaluate(async (kind) => {
  const res = await fetch(`/api/structure/export?kind=${encodeURIComponent(kind)}`, { credentials: 'include' })
  return new TextDecoder('utf-8').decode(await res.arrayBuffer())
}, kindForFilter)
const kindRows = csvKind.split(/\r?\n/).filter((line) => line.trim()).slice(1)
kindRows.length > 0 && kindRows.every((line) => line.split(';')[2] === kindForFilter)
  ? ok(`представления: фильтр выгрузки по типу «${kindForFilter}» оставил ${kindRows.length} строк`)
  : fail(`представления: фильтр по типу вернул ${kindRows.length} строк`)

// --- Интерфейс: четыре представления, поиск, настройки ---
await page.goto(`${BASE}/structure`, { waitUntil: 'networkidle' })
const viewButtons = ['tree', 'chart', 'people', 'table']
  .map((value) => page.locator(`[data-testid="view-mode-${value}"]`))
const viewsPresent = (await Promise.all(viewButtons.map((locator) => locator.count())))
  .every((count) => count === 1)
viewsPresent
  ? ok('интерфейс: переключатель показывает четыре представления')
  : fail('интерфейс: в переключателе не все четыре представления')

const firstUnit = flatten(viewStructure.data?.items)[0]?.node
await page.locator('[data-testid="view-mode-chart"]').click()
await page.locator('.unit-card').first().waitFor({ timeout: 15000 }).catch(() => null)
const chartCards = await page.locator('.unit-card').count()
chartCards > 0
  ? ok(`интерфейс: оргсхема рисует карточки подразделений (${chartCards})`)
  : fail('интерфейс: на оргсхеме нет карточек подразделений')

const zoomLabel = page.locator('[data-testid="structure-zoom-reset"]')
const zoomBefore = (await zoomLabel.innerText()).trim()
await page.locator('[data-testid="structure-zoom-in"]').click()
const zoomAfter = (await zoomLabel.innerText()).trim()
zoomBefore !== zoomAfter
  ? ok(`интерфейс: масштаб схемы меняется (${zoomBefore} → ${zoomAfter})`)
  : fail(`интерфейс: масштаб не изменился (${zoomBefore})`)

await page.locator('[data-testid="structure-orientation"]').click()
await page.locator('.oc-canvas.oc--horizontal').first().waitFor({ timeout: 10000 }).catch(() => null)
const horizontal = await page.locator('.oc-canvas.oc--horizontal').count()
horizontal > 0
  ? ok('интерфейс: ориентация схемы переключается на «слева направо»')
  : fail('интерфейс: ориентация схемы не переключилась')

// поиск: переход к узлу с раскрытием пути
await page.fill('[data-testid="structure-search"]', firstUnit?.name || '')
await page.locator('[data-testid="structure-search-result"]').first().waitFor({ timeout: 10000 }).catch(() => null)
const foundResults = await page.locator('[data-testid="structure-search-result"]').count()
await page.locator('[data-testid="structure-search-result"]').first().click()
await page.locator('[data-testid="structure-selection"]').waitFor({ timeout: 10000 }).catch(() => null)
const selectionText = (await page.locator('[data-testid="structure-selection"]').innerText().catch(() => '')) || ''
const selectionUrl = page.url()
foundResults > 0 && selectionText.includes(firstUnit?.name || '—') && selectionUrl.includes('unit=')
  ? ok(`интерфейс: поиск нашёл ${foundResults} совпадений и перешёл к узлу с раскрытием пути`)
  : fail(`интерфейс: поиск — совпадений ${foundResults}, панель «${selectionText.slice(0, 80)}», адрес ${selectionUrl}`)

await page.locator('[data-testid="view-mode-people"]').click()
await page.locator('.person-node').first().waitFor({ timeout: 15000 }).catch(() => null)
const personCards = await page.locator('.person-node').count()
personCards > 0
  ? ok(`интерфейс: схема «Люди» рисует карточки сотрудников (${personCards})`)
  : fail('интерфейс: на схеме «Люди» нет карточек сотрудников')

await page.locator('[data-testid="view-mode-table"]').click()
await page.locator('.structure-table tbody tr').first().waitFor({ timeout: 15000 }).catch(() => null)
const tableRows = await page.locator('.structure-table tbody tr').count()
const exportHref = await page.locator('[data-testid="structure-export-csv"]').getAttribute('href')
tableRows === departmentsTotal && (exportHref || '').includes('/structure/export')
  ? ok(`интерфейс: таблица показывает все ${tableRows} подразделений и ссылку на выгрузку`)
  : fail(`интерфейс: в таблице ${tableRows} строк вместо ${departmentsTotal}, ссылка ${exportHref}`)

// сортировка по числу сотрудников: первая строка — самое крупное подразделение
await page.locator('.structure-table th button:has-text("В отделе")').click()
const firstRowAfterSort = await page.locator('.structure-table tbody tr').first().innerText()
const largest = Math.max(...flatten(viewStructure.data?.items).map((x) => x.node.directCount || 0))
firstRowAfterSort.includes(String(largest))
  ? ok(`интерфейс: сортировка по численности ставит наверх подразделение с ${largest} сотрудниками`)
  : fail(`интерфейс: после сортировки первая строка — «${firstRowAfterSort.replace(/\s+/g, ' ').slice(0, 80)}»`)

// выбранный вид сохраняется за пользователем (настройки на сервере)
await page.reload({ waitUntil: 'networkidle' })
const viewAfterReload = await page.locator('.structure-table').count()
viewAfterReload > 0
  ? ok('интерфейс: выбранное представление сохранилось после перезагрузки')
  : fail('интерфейс: после перезагрузки открылось не то представление')

// глубокая ссылка: вид и узел из адресной строки
await page.goto(`${BASE}/structure?view=chart&unit=${firstUnit?.id}`, { waitUntil: 'networkidle' })
const deepLinked = await page.locator('[data-testid="structure-selection"]').count()
  + await page.locator('.unit-card').count()
deepLinked >= 2
  ? ok('интерфейс: глубокая ссылка открывает оргсхему с выбранным подразделением')
  : fail('интерфейс: глубокая ссылка не открыла оргсхему с выбранным подразделением')

// уборка: возвращаем вид и ориентацию к значениям по умолчанию
const prefsReset = await api(page, '/preferences', {
  method: 'PATCH',
  body: { preferences: { structureView: 'tree', structureOrientation: 'vertical' } },
})
prefsReset.status === 200 && prefsReset.data?.preferences?.structureView === 'tree'
  ? ok('уборка: настройки представления возвращены к значениям по умолчанию')
  : fail(`уборка: настройки не сброшены — ${prefsReset.status}`)

// --- Порция 5а: перенос структуры между окружениями ---
// Файл podelu.org-structure: выгрузка, план, применение, повторная загрузка.
const mark5 = Date.now().toString(36)
const transferRoot = `Перенос ${mark5}`
const transferChild = `Отдел переноса ${mark5}`
const transferDeptBefore = ((await api(page, '/directories')).data?.departments || []).length
const transferStructureBefore = await api(page, '/structure')
const transferDepthBefore = (await api(page, '/settings')).data?.settings?.org_max_depth

// выгрузка: файл отдаётся вложением, не кэшируется и не содержит сотрудников
const transferExport = await page.evaluate(async () => {
  const res = await fetch('/api/structure/transfer/export', { credentials: 'include' })
  const text = await res.text()
  let data = null
  try { data = JSON.parse(text) } catch { data = null }
  return {
    status: res.status,
    disposition: res.headers.get('Content-Disposition') || '',
    cacheControl: res.headers.get('Cache-Control') || '',
    format: data?.format,
    version: data?.version,
    departments: (data?.departments || []).length,
    lines: Array.isArray(data?.lines),
    acting: Array.isArray(data?.acting),
    hasEmployees: 'employees' in (data || {}),
    orgMaxDepth: data?.settings?.orgMaxDepth,
  }
})
transferExport.status === 200 && transferExport.format === 'podelu.org-structure'
  && transferExport.version === 1 && transferExport.disposition.includes('podelu-structure-')
  && transferExport.cacheControl.includes('no-store')
  && transferExport.departments === transferDeptBefore
  && transferExport.lines && transferExport.acting && !transferExport.hasEmployees
  ? ok(`перенос: выгрузка отдаёт файл формата (подразделений ${transferExport.departments}, сотрудников нет)`)
  : fail(`перенос: выгрузка — ${JSON.stringify(transferExport).slice(0, 260)}`)

const transferBad = await api(page, '/structure/transfer/import', {
  method: 'POST', body: { content: '{"format": "other", "version": 1, "departments": []}' },
})
transferBad.status === 400 && transferBad.data?.error === 'invalid_request'
  ? ok('перенос: файл чужого формата отклонён (400)')
  : fail(`перенос: чужой формат вернул ${transferBad.status}`)

// сотрудник не найден: ошибка плана, применение 409 и база не меняется
const transferMissing = {
  format: 'podelu.org-structure',
  version: 1,
  settings: { orgMaxDepth: 10 },
  departments: [{
    path: transferRoot,
    name: transferRoot,
    kind: 'department',
    sortOrder: 100,
    description: '',
    reportsToNone: false,
    leads: [{
      employee: {
        externalId: '',
        email: `nobody-${mark5}@example.local`,
        login: '',
        fullName: 'Никого нет',
      },
      isPrimary: true,
    }],
  }],
  lines: [],
  acting: [],
}
const transferMissingPlan = await api(page, '/structure/transfer/import', {
  method: 'POST', body: { content: JSON.stringify(transferMissing) },
})
const transferMissingApply = await api(page, '/structure/transfer/import', {
  method: 'POST', body: { content: JSON.stringify(transferMissing), apply: true },
})
const transferDeptAfterMissing = ((await api(page, '/directories')).data?.departments || []).length
transferMissingPlan.status === 200 && transferMissingPlan.data?.canApply === false
  && (transferMissingPlan.data?.summary?.errors || 0) >= 1
  && transferMissingApply.status === 409 && transferMissingApply.data?.error === 'import_has_errors'
  && transferDeptAfterMissing === transferDeptBefore
  ? ok('перенос: ненайденный сотрудник блокирует применение (409), база не изменилась')
  : fail(`перенос: ненайденный сотрудник — план ${transferMissingPlan.status}, применение ${transferMissingApply.status}`)

const transferSkipPlan = await api(page, '/structure/transfer/import', {
  method: 'POST',
  body: { content: JSON.stringify(transferMissing), skipMissingEmployees: true },
})
transferSkipPlan.status === 200 && transferSkipPlan.data?.canApply === true
  && (transferSkipPlan.data?.summary?.warnings || 0) >= 1
  ? ok('перенос: флаг «пропускать ненайденных» превращает ошибку в предупреждение')
  : fail(`перенос: флаг пропуска — ${transferSkipPlan.status} ${JSON.stringify(transferSkipPlan.data?.summary)}`)

// пара сотрудников для линии и замещения: без существующих связей и без подчинения
const transferAll = (await api(page, '/employees?perPage=200')).data?.items || []
const transferLinesNow = (await api(page, '/reporting-lines?perPage=500')).data?.items || []
const transferActingNow = (await api(page, '/acting?perPage=500')).data?.items || []
const transferEdge = (a, b) => transferLinesNow.some((l) => l.employeeId === a && l.managerId === b)
  || transferActingNow.some((x) => x.actingEmployeeId === a && x.forEmployeeId === b)
const transferPairs = []
for (const sub of transferAll) {
  for (const func of transferAll) {
    if (sub.id === func.id || sub.managerId === func.id || func.managerId === sub.id) continue
    if (transferEdge(sub.id, func.id) || transferEdge(func.id, sub.id)) continue
    transferPairs.push({ sub, func })
  }
}
const transferRef = (person) => ({
  externalId: person.sourceId || '',
  email: (person.email || '').toLowerCase(),
  login: '',
  fullName: person.fullName,
})
const transferBuild = (pair) => ({
  format: 'podelu.org-structure',
  version: 1,
  settings: { orgMaxDepth: 10 },
  departments: [
    {
      path: transferRoot,
      name: transferRoot,
      kind: 'company',
      sortOrder: 10,
      description: 'Проверка переноса',
      reportsToNone: true,
      leads: [],
    },
    {
      path: `${transferRoot} / ${transferChild}`,
      name: transferChild,
      kind: 'department',
      sortOrder: 100,
      description: '',
      reportsToNone: false,
      leads: [{ employee: transferRef(pair.func), isPrimary: true }],
    },
  ],
  lines: [{
    employee: transferRef(pair.sub),
    manager: transferRef(pair.func),
    startsAt: '2026-01-01T00:00:00',
    endsAt: null,
    comment: 'проверка переноса',
  }],
  acting: [{
    acting: transferRef(pair.sub),
    for: transferRef(pair.func),
    startsAt: '2026-02-01T00:00:00',
    endsAt: '2026-02-15T00:00:00',
    comment: 'проверка переноса',
  }],
})

// план должен быть применим: линия не должна замкнуть подчинение
let transferPair = null
let transferPlan = null
for (const pair of transferPairs.slice(0, 20)) {
  const res = await api(page, '/structure/transfer/import', {
    method: 'POST', body: { content: JSON.stringify(transferBuild(pair)) },
  })
  if (res.status === 200 && res.data?.canApply === true) {
    transferPair = pair
    transferPlan = res
    break
  }
}

let transferChildNode = null
if (!transferPair) {
  fail('перенос: не нашли пару сотрудников, для которой план применим')
} else {
  const planSummary = transferPlan.data?.summary || {}
  planSummary.createDepartments === 2 && planSummary.addLeads === 1
    && planSummary.addLines === 1 && planSummary.addActing === 1
    && transferPlan.data?.applied === false
    ? ok(`перенос: план посчитан без записи (подразделений +${planSummary.createDepartments}, назначений +${planSummary.addLeads}, линий +${planSummary.addLines}, замещений +${planSummary.addActing})`)
    : fail(`перенос: план — ${JSON.stringify(planSummary)}`)

  const transferDeptAfterPlan = ((await api(page, '/directories')).data?.departments || []).length
  transferDeptAfterPlan === transferDeptBefore
    ? ok('перенос: план ничего не записал в базу')
    : fail(`перенос: после плана подразделений ${transferDeptAfterPlan} вместо ${transferDeptBefore}`)

  const transferContent = JSON.stringify(transferBuild(transferPair))
  const transferApplied = await api(page, '/structure/transfer/import', {
    method: 'POST', body: { content: transferContent, apply: true },
  })
  transferApplied.status === 200 && transferApplied.data?.applied === true
    ? ok('перенос: план применён одной транзакцией')
    : fail(`перенос: применение вернуло ${transferApplied.status} — ${JSON.stringify(transferApplied.data)?.slice(0, 220)}`)

  // --- что именно получилось ---
  const transferStructureAfter = await api(page, '/structure')
  const transferNodes = flatten(transferStructureAfter.data?.items).map((x) => x.node)
  const rootNode5 = transferNodes.find((n) => n.name === transferRoot)
  transferChildNode = transferNodes.find((n) => n.name === transferChild) || null
  const nested5 = rootNode5 && transferChildNode
    && (rootNode5.children || []).some((c) => c.id === transferChildNode.id)
  nested5 && transferChildNode?.leads?.length === 1 && transferChildNode.leads[0].isPrimary === true
    ? ok('перенос: подразделения созданы по пути, руководитель назначен основным')
    : fail(`перенос: в снимке нет вложенности или назначения — ${JSON.stringify({ root: rootNode5?.id, child: transferChildNode?.id, leads: transferChildNode?.leads?.length })}`)

  transferStructureAfter.data?.version > transferStructureBefore.data?.version
    ? ok(`перенос: версия структуры выросла ${transferStructureBefore.data?.version} → ${transferStructureAfter.data?.version}`)
    : fail(`перенос: версия структуры не изменилась (${transferStructureBefore.data?.version})`)

  const transferLinesAfter = (await api(page, `/reporting-lines?employeeId=${transferPair.sub.id}`)).data?.items || []
  const transferActingAfter = (await api(page, '/acting?perPage=500')).data?.items || []
  const newLine5 = transferLinesAfter.find((l) => l.managerId === transferPair.func.id) || null
  const newActing5 = transferActingAfter
    .find((x) => x.actingEmployeeId === transferPair.sub.id && x.forEmployeeId === transferPair.func.id) || null
  newLine5 && newActing5
    ? ok('перенос: функциональная линия и замещение добавлены')
    : fail(`перенос: линия ${!!newLine5}, замещение ${!!newActing5}`)

  const transferAudit = await api(page, '/users/audit?entity=structure&perPage=20')
  ;(transferAudit.data?.items || []).some((item) => item.action === 'structure.transferred')
    ? ok('перенос: в аудите есть событие structure.transferred')
    : fail('перенос: в аудите нет события structure.transferred')

  // повторная загрузка того же файла ничего не дублирует
  const transferRepeat = await api(page, '/structure/transfer/import', {
    method: 'POST', body: { content: transferContent, apply: true },
  })
  const repeatSummary = transferRepeat.data?.summary || {}
  const transferDeptAfterRepeat = ((await api(page, '/directories')).data?.departments || []).length
  transferRepeat.status === 200 && repeatSummary.createDepartments === 0
    && repeatSummary.addLeads === 0 && repeatSummary.addLines === 0 && repeatSummary.addActing === 0
    && repeatSummary.skipLines === 1 && repeatSummary.skipActing === 1
    && transferDeptAfterRepeat === transferDeptBefore + 2
    ? ok('перенос: повторная загрузка того же файла ничего не дублирует')
    : fail(`перенос: повторная загрузка — ${JSON.stringify(repeatSummary)}`)

  // настройка глубины применяется только с флагом
  const depthFile = { ...transferBuild(transferPair), settings: { orgMaxDepth: 12 } }
  const depthPlan = await api(page, '/structure/transfer/import', {
    method: 'POST',
    body: { content: JSON.stringify(depthFile), applySettings: true, apply: true },
  })
  const depthAfter = (await api(page, '/settings')).data?.settings?.org_max_depth
  depthPlan.status === 200 && String(depthAfter) === '12'
    ? ok('перенос: настройка глубины из файла применена с флагом')
    : fail(`перенос: глубина после применения — ${depthAfter} (${depthPlan.status})`)
  const depthRestore = await api(page, '/settings', {
    method: 'PATCH', body: { org_max_depth: transferDepthBefore || 10 },
  })
  depthRestore.status === 200
    ? ok('уборка: настройка глубины возвращена')
    : fail(`уборка: настройка глубины не восстановлена — ${depthRestore.status}`)

  // --- уборка: назначение, линия, замещение, затем подразделения (сначала вложенные) ---
  let transferCleanupFailed = 0
  if (transferChildNode) {
    const removedLead = await api(page, `/departments/${transferChildNode.id}/leads/${transferPair.func.id}`, { method: 'DELETE' })
    if (removedLead.status !== 204) transferCleanupFailed += 1
  }
  for (const target of [newLine5, newActing5]) {
    if (!target) continue
    const path = target === newLine5 ? `/reporting-lines/${target.id}` : `/acting/${target.id}`
    const removed = await api(page, path, { method: 'DELETE' })
    if (removed.status !== 204) transferCleanupFailed += 1
  }
  const transferLeftovers = ((await api(page, '/directories')).data?.departments || [])
    .filter((d) => d.path === transferRoot || d.path.startsWith(`${transferRoot} /`))
    .sort((a, b) => b.path.length - a.path.length)
  for (const department of transferLeftovers) {
    const removed = await api(page, `/departments/${department.id}`, { method: 'DELETE' })
    if (removed.status !== 204) transferCleanupFailed += 1
  }
  const transferDeptFinal = ((await api(page, '/directories')).data?.departments || []).length
  transferCleanupFailed === 0 && transferDeptFinal === transferDeptBefore
    ? ok('уборка: подразделения, назначение, линия и замещение переноса удалены')
    : fail(`уборка: не удалено ${transferCleanupFailed}, подразделений ${transferDeptFinal} вместо ${transferDeptBefore}`)
}

// --- Интерфейс: вкладка «Перенос» в администрировании ---
// Пример из файла только проверяется (план), ничего не применяется.
await page.goto(`${BASE}/admin?tab=structure`, { waitUntil: 'networkidle' })
const transferTab = page.locator('.view-toggle button:has-text("Перенос")')
if (await transferTab.count()) {
  await transferTab.first().click()
  const panel5 = page.locator('.structure-transfer')
  await panel5.locator('textarea').first().waitFor({ timeout: 10000 })
  const exportHref5 = await panel5.locator('[data-testid="transfer-export"]').getAttribute('href')
  await panel5.locator('button:has-text("Вставить пример")').first().click()
  await panel5.locator('button:has-text("Проверить")').first().click()
  await panel5.locator('table.grid').first().waitFor({ timeout: 15000 }).catch(() => null)
  const rows5 = await panel5.locator('table.grid tbody tr').count()
  const applyDisabled5 = await panel5.locator('button:has-text("Применить")').first().isDisabled()
  const panelText5 = (await panel5.innerText()) || ''
  ;(exportHref5 || '').includes('/structure/transfer/export') && rows5 >= 2
    && panelText5.includes('Подразделений в файле')
    ? ok(`интерфейс: вкладка «Перенос» показывает план примера (${rows5} подразделений) и ссылку на выгрузку`)
    : fail(`интерфейс: вкладка «Перенос» — строк ${rows5}, ссылка ${exportHref5}, «Применить» заблокирована: ${applyDisabled5}`)
} else {
  fail('интерфейс: вкладка «Перенос» не найдена')
}

// --- Порция 5б: перенос сотрудников между окружениями ---
// Файл podelu.employees: выгрузка в трёх форматах, план, применение, решения
// по расхождениям, повторная загрузка и уборка созданного.
const mark5b = Date.now().toString(36)
const empEmail = `transfer-5b-${mark5b}@example.local`
const empName = `Сотрудник переноса ${mark5b}`
const empRoot = `Перенос сотрудников ${mark5b}`
const empChild = `Отдел ${mark5b}`
const empPosition = `Должность ${mark5b}`
const empPositionNext = `Должность 2 ${mark5b}`

const empCountBefore = ((await api(page, '/employees?perPage=1000')).data?.items || []).length
const dirs5bBefore = (await api(page, '/directories')).data || {}
const empDeptBefore = (dirs5bBefore.departments || []).length
const empPosBefore = (dirs5bBefore.positions || []).length
const empStructureBefore = await api(page, '/structure')

const empRecord = (overrides = {}) => ({
  email: empEmail,
  externalId: `5b-${mark5b}`,
  fullName: empName,
  phone: '+7 900 000-00-01',
  isActive: true,
  position: empPosition,
  department: `${empRoot} / ${empChild}`,
  manager: '',
  ...overrides,
})
const empDoc = (records) => JSON.stringify({
  format: 'podelu.employees', version: 1, employees: records,
})

// выгрузка: вложение, не кэшируется, без логинов и паролей
const empExport = await page.evaluate(async () => {
  const read = async (format) => {
    const res = await fetch(`/api/employees/transfer/export?format=${format}`, { credentials: 'include' })
    const text = await res.text()
    return {
      status: res.status,
      type: res.headers.get('Content-Type') || '',
      disposition: res.headers.get('Content-Disposition') || '',
      cacheControl: res.headers.get('Cache-Control') || '',
      head: text.slice(0, 400),
      size: text.length,
    }
  }
  const json = await read('json')
  const csv = await read('csv')
  const zip = await read('zip')
  const full = await (await fetch('/api/employees/transfer/export?format=json', { credentials: 'include' })).json()
  return { json, csv, zip, full }
})
empExport.json.status === 200 && empExport.json.disposition.includes('podelu-employees-')
  && empExport.json.cacheControl.includes('no-store')
  && empExport.full?.format === 'podelu.employees' && empExport.full?.version === 1
  && (empExport.full?.employees || []).length === empCountBefore
  && empExport.full.employees.every((e) => !('login' in e) && !('password' in e))
  ? ok(`перенос сотрудников: выгрузка JSON — ${empExport.full.employees.length} карточек, без логинов и паролей`)
  : fail(`перенос сотрудников: выгрузка JSON — ${JSON.stringify(empExport.json).slice(0, 220)}`)

empExport.csv.status === 200 && empExport.csv.type.includes('text/csv')
  && empExport.csv.disposition.includes('.csv')
  && empExport.csv.head.replace(/^\ufeff/, '').startsWith('Email;Табельный номер;ФИО')
  ? ok('перенос сотрудников: выгрузка CSV с русскими заголовками и разделителем «;»')
  : fail(`перенос сотрудников: выгрузка CSV — ${JSON.stringify(empExport.csv).slice(0, 220)}`)

empExport.zip.status === 200 && empExport.zip.type.includes('application/zip')
  && empExport.zip.disposition.includes('.zip') && empExport.zip.size > 0
  ? ok(`перенос сотрудников: выгрузка ZIP с фотографиями (${empExport.zip.size} байт)`)
  : fail(`перенос сотрудников: выгрузка ZIP — ${JSON.stringify(empExport.zip).slice(0, 220)}`)

const empBad = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: '{"format": "other", "version": 1, "employees": []}' },
})
empBad.status === 400 && empBad.data?.error === 'invalid_request'
  ? ok('перенос сотрудников: файл чужого формата отклонён (400)')
  : fail(`перенос сотрудников: чужой формат вернул ${empBad.status}`)

// план ничего не пишет в базу
const empPlan = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: empDoc([empRecord()]) },
})
const empAfterPlan = (await api(page, '/directories')).data || {}
empPlan.status === 200 && empPlan.data?.applied === false && empPlan.data?.canApply === true
  && empPlan.data?.summary?.create === 1 && empPlan.data?.summary?.newDepartments === 2
  && empPlan.data?.summary?.newPositions === 1
  && (empAfterPlan.departments || []).length === empDeptBefore
  && (empAfterPlan.positions || []).length === empPosBefore
  ? ok(`перенос сотрудников: план посчитан без записи (сотрудник +1, подразделений +${empPlan.data?.summary?.newDepartments}, должностей +${empPlan.data?.summary?.newPositions})`)
  : fail(`перенос сотрудников: план — ${empPlan.status} ${JSON.stringify(empPlan.data?.summary)}`)

// сотрудник — свой руководитель: ошибка плана, 409 и база не меняется
const empCycle = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: empDoc([empRecord({ manager: empEmail })]), apply: true },
})
const empAfterCycle = (await api(page, '/directories')).data || {}
empCycle.status === 409 && empCycle.data?.error === 'import_has_errors'
  && (empAfterCycle.departments || []).length === empDeptBefore
  ? ok('перенос сотрудников: цикл подчинения блокирует применение (409), база не изменилась')
  : fail(`перенос сотрудников: цикл вернул ${empCycle.status}`)

// применение
const empApply = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: empDoc([empRecord()]), apply: true },
})
const empCreated = (await api(page, `/employees?q=${encodeURIComponent(empEmail)}&perPage=10`)).data?.items || []
const empPerson = empCreated[0] || null
empApply.status === 200 && empApply.data?.applied === true && empPerson
  ? ok('перенос сотрудников: план применён одной транзакцией')
  : fail(`перенос сотрудников: применение вернуло ${empApply.status} — ${JSON.stringify(empApply.data?.summary)}`)

const empStructureAfter = await api(page, '/structure')
const empNodes = flatten(empStructureAfter.data?.items).map((x) => x.node)
const empRootNode = empNodes.find((n) => n.name === empRoot)
const empChildNode = empNodes.find((n) => n.name === empChild)
const empNested = empRootNode && empChildNode
  && (empRootNode.children || []).some((c) => c.id === empChildNode.id)
empNested && empChildNode?.directCount === 1
  ? ok('перенос сотрудников: подразделения созданы по пути, сотрудник распределён')
  : fail(`перенос сотрудников: в снимке нет вложенности — ${JSON.stringify({ root: empRootNode?.id, child: empChildNode?.id })}`)

empStructureAfter.data?.version > empStructureBefore.data?.version
  ? ok(`перенос сотрудников: версия структуры выросла ${empStructureBefore.data?.version} → ${empStructureAfter.data?.version}`)
  : fail(`перенос сотрудников: версия структуры не изменилась (${empStructureBefore.data?.version})`)

const empAudit = await api(page, '/users/audit?entity=employee&perPage=20')
;(empAudit.data?.items || []).some((item) => item.action === 'employees.transferred')
  ? ok('перенос сотрудников: в аудите есть событие employees.transferred')
  : fail('перенос сотрудников: в аудите нет события employees.transferred')

// расхождение по должности: по умолчанию остаётся за системой
const empConflictPlan = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: empDoc([empRecord({ position: empPositionNext })]) },
})
const empConflictField = (empConflictPlan.data?.employees?.[0]?.fields || [])
  .find((f) => f.field === 'position') || null
empConflictPlan.status === 200 && empConflictField?.conflict === true
  && empConflictField?.choice === 'current'
  && (empConflictField?.choices || []).includes('incoming')
  ? ok('перенос сотрудников: расхождение по должности по умолчанию остаётся за системой')
  : fail(`перенос сотрудников: расхождение — ${JSON.stringify(empConflictField)?.slice(0, 220)}`)

const empKeep = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: empDoc([empRecord({ position: empPositionNext })]), apply: true },
})
const empAfterKeep = (await api(page, `/employees?q=${encodeURIComponent(empEmail)}&perPage=10`)).data?.items || []
empKeep.status === 200 && empAfterKeep[0]?.position === empPosition
  ? ok('перенос сотрудников: без решения значение из файла не применяется')
  : fail(`перенос сотрудников: после применения без решения должность — ${empAfterKeep[0]?.position}`)

// решение «из файла»
const empDecision = { [empEmail]: { fields: { position: { choice: 'incoming' } } } }
const empTake = await api(page, '/employees/transfer/import', {
  method: 'POST',
  body: { content: empDoc([empRecord({ position: empPositionNext })]), decisions: empDecision, apply: true },
})
const empAfterTake = (await api(page, `/employees?q=${encodeURIComponent(empEmail)}&perPage=10`)).data?.items || []
empTake.status === 200 && empAfterTake[0]?.position === empPositionNext
  ? ok('перенос сотрудников: решение «из файла» записало должность')
  : fail(`перенос сотрудников: после решения «из файла» должность — ${empAfterTake[0]?.position}`)

// повторная загрузка того же файла ничего не дублирует
const empRepeat = await api(page, '/employees/transfer/import', {
  method: 'POST', body: { content: empDoc([empRecord({ position: empPositionNext })]), apply: true },
})
const empAfterRepeat = (await api(page, '/employees?perPage=1000')).data?.items || []
const empDirsRepeat = (await api(page, '/directories')).data || {}
empRepeat.status === 200 && empRepeat.data?.summary?.create === 0
  && empRepeat.data?.summary?.update === 0 && empRepeat.data?.summary?.unchanged === 1
  && empAfterRepeat.length === empCountBefore + 1
  && (empDirsRepeat.departments || []).length === empDeptBefore + 2
  ? ok('перенос сотрудников: повторная загрузка того же файла ничего не дублирует')
  : fail(`перенос сотрудников: повторная загрузка — ${JSON.stringify(empRepeat.data?.summary)}`)

// --- уборка: сотрудник, затем подразделения (сначала вложенные) и должности ---
let empCleanupFailed = 0
if (empPerson) {
  const removed = await api(page, `/employees/${empPerson.id}`, { method: 'DELETE' })
  if (removed.status !== 204) empCleanupFailed += 1
}
const empLeftoverDirs = ((await api(page, '/directories')).data?.departments || [])
  .filter((d) => d.path === empRoot || d.path.startsWith(`${empRoot} /`))
  .sort((a, b) => b.path.length - a.path.length)
for (const department of empLeftoverDirs) {
  const removed = await api(page, `/departments/${department.id}`, { method: 'DELETE' })
  if (removed.status !== 204) empCleanupFailed += 1
}
const empLeftoverPositions = ((await api(page, '/directories')).data?.positions || [])
  .filter((p) => p.name === empPosition || p.name === empPositionNext)
for (const position of empLeftoverPositions) {
  const removed = await api(page, `/positions/${position.id}`, { method: 'DELETE' })
  if (removed.status !== 204) empCleanupFailed += 1
}
const empFinal = (await api(page, '/directories')).data || {}
const empFinalCount = ((await api(page, '/employees?perPage=1000')).data?.items || []).length
empCleanupFailed === 0 && empFinalCount === empCountBefore
  && (empFinal.departments || []).length === empDeptBefore
  && (empFinal.positions || []).length === empPosBefore
  ? ok('уборка: сотрудник, подразделения и должности переноса удалены')
  : fail(`уборка: не удалено ${empCleanupFailed}, сотрудников ${empFinalCount} вместо ${empCountBefore}, подразделений ${(empFinal.departments || []).length} вместо ${empDeptBefore}, должностей ${(empFinal.positions || []).length} вместо ${empPosBefore}`)

// --- Интерфейс: вкладка «Перенос сотрудников» в администрировании ---
// Пример из файла только проверяется (план), ничего не применяется.
await page.goto(`${BASE}/admin?tab=structure`, { waitUntil: 'networkidle' })
const empTab = page.locator('.view-toggle button:has-text("Перенос сотрудников")')
if (await empTab.count()) {
  await empTab.first().click()
  const panel5b = page.locator('.employees-transfer')
  await panel5b.locator('textarea').first().waitFor({ timeout: 10000 })
  const exportHref5b = await panel5b.locator('[data-testid="employees-transfer-export-zip"]').getAttribute('href')
  await panel5b.locator('button:has-text("Вставить пример")').first().click()
  await panel5b.locator('[data-testid="employees-transfer-check"]').click()
  await panel5b.locator('[data-testid="employees-transfer-plan"]').waitFor({ timeout: 15000 }).catch(() => null)
  const entries5b = await panel5b.locator('.transfer-entry').count()
  const panelText5b = (await panel5b.innerText()) || ''
  ;(exportHref5b || '').includes('/employees/transfer/export') && entries5b >= 1
    && panelText5b.includes('Сотрудников в файле')
    ? ok(`интерфейс: вкладка «Перенос сотрудников» показывает план примера (${entries5b} записей) и ссылку на выгрузку`)
    : fail(`интерфейс: вкладка «Перенос сотрудников» — записей ${entries5b}, ссылка ${exportHref5b}`)
} else {
  fail('интерфейс: вкладка «Перенос сотрудников» не найдена')
}

if (errors.length) {
  errors.forEach((e) => fail(`консоль: ${e}`))
} else {
  ok('консоль: ошибок страницы нет')
}

console.log(`\nИтог: ${passed} успешно, ${failed} неудачно`)
await browser.close()
process.exit(failed ? 1 : 0)
