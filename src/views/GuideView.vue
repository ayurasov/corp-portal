<script setup>
/** Онлайн-руководство пользователя (подход todo-planner): разделы слева,
 * статья справа; markdown-рендер (заголовки, ссылки, скриншоты реальных
 * страниц). Внутренние ссылки ведут в разделы портала и между статьями —
 * без перезагрузки (перехват кликов по data-spa-link). */
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import Lightbox from '../components/common/Lightbox.vue'
import { renderRichText } from '../utils/richText'

const route = useRoute()
const router = useRouter()
const active = ref(typeof route.query.section === 'string' ? route.query.section : 'start')

const SECTIONS = [
  { id: 'start', title: 'Начало работы', icon: 'home' },
  { id: 'search', title: 'Поиск по порталу', icon: 'search' },
  { id: 'employees', title: 'Сотрудники', icon: 'users' },
  { id: 'structure', title: 'Структура компании', icon: 'building' },
  { id: 'documents', title: 'Документы и положения', icon: 'folder' },
  { id: 'correspondence', title: 'Корреспонденция', icon: 'send' },
  { id: 'calendar', title: 'Календарь', icon: 'calendar' },
  { id: 'analytics', title: 'Аналитика', icon: 'grid' },
  { id: 'rights', title: 'Права и роли', icon: 'shield' },
  { id: 'products', title: 'Продукты линейки и вход', icon: 'layers' },
]

