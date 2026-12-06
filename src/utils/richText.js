/**
 * Минимальный markdown-рендер для извещений (без внешних зависимостей):
 * **жирный**, *курсив*, [текст](http…), списки «- », абзацы.
 * Сначала полное HTML-экранирование — вставка разметки безопасна (XSS).
 */

function escapeHtml(s) {
  return s
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

export function renderRichText(markdown) {
  if (!markdown) return ''
  const lines = escapeHtml(String(markdown)).split(/\r?\n/)
  const out = []
  let inList = false
  for (const line of lines) {
    const trimmed = line.trim()
    if (/^- /.test(trimmed)) {
      if (!inList) {
        out.push('<ul>')
        inList = true
      }
      out.push(`<li>${inline(trimmed.slice(2))}</li>`)
      continue
    }
    if (inList) {
      out.push('</ul>')
      inList = false
    }
    if (!trimmed) continue
    out.push(`<p>${inline(trimmed)}</p>`)
  }
  if (inList) out.push('</ul>')
  return out.join('')
}

function inline(text) {
  return text
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>')
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
}

/** Оборачивает выделение в маркеры (для тулбара редактора). */
export function wrapSelection(text, before, after = before, placeholder = 'текст') {
  return `${before}${text || placeholder}${after}`
}
