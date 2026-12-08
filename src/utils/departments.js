/**
 * Подразделения: общие помощники для работы по идентификатору.
 *
 * Подразделение опознаётся по идентификатору (departmentId), а название
 * осталось подписью и запасным вариантом для старых ссылок вида
 * ?department=<название>. Помощники собраны здесь, потому что ими
 * пользуются каталог сотрудников, карточка сотрудника и админка.
 */

/**
 * Подпись подразделения: полный путь от корня (path), если сервер его
 * прислал, иначе название.
 */
export function departmentLabel(department) {
  if (!department) return ''
  return department.path || department.name || ''
}

/**
 * Опции выбора подразделения: значение — идентификатор (строкой),
 * подпись — путь подразделения или его название.
 */
export function departmentOptions(directories) {
  const list = directories?.departments || []
  return list.map((d) => ({ id: String(d.id), label: departmentLabel(d) }))
}

/**
 * Отделы с указанным названием — без учёта регистра и лишних пробелов.
 * Названия могут совпадать у разных отделов, поэтому возвращаем список.
 */
export function findDepartmentsByName(directories, name) {
  const wanted = String(name ?? '').trim().toLowerCase()
  if (!wanted) return []
  const list = directories?.departments || []
  return list.filter((d) => String(d.name ?? '').trim().toLowerCase() === wanted)
}

/**
 * Идентификаторы подразделений из ссылки на каталог сотрудников:
 *   ?departmentId=<id>   — подразделение по идентификатору (приоритет);
 *   ?department=<название> — старая ссылка: все отделы с таким названием.
 * Значения — строки, как их передаёт мультиселект фильтра.
 */
export function resolveDepartmentIds(query, directories) {
  const ids = []
  const add = (value) => {
    const id = String(value ?? '').trim()
    if (id && !ids.includes(id)) ids.push(id)
  }
  const rawId = query?.departmentId
  const hasId = Array.isArray(rawId)
    ? rawId.some((v) => v !== undefined && v !== null && v !== '')
    : rawId !== undefined && rawId !== null && rawId !== ''
  if (hasId) {
    for (const part of (Array.isArray(rawId) ? rawId : [rawId])) {
      for (const piece of String(part).split(',')) add(piece)
    }
    return ids
  }
  for (const d of findDepartmentsByName(directories, query?.department)) add(d.id)
  return ids
}

/**
 * Идентификатор подразделения сотрудника: из ответа сервера, а если его
 * нет (старый ответ) — по названию подразделения из справочника.
 */
export function resolveEmployeeDepartmentId(employee, directories) {
  if (!employee) return null
  const id = employee.departmentId
  if (id !== undefined && id !== null && id !== '') {
    const num = Number(id)
    return Number.isFinite(num) ? num : null
  }
  const found = findDepartmentsByName(directories, employee.department)
  return found.length ? Number(found[0].id) : null
}

/**
 * Данные узла структуры для перехода в каталог сотрудников: идентификатор
 * и название. Название оставлено для подсказок, фильтр строится по id.
 */
export function departmentNodePayload(node) {
  return { id: node?.id ?? null, name: node?.name ?? '' }
}
