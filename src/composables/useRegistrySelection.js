/**
 * Выбор записей реестра на текущей странице (массовые операции, релиз 1.6.0).
 *
 * Выбор живёт на странице: при смене страницы или фильтров он сбрасывается —
 * иначе массовая операция применялась бы к записям, которых пользователь
 * уже не видит. «Выбрать все» отмечает только текущую страницу.
 *
 *   const selection = useRegistrySelection()
 *   selection.setPage(table.items.map((item) => item.id))  // кто на странице
 *   selection.toggle(item.id)     // переключить строку
 *   selection.toggleAll()         // выбрать (или снять) всех на странице
 *   selection.reset()             // снять выделение
 */
import { computed, reactive, ref } from 'vue'

export function useRegistrySelection() {
  // Выбранные id записи.
  const selected = ref([])
  // Записи текущей страницы — по ним работает «выбрать все на странице».
  const pageIds = ref([])

  /** Число выбранных записей. */
  const count = computed(() => selected.value.length)

  /** Выбрана ли запись с таким id. */
  function isSelected(id) {
    return selected.value.includes(id)
  }

  /** Переключить запись в выделении. */
  function toggle(id) {
    const index = selected.value.indexOf(id)
    if (index >= 0) selected.value.splice(index, 1)
    else selected.value.push(id)
  }

  /** Запомнить записи текущей страницы. */
  function setPage(ids) {
    pageIds.value = [...(ids || [])]
  }

  /** Все записи страницы выбраны — галочка в шапке отмечена целиком. */
  const allSelected = computed(() => pageIds.value.length > 0
    && pageIds.value.every((id) => selected.value.includes(id)))

  /** Выбрана часть записей страницы — галочка в шапке в неопределённом состоянии. */
  const someSelected = computed(() => count.value > 0 && !allSelected.value)

  /** «Выбрать все на странице»: отмечает страницу целиком или снимает отметку. */
  function toggleAll() {
    const ids = pageIds.value
    if (!ids.length) return
    if (allSelected.value) {
      selected.value = selected.value.filter((id) => !ids.includes(id))
      return
    }
    selected.value = [...new Set([...selected.value, ...ids])]
  }

  /** Снять выделение (кнопка «Снять выделение», смена страницы или фильтров). */
  function reset() {
    selected.value = []
  }

  /** Список выбранных id — для запроса массовой операции. */
  const selectedIds = computed(() => [...selected.value])

  // reactive-обёртка: в шаблоне значения доступны без .value (как в useRegistryTable)
  return reactive({
    selectedIds,
    count,
    allSelected,
    someSelected,
    isSelected,
    toggle,
    toggleAll,
    setPage,
    reset,
  })
}
