/**
 * Операции визуального редактора текста: чистые функции над строкой и
 * выделением. Компонент `MarkdownEditor.vue` вызывает их и подставляет
 * результат в поле ввода — здесь нет ни DOM, ни состояния, поэтому логика
 * проверяется обычными модульными тестами.
 *
 * Все функции возвращают `{text, start, end}`: новый текст и новое выделение,
 * которое компонент восстанавливает в поле ввода.
 */

/** Кнопки панели редактора: id — действие, label — короткая подпись, title — подсказка. */
export const TOOLBAR = [
  { id: 'bold', label: 'Ж', title: 'Жирный (Ctrl+B)' },
  { id: 'italic', label: 'К', title: 'Курсив (Ctrl+I)' },
  { id: 'code', label: '`', title: 'Код в строке' },
  { id: 'h2', label: 'H2', title: 'Заголовок раздела' },
  { id: 'h3', label: 'H3', title: 'Подзаголовок' },
  { id: 'bullet', label: '•', title: 'Маркированный список' },
  { id: 'ordered', label: '1.', title: 'Нумерованный список' },
  { id: 'quote', label: '❝', title: 'Цитата' },
  { id: 'link', label: 'Ссылка', title: 'Ссылка (Ctrl+K)' },
  { id: 'image', label: 'Рисунок', title: 'Рисунок по адресу' },
  { id: 'rule', label: '—', title: 'Разделитель' },
]

/** Границы строк, которые пересекает выделение. */
function lineBounds(text, start, end) {
  const from = text.lastIndexOf('\n', Math.max(0, start - 1)) + 1
  const nextBreak = text.indexOf('\n', end)
  return { from, to: nextBreak === -1 ? text.length : nextBreak }
}

/**
 * Оборачивает выделение маркерами; повторное применение снимает обёртку.
 * Пустое выделение даёт заполнитель, который остаётся выделенным.
 */
function toggleWrap(text, start, end, marker, placeholder) {
  const selected = text.slice(start, end)
  const before = text.slice(0, start)
  const after = text.slice(end)

  if (selected.length >= marker.length * 2
    && selected.startsWith(marker) && selected.endsWith(marker)) {
    const inner = selected.slice(marker.length, -marker.length)
    return { text: before + inner + after, start, end: start + inner.length }
  }
  if (before.endsWith(marker) && after.startsWith(marker)) {
    const text2 = before.slice(0, -marker.length) + selected + after.slice(marker.length)
    return { text: text2, start: start - marker.length, end: end - marker.length }
  }

  const inner = selected || placeholder
  const wrapped = marker + inner + marker
  return {
    text: before + wrapped + after,
    start: start + marker.length,
    end: start + marker.length + inner.length,
  }
}

/**
 * Ставит префикс в начало каждой строки выделения; если префикс уже стоит
 * во всех строках — снимает его. Для нумерованного списка нумерация
 * проставляется по порядку строк.
 */
function togglePrefix(text, start, end, prefix, { numbered = false } = {}) {
  const { from, to } = lineBounds(text, start, end)
  const lines = text.slice(from, to).split('\n')
  const has = (line) => (numbered ? /^\d+[.)]\s+/.test(line) : line.startsWith(prefix))
  const all = lines.every(has)

  const next = lines.map((line, index) => {
    if (all) return numbered ? line.replace(/^\d+[.)]\s+/, '') : line.slice(prefix.length)
    if (has(line)) return line
    return numbered ? `${index + 1}. ${line}` : prefix + line
  })
  const block = next.join('\n')
  return { text: text.slice(0, from) + block + text.slice(to), start: from, end: from + block.length }
}

/** Вставка ссылки или рисунка: адрес остаётся выделенным, его сразу заменяют. */
function insertLink(text, start, end, { image = false } = {}) {
  const selected = text.slice(start, end)
  const label = selected || (image ? 'иллюстрация' : 'текст')
  const open = image ? '![' : '['
  const insert = `${open}${label}](https://)`
  const urlStart = start + open.length + label.length + 2
  return {
    text: text.slice(0, start) + insert + text.slice(end),
    start: urlStart,
    end: urlStart + 'https://'.length,
  }
}

/** Разделитель: вставляется отдельной строкой, пустая строка не нужна. */
function insertRule(text, start, end) {
  const { from, to } = lineBounds(text, start, end)
  const line = text.slice(from, to)
  const insert = `${line.trim() ? '\n' : ''}---\n`
  const position = to
  return {
    text: text.slice(0, position) + insert + text.slice(position),
    start: position + insert.length,
    end: position + insert.length,
  }
}

/**
 * Применяет действие панели к тексту и выделению.
 * Неизвестное действие возвращает текст без изменений.
 */
export function applyAction(text, start, end, action) {
  const source = String(text ?? '')
  const from = Math.max(0, Math.min(start ?? 0, source.length))
  const to = Math.max(from, Math.min(end ?? from, source.length))

  switch (action) {
    case 'bold':
      return toggleWrap(source, from, to, '**', 'жирный текст')
    case 'italic':
      return toggleWrap(source, from, to, '*', 'курсив')
    case 'code':
      return toggleWrap(source, from, to, '`', 'код')
    case 'h2':
      return togglePrefix(source, from, to, '## ')
    case 'h3':
      return togglePrefix(source, from, to, '### ')
    case 'bullet':
      return togglePrefix(source, from, to, '- ')
    case 'ordered':
      return togglePrefix(source, from, to, '', { numbered: true })
    case 'quote':
      return togglePrefix(source, from, to, '> ')
    case 'link':
      return insertLink(source, from, to)
    case 'image':
      return insertLink(source, from, to, { image: true })
    case 'rule':
      return insertRule(source, from, to)
    default:
      return { text: source, start: from, end: to }
  }
}
