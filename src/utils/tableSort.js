/** Сортировка таблиц по клику на заголовок (стандарт реестров).
 *
 * useTableSort() → { sortBy, sortDir, toggle, apply }
 *   apply(list, accessors) — новый массив, сортировка по текущему ключу;
 *   пустые значения всегда в конце; строки — по правилам локали ru.
 */
import { ref } from 'vue'

export function useTableSort(initialKey = '', initialDir = 'asc') {
  const sortBy = ref(initialKey)
  const sortDir = ref(initialDir)

  function toggle(key) {
    if (sortBy.value === key) {
      sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
    } else {
      sortBy.value = key
      sortDir.value = 'asc'
    }
  }

  function apply(list, accessors) {
    const key = sortBy.value
    if (!key || !accessors[key]) return list
    const get = accessors[key]
    const dir = sortDir.value === 'desc' ? -1 : 1
    const collator = new Intl.Collator('ru', { numeric: true, sensitivity: 'base' })
    return [...list].sort((a, b) => {
      const va = get(a)
      const vb = get(b)
      if (va == null || va === '') return 1   // пустые — в конце при любом направлении
      if (vb == null || vb === '') return -1
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir
      return collator.compare(String(va), String(vb)) * dir
    })
  }

  return { sortBy, sortDir, toggle, apply }
}
