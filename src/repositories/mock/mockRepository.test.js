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

describe('mock-репозиторий: функциональное подчинение и замещения', () => {
  it('карточка сотрудника отдаёт функционального руководителя', async () => {
    const card = await mockRepo.employee(6)
    expect(card.functionalManagers).toHaveLength(1)
    expect(card.functionalManagers[0].fullName).toBe('Юрасов Александр В. (демо)')
    expect(card.functionalManagers[0].position).toBe('Руководитель отдела разработки')
    expect(card.functionalManagers[0].lineId).toBe(1)
  })

  it('активность линии определяется по периоду', async () => {
    // Линия 1 закрыта (2025-01-10 — 2025-01-20), линия 2 бессрочна и действует.
    const closed = await mockRepo.employee(6)
    expect(closed.functionalManagers[0].active).toBe(false)
    const open = await mockRepo.employee(5)
    expect(open.functionalManagers[0].active).toBe(true)
  })

  it('считаются только активные функциональные подчинённые', async () => {
    // У Александрова (id 1) действует бессрочная линия от Юрасова (id 5).
    const card = await mockRepo.employee(1)
    expect(card.functionalReports).toBe(1)
    // У Юрасова (id 5) линия от Лебедева закрыта — активных подчинённых нет.
    const manager = await mockRepo.employee(5)
    expect(manager.functionalReports).toBe(0)
  })

  it('карточка отдаёт замещения с обеих сторон', async () => {
    const actor = await mockRepo.employee(4)
    expect(actor.actingFor).toHaveLength(1)
    expect(actor.actingFor[0].fullName).toBe('Юрасов Александр В. (демо)')
    expect(actor.actingFor[0].active).toBe(false)
    const target = await mockRepo.employee(5)
    expect(target.actingBy).toHaveLength(1)
    expect(target.actingBy[0].fullName).toBe('Гурьева Наталья Андреевна')
  })

  it('список линий и замещений фильтруется по сотруднику', async () => {
    const lines = await mockRepo.reportingLines({ employeeId: 6 })
    expect(lines.items).toHaveLength(1)
    expect(lines.items[0].managerName).toBe('Юрасов Александр В. (демо)')
    const acting = await mockRepo.acting({ employeeId: 5 })
    expect(acting.items).toHaveLength(1)
    expect(acting.items[0].actingName).toBe('Гурьева Наталья Андреевна')
  })

  it('созданная линия попадает в карточку и снимается', async () => {
    const created = await mockRepo.createReportingLine({
      employeeId: 4, managerId: 2, startsAt: '2025-02-01', comment: 'Тестовая линия',
    })
    const card = await mockRepo.employee(4)
    const line = card.functionalManagers.find((m) => m.lineId === created.id)
    expect(line).toBeTruthy()
    expect(line.comment).toBe('Тестовая линия')
    expect(line.active).toBe(true)

    await mockRepo.deleteReportingLine(created.id)
    const after = await mockRepo.employee(4)
    expect(after.functionalManagers.some((m) => m.lineId === created.id)).toBe(false)
  })

  it('повторная линия отклоняется как конфликт', async () => {
    await expect(mockRepo.createReportingLine({ employeeId: 6, managerId: 5 }))
      .rejects.toMatchObject({ status: 409 })
  })

  it('сотрудник не может быть руководителем самого себя', async () => {
    await expect(mockRepo.createReportingLine({ employeeId: 3, managerId: 3 }))
      .rejects.toMatchObject({ status: 400 })
  })

  it('неизвестный сотрудник отклоняется', async () => {
    await expect(mockRepo.createReportingLine({ employeeId: 999, managerId: 1 }))
      .rejects.toMatchObject({ status: 400 })
  })

  it('замещение попадает в обе карточки и снимается', async () => {
    const created = await mockRepo.createActing({
      actingEmployeeId: 3, forEmployeeId: 6, startsAt: '2025-03-01', comment: 'Тестовое замещение',
    })
    const actor = await mockRepo.employee(3)
    expect(actor.actingFor.map((a) => a.id)).toContain(created.id)
    const target = await mockRepo.employee(6)
    expect(target.actingBy.map((a) => a.id)).toContain(created.id)

    await mockRepo.deleteActing(created.id)
    const after = await mockRepo.employee(3)
    expect(after.actingFor.map((a) => a.id)).not.toContain(created.id)
  })

  it('замещение без даты начала отклоняется', async () => {
    await expect(mockRepo.createActing({ actingEmployeeId: 3, forEmployeeId: 6 }))
      .rejects.toMatchObject({ status: 400 })
  })

  it('пересекающийся период той же пары отклоняется как конфликт', async () => {
    await expect(mockRepo.createActing({
      actingEmployeeId: 2, forEmployeeId: 3, startsAt: '2025-01-01', endsAt: '2025-01-05',
    })).rejects.toMatchObject({ status: 409 })
  })
})

