/**
 * Минимальный markdown-рендер (без внешних зависимостей):
 * **жирный**, *курсив*, [текст](http…), списки «- », заголовки ##/###,
 * изображения ![alt](url), абзацы. Относительные ссылки получают
 * data-spa-link — приложение перехватывает их для навигации без перезагрузки.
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
    // заголовки (##/###) и изображения ![alt](url) — для руководства
    const heading = trimmed.match(/^(#{2,4})\s+(.*)$/)
    if (heading) {
      const level = Math.min(heading[1].length + 1, 5) // ## → h3, ### → h4
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`)
      continue
    }
    const image = trimmed.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/)
    if (image) {
      const alt = image[1] || 'Иллюстрация'
      out.push(`<figure class="rt-figure"><img src="${image[2]}" alt="${alt}" loading="lazy"><figcaption>${alt}</figcaption></figure>`)
      continue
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
    // изображения в строке: ![alt](url)
    .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g,
      '<img src="$2" alt="$1" class="rt-inline-img" loading="lazy">')
    // ссылки: внешние (http…) — в новой вкладке, относительные — навигация по SPA
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, href) => {
      if (/^https?:\/\//.test(href)) {
        return `<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`
      }
      return `<a href="${href}" class="rt-link" data-spa-link>${label}</a>`
    })
}

/** Оборачивает выделение в маркеры (для тулбара редактора). */
export function wrapSelection(text, before, after = before, placeholder = 'текст') {
  return `${before}${text || placeholder}${after}`
}