const CONTENT = {
  start: {
    title: 'Начало работы',
    body: `Портал открывается в браузере. Вход — по учётной записи домена
(логин и пароль как на рабочем компьютере) или локальной учётной записи портала.

## Что есть на портале

- **Сотрудники** — [каталог](/guide?section=employees) с фото, контактами и карточками;
- **Структура** — [дерево служб и отделов](/guide?section=structure);
- **Извещения** — новости для всего коллектива;
- **Документы** и **Внутренняя политика** — [библиотека файлов и реестр положений](/guide?section=documents);
- **Обязанности** — кто за что отвечает;
- **Корреспонденция** — [журнал входящих и исходящих писем](/guide?section=correspondence) со сканами;
- **Календарь** — события, праздники и отпуска;
- **Аналитика** — сводка по людям, документам и корреспонденции.

![Главная страница портала](/guide/home.png)

## Навигация

Разделы — в меню слева; на телефоне меню открывается кнопкой в шапке.
Внизу меню — кнопка **«Что нового»**: история изменений портала релиз за
релизом; метка «новое» появляется, пока вы не откроете свежую версию.

Тёмная тема переключается кнопкой в шапке и запоминается.

Любое модальное окно разворачивается на весь экран кнопкой в его шапке
(или клавишей **F**) и закрывается по **Esc** или клику по фону.`,
  },
  search: {
    title: 'Поиск по порталу',
    body: `Строка поиска в шапке ищет сразу по всему порталу:

- сотрудников — по ФИО, почте, телефону, должности и подразделению;
- положения и их файлы;
- обязанности;
- извещения;
- корреспонденцию — корреспондент, тема, рег. номер;
- события календаря.

Начните печатать (от двух символов) — под строкой появятся группы результатов.
Клик по сотруднику открывает карточку, по положению или обязанности —
раздел с уже применённым фильтром, по файлу — предпросмотр или скачивание.

![Глобальный поиск](/guide/search.png)`,
  },
  employees: {
    title: 'Сотрудники',
    body: `Каталог показывает всех активных сотрудников.

## Фильтры и группировка

Поиск, подразделения (можно несколько), город и формат работы
(Офис / Гибрид / Удалённо). Переключатель **«По службам»** группирует карточки
по подразделениям — группы сворачиваются кликом по заголовку, состояние
запоминается.

**Виды:** карточки или таблица. В таблице заголовки колонок сортируют список
по клику (повторный клик — обратный порядок).

![Каталог сотрудников с группировкой по службам](/guide/employees.png)

## Карточка сотрудника

Клик по строке или карточке открывает карточку: большое фото (нажмите —
откроется на весь экран), контакты, должность, подразделение, дата рождения,
режим работы.

## Управление каталогом

**Для администраторов** (право «Структура компании»): кнопка «Добавить»,
карандаш на карточке, скрытие сотрудника из каталога (луна/солнце) и удаление.
Скрытые показываются с тумблером «Скрытые». Сотруднику без карточки,
привязанному к учётной записи, удаление запрещено.`,
  },
  structure: {
    title: 'Структура компании',
    body: `Раздел показывает дерево служб и отделов. У каждого узла — счётчик
сотрудников: прямых и вместе с вложенными отделами.

- клик по подразделению открывает его сотрудников в каталоге;
- узлы с отделами сворачиваются, состояние запоминается;
- вложенность задаёт администратор в «Администрирование → Структура»
(поле «Входит в»); приложение не даст зациклить структуру.

![Дерево структуры компании](/guide/structure.png)`,
  },
  documents: {
    title: 'Документы и положения',
    body: `**Библиотека документов** — файлы портала, сгруппированные по категориям.
Кнопка **«Открыть»** показывает предпросмотр прямо в окне: pdf, картинки
и офисные файлы (Word, Excel, PowerPoint) — сервер сам конвертирует их в PDF.

![Предпросмотр документа](/guide/documents.png)

## Внутренняя политика

Реестр положений: номер, тип, статус, ответственный, версия. Клик по строке —
карточка положения с файлами (предпросмотр и скачивание). Статусы:
«ДЕЙСТВУЕТ / НЕ ДЕЙСТВУЕТ» и этап утверждения.

Файлы положений могут быть видны не всем: администратор задаёт фокус-группы
(«Вся компания» или конкретные подразделения) — сотрудники видят файлы
своих групп и общие.

Загрузка документов — право «Документы»; выгрузка реестра — кнопка CSV
(открывается в Excel).`,
  },
  correspondence: {
    title: 'Корреспонденция',
    body: `Журнал входящих и исходящих писем. Переключение направления — вкладками
«Входящая / Исходящая».

## Карточка записи

Клик по строке — реквизиты письма (рег. номер и дата, корреспондент, тема,
исх. номер, исполнитель) и **вложения-сканы**: предпросмотр pdf, картинок
и офисных файлов, скачивание.

![Карточка записи корреспонденции со сканом](/guide/correspondence.png)

## Регистрация письма

Право «Корреспонденция»: кнопка «Зарегистрировать» — номер предлагается
автоматически. Скан прикрепляется в карточке записи — кнопка «Прикрепить скан».

Список сортируется кликом по заголовкам колонок; длинный журнал листается
кнопкой «Показать ещё». Выгрузка журнала — CSV.`,
  },
  calendar: {
    title: 'Календарь',
    body: `Сетка месяца: события (собрания), праздники и отпуска сотрудников.
Клик по дню — создать событие (название, описание), клик по событию —
подробнее или удалить.

Отпуска попадают в календарь автоматически из планировщика отпусков линейки —
руками их создавать не нужно.

![Календарь на месяц](/guide/calendar.png)`,
  },
  analytics: {
    title: 'Аналитика',
    body: `Сводка для руководителя одним экраном:

- KPI: сотрудники, отпуска на 30 дней, действующие положения, извещения;
- сотрудники по службам (полосы);
- формат работы: Офис / Гибрид / Удалённо (кольцевая);
- корреспонденция за 12 месяцев (входящая и исходящая);
- география по городам.

Кнопка **CSV** выгружает всю сводку книгой для Excel.

![Экран аналитики](/guide/analytics.png)`,
  },
  rights: {
    title: 'Права и роли',
    body: `**Роли:** администратор (все права) и пользователь.

**Полномочия** выдаются администратором отдельно
(Администрирование → Пользователи):

- Структура компании — сотрудники и подразделения: создание, изменение, скрытие;
- Пользователи — учётные записи и права;
- Настройки — название организации, модули, лимиты;
- Извещения — редактирование новостей;
- Документы — загрузка и удаление файлов;
- Корреспонденция — регистрация писем и вложения;
- Интеграции — ключи продуктов линейки.

Все действия администраторов попадают в журнал аудита.`,
  },
  products: {
    title: 'Продукты линейки и вход',
    body: `**Продукты линейки** — раздел и блок на главной: «По Делу» (задачи),
планировщик отпусков и другие продукты компании.

У продуктов с меткой **SSO** вход без пароля: портал передаёт одноразовый
ключ, продукт узнаёт вас и открывает сессию. Ключ действует 60 секунд
и используется один раз.

**Репозитории и сервисы** (например, Gitea) показываются отдельной группой —
это средства разработки, вход в них обычный.

Управляет реестром продуктов администратор (право «Интеграции»).`,
  },
}

