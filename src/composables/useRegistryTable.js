/**
 * Серверная таблица реестра: сортировка и постраничная выдача.
 *
 * Сортировка выполняется на сервере — поэтому клик по заголовку
 * меняет порядок всего набора данных, а не только загруженной страницы.
 * Ответ сервера: {items, total, page, perPage, pages}.
 *
 * Два способа загрузки:
 *   1. store + key — реестры портала (сотрудники, положения, обязанности,
 *      документы): данные складываются в стор, оттуда же берутся
 *      панелями карточек;
 *   2. fetcher — локальные списки раздела (корреспонденция, пользователи,
 *      аудит, продукты): загрузчик возвращает ответ сервера как есть.
 *
 *   const table = useRegistryTable({
 *     store: portal,
 *     key: 'duties',
 *     sortKey: 'title',
 *     buildParams: (state) => ({ q: q.value, ...state }),
 *   })
 *
 * Размер страницы по умолчанию берётся из настроек профиля (preferencesStore),
 * а выбор пользователя сохраняется туда же.
 */
import { computed, reactive, ref, watch } from 'vue'

import { usePreferencesStore } from '../stores/preferencesStore'

export function useRegistryTable({
  store = null,
  key = null,
  fetcher = null,
  sortKey = '',
  sortDir = 'asc',
  perPage = null,
  buildParams = null,
  auto = true,
}) {
  // Размер страницы по умолчанию берём из настроек профиля (см. preferencesStore)
  const preferences = usePreferencesStore()
  const sortBy = ref(sortKey)
  const direction = ref(sortDir)
  const page = ref(1)
  const size = ref(perPage || preferences.perPage || 50)
  const loading = ref(false)
  const localItems = ref([])
  const total = ref(0)
  const pages = ref(1)

  const items = computed(() => (fetcher ? localItems.value : (store?.[key] || [])))
  const from = computed(() => (total.value ? (page.value - 1) * size.value + 1 : 0))
  const to = computed(() => Math.min(page.value * size.value, total.value))
  const isEmpty = computed(() => !loading.value && total.value === 0)

  async function load() {
    loading.value = true
    try {
      const state = {
        sort: sortBy.value,
        dir: direction.value,
        page: page.value,
        perPage: size.value,
      }
      const params = buildParams ? buildParams(state) : state
      const data = fetcher
        ? await fetcher(params)
        : await store.fetchRegistry(key, { ...state, ...params })
      const list = data?.items || []
      if (fetcher) localItems.value = list
      total.value = data?.total ?? list.length
      pages.value = data?.pages ?? 1
      // сервер мог скорректировать страницу (после удаления или фильтрации)
      if (data?.page) page.value = data.page
    } finally {
      loading.value = false
    }
  }

  function toggleSort(nextKey) {
    if (sortBy.value === nextKey) {
      direction.value = direction.value === 'asc' ? 'desc' : 'asc'
    } else {
      sortBy.value = nextKey
      direction.value = 'asc'
    }
    page.value = 1
    load()
  }

  function setPage(next) {
    const target = Math.min(Math.max(1, next), Math.max(1, pages.value))
    if (target === page.value) return
    page.value = target
    load()
  }

  function setPerPage(next) {
    size.value = next
    page.value = 1
    // Выбор сохраняется в настройках профиля: не сбрасывается при перезагрузке
    // и переносится между устройствами.
    preferences.set('perPage', next)
    load()
  }

  // Размер страницы из настроек может прийти уже после создания таблицы
  // (настройки грузятся с сервера после входа) — тогда перечитываем его.
  watch(() => preferences.perPage, (value) => {
    if (!value || value === size.value) return
    size.value = value
    page.value = 1
    load()
  })

  function reload() {
    return load()
  }

  if (auto) load()

  // reactive-обёртка: в шаблоне значения доступны без .value
  return reactive({
    items,
    loading,
    total,
    pages,
    page,
    perPage: size,
    sortBy,
    sortDir: direction,
    from,
    to,
    isEmpty,
    toggleSort,
    setPage,
    setPerPage,
    reload,
    load,
  })
}

/** Наблюдатель: перезагрузка таблицы при смене фильтров. */
export function watchTableFilters(table, sources) {
  watch(sources, () => {
    table.page = 1
    table.load()
  })
}
