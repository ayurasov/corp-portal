import { describe, expect, it } from 'vitest'

import { mockRepo } from '../index'
import {
  mockAnnouncements, mockDirectories, mockDuties, mockEmployees, mockPolicies,
} from './mockData'

describe('mock-данные стенда', () => {
  it('содержат все разделы портала', () => {
    expect(mockEmployees.length).toBeGreaterThan(0)
    expect(mockPolicies.length).toBeGreaterThan(0)
    expect(mockDuties.length).toBeGreaterThan(0)
    expect(mockAnnouncements.length).toBeGreaterThan(0)
    expect(mockDirectories.departments.length).toBeGreaterThan(0)
  })

  it('у действующих положений статус утверждения «УТВЕРЖДЕН»', () => {
    for (const p of mockPolicies) {
      if (p.actionStatus === 'ДЕЙСТВУЕТ') {
        expect(p.approvalStatus).toBe('УТВЕРЖДЕН')
      }
    }
  })

  it('у сотрудника есть идентификатор подразделения', () => {
    for (const e of mockEmployees) {
      expect(e.departmentId).toBeTypeOf('number')
    }
  })

  it('у подразделения есть полный путь от корня', () => {
    const paths = Object.fromEntries(mockDirectories.departments.map((d) => [d.name, d.path]))
    expect(paths['Администрация']).toBe('Администрация')
    expect(paths['Служба персонала']).toBe('Администрация / Служба персонала')
    expect(paths['AlterSoft (разработка)']).toBe('ТехСлужба / AlterSoft (разработка)')
  })
})

describe('mock-репозиторий: подразделение по идентификатору', () => {
  it('каталог сотрудников фильтруется по списку идентификаторов', async () => {
    const data = await mockRepo.employees({ departmentIds: '2' })
    expect(data.total).toBeGreaterThan(0)
    for (const e of data.items) expect(String(e.departmentId)).toBe('2')
  })

  it('каталог принимает и одиночный идентификатор', async () => {
    const data = await mockRepo.employees({ departmentId: 7 })
    expect(data.total).toBeGreaterThan(0)
    for (const e of data.items) expect(String(e.departmentId)).toBe('7')
  })

  it('каталог по-прежнему фильтруется по названию', async () => {
    const data = await mockRepo.employees({ department: 'ЮрСлужба' })
    expect(data.total).toBeGreaterThan(0)
    for (const e of data.items) expect(e.department).toBe('ЮрСлужба')
  })

  it('без фильтра отдаёт всех сотрудников', async () => {
    const data = await mockRepo.employees({})
    expect(data.total).toBe(mockEmployees.length)
  })

  it('обязанности фильтруются по идентификатору подразделения', async () => {
    const data = await mockRepo.duties({ departmentId: 4 })
    expect(data.total).toBeGreaterThan(0)
    for (const d of data.items) expect(String(d.departmentId)).toBe('4')
  })

  it('обязанности по-прежнему фильтруются по названию', async () => {
    const data = await mockRepo.duties({ department: 'ФинСлужба' })
    expect(data.total).toBeGreaterThan(0)
    for (const d of data.items) expect(d.department).toBe('ФинСлужба')
  })

  it('справочник подразделений отдаёт полный путь', async () => {
    const data = await mockRepo.directories()
    const dept = data.departments.find((d) => d.name === 'Служба персонала')
    expect(dept.path).toBe('Администрация / Служба персонала')
  })
})