const article = computed(() => CONTENT[active.value] || CONTENT.start)
const articleHtml = computed(() => renderRichText(article.value.body))

function selectSection(id) {
  active.value = id
  router.replace({ query: { ...route.query, section: id } })
}

// внутренние ссылки из статьи — переходы без перезагрузки страницы;
// клик по скриншоту — полноэкранный просмотр
const zoomedShot = ref(null)

function onArticleClick(event) {
  const link = event.target.closest('a[data-spa-link]')
  if (link) {
    const href = link.getAttribute('href')
    if (href && href.startsWith('/')) {
      event.preventDefault()
      if (href.startsWith('/guide')) {
        const section = href.match(/section=([\w-]+)/)
        selectSection(section ? section[1] : 'start')
        return
      }
      router.push(href)
    }
    return
  }
  const img = event.target.closest('figure.rt-figure img')
  if (img) {
    zoomedShot.value = { src: img.getAttribute('src'), title: img.getAttribute('alt') || 'Скриншот' }
  }
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Руководство пользователя</h2>
      <div class="view-subtitle">Как устроен портал и где что искать</div>
    </div>
  </div>

  <div class="guide-layout">
    <nav class="card guide-nav" aria-label="Разделы руководства">
      <button
        v-for="s in SECTIONS"
        :key="s.id"
        class="guide-nav-item"
        :class="{ active: active === s.id }"
        type="button"
        @click="selectSection(s.id)"
      >
        <AppIcon :name="s.icon" :size="15" />
        {{ s.title }}
      </button>
    </nav>
    <article class="card guide-article" @click="onArticleClick">
      <h3>{{ article.title }}</h3>
      <!-- eslint-disable-next-line vue/no-v-html — содержимое экранируется в renderRichText -->
      <div class="guide-body" v-html="articleHtml" />
    </article>
  </div>

  <Lightbox
    v-if="zoomedShot"
    :src="zoomedShot.src"
    :title="zoomedShot.title"
    @close="zoomedShot = null"
  />
</template>

<style scoped>
.guide-layout {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}
.guide-nav { padding: 6px; position: sticky; top: 12px; }
.guide-nav-item {
  display: flex; align-items: center; gap: 8px;
  width: 100%; padding: 8px 10px; border: 0; background: none;
  border-radius: var(--radius-sm); font-size: 13px; text-align: left;
  cursor: pointer; color: var(--color-text);
}
.guide-nav-item:hover { background: #f0f2f8; }
html[data-theme='dark'] .guide-nav-item:hover { background: #232b37; }
.guide-nav-item.active { background: var(--color-primary); color: #fff; }
.guide-article { padding: 18px 22px; }
.guide-article h3 { margin: 0 0 10px; font-size: 17px; }

/* отрендеренный markdown статьи */
.guide-body { font-size: 13.5px; line-height: 1.7; }
.guide-body :deep(h3) { font-size: 15px; margin: 20px 0 8px; }
.guide-body :deep(h4) { font-size: 13.5px; margin: 16px 0 6px; }
.guide-body :deep(p) { margin: 0 0 10px; }
.guide-body :deep(ul) { margin: 0 0 12px; padding-left: 22px; }
.guide-body :deep(li) { margin-bottom: 4px; }
.guide-body :deep(a) { color: var(--color-primary); text-decoration: none; }
.guide-body :deep(a:hover) { text-decoration: underline; }

/* скриншоты: рамка, подпись, клик — полный размер */
.guide-body :deep(figure.rt-figure) {
  margin: 14px 0 18px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  overflow: hidden;
  background: var(--color-bg);
}
.guide-body :deep(figure.rt-figure img) {
  display: block;
  width: 100%;
  cursor: zoom-in;
}
.guide-body :deep(figure.rt-figure figcaption) {
  padding: 7px 12px;
  font-size: 12px;
  color: var(--color-text-muted);
  border-top: 1px solid var(--color-border);
}
@media (max-width: 800px) {
  .guide-layout { grid-template-columns: 1fr; }
  .guide-nav { position: static; display: flex; flex-wrap: wrap; }
}
</style>
