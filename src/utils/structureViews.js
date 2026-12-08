/**
 * Представления структуры компании (релиз 1.8.0, порция 4).
 *
 * Все функции чистые: на вход — ответ `GET /api/structure` (дерево
 * подразделений `items` и список людей `people`), на выход — готовые данные
 * для четырёх представлений: оргсхемы, схемы «Люди», дерева и таблицы.
 *
 * Почему так: снимок структуры уже лежит в памяти браузера, поэтому
 * сортировка таблицы, поиск и раскрытие пути считаются на клиенте и не
 * требуют запросов к серверу. Дерево подразделений клиент не пересортировывает —
 * порядок уровней задаёт сервер (sortOrder, затем название).
 *
 * Руководитель сотрудника приходит с сервера уже вычисленным
 * (`managerResolvedId`): правило «явный руководитель → руководитель отдела →
 * предок → обрыв на первом лице» клиенту неизвестно.
 */

/** Разделитель уровней пути — тот же, что на сервере (`rules.PATH_SEPARATOR`). */
export const PATH_SEPARATOR = ' / '

/** Сколько результатов поиска показываем в выпадающем списке. */
export const SEARCH_LIMIT = 12

/**
 * Границы масштаба оргсхемы. В эталоне границы кнопок и колеса мыши
 * расходились (0.3 и 0.2) — здесь они единые, чтобы схема не «уезжала»
 * при переключении способа масштабирования.
 */
export const ZOOM_MIN = 0.3
export const ZOOM_MAX = 1.6

/** Приводит масштаб к допустимым границам. */
export function clampZoom(value, min = ZOOM_MIN, max = ZOOM_MAX) {
  const zoom = Number(value)
  if (!Number.isFinite(zoom)) return 1
  return Math.min(max, Math.max(min, zoom))
}

/**
 * Склонение существительного после числа: `pluralRu(2, ['сотрудник',
 * 'сотрудника', 'сотрудников'])` → «сотрудника».
 */
export function pluralRu(count, forms) {
  const value = Math.abs(Number(count) || 0)
  const mod100 = value % 100
  const mod10 = value % 10
  if (mod100 > 10 && mod100 < 20) return forms[2]
  if (mod10 > 1 && mod10 < 5) return forms[1]
  if (mod10 === 1) return forms[0]
  return forms[2]
}

/**
 * Лес подразделений из вложенного дерева снимка: `[{ id, item, depth, children }]`.
 *
 * Узел, встречающийся второй раз (битые данные), не дублируется — иначе
 * рекурсивные компоненты схемы разошлись бы по кругу.
 */
export function unitForest(items = [], depth = 0, seen = new Set()) {
  const forest = []
  for (const item of items || []) {
    if (!item || item.id === undefined || item.id === null) continue
    if (seen.has(item.id)) continue
    seen.add(item.id)
    forest.push({
      id: item.id,
      item,
      depth,
      children: unitForest(item.children || [], depth + 1, seen),
    })
  }
  return forest
}

/** Индекс леса: `id → { node, parentId }`. */
export function indexForest(forest = []) {
  const index = new Map()
  const walk = (nodes, parentId) => {
    for (const node of nodes) {
      index.set(node.id, { node, parentId })
      walk(node.children || [], node.id)
    }
  }
  walk(forest, null)
  return index
}

/** Предки узла от корня, без самого узла. */
export function ancestorsOf(index, id) {
  const path = []
  const seen = new Set()
  let current = index.get(id)?.parentId ?? null
  while (current !== null && current !== undefined && !seen.has(current)) {
    seen.add(current)
    path.unshift(current)
    current = index.get(current)?.parentId ?? null
  }
  return path
}

/** Множество узлов, раскрытых до заданной глубины (`levels = null` — все уровни). */
export function expandedToLevel(forest = [], levels = null) {
  const result = new Set()
  const walk = (nodes) => {
    for (const node of nodes) {
      const kids = node.children || []
      if (kids.length && (levels === null || node.depth + 1 < levels)) result.add(node.id)
      walk(kids)
    }
  }
  walk(forest)
  return result
}

/** Максимальная глубина леса (1 — только корни). */
export function forestDepth(forest = []) {
  let depth = 0
  const walk = (nodes) => {
    for (const node of nodes) {
      depth = Math.max(depth, node.depth + 1)
      walk(node.children || [])
    }
  }
  walk(forest)
  return depth
}

