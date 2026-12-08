<script setup>
/** Печатная форма «Карточка сотрудника» (релиз v1.6.1).
 *
 * Экран открывается без оболочки портала: маршрут /print/employee/:id помечен
 * meta.print, поэтому App.vue рендерит только его (App.vue:144). Лист собран
 * на общих классах печати из src/style.css (.print-screen, .print-toolbar,
 * .print-sheet, .print-header, .print-fields, .print-table, .print-meta) —
 * сами классы не меняем, общие правила @media print описывают лист целиком.
 * Заголовок страницы ставит роутер: meta.title + « — Корпоративный портал».
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { repo } from '../repositories'
import { useSettingsStore } from '../stores/settingsStore'

const route = useRoute()
const router = useRouter()
const settings = useSettingsStore()

const employee = ref(null)
const duties = ref([])
const loading = ref(true)
const errorText = ref('')
const autoPrinted = ref(false) // автопечать уже сработала — второй раз не печатаем

const employeeId = computed(() => Number(route.params.id) || 0)

/** Название организации для шапки формы; без настройки — нейтральная подпись. */
const orgLabel = computed(() => settings.orgName || 'Корпоративный портал')

/** Значение поля: незаполненное печатаем прочерком. */
function value(text) {
  const trimmed = (text ?? '').toString().trim()
  return trimmed || '—'
}

/**
 * Дата в формате ДД.ММ.ГГГГ (пустая строка — даты нет).
 * Сервер отдаёт дату без времени («1990-05-13»): разбираем её по частям,
 * чтобы `new Date()` не сдвинул день назад в поясах с отрицательным смещением.
 */
