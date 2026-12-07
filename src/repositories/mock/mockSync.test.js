import { describe, expect, it } from 'vitest'

import {
  mockSyncConflicts, mockSyncReconcile, mockSyncRequestRun, mockSyncResolveConflict,
  mockSyncRun, mockSyncRuns, mockSyncSources,
} from './mockSync'

describe('демо-данные журнала синхронизации', () => {
  it('содержат шесть источников с последними запусками', () => {
    const data = mockSyncSources()
    expect(data.items).toHaveLength(6)
    expect(data.items.every((s) => s.name && s.title && s.entity && s.rowLimit > 0)).toBe(true)
    // у части источников есть история запусков
    expect(data.items.some((s) => s.lastRun)).toBe(true)
    expect(typeof data.queued).toBe('number')
  })

  it('журнал запусков фильтруется по источнику и статусу', () => {
    const all = mockSyncRuns({})
    expect(all.items.length).toBeGreaterThan(4)
    expect(all.total).toBe(all.items.length)

    const onlySuccess = mockSyncRuns({ status: 'success' })
    expect(onlySuccess.items.every((run) => run.status === 'success')).toBe(true)

    const onlyReconcile = mockSyncRuns({ source: 'reconcile' })
    expect(onlyReconcile.items.every((run) => run.source === 'reconcile')).toBe(true)
  })

  it('запуск раскрывается со списком изменений', () => {
    const run = mockSyncRuns({ status: 'success' }).items[0]
    const full = mockSyncRun(run.id)
    expect(full.id).toBe(run.id)
    expect(Array.isArray(full.changes)).toBe(true)
    expect(full.changes.length).toBeGreaterThan(0)
  })

  it('несуществующий запуск даёт ошибку «Запуск не найден»', () => {
    expect(() => mockSyncRun(999999)).toThrow(/Запуск не найден/)
  })

  it('ручной запуск добавляет запись в очередь', () => {
    const before = mockSyncSources().queued
    const run = mockSyncRequestRun('duties')
    expect(run.status).toBe('queued')
    expect(run.trigger).toBe('manual')
    expect(mockSyncSources().queued).toBe(before + 1)
  })

  it('неразрешённые конфликты уходят из списка после решения', () => {
    const unresolved = mockSyncConflicts({ resolved: '0' })
    expect(unresolved.items.length).toBeGreaterThanOrEqual(2)
    const conflict = unresolved.items[0]
    expect(Object.values(conflict.fields).every((pair) => pair.length === 2)).toBe(true)

    const resolved = mockSyncResolveConflict(conflict.id, 'portal')
    expect(resolved.resolution).toBe('portal')
    expect(resolved.resolvedBy).toBeTruthy()

    const after = mockSyncConflicts({ resolved: '0' })
    expect(after.total).toBe(unresolved.total - 1)
    expect(mockSyncConflicts({ resolved: '1' }).items.some((c) => c.id === conflict.id)).toBe(true)
  })

  it('повторное разрешение конфликта отклоняется', () => {
    const conflict = mockSyncConflicts({ resolved: '0' }).items[0]
    mockSyncResolveConflict(conflict.id, 'source')
    expect(() => mockSyncResolveConflict(conflict.id, 'source')).toThrow(/уже разрешён/)
  })

  it('отчёт сверки содержит расхождения и время формирования', () => {
    const report = mockSyncReconcile()
    expect(report.items.length).toBeGreaterThan(0)
    expect(report.generatedAt).toBeTruthy()
    expect(report.items.some((item) => item.missing > 0 || item.extra > 0)).toBe(true)
    expect(report.items.every((item) => item.source && typeof item.sourceCount === 'number')).toBe(true)
  })

  it('отчёт сверки различает весь список и выборку синхронизации', () => {
    const report = mockSyncReconcile()
    // «не хватает» считается по выборке, а не по всему списку источника
    for (const item of report.items.filter((i) => typeof i.sourceFetched === 'number' && !i.error)) {
      expect(item.notInView).toBe(Math.max(0, item.sourceCount - item.sourceFetched))
      expect(item.missing).toBe(item.sourceFetched - item.portalLinked)
      expect(item.extra).toBe(item.portalTotal - item.portalLinked)
    }
    // хотя бы один список отдаёт меньше, чем содержит
    expect(report.items.some((item) => item.notInView > 0)).toBe(true)
  })
})
