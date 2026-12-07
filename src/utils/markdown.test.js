import { describe, expect, it } from 'vitest'

import { escapeHtml, renderMarkdown, slugify } from './markdown'

describe('markdown-рендер руководства', () => {
  it('экранирует опасные символы в тексте', () => {
    expect(escapeHtml('<a href="x">&</a>')).toBe('&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;')
    const { html } = renderMarkdown('Опасно <script>alert("x")</script> & прочее')
    expect(html).not.toContain('<script>')
    expect(html).toContain('&lt;script&gt;')
    expect(html).toContain('&amp;')
  })

  it('экранирует кавычки в атрибутах ссылок и рисунков', () => {
    const { html } = renderMarkdown('![вред "onload="x](/guide/home.png)')
    expect(html).toContain('alt="вред &quot;onload=&quot;x"')
    expect(html).not.toContain('onload="x"')
  })

  it('экранирует опасный адрес ссылки — показывается как обычный текст', () => {
    const { html } = renderMarkdown('[клик](javascript:alert(1))')
    expect(html).not.toContain('<a')
    expect(html).not.toContain('javascript:')
    expect(html).toContain('клик')
  })

  it('не ставит data-spa-link на внешний адрес и на javascript:', () => {
    const { html } = renderMarkdown('[внешний](https://example.com) [вред](javascript:alert(1))')
    expect(html).toContain('href="https://example.com"')
    expect(html).not.toContain('data-spa-link')
  })

  it('разбирает титульный блок front-matter', () => {
    const { meta } = renderMarkdown([
      '---',
      'title: "По Делу — руководство пользователя"',
      'subtitle: "Версия 1.3.0"',
      'date: "Декабрь 2026"',
      'lang: ru',
      '---',
      '',
      '# Раздел',
    ].join('\n'))
    expect(meta).toEqual({
      title: 'По Делу — руководство пользователя',
      subtitle: 'Версия 1.3.0',
      date: 'Декабрь 2026',
      lang: 'ru',
    })
  })

  it('без front-matter отдаёт пустые метаданные', () => {
    const { meta } = renderMarkdown('# Раздел')
    expect(meta).toEqual({})
  })

  it('даёт заголовкам якоря и собирает оглавление', () => {
    const { html, headings } = renderMarkdown('# Начало работы\n\n## Что есть на портале')
    expect(headings).toEqual([
      { level: 1, text: 'Начало работы', id: 'начало-работы' },
      { level: 2, text: 'Что есть на портале', id: 'что-есть-на-портале' },
    ])
    expect(html).toContain('<h1 id="начало-работы">')
    expect(html).toContain('<h2 id="что-есть-на-портале">')
  })

  it('делает якоря уникальными при повторе заголовка', () => {
    const { headings } = renderMarkdown('# Обязанности\n\n# Обязанности\n\n# Обязанности')
    expect(headings.map((h) => h.id)).toEqual(['обязанности', 'обязанности-2', 'обязанности-3'])
  })

  it('превращает slugify в безопасный якорь', () => {
    expect(slugify('Права и роли!')).toBe('права-и-роли')
    expect(slugify('***')).toBe('section')
  })

  it('разбирает таблицу в обёртке md-table', () => {
    const { html } = renderMarkdown([
      '| Поле | Значение |',
      '| --- | --- |',
      '| Отдел | Бухгалтерия |',
      '| Статус | Действует |',
    ].join('\n'))
    expect(html).toContain('<div class="md-table">')
    expect(html).toContain('<th>Поле</th>')
    expect(html).toContain('<td>Бухгалтерия</td>')
    expect(html).toContain('</table></div>')
  })

  it('разбирает рисунок отдельной строкой в figure.rt-figure', () => {
    const { html } = renderMarkdown('![Каталог сотрудников](/guide/employees.png)')
    expect(html).toContain('<figure class="rt-figure">')
    expect(html).toContain('<img src="/guide/employees.png" alt="Каталог сотрудников" loading="lazy">')
    expect(html).toContain('<figcaption>Каталог сотрудников</figcaption>')
  })

  it('ставит data-spa-link на ссылку на раздел портала', () => {
    const { html } = renderMarkdown('[каталог](/employees)')
    expect(html).toContain('<a href="/employees" data-spa-link>каталог</a>')
  })

  it('ставит data-spa-link на ссылку на раздел руководства', () => {
    const { html } = renderMarkdown('[структура](/guide?section=structure)')
    expect(html).toContain('<a href="/guide?section=structure" data-spa-link>структура</a>')
  })

  it('не ставит data-spa-link на протокол-относительный адрес', () => {
    const { html } = renderMarkdown('[внешний](//example.com/x)')
    expect(html).not.toContain('data-spa-link')
    expect(html).not.toContain('<a')
  })

  it('оставляет якорную ссылку внутри статьи', () => {
    const { html } = renderMarkdown('[к разделу](#обязанности)')
    expect(html).toContain('<a href="#обязанности">к разделу</a>')
    expect(html).not.toContain('data-spa-link')
  })

  it('разбирает списки, цитату, разделитель и форматирование', () => {
    const { html } = renderMarkdown([
      '- пункт один',
      '- пункт два',
      '',
      '1. первый',
      '2. второй',
      '',
      '> цитата',
      '',
      '---',
      '',
      'Обычный **жирный** и *курсив* и `код`.',
    ].join('\n'))
    expect(html).toContain('<ul><li>пункт один</li><li>пункт два</li></ul>')
    expect(html).toContain('<ol><li>первый</li><li>второй</li></ol>')
    expect(html).toContain('<blockquote><p>цитата</p></blockquote>')
    expect(html).toContain('<hr>')
    expect(html).toContain('<strong>жирный</strong>')
    expect(html).toContain('<em>курсив</em>')
    expect(html).toContain('<code>код</code>')
  })

  it('экранирует опасное содержимое ссылки (кавычки в адресе)', () => {
    const { html } = renderMarkdown('[клик](/employees" onmouseover="x)')
    expect(html).not.toContain('onmouseover="x"')
  })
})
