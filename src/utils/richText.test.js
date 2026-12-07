/** Проверка рендера текста извещений и описаний (utils/richText). */
import { describe, expect, it } from 'vitest'

import { renderRichText, wrapSelection } from './richText'

describe('строчная разметка', () => {
  it('жирный, курсив и код', () => {
    expect(renderRichText('**жирный** и *курсив* и `код`'))
      .toBe('<p><strong>жирный</strong> и <em>курсив</em> и <code>код</code></p>')
  })

  it('разметка внутри кода не разбирается', () => {
    expect(renderRichText('`a **b** c`')).toBe('<p><code>a **b** c</code></p>')
  })

  it('внешняя ссылка открывается в новой вкладке', () => {
    expect(renderRichText('[сайт](https://example.com)'))
      .toBe('<p><a href="https://example.com" target="_blank" rel="noopener noreferrer">сайт</a></p>')
  })

  it('относительная ссылка помечается для навигации по порталу', () => {
    expect(renderRichText('[сотрудники](/employees)'))
      .toBe('<p><a href="/employees" class="rt-link" data-spa-link>сотрудники</a></p>')
  })

  it('небезопасная схема ссылки не попадает в href', () => {
    const html = renderRichText('[клик](javascript:alert)')
    expect(html).not.toContain('javascript:')
    expect(html).toBe('<p>клик</p>')
  })

  it('ссылка с небезопасной схемой и скобками внутри адреса тоже не попадает в href', () => {
    const html = renderRichText('[клик](javascript:alert(1))')
    expect(html).not.toContain('javascript:')
    expect(html).not.toContain('<a')
  })

  it('небезопасный адрес рисунка не попадает в src', () => {
    const html = renderRichText('![alt](javascript:alert)')
    expect(html).not.toContain('javascript:')
    expect(html).toBe('<p>alt</p>')
  })

  it('HTML в тексте экранируется', () => {
    const html = renderRichText('<script>alert(1)</script>')
    expect(html).toBe('<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>')
    expect(html).not.toContain('<script>')
  })
})

describe('блочная разметка', () => {
  it('маркированный список', () => {
    expect(renderRichText('- один\n- два')).toBe('<ul><li>один</li><li>два</li></ul>')
  })

  it('нумерованный список с сохранением начала', () => {
    expect(renderRichText('1. один\n2. два')).toBe('<ol><li>один</li><li>два</li></ol>')
    expect(renderRichText('3. три')).toBe('<ol start="3"><li>три</li></ol>')
  })

  it('списки разного вида не сливаются', () => {
    expect(renderRichText('- один\n1. два')).toBe('<ul><li>один</li></ul><ol><li>два</li></ol>')
  })

  it('заголовки', () => {
    expect(renderRichText('## Раздел')).toBe('<h3>Раздел</h3>')
    expect(renderRichText('### Подраздел')).toBe('<h4>Подраздел</h4>')
  })

  it('цитата из нескольких строк', () => {
    expect(renderRichText('> первая\n> вторая'))
      .toBe('<blockquote><p>первая</p><p>вторая</p></blockquote>')
  })

  it('разделитель', () => {
    expect(renderRichText('---')).toBe('<hr>')
  })

  it('рисунок отдельной строкой', () => {
    expect(renderRichText('![Схема](https://example.com/a.png)'))
      .toBe('<figure class="rt-figure"><img src="https://example.com/a.png" alt="Схема" loading="lazy"><figcaption>Схема</figcaption></figure>')
  })

  it('пустой текст даёт пустую строку', () => {
    expect(renderRichText('')).toBe('')
    expect(renderRichText(null)).toBe('')
  })
})

describe('обёртка выделения', () => {
  it('оборачивает текст, а пустое выделение заменяет заполнителем', () => {
    expect(wrapSelection('привет', '**')).toBe('**привет**')
    expect(wrapSelection('', '**')).toBe('**текст**')
  })
})
