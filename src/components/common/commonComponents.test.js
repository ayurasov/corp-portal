import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import { describe, expect, it } from 'vitest'

import { backdropClose } from '../../directives/backdropClose'
import { clickOutside } from '../../directives/clickOutside'
import AttachmentGallery from './AttachmentGallery.vue'
import ConfirmModal from './ConfirmModal.vue'
import ContextMenu from './ContextMenu.vue'
import FileErrorList from './FileErrorList.vue'
import IdentifierChip, { copyText, shortId } from './IdentifierChip.vue'
import QuickFiltersBar from './QuickFiltersBar.vue'
import UserMultiSelect from './UserMultiSelect.vue'
import ViewSettingsPanel from './ViewSettingsPanel.vue'

/**
 * Рендер компонента на сервере (в проекте нет @vue/test-utils и DOM-окружения):
 * проверяем, что компонент собирается и отдаёт ожидаемую разметку.
 * Телепортированный контент (модалки, выпадающие списки) попадает в ctx.teleports.
 */
async function render(Component, props = {}) {
  const app = createSSRApp(Component, props)
  app.directive('backdrop-close', backdropClose)
  app.directive('click-outside', clickOutside)
  const ctx = {}
  const html = await renderToString(app, ctx)
  const teleports = Object.values(ctx.teleports || {}).join('')
  return { html, teleports, text: `${html}${teleports}` }
}

describe('короткий идентификатор', () => {
  it('показывает первые 8 символов UUID без многоточия', () => {
    expect(shortId('3F2A9C1D-1111-2222-3333-444455556666')).toBe('3f2a9c1d')
  })

  it('короткий номер оставляет целиком', () => {
    expect(shortId('ИО-12/2026')).toBe('ИО-12/2026')
  })

  it('длинный номер обрезает до 8 символов с многоточием', () => {
    expect(shortId('Исх-№-1234/2026')).toBe('Исх-№-12…')
  })

  it('пустой идентификатор не даёт исключения', () => {
    expect(shortId('')).toBe('')
  })
})

describe('копирование в буфер обмена', () => {
  it('не падает, когда Clipboard API недоступен', async () => {
    // В окружении узла нет ни navigator.clipboard, ни document — функция
    // обязана тихо вернуть false, а не уронить интерфейс.
    await expect(copyText('3f2a9c1d')).resolves.toBe(false)
  })
})

describe('контекстное меню', () => {
  it('рендерится с пунктами и разделителем', async () => {
    const { text } = await render(ContextMenu, {
      x: 100,
      y: 200,
      items: [
        { id: 'edit', label: 'Редактировать', icon: 'edit' },
        { id: 'sep', divider: true },
        { id: 'delete', label: 'Удалить', danger: true },
      ],
    })
    expect(text).toContain('Редактировать')
    expect(text).toContain('Удалить')
    expect(text).toContain('context-divider')
  })
})

describe('список ошибок файлов', () => {
  it('показывает сообщения и кнопку скрытия', async () => {
    const { text } = await render(FileErrorList, { messages: ['Файл слишком большой'] })
    expect(text).toContain('Файл слишком большой')
    expect(text).toContain('Скрыть')
  })

  it('без сообщений ничего не рисует', async () => {
    const { text } = await render(FileErrorList, { messages: [] })
    expect(text).not.toContain('file-errors')
  })
})

describe('чип идентификатора', () => {
  it('показывает подпись и короткий ID', async () => {
    const { text } = await render(IdentifierChip, { id: '3f2a9c1d-1111-2222-3333-444455556666', label: '№' })
    expect(text).toContain('3f2a9c1d')
    expect(text).toContain('id-chip')
  })
})

describe('мультиселект сотрудников', () => {
  it('рендерится с переданным списком сотрудников', async () => {
    const { text } = await render(UserMultiSelect, {
      modelValue: [1],
      users: [{ id: 1, fullName: 'Александров Пётр Николаевич', position: 'Генеральный директор' }],
    })
    expect(text).toContain('Александров Пётр Николаевич')
    expect(text).toContain('Добавить участника')
  })

  it('без справочника показывает подсказку и не падает', async () => {
    const { text } = await render(UserMultiSelect, { modelValue: [] })
    expect(text).toContain('Никого не выбрано')
  })
})

describe('модальное подтверждение', () => {
  it('рендерится в телепорте с текстом и кнопками', async () => {
    const { teleports } = await render(ConfirmModal, {
      title: 'Удалить запись?',
      message: 'Запись будет удалена из реестра.',
    })
    expect(teleports).toContain('Удалить запись?')
    expect(teleports).toContain('Запись будет удалена из реестра.')
    expect(teleports).toContain('confirm-actions')
    // Значения по умолчанию контракта: подтверждение — «Удалить», отмена — «Отмена».
    expect(teleports).toContain('Удалить')
    expect(teleports).toContain('Отмена')
  })
})

describe('панель быстрых фильтров', () => {
  it('показывает кнопки фильтров, счётчики и сводку', async () => {
    const { text } = await render(QuickFiltersBar, {
      items: [
        { id: 'all', label: 'Все', count: 12 },
        { id: 'active', label: 'Активные', count: 4 },
      ],
      modelValue: 'active',
      totalCount: 12,
      filteredCount: 4,
    })
    expect(text).toContain('Все')
    expect(text).toContain('Активные')
    expect(text).toContain('Показано 4 из 12')
  })
})

describe('панель настроек таблицы', () => {
  it('показывает поля настроек и список колонок', async () => {
    const { text } = await render(ViewSettingsPanel, {
      settings: { density: 'compact' },
      options: {
        density: {
          label: 'Плотность строк',
          type: 'segmented',
          choices: [{ value: 'compact', label: 'Компактно' }, { value: 'roomy', label: 'Свободно' }],
        },
        showDueDate: { label: 'Крайний срок', type: 'toggle' },
      },
      columns: [
        { key: 'title', label: 'Название', visible: true },
        { key: 'due', label: 'Срок', visible: false },
      ],
    })
    expect(text).toContain('Плотность строк')
    expect(text).toContain('Компактно')
    expect(text).toContain('Крайний срок')
    expect(text).toContain('Видимость колонок')
    expect(text).toContain('Название')
  })
})

describe('галерея вложений', () => {
  it('рендерится плиткой и списком файлов', async () => {
    const { text } = await render(AttachmentGallery, {
      items: [
        { id: 'a', name: 'схема.png', contentUrl: '/files/a.png', mimeType: 'image/png', isImage: true },
        { id: 'b', name: 'приказ.pdf', contentUrl: '/files/b.pdf', mimeType: 'application/pdf', size: 2048 },
      ],
    })
    expect(text).toContain('attachment-media')
    expect(text).toContain('схема.png')
    expect(text).toContain('приказ.pdf')
    expect(text).toContain('attachment-file')
  })

  it('ошибки загрузки выводятся списком ошибок', async () => {
    const { text } = await render(AttachmentGallery, {
      items: [],
      errors: ['Не удалось загрузить файл'],
    })
    expect(text).toContain('Не удалось загрузить файл')
  })
})