/** Сколько подразделений во всей ветке узла (без него самого). */
function branchUnits(node) {
  return (node.children || []).reduce((sum, child) => sum + 1 + branchUnits(child), 0)
}

/**
 * Плоские строки подразделений в порядке дерева — основа таблицы и выгрузки.
 *
 * Строка несёт путь от корня, уровень, руководителя и счётчики. `treeOrder`
 * нужен сортировке «как в структуре»: при сортировке по числам порядок
 * уровней сбивается, а по `treeOrder` восстанавливается.
 */
export function unitRows(forest = []) {
  const rows = []
  const walk = (nodes, parentPath, parentId, level) => {
    for (const node of nodes) {
      const item = node.item || {}
      const name = item.name || ''
      const path = parentPath ? `${parentPath}${PATH_SEPARATOR}${name}` : name
      const lead = item.lead || null
      const kids = node.children || []
      rows.push({
        id: node.id,
        item,
        name,
        path,
        parentPath,
        parentId,
        level,
        kind: item.kind || 'department',
        leadId: lead?.id ?? null,
        leadName: lead?.fullName || '',
        leadPosition: lead?.position || '',
        leadCount: Array.isArray(item.leads) ? item.leads.length : 0,
        directCount: Number(item.directCount) || 0,
        totalCount: Number(item.totalCount) || 0,
        childCount: kids.length,
        branchUnitCount: branchUnits(node),
        directReports: Number(item.directReports) || 0,
        staffWithoutLead: Number(item.staffWithoutLead) || 0,
        treeOrder: rows.length,
      })
      walk(kids, path, node.id, level + 1)
    }
  }
  walk(forest, '', null, 1)
  return rows
}

/**
 * Сортировка строк таблицы: путь — порядком дерева, числа — по величине,
 * строки — по алфавиту. При равенстве строки возвращаются к порядку дерева.
 */
export function sortRows(rows = [], key = 'path', dir = 'asc') {
  const sign = dir === 'desc' ? -1 : 1
  if (key === 'path') return [...rows].sort((a, b) => (a.treeOrder - b.treeOrder) * sign)
  return [...rows].sort((a, b) => {
    const left = a[key]
    const right = b[key]
    if (typeof left === 'number' && typeof right === 'number') {
      return (left - right) * sign || a.treeOrder - b.treeOrder
    }
    return String(left ?? '').localeCompare(String(right ?? ''), 'ru') * sign
      || a.treeOrder - b.treeOrder
  })
}

/** Типы уровней для фильтра таблицы: `[{ value, label, count }]`. */
export function kindOptions(rows = []) {
  const counts = new Map()
  for (const row of rows) {
    const kind = row.kind || 'department'
    counts.set(kind, (counts.get(kind) || 0) + 1)
  }
  return [...counts.entries()]
    .map(([value, count]) => ({ value, label: value, count }))
    .sort((a, b) => a.label.localeCompare(b.label, 'ru'))
}

/**
 * Лес «кто кому подчиняется» по вычисленному руководителю.
 *
 * Узел: `{ id, item, depth, children, functional, directCount, functionalCount, branchCount }`.
 * Сотрудник без линейного руководителя встаёт под функционального и получает
 * признак `functional` (пунктирная линия) — иначе он повисает отдельным корнем.
 * Цикл в данных не прячет людей: оставшиеся становятся корнями.
 */
export function peopleForest(people = []) {
  const active = (people || []).filter((person) => person && person.isActive !== false
    && person.id !== undefined && person.id !== null)
  const ids = new Set(active.map((person) => person.id))
  const children = new Map()
  const viaFunctional = new Set()
  for (const person of active) {
    let parent = person.managerResolvedId
    if (!ids.has(parent) || parent === person.id) parent = null
    if (parent === null) {
      const functional = (person.functionalManagerIds || [])
        .find((id) => id !== person.id && ids.has(id))
      if (functional !== undefined) {
        parent = functional
        viaFunctional.add(person.id)
      }
    }
    if (!children.has(parent)) children.set(parent, [])
    children.get(parent).push(person)
  }

  const seen = new Set()
  const build = (person, depth) => {
    seen.add(person.id)
    const kids = (children.get(person.id) || []).filter((kid) => !seen.has(kid.id))
    const node = {
      id: person.id,
      item: person,
      depth,
      functional: depth > 0 && viaFunctional.has(person.id),
      children: [],
      directCount: 0,
      functionalCount: 0,
      branchCount: 0,
    }
    node.children = kids.map((kid) => build(kid, depth + 1))
    node.directCount = node.children.length
    node.functionalCount = node.children.filter((kid) => kid.functional).length
    node.branchCount = node.children.reduce(
      (sum, kid) => sum + 1 + kid.branchCount, 0)
    return node
  }

  const order = (a, b) => (b.branchCount - a.branchCount)
    || String(a.item.fullName || '').localeCompare(String(b.item.fullName || ''), 'ru')
  const roots = (children.get(null) || []).map((person) => build(person, 0))
  for (const person of active) {
    if (!seen.has(person.id)) roots.push(build(person, 0))
  }
  return roots.sort(order)
}

