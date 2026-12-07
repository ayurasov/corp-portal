<script setup>
/** Печатная форма «Реестр» (релиз v1.6.1).
 *
 * Экран открывается без оболочки портала: маршрут /print/registry/:name помечен
 * meta.print, поэтому App.vue рендерит только его (App.vue:144). Лист собран
 * на общих классах печати из src/style.css (.print-screen, .print-toolbar,
 * .print-sheet, .print-header, .print-table, .print-meta, .print-empty) —
 * сами классы не меняем, общие правила @media print описывают лист целиком.
 *
 * Данные листа берутся из GET /<реестр>/print: те же фильтры и сортировка,
 * что у списка и выгрузки, и (по желанию) отбор по выбранным записям (ids).
 * Параметры приходят из адреса страницы — их формирует раздел реестра.
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { repo } from '../repositories'
import { useSettingsStore } from '../stores/settingsStore'

/**
 * Реестры портала: имя в адресе печати, название для листа, раздел-источник
 * (куда возвращаемся по кнопке «Назад») и его фильтры. Имена фильтров — те
 * же, что раздел реестра шлёт в список и в выгрузку.
 */
const REGISTRIES = {
  counterparties: {
    title: 'Контрагенты',
    path: '/counterparties',
    filters: ['hasContacts'],
  },
  software: {
    title: 'Программное обеспечение',
    path: '/software',
    filters: ['category', 'status'],
  },
  infrastructure: {
    title: 'Инфраструктура',
    path: '/infrastructure',
    filters: ['purpose', 'platform'],
  },
  media: {
    title: 'Контроль СМИ',
    path: '/media',
    filters: ['from', 'to'],
  },
  stands: {
    title: 'Демо-стенды',
    path: '/stands',
    filters: ['status'],
  },
}

/** Подписи фильтров в шапке листа. */
const FILTER_LABELS = {
  q: 'Поиск',
  hasContacts: 'Только с контактами',
  category: 'Категория',
  status: 'Статус',
  purpose: 'Назначение',
  platform: 'Платформа',
  from: 'С даты',
  to: 'По дату',
}

const route = useRoute()
const router = useRouter()
const settings = useSettingsStore()

// Данные листа (ответ сервера), состояние загрузки и сообщение об ошибке
const sheet = ref(null)
const loading = ref(true)
const errorText = ref('')
const autoPrinted = ref(false) // автопечать уже сработала — второй раз не печатаем

/** Имя реестра из адреса печати. */
const registryName = computed(() => String(route.params.name || ''))
/** Описание реестра (null — такого реестра в портале нет). */
const registry = computed(() => REGISTRIES[registryName.value] || null)
/** Название реестра для панели и шапки листа. */
const title = computed(() => registry.value?.title || 'Реестр')
/** Раздел портала, куда возвращаемся, если назад идти некуда. */
const fallbackPath = computed(() => registry.value?.path || '/home')
/** Название организации для шапки формы; без настройки — нейтральная подпись. */
const orgLabel = computed(() => settings.orgName || 'Корпоративный портал')

/** Колонки таблицы — заголовки приходят с сервера. */
const columns = computed(() => (Array.isArray(sheet.value?.columns) ? sheet.value.columns : []))
/** Строки таблицы — значения уже строками, выровненными по колонкам. */
const rows = computed(() => (Array.isArray(sheet.value?.rows) ? sheet.value.rows : []))
/** Всего записей на листе. */
const total = computed(() => Number(sheet.value?.total ?? rows.value.length))

/** Значение query-параметра как строка (в адресе он может быть списком). */
function queryText(key) {
  const value = route.query[key]
  if (Array.isArray(value)) return String(value[0] ?? '').trim()
  return typeof value === 'string' ? value.trim() : ''
}

/**
 * Параметры запроса листа — те же, что у списка реестра: поиск, фильтры
 * этого реестра и сортировка. Отбор по записям (ids) добавляет кнопка
 * «Печать» в панели массовых операций. Пустые значения не отправляем.
 */
function buildParams() {
  const params = {}
  const q = queryText('q')
  if (q) params.q = q
  for (const key of registry.value?.filters || []) {
    const value = queryText(key)
    if (value) params[key] = value
  }
  const sort = queryText('sort')
  const dir = queryText('dir')
  if (sort) params.sort = sort
  if (dir) params.dir = dir
  const ids = queryText('ids')
  if (ids) params.ids = ids
  return params
}

