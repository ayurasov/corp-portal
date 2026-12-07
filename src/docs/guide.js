import source from '../../docs/manuals/guide.md?raw'

import { renderMarkdown } from '../utils/markdown'

/**
 * Руководство пользователя портала — один документ в двух видах: здесь
 * (docs/manuals/guide.md) и в файлах PDF/DOCX (tools/docs/build_guide.mjs).
 * Разбор выполняется один раз, результат кэшируется.
 */
let rendered = null

export function guide() {
  if (!rendered) rendered = renderMarkdown(source)
  return rendered
}
