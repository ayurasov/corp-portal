import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it } from 'vitest'

import EmployeeSubordination from './EmployeeSubordination.vue'
import { useAuthStore } from '../../stores/authStore'
import { usePortalStore } from '../../stores/portalStore'

/**
 * Рендер блоков функционального подчинения и замещений на сервере (в проекте
 * нет @vue/test-utils и DOM-окружения): проверяем, что блоки появляются
 * только когда сервер прислал соответствующие поля карточки.
 */
async function render(employee, { capabilities = [] } = {}) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const auth = useAuthStore()
  auth.user = { id: 10, login: 'test', displayName: 'Тестовый пользователь', role: 'user', capabilities }
  const portal = usePortalStore()
  portal.employeeDirectory = [
    { id: 5, fullName: 'Юрасов Александр В. (демо)', position: 'Руководитель отдела разработки' },
    { id: 6, fullName: 'Лебедев Максим Игоревич', position: 'Разработчик' },
  ]
  const app = createSSRApp(EmployeeSubordination, { employee })
  app.use(pinia)
  const ctx = {}
  const html = await renderToString(app, ctx)
  const teleports = Object.values(ctx.teleports || {}).join('')
  return `${html}${teleports}`
}

/** Карточка сотрудника с функциональными руководителями и замещениями. */
function cardWithLinks() {
  return {
    id: 6,
    fullName: 'Лебедев Максим Игоревич',
    functionalManagers: [
      {
        id: 5,
        fullName: 'Юрасов Александр В. (демо)',
        position: 'Руководитель отдела разработки',
        startsAt: '2026-01-10',
        endsAt: '2026-01-20',
        comment: 'Ведение релиза',
        active: true,
        lineId: 11,
      },
    ],
    functionalReports: 2,
    actingFor: [
      {
        id: 21,
        employeeId: 5,
        fullName: 'Юрасов Александр В. (демо)',
        position: 'Руководитель отдела разработки',
        startsAt: '2026-02-01',
        endsAt: '2026-02-15',
        comment: 'Замещение на время отпуска',
        active: true,
      },
    ],
    actingBy: [
      {
        id: 22,
        employeeId: 3,
        fullName: 'Соловьёва Мария Петровна',
        position: 'Бухгалтер',
        startsAt: '2025-04-01',
        endsAt: null,
        comment: '',
        active: false,
      },
    ],
  }
}

describe('блок функциональных руководителей в карточке сотрудника', () => {
  it('показывает ФИО, должность, период, комментарий и признак действия', async () => {
    const text = await render(cardWithLinks())
    expect(text).toContain('Функциональные руководители')
    expect(text).toContain('Юрасов Александр В. (демо)')
    expect(text).toContain('Руководитель отдела разработки')
    expect(text).toContain('с 10.01.2026 по 20.01.2026')
    expect(text).toContain('Ведение релиза')
    expect(text).toContain('действует')
    expect(text).toContain('Функциональных подчинённых: 2')
  })

  it('пустой список показывается короткой подписью', async () => {
    const text = await render({ id: 6, fullName: 'Лебедев Максим Игоревич', functionalManagers: [] })
    expect(text).toContain('Функциональных руководителей не назначено')
  })

  it('старый ответ без полей — блок не рисуется', async () => {
    const text = await render({ id: 6, fullName: 'Лебедев Максим Игоревич' })
    expect(text).not.toContain('Функциональные руководители')
    expect(text).not.toContain('Замещения')
  })

  it('период с одной границей подписывается частично', async () => {
    const text = await render({
      id: 6,
      functionalManagers: [
        { id: 5, fullName: 'Юрасов', position: 'Руководитель', startsAt: '2026-01-10', endsAt: null, active: true },
        { id: 4, fullName: 'Гурьева', position: 'Юрист', startsAt: null, endsAt: '2026-03-20', active: false },
        { id: 3, fullName: 'Соловьёва', position: 'Бухгалтер', startsAt: null, endsAt: null, active: true },
      ],
    })
    expect(text).toContain('с 10.01.2026')
    expect(text).toContain('по 20.03.2026')
    expect(text).toContain('бессрочно')
  })

  it('завершённая линия помечается как завершённая', async () => {
    const text = await render({
      id: 6,
      functionalManagers: [
        { id: 5, fullName: 'Юрасов', position: 'Руководитель', startsAt: '2025-01-10', endsAt: '2025-01-20', active: false },
      ],
    })
    expect(text).toContain('завершено')
    expect(text).not.toContain('действует')
  })
})

describe('блок замещений в карточке сотрудника', () => {
  it('показывает оба подсписка: замещает и замещают', async () => {
    const text = await render(cardWithLinks())
    expect(text).toContain('Замещения')
    expect(text).toContain('Замещает')
    expect(text).toContain('Замещают')
    expect(text).toContain('Замещение на время отпуска')
    expect(text).toContain('Соловьёва Мария Петровна')
    expect(text).toContain('с 01.02.2026 по 15.02.2026')
    expect(text).toContain('с 01.04.2025')
  })

  it('пустые подсписки показываются подписью', async () => {
    const text = await render({ id: 6, functionalManagers: [], actingFor: [], actingBy: [] })
    expect(text).toContain('Замещений нет')
  })
})

describe('управление подчинением и замещениями в карточке', () => {
  it('без полномочия org.manage кнопок управления нет', async () => {
    const text = await render(cardWithLinks(), { capabilities: ['audit.view'] })
    expect(text).not.toContain('Добавить')
  })

  it('с полномочием org.manage есть кнопки добавления', async () => {
    const text = await render(cardWithLinks(), { capabilities: ['org.manage'] })
    expect(text).toContain('Добавить')
  })
})
