import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  formatDate,
  formatDateTime,
  formatSize,
  relativeDay,
  relativeTimeAgo,
  stripHtml,
  truncateText,
} from './formatters'

// Опорный момент: 7 декабря 2026, 12:00 по локальному времени.
const BASE = new Date(2026, 11, 7, 12, 0, 0)

/** ISO-момент, отстоящий от опорного на offsetMinutes минут назад. */
function at(offsetMinutes) {
  return new Date(BASE.getTime() - offsetMinutes * 60000).toISOString()
}

/** ISO-момент указанного локального дня (час — чтобы не попасть на границу суток). */
function day(year, month, dayOfMonth) {
  return new Date(year, month - 1, dayOfMonth, 9, 0, 0).toISOString()
}

describe('форматтеры портала', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.setSystemTime(BASE)
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('существующие форматтеры не изменились', () => {
    expect(formatDate(null)).toBe('—')
    expect(formatDate('не дата')).toBe('—')
    expect(formatDate(day(2026, 12, 7))).toBe('07.12.2026')
    expect(formatDateTime(null)).toBe('—')
    expect(formatSize(0)).toBe('—')
    expect(formatSize(2048)).toBe('2 КБ')
    expect(formatSize(1024 * 1024 * 1.5)).toBe('1.5 МБ')
  })

  describe('relativeTimeAgo', () => {
    it('склоняет минуты по-русски', () => {
      expect(relativeTimeAgo(at(0))).toBe('только что')
      expect(relativeTimeAgo(at(1))).toBe('1 минуту назад')
      expect(relativeTimeAgo(at(2))).toBe('2 минуты назад')
      expect(relativeTimeAgo(at(5))).toBe('5 минут назад')
      expect(relativeTimeAgo(at(11))).toBe('11 минут назад')
      expect(relativeTimeAgo(at(21))).toBe('21 минуту назад')
    })

    it('склоняет часы и дни по-русски', () => {
      expect(relativeTimeAgo(at(60))).toBe('1 час назад')
      expect(relativeTimeAgo(at(120))).toBe('2 часа назад')
      expect(relativeTimeAgo(at(60 * 5))).toBe('5 часов назад')
      expect(relativeTimeAgo(at(60 * 24))).toBe('1 день назад')
      expect(relativeTimeAgo(at(60 * 24 * 3))).toBe('3 дня назад')
      expect(relativeTimeAgo(at(60 * 24 * 6))).toBe('6 дней назад')
    })

    it('для моментов старше недели возвращает обычную дату', () => {
      const tenDaysAgo = at(60 * 24 * 10)
      expect(relativeTimeAgo(tenDaysAgo)).toBe(new Date(tenDaysAgo).toLocaleDateString('ru-RU'))
    })

    it('пустые и некорректные значения дают пустую строку', () => {
      expect(relativeTimeAgo(null)).toBe('')
      expect(relativeTimeAgo(undefined)).toBe('')
      expect(relativeTimeAgo('')).toBe('')
      expect(relativeTimeAgo('не дата')).toBe('')
    })
  })

  describe('relativeDay', () => {
    it('называет ближайшие дни', () => {
      expect(relativeDay(day(2026, 12, 7))).toBe('Сегодня')
      expect(relativeDay(day(2026, 12, 8))).toBe('Завтра')
      expect(relativeDay(day(2026, 12, 6))).toBe('Вчера')
    })

    it('считает просрочку в днях со склонением', () => {
      expect(relativeDay(day(2026, 12, 4))).toBe('Просрочено на 3 дня')
      expect(relativeDay(day(2026, 12, 2))).toBe('Просрочено на 5 дней')
      expect(relativeDay(day(2026, 11, 16))).toBe('Просрочено на 21 день')
    })

    it('для закрытых записей показывает обычную дату', () => {
      const iso = day(2026, 12, 4)
      expect(relativeDay(iso, 'done')).toBe(new Date(iso).toLocaleDateString('ru-RU'))
    })

    it('пустые и некорректные значения дают пустую строку', () => {
      expect(relativeDay(null)).toBe('')
      expect(relativeDay(undefined)).toBe('')
      expect(relativeDay('не дата')).toBe('')
    })
  })

  describe('truncateText', () => {
    it('не трогает короткий текст', () => {
      expect(truncateText('Короткий текст')).toBe('Короткий текст')
      expect(truncateText('Короткий текст', 80)).toBe('Короткий текст')
    })

    it('обрезает длинный текст и добавляет многоточие', () => {
      expect(truncateText('а'.repeat(100), 10)).toBe(`${'а'.repeat(10)}…`)
      expect(truncateText('Короткий   текст', 10)).toBe('Короткий…')
    })

    it('пустые значения дают пустую строку', () => {
      expect(truncateText('')).toBe('')
      expect(truncateText(null)).toBe('')
      expect(truncateText(undefined)).toBe('')
    })
  })

  describe('stripHtml', () => {
    it('убирает теги и оставляет текст', () => {
      expect(stripHtml('<p>Привет <b>мир</b></p>')).toBe('Привет мир')
      expect(stripHtml('<div>Строка 1</div>\n<div>Строка 2</div>')).toBe('Строка 1 Строка 2')
    })

    it('декодирует сущности', () => {
      expect(stripHtml('&amp; &laquo;кавычки&raquo;')).toBe('& «кавычки»')
    })

    it('пустые значения дают пустую строку', () => {
      expect(stripHtml('')).toBe('')
      expect(stripHtml(null)).toBe('')
      expect(stripHtml(undefined)).toBe('')
    })
  })
})
