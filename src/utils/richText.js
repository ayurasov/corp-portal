/**
 * Минимальный markdown-рендер (без внешних зависимостей) для текста,
 * который редактируют сотрудники: извещения, описания документов и положений.
 *
 * Поддерживает: **жирный**, *курсив*, `код`, [текст](http…),
 * маркированные («- », «* », «+ ») и нумерованные («1. », «1) ») списки,
 * заголовки ##–####, цитаты «> », разделитель «---», изображения
 * ![alt](url), абзацы. Относительные ссылки получают data-spa-link —
 * приложение перехватывает их для навигации без перезагрузки.
 *
 * Сначала выполняется полное HTML-экранирование, затем разметка: вставка
 * произвольного HTML безопасна (XSS невозможен). Дополнительно проверяются
 * адреса ссылок и рисунков: небезопасная схема (javascript:, data:) не
 * попадает в атрибут — такая ссылка показывается обычным текстом.
 */

function escapeHtml(s) {
  return s
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

/**
 * Проверка адреса: возвращает {href, external} или null, если адрес
 * небезопасен. Внешние — только http(s) и mailto; внутренние — путь раздела
 * портала (начинается с одного «/») или якорь.
 */
function safeHref(href) {
  if (/^(https?:|mailto:)/i.test(href)) return { href, external: true }
  if (/^\/(?!\/)/.test(href) || /^#[\p{L}\p{N}_-]*$/u.test(href)) return { href, external: false }
  return null
}

const BULLET = /^[-*+]\s+(.*)$/
const ORDERED = /^(\d+)[.)]\s+(.*)$/
const RULE = /^(-{3,}|\*{3,}|_{3,})$/
const CODE_SPAN = /`([^`]+)`/g

export function renderRichText(markdown) {
  if (!markdown) return ''
  // Блоки разбираются по сырым строкам, экранирование выполняется позже — в
  // момент вывода содержимого. Иначе «>» превращается в «&gt;» раньше, чем
  // распознаётся цитата.
  const lines = String(markdown).split(/\r?\n/)
  const out = []
  let listTag = null
  let quote = []

  const closeList = () => {
    if (listTag) {
      out.push(`</${listTag}>`)
      listTag = null
    }
  }
  const flushQuote = () => {
    if (quote.length) {
      out.push(`<blockquote>${quote.map((line) => `<p>${inline(line)}</p>`).join('')}</blockquote>`)
      quote = []
    }
  }

  for (const line of lines) {
    const trimmed = line.trim()

    const bullet = trimmed.match(BULLET)
    const ordered = trimmed.match(ORDERED)
    if (bullet || ordered) {
      flushQuote()
      const tag = bullet ? 'ul' : 'ol'
      if (listTag !== tag) {
        closeList()
        const start = !bullet && ordered[1] !== '1' ? ` start="${Number(ordered[1])}"` : ''
        out.push(`<${tag}${start}>`)
        listTag = tag
      }
      out.push(`<li>${inline(bullet ? bullet[1] : ordered[2])}</li>`)
      continue
    }
    closeList()

    if (trimmed.startsWith('>')) {
      const quoted = trimmed.replace(/^>\s?/, '')
      if (quoted) quote.push(quoted)
      continue
    }
    flushQuote()

    if (RULE.test(trimmed)) {
      out.push('<hr>')
      continue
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
      const alt = escapeHtml(image[1] || 'Иллюстрация')
      const src = safeHref(image[2])
      if (src) {
        out.push(`<figure class="rt-figure"><img src="${escapeHtml(src.href)}" alt="${alt}" loading="lazy"><figcaption>${alt}</figcaption></figure>`)
      } else {
        out.push(`<p>${alt}</p>`)
      }
      continue
    }
    if (!trimmed) continue
    out.push(`<p>${inline(trimmed)}</p>`)
  }
  closeList()
  flushQuote()
  return out.join('')
}

/**
 * Строчная разметка. Текст сначала экранируется целиком, затем разбирается;
 * код в обратных кавычках вырезается первым — внутри него звёздочки и
 * скобки не должны превращаться в разметку.
 */
function inline(text) {
  const escaped = escapeHtml(text)
  const parts = []
  let last = 0
  for (const match of escaped.matchAll(CODE_SPAN)) {
    parts.push(formatInline(escaped.slice(last, match.index)))
    parts.push(`<code>${match[1]}</code>`)
    last = match.index + match[0].length
  }
  parts.push(formatInline(escaped.slice(last)))
  return parts.join('')
}

function formatInline(text) {
  return text
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>')
    // изображения в строке: ![alt](url)
    .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (m, alt, href) => {
      const src = safeHref(href)
      return src ? `<img src="${src.href}" alt="${alt}" class="rt-inline-img" loading="lazy">` : alt
    })
    // ссылки: внешние (http…) — в новой вкладке, относительные — навигация по SPA
    .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, label, href) => {
      const safe = safeHref(href)
      if (!safe) return label
      if (safe.external) {
        return `<a href="${safe.href}" target="_blank" rel="noopener noreferrer">${label}</a>`
      }
      return `<a href="${safe.href}" class="rt-link" data-spa-link>${label}</a>`
    })
}

/** Оборачивает выделение в маркеры (для тулбара редактора). */
export function wrapSelection(text, before, after = before, placeholder = 'текст') {
  return `${before}${text || placeholder}${after}`
}
