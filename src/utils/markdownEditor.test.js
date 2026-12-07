/** Проверка операций визуального редактора текста (utils/markdownEditor). */
import { describe, expect, it } from 'vitest'

import { TOOLBAR, applyAction } from './markdownEditor'

/** Применяет действие к тексту и возвращает результат. */
const run = (text, start, end, action) => applyAction(text, start, end, action)

describe('обёртка выделения', () => {
  it('оборачивает выделенный текст и оставляет его выделенным', () => {
    const result = run('привет мир', 0, 6, 'bold')
    expect(result.text).toBe('**привет** мир')
    expect(result.text.slice(result.start, result.end)).toBe('привет')
  })

  it('при пустом выделении вставляет заполнитель и выделяет его', () => {
    const result = run('', 0, 0, 'italic')
    expect(result.text).toBe('*курсив*')
    expect(result.text.slice(result.start, result.end)).toBe('курсив')
  })

  it('повторное применение снимает обёртку', () => {
    const first = run('привет', 0, 6, 'bold')
    const second = run(first.text, first.start, first.end, 'bold')
    expect(second.text).toBe('привет')
    expect(second.text.slice(second.start, second.end)).toBe('привет')
  })

  it('снимает маркеры, стоящие вокруг выделения', () => {
    const result = run('**привет**', 2, 8, 'bold')
    expect(result.text).toBe('привет')
  })

  it('код в обратных кавычках', () => {
    const result = run('команда', 0, 7, 'code')
    expect(result.text).toBe('`команда`')
  })
})

describe('префиксы строк', () => {
  it('заголовок ставится в начало строки', () => {
    const result = run('Раздел', 3, 3, 'h2')
    expect(result.text).toBe('## Раздел')
  })

  it('маркированный список применяется ко всем строкам выделения', () => {
    const result = run('первая\nвторая', 0, 13, 'bullet')
    expect(result.text).toBe('- первая\n- вторая')
  })

  it('повторное применение снимает префикс', () => {
    const first = run('первая\nвторая', 0, 13, 'bullet')
    const second = run(first.text, 0, first.text.length, 'bullet')
    expect(second.text).toBe('первая\nвторая')
  })

  it('нумерованный список нумерует строки по порядку', () => {
    const result = run('первая\nвторая\nтретья', 0, 20, 'ordered')
    expect(result.text).toBe('1. первая\n2. вторая\n3. третья')
  })

  it('нумерация снимается повторным применением', () => {
    const first = run('первая\nвторая', 0, 13, 'ordered')
    const second = run(first.text, 0, first.text.length, 'ordered')
    expect(second.text).toBe('первая\nвторая')
  })

  it('цитата', () => {
    const result = run('сказал', 0, 6, 'quote')
    expect(result.text).toBe('> сказал')
  })
})

describe('ссылки и рисунки', () => {
  it('ссылка из выделенного текста: адрес выделен', () => {
    const result = run('портал', 0, 6, 'link')
    expect(result.text).toBe('[портал](https://)')
    expect(result.text.slice(result.start, result.end)).toBe('https://')
  })

  it('ссылка без выделения получает заполнитель', () => {
    const result = run('', 0, 0, 'link')
    expect(result.text).toBe('[текст](https://)')
  })

  it('рисунок вставляется с подписью-заполнителем', () => {
    const result = run('', 0, 0, 'image')
    expect(result.text).toBe('![иллюстрация](https://)')
    expect(result.text.slice(result.start, result.end)).toBe('https://')
  })
})

describe('разделитель и границы', () => {
  it('разделитель вставляется отдельной строкой после текста', () => {
    const result = run('абзац', 6, 6, 'rule')
    expect(result.text).toBe('абзац\n---\n')
    expect(result.start).toBe(result.text.length)
  })

  it('разделитель в пустой строке не даёт лишнего перевода', () => {
    const result = run('', 0, 0, 'rule')
    expect(result.text).toBe('---\n')
  })

  it('неизвестное действие текст не меняет', () => {
    const result = run('текст', 1, 3, 'нет-такого')
    expect(result).toEqual({ text: 'текст', start: 1, end: 3 })
  })

  it('выделение за пределами текста не ломает результат', () => {
    const result = run('текст', 10, 20, 'bold')
    expect(result.text).toBe('текст**жирный текст**')
  })
})

describe('панель', () => {
  it('у каждой кнопки есть id, подпись и подсказка', () => {
    for (const item of TOOLBAR) {
      expect(typeof item.id).toBe('string')
      expect(item.label.length).toBeGreaterThan(0)
      expect(item.title.length).toBeGreaterThan(0)
    }
  })

  it('каждое действие панели обрабатывается', () => {
    for (const item of TOOLBAR) {
      const result = run('текст', 0, 5, item.id)
      expect(typeof result.text).toBe('string')
      expect(result.start).toBeLessThanOrEqual(result.end)
    }
  })
})