describe('mock-репозиторий: уникальность названия среди соседей', () => {
  it('одинаковые названия в разных родителях допустимы', async () => {
    const parentA = await mockRepo.createDepartment({ name: 'Родитель-А (тёзки)' })
    const parentB = await mockRepo.createDepartment({ name: 'Родитель-Б (тёзки)' })
    const first = await mockRepo.createDepartment({ name: 'Отдел кадров (тёзка)', parentId: parentA.id })
    const second = await mockRepo.createDepartment({ name: 'Отдел кадров (тёзка)', parentId: parentB.id })
    expect(first.id).not.toBe(second.id)

    await mockRepo.deleteDepartment(first.id)
    await mockRepo.deleteDepartment(second.id)
    await mockRepo.deleteDepartment(parentA.id)
    await mockRepo.deleteDepartment(parentB.id)
  })

  it('одноимённый сосед отклоняется как конфликт без учёта регистра', async () => {
    const parent = await mockRepo.createDepartment({ name: 'Родитель-конфликт' })
    const child = await mockRepo.createDepartment({ name: 'Отдел охраны (конфликт)', parentId: parent.id })
    await expect(mockRepo.createDepartment({ name: 'отдел ОХРАНЫ (конфликт)', parentId: parent.id }))
      .rejects.toMatchObject({ status: 409 })

    await mockRepo.deleteDepartment(child.id)
    await mockRepo.deleteDepartment(parent.id)
  })

  it('перенос к одноимённому соседу отклоняется, на свободное место — проходит', async () => {
    const parentA = await mockRepo.createDepartment({ name: 'Родитель-приёмник (тёзки)' })
    const parentB = await mockRepo.createDepartment({ name: 'Родитель-источник (тёзки)' })
    const settled = await mockRepo.createDepartment({ name: 'Отдел кадров (перенос)', parentId: parentA.id })
    const moving = await mockRepo.createDepartment({ name: 'Отдел кадров (перенос)', parentId: parentB.id })

    await expect(mockRepo.updateDepartment(moving.id, { parentId: parentA.id }))
      .rejects.toMatchObject({ status: 409 })
    // переименование в имя соседа тоже отклоняется
    const neighbour = await mockRepo.createDepartment({ name: 'Сосед (перенос)', parentId: parentA.id })
    await expect(mockRepo.updateDepartment(neighbour.id, { name: 'Отдел кадров (перенос)' }))
      .rejects.toMatchObject({ status: 409 })
    // а на свободное место перенос проходит
    await expect(mockRepo.updateDepartment(moving.id, { parentId: null })).resolves.toBeTruthy()

    await mockRepo.deleteDepartment(neighbour.id)
    await mockRepo.deleteDepartment(settled.id)
    await mockRepo.deleteDepartment(moving.id)
    await mockRepo.deleteDepartment(parentA.id)
    await mockRepo.deleteDepartment(parentB.id)
  })
})