/**
 * Поиск по структуре: подразделения и люди, до `limit` совпадений.
 *
 * Сначала показываем то, что начинается с запроса, потом — где он встречается
 * внутри. Результат несёт `type` (`unit` | `person`), `id`, `title` и
 * `subtitle` — по нему представление переходит к узлу и раскрывает путь.
 */
export function searchStructure(query, rows = [], people = [], limit = SEARCH_LIMIT) {
  const needle = String(query || '').trim().toLocaleLowerCase('ru')
  if (!needle) return []
  const score = (text) => {
    const value = String(text || '').toLocaleLowerCase('ru')
    if (!value) return 0
    if (value === needle) return 3
    if (value.startsWith(needle)) return 2
    return value.includes(needle) ? 1 : 0
  }
  const results = []
  for (const row of rows) {
    // путь даёт более высокий вес, если запрос совпал с ним целиком или с
    // начала: «компания / служба» — это про службу, а не про отдел внутри неё
    const value = Math.max(score(row.name), score(row.path))
    if (value) {
      results.push({
        type: 'unit',
        id: row.id,
        title: row.name,
        subtitle: row.parentPath || '',
        score: value,
      })
    }
  }
  for (const person of people || []) {
    if (!person || person.isActive === false) continue
    const value = Math.max(score(person.fullName), score(person.position) ? 1 : 0)
    if (value) {
      results.push({
        type: 'person',
        id: person.id,
        title: person.fullName || '',
        subtitle: person.position || '',
        score: value,
      })
    }
  }
  return results
    .sort((a, b) => b.score - a.score || a.title.localeCompare(b.title, 'ru'))
    .slice(0, limit)
}

/**
 * «Мои подразделения» для метки «Вы здесь»: свой отдел сотрудника и все
 * подразделения, где он назначен руководителем.
 *
 * В портале учётная запись и сотрудник — разные сущности, поэтому метка
 * считается от сотрудника пользователя (`auth.user.employeeId`), а не от
 * идентификатора учётной записи.
 */
export function myUnitIds(items = [], employeeId = null, departmentId = null) {
  const mine = new Set()
  const wanted = employeeId === null || employeeId === undefined ? null : Number(employeeId)
  const own = departmentId === null || departmentId === undefined ? null : Number(departmentId)
  if (own !== null) mine.add(own)
  if (wanted === null) return mine
  const walk = (nodes) => {
    for (const node of nodes || []) {
      if (!node) continue
      const leads = Array.isArray(node.leads) ? node.leads : []
      if (leads.some((lead) => Number(lead.employeeId ?? lead.id) === wanted)) mine.add(node.id)
      walk(node.children || [])
    }
  }
  walk(items)
  return mine
}

/**
 * Раскрывает путь к узлу в наборе «свёрнутых» узлов дерева: возвращает новое
 * множество без предков узла. Дерево структуры хранит свёрнутость (а не
 * раскрытость), поэтому «раскрыть путь» — это убрать предков из `collapsed`.
 */
export function revealInCollapsed(collapsed, index, id) {
  const next = new Set(collapsed || [])
  for (const ancestor of ancestorsOf(index, id)) next.delete(ancestor)
  next.delete(id)
  return next
}

/** Раскрывает путь к узлу в наборе «раскрытых» узлов схемы. */
export function revealInExpanded(expanded, index, id) {
  const next = new Set(expanded || [])
  for (const ancestor of ancestorsOf(index, id)) next.add(ancestor)
  return next
}