function formatDate(iso) {
  if (!iso) return ''
  const parts = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso))
  if (parts) return `${parts[3]}.${parts[2]}.${parts[1]}`
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${date.getFullYear()}`
}

/** Отметка о времени формирования листа: ДД.ММ.ГГГГ ЧЧ:ММ. */
const stamp = computed(() => {
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  return `${pad(now.getDate())}.${pad(now.getMonth() + 1)}.${now.getFullYear()} ${pad(now.getHours())}:${pad(now.getMinutes())}`
})

/** Статус сотрудника: скрытые сотрудники в каталоге есть, но не работают. */
const statusLabel = computed(() => (employee.value?.isActive === false ? 'Не работает' : 'Работает'))

/** Нормализация строки — для сравнения должностей без лишних пробелов и регистра. */
function normalize(text) {
  return (text ?? '').toString().trim().toLowerCase().replace(/\s+/g, ' ')
}

/**
 * Обязанности сотрудника. Отдельной связи «сотрудник → обязанности» в API нет:
 * реестр обязанностей (/api/duties) хранит отдел и должность ответственного.
 * Поэтому берём обязанности подразделения сотрудника (по его идентификатору,
 * а при старом ответе сервера — по названию) и оставляем те, у которых
 * «Ответственный» совпадает с должностью сотрудника. Нет данных — раздел на
 * лист не выводим (ничего не выдумываем).
 */
async function loadDuties(person) {
  if (!person.position) return []
  const hasId = person.departmentId != null
  if (!hasId && !person.department) return []
  try {
    const data = hasId
      ? await repo.duties({ departmentId: person.departmentId, perPage: 100 })
      : await repo.duties({ department: person.department, perPage: 100 })
    const items = data?.items || []
    const position = normalize(person.position)
    return items.filter((duty) => normalize(duty.responsiblePosition) === position)
  } catch {
    // Карточка печатается и без раздела обязанностей
    return []
  }
}

/** Понятное сообщение об ошибке загрузки карточки. */
function describeError(error) {
  if (error?.status === 404) return 'Сотрудник не найден: карточка удалена или ссылка устарела.'
  if (error?.status === 403) return 'Недостаточно прав для просмотра карточки сотрудника.'
  return error?.payload?.message || 'Не удалось загрузить карточку сотрудника. Проверьте соединение с сервером.'
}

/** Загрузка карточки и обязанностей сотрудника. */
async function load() {
  loading.value = true
  errorText.value = ''
  employee.value = null
  duties.value = []
  try {
    const data = await repo.employee(employeeId.value)
    if (!data) throw new Error('empty')
    employee.value = data
    duties.value = await loadDuties(data)
  } catch (error) {
    errorText.value = describeError(error)
  } finally {
    loading.value = false
  }
  await nextTick()
  await autoPrint()
}

/** Ждём загрузки картинок листа — иначе фото может не попасть в печать. */
function waitForImages() {
  const images = Array.from(document.querySelectorAll('.print-sheet img'))
  return Promise.all(images.map((img) => (img.complete
    ? Promise.resolve()
    : new Promise((resolve) => {
        img.addEventListener('load', resolve, { once: true })
        img.addEventListener('error', resolve, { once: true })
      }))))
}

/** Автопечать: ?autoprint=1 — печатаем один раз, когда данные и фото готовы. */
async function autoPrint() {
  if (autoPrinted.value) return
  if (route.query.autoprint !== '1') return
  if (loading.value || errorText.value || !employee.value) return
  autoPrinted.value = true
  await nextTick()
  await waitForImages()
  window.print()
}

/** Кнопка «Печать». */
function printForm() {
  window.print()
}

/**
 * Кнопка «Назад»: по истории браузера, а из отдельной вкладки (форму открыли
 * в новой) — сразу в каталог сотрудников.
 */
function goBack() {
  if (window.history.length > 1) router.back()
  else router.push('/employees')
}

onMounted(async () => {
  settings.loadPublic() // название организации для шапки формы
  await load()
})

// Другая карточка в том же маршруте — перезагружаем лист
watch(employeeId, () => {
  load()
})
</script>

<template>
  <div class="print-screen">
    <div class="print-toolbar">
      <div class="print-toolbar-title">Карточка сотрудника</div>
      <button
        class="btn btn-primary"
        type="button"
        :disabled="loading || !employee"
        aria-label="Печать карточки сотрудника"
        @click="printForm"
      >
        Печать
      </button>
      <button class="btn" type="button" aria-label="Вернуться назад" @click="goBack">Назад</button>
    </div>

    <p v-if="loading" class="no-print print-loading" role="status" aria-live="polite">
      Загрузка карточки сотрудника…
    </p>

    <div v-else-if="errorText" class="print-sheet">
      <div class="print-header">
        <div class="print-org">{{ orgLabel }}</div>
        <h1>Карточка сотрудника</h1>
      </div>
      <div class="print-empty">{{ errorText }}</div>
      <div class="no-print print-error-actions">
        <button class="btn" type="button" @click="goBack">Назад</button>
      </div>
    </div>

    <div v-else-if="employee" class="print-sheet">
      <div class="print-header">
        <div class="print-org">{{ orgLabel }}</div>
        <h1>Карточка сотрудника</h1>
      </div>

      <div v-if="employee.photoUrl" class="print-photo-row">
        <img class="print-photo" :src="employee.photoUrl" :alt="employee.fullName">
      </div>

      <dl class="print-fields">
        <dt>ФИО</dt>
        <dd>{{ value(employee.fullName) }}</dd>
        <dt>Подразделение</dt>
        <dd>{{ value(employee.department) }}</dd>
        <dt>Должность</dt>
        <dd>{{ value(employee.position) }}</dd>
        <dt>Руководитель</dt>
        <dd>{{ value(employee.managerName) }}</dd>
        <dt>Электронная почта</dt>
        <dd>{{ value(employee.email) }}</dd>
        <dt>Телефон</dt>
        <dd>{{ value(employee.phone) }}</dd>
        <dt>Добавочный номер</dt>
        <dd>{{ employee.phoneExt ? `вн. ${employee.phoneExt}` : '—' }}</dd>
        <dt>Telegram</dt>
        <dd>{{ value(employee.telegram) }}</dd>
        <dt>Режим работы</dt>
        <dd>{{ value(employee.workMode) }}</dd>
        <dt>Местонахождение</dt>
        <dd>{{ value(employee.location) }}</dd>
        <dt>Дата рождения</dt>
        <dd>{{ formatDate(employee.birthDate) || '—' }}</dd>
        <dt>Статус</dt>
        <dd>{{ statusLabel }}</dd>
      </dl>

      <template v-if="duties.length">
        <h2>Обязанности</h2>
        <table class="print-table">
          <thead>
            <tr>
              <th>Обязанность</th>
              <th>Ответственный</th>
              <th>Статус</th>
              <th>Версия</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="duty in duties" :key="duty.id">
              <td>{{ value(duty.title) }}</td>
              <td>{{ value(duty.responsiblePosition) }}</td>
              <td>{{ value(duty.status) }}</td>
              <td>{{ value(duty.version) }}</td>
            </tr>
          </tbody>
        </table>
      </template>

      <div class="print-meta">Сформировано {{ stamp }} в корпоративном портале</div>
    </div>
  </div>
</template>

<style scoped>
.print-loading { text-align: center; padding: 24px 0; color: var(--color-text-muted); }
.print-error-actions { text-align: center; }
/* Фото в правом верхнем углу листа — в размер визитной карточки */
.print-photo-row { display: flex; justify-content: flex-end; margin-bottom: 4mm; }
.print-photo {
  width: 28mm;
  height: 34mm;
  object-fit: contain;
  border: 1px solid #999;
}
</style>