/** Отметка о времени формирования листа: ДД.ММ.ГГГГ ЧЧ:ММ. */
function formatStamp(date) {
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${date.getFullYear()} `
    + `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/**
 * Время формирования листа — из отметки сервера, в местном времени
 * пользователя (сервер отдаёт метку с часовым поясом).
 */
const stamp = computed(() => {
  const source = sheet.value?.generatedAt
  const date = source ? new Date(source) : new Date()
  if (Number.isNaN(date.getTime())) return formatStamp(new Date())
  return formatStamp(date)
})

/** Дата в фильтре — из ISO-вида «ГГГГ-ММ-ДД» в привычный «ДД.ММ.ГГГГ». */
function formatFilterValue(key, value) {
  if (key === 'from' || key === 'to') {
    const parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
    if (parts) return `${parts[3]}.${parts[2]}.${parts[1]}`
  }
  return value
}

/**
 * Строка применённых фильтров — человекочитаемо («Поиск: …», «Статус: …»).
 * Пустые значения не показываем: фильтр не применялся.
 */
const filterLine = computed(() => {
  const filters = sheet.value?.filters || {}
  const parts = []
  for (const [key, raw] of Object.entries(filters)) {
    const value = String(raw ?? '').trim()
    if (!value) continue
    const label = FILTER_LABELS[key] || key
    // «Только с контактами» — переключатель: самого значения достаточно.
    if (key === 'hasContacts') {
      parts.push(label)
      continue
    }
    parts.push(`${label}: ${formatFilterValue(key, value)}`)
  }
  return parts.join(' · ')
})

/** Значение ячейки: незаполненное печатаем прочерком. */
function cellValue(row, index) {
  const raw = Array.isArray(row) ? row[index] : ''
  const text = (raw ?? '').toString().trim()
  return text || '—'
}

/** Понятное сообщение об ошибке загрузки листа. */
function describeError(error) {
  const status = error?.status
  if (status === 403) {
    return registryName.value === 'infrastructure'
      ? 'Недостаточно прав для печати реестра инфраструктуры: нужно полномочие «infra.view».'
      : 'Недостаточно прав для печати этого реестра. Обратитесь к администратору портала.'
  }
  if (status === 404) return 'Реестр не найден: печатная форма недоступна.'
  if (status === 400) return error?.payload?.message || 'Запрос отклонён: проверьте параметры печати.'
  return error?.payload?.message || 'Не удалось загрузить данные реестра. Проверьте соединение с сервером.'
}

/** Загрузка листа реестра. */
async function load() {
  if (!registry.value) {
    sheet.value = null
    errorText.value = registryName.value
      ? `Неизвестный реестр: «${registryName.value}». Проверьте адрес печатной формы.`
      : 'Не указан реестр для печати. Проверьте адрес печатной формы.'
    loading.value = false
    return
  }
  loading.value = true
  errorText.value = ''
  sheet.value = null
  try {
    const data = await repo.registryPrint(registryName.value, buildParams())
    if (!data) throw new Error('empty')
    sheet.value = data
  } catch (error) {
    errorText.value = describeError(error)
  } finally {
    loading.value = false
  }
  await nextTick()
  await autoPrint()
}

/** Автопечать: ?autoprint=1 — печатаем один раз, когда данные готовы. */
async function autoPrint() {
  if (autoPrinted.value) return
  if (route.query.autoprint !== '1') return
  if (loading.value || errorText.value || !sheet.value) return
  autoPrinted.value = true
  await nextTick()
  window.print()
}

/** Кнопка «Печать». */
function printForm() {
  window.print()
}

/**
 * Кнопка «Назад»: по истории браузера, а из отдельной вкладки (форму открыли
 * в новой) — сразу в раздел реестра.
 */
function goBack() {
  if (window.history.length > 1) router.back()
  else router.push(fallbackPath.value)
}

onMounted(async () => {
  settings.loadPublic() // название организации для шапки формы
  await load()
})

// Другой реестр или другие фильтры в адресе — перезагружаем лист
watch(() => route.fullPath, () => {
  autoPrinted.value = false
  load()
})
</script>

<template>
  <div class="print-screen">
    <div class="print-toolbar">
      <div class="print-toolbar-title">{{ title }}</div>
      <button
        class="btn btn-primary"
        type="button"
        :disabled="loading || !sheet"
        aria-label="Печать реестра"
        @click="printForm"
      >
        Печать
      </button>
      <button class="btn" type="button" aria-label="Вернуться назад" @click="goBack">Назад</button>
    </div>

    <p v-if="loading" class="no-print print-loading" role="status" aria-live="polite">
      Загрузка реестра «{{ title }}»…
    </p>

    <div v-else-if="errorText" class="print-sheet">
      <div class="print-header">
        <div class="print-org">{{ orgLabel }}</div>
        <h1>{{ title }}</h1>
      </div>
      <div class="print-empty">{{ errorText }}</div>
      <div class="no-print print-error-actions">
        <button class="btn" type="button" @click="goBack">Назад</button>
      </div>
    </div>

    <div v-else class="print-sheet">
      <div class="print-header">
        <div class="print-org">{{ orgLabel }}</div>
        <h1>{{ title }}</h1>
        <p v-if="filterLine" class="print-filters">{{ filterLine }}</p>
        <p class="print-date">Дата формирования: {{ stamp }}</p>
      </div>

      <table v-if="rows.length" class="print-table">
        <thead>
          <tr>
            <th v-for="(column, index) in columns" :key="column.key || index">
              {{ column.header }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, rowIndex) in rows" :key="rowIndex">
            <td v-for="(column, cellIndex) in columns" :key="column.key || cellIndex">
              {{ cellValue(row, cellIndex) }}
            </td>
          </tr>
        </tbody>
      </table>
      <div v-else class="print-empty">Нет записей по заданным фильтрам</div>

      <div class="print-meta">
        Сформировано {{ stamp }} в корпоративном портале · записей: {{ total }}
      </div>
    </div>
  </div>
</template>

<style scoped>
.print-loading { text-align: center; padding: 24px 0; color: var(--color-text-muted); }
.print-error-actions { text-align: center; }
/* Применённые фильтры и дата формирования — под заголовком листа */
.print-filters { margin: 2mm 0 0; font-size: 10pt; color: #333; }
.print-date { margin: 1mm 0 0; font-size: 9.5pt; color: #333; }
</style>
