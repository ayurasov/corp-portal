<script setup>
/**
 * Перенос сотрудников между окружениями (релиз 1.8.0, порция 5б).
 *
 * Файл `podelu.employees` выгружают на одном стенде и загружают на другом:
 * сотрудники сопоставляются по email, а при его отсутствии — по табельному
 * номеру. Разбирает файл сервер: сюда приходит готовый план с полями, где
 * нужно принять решение — «оставить», «из файла» или «своё».
 *
 * Применение — одной транзакцией: если в плане есть ошибки, сервер отвечает
 * 409 и не меняет ничего, поэтому мы показываем тот же план с ошибками и
 * оставляем кнопку «Применить» заблокированной.
 */
import { computed, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'
import {
  ACTION_BADGES, ACTION_LABELS, CHOICE_LABELS, PAGE_SIZE, SAMPLE_EMPLOYEES,
  buildDecisions, bulkDecisions, checkZipSize, decisionStats, employeeCounters,
  entrySubtitle, entryTitle, fieldDecision, filterEmployees, formatValue,
  isZipFile, readTextFile, visibleEmployees,
} from '../../utils/employeeTransfer'

const emit = defineEmits(['applied'])
const toast = useToastStore()

const text = ref('')
const fileName = ref('')
/** Выбранный архив с фотографиями — уходит на сервер файлом, а не текстом. */
const zipFile = ref(null)
const overwritePortalEdits = ref(false)
const plan = ref(null)
const applied = ref(false)
const loading = ref(false)
const error = ref('')
const filter = ref('all')
/** Решения администратора: `{ключ записи: {fields: {поле: {choice, value}}}}`. */
const decisions = ref({})
const limit = ref(PAGE_SIZE)

const exportUrls = computed(() => ({
  json: repo.employeesTransferExportUrl('json'),
  csv: repo.employeesTransferExportUrl('csv'),
  zip: repo.employeesTransferExportUrl('zip'),
}))
const counters = computed(() => employeeCounters(plan.value))
const stats = computed(() => decisionStats(plan.value))
const filtered = computed(() => filterEmployees(plan.value?.employees, filter.value))
const page = computed(() => visibleEmployees(filtered.value, limit.value))
const canApply = computed(() => !!plan.value?.canApply && !applied.value)
const hasSource = computed(() => !!zipFile.value || !!text.value.trim())

/** Сбросить план: источник или флаг изменились — прежний план больше не актуален. */
function resetPlan() {
  plan.value = null
  applied.value = false
  error.value = ''
  decisions.value = {}
  limit.value = PAGE_SIZE
}

function onTextInput() {
  if (plan.value || applied.value || error.value) resetPlan()
}

function insertSample() {
  text.value = SAMPLE_EMPLOYEES
  fileName.value = ''
  zipFile.value = null
  resetPlan()
}

async function onFile(event) {
  const input = event.target
  const file = input?.files?.[0]
  if (!file) return
  try {
    if (isZipFile(file)) {
      checkZipSize(file)
      zipFile.value = file
      text.value = ''
    } else {
      text.value = await readTextFile(file)
      zipFile.value = null
    }
    fileName.value = file.name
    resetPlan()
  } catch (e) {
    error.value = e?.message || 'Не удалось прочитать файл'
    toast.push(error.value, 'error')
  } finally {
    // тот же файл можно выбрать повторно после правки
    if (input) input.value = ''
  }
}

/** Решения из плана — то, что сервер выбрал по умолчанию. */
function adoptDecisions(data) {
  const state = {}
  for (const entry of data?.employees || []) {
    const fields = {}
    for (const field of entry.fields || []) {
      fields[field.field] = { choice: field.choice, value: field.value ?? '' }
    }
    if (Object.keys(fields).length) state[entry.key] = { fields }
  }
  decisions.value = state
}

/** Один запрос к серверу: план (`apply=false`) или применение (`apply=true`). */
async function request(apply) {
  if (!hasSource.value || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const options = {
      apply,
      overwritePortalEdits: overwritePortalEdits.value,
      decisions: buildDecisions(decisions.value),
    }
    const data = zipFile.value
      ? await repo.importEmployeesTransferFile(zipFile.value, options)
      : await repo.importEmployeesTransfer({ ...options, content: text.value })
    plan.value = data
    applied.value = !!data?.applied
    adoptDecisions(data)
    if (applied.value) {
      toast.push('Перенос применён. Сотрудники обновлены.')
      emit('applied')
    }
  } catch (e) {
    // 409: сервер вернул план с ошибками и ничего не применил
    if (e?.payload?.employees) {
      plan.value = e.payload
      applied.value = false
      adoptDecisions(e.payload)
      error.value = e.payload.message || 'Исправьте ошибки в файле'
    } else {
      error.value = e?.status === 413
        ? 'Файл больше, чем принимает сервер (200 МБ)'
        : (e?.payload?.message || e?.message || 'Не удалось выполнить перенос')
    }
    toast.push(error.value, 'error')
  } finally {
    loading.value = false
  }
}

const preview = () => request(false)
const applyPlan = () => request(true)

function choose(entry, field, choice) {
  decisions.value = fieldDecision(decisions.value, entry.key, field.field, choice)
}

function chooseValue(entry, field, value) {
  const current = decisions.value[entry.key]?.fields?.[field.field] || {}
  decisions.value = fieldDecision(decisions.value, entry.key, field.field,
    current.choice || field.choice, value)
}

function bulk(choice) {
  decisions.value = bulkDecisions(plan.value, choice, decisions.value)
}

function showMore() {
  limit.value += PAGE_SIZE
}

/** Решение по полю: из состояния администратора, иначе то, что прислал сервер. */
function choiceOf(entry, field) {
  return decisions.value[entry.key]?.fields?.[field.field]?.choice || field.choice
}

function valueOf(entry, field) {
  return decisions.value[entry.key]?.fields?.[field.field]?.value ?? ''
}
</script>

<template>
  <div class="card card-pad employees-transfer">
    <div class="transfer-export">
      <div>
        <div class="transfer-title">Выгрузка</div>
        <div class="muted" style="font-size: 12px">
          Файл со всеми карточками сотрудников: ФИО, контакты, должность, подразделение и
          руководитель. Учётные записи в файл не попадают — доступ выдаётся отдельно.
        </div>
      </div>
      <div class="transfer-export-buttons">
        <a class="btn btn-sm" :href="exportUrls.json" download data-testid="employees-transfer-export-json">
          <AppIcon name="download" :size="13" /> JSON
        </a>
        <a class="btn btn-sm" :href="exportUrls.csv" download data-testid="employees-transfer-export-csv">
          <AppIcon name="download" :size="13" /> CSV
        </a>
        <a class="btn btn-sm btn-primary" :href="exportUrls.zip" download data-testid="employees-transfer-export-zip">
          <AppIcon name="download" :size="13" /> ZIP с фото
        </a>
      </div>
    </div>

    <div class="field" style="margin-top: 16px">
      <label for="employees-transfer-text">Загрузка: вставьте текст файла или выберите файл</label>
      <textarea
        id="employees-transfer-text"
        v-model="text"
        class="input"
        rows="8"
        data-testid="employees-transfer-text"
        placeholder='{"format": "podelu.employees", "version": 1, "employees": [ … ]}'
        @input="onTextInput"
      ></textarea>
      <span class="muted" style="font-size: 11px">
        Формат — JSON «podelu.employees» версии 1, CSV с русскими или английскими заголовками
        (разделитель «;» или «,») либо ZIP-архив с файлом employees.json и папкой avatars/.
        До 5 МБ текста, до 20 МБ архива и 5000 сотрудников. Сотрудники сопоставляются по email,
        а при его отсутствии — по табельному номеру; учётные записи не создаются.
      </span>
    </div>

    <div class="toolbar">
      <label class="btn btn-sm">
        <AppIcon name="upload" :size="13" /> Загрузить файл
        <input
          type="file"
          accept=".json,.csv,.zip,application/json,text/csv,application/zip"
          style="display: none"
          data-testid="employees-transfer-file"
          @change="onFile"
        >
      </label>
      <button class="btn btn-sm" type="button" @click="insertSample">
        <AppIcon name="file" :size="13" /> Вставить пример
      </button>
      <span v-if="fileName" class="muted" style="font-size: 12px">{{ fileName }}</span>
    </div>

    <div class="transfer-flags">
      <label class="checkbox-row">
        <input v-model="overwritePortalEdits" type="checkbox" @change="resetPlan">
        Разрешить файлу затирать записи, правленные в портале после синхронизации
      </label>
    </div>

    <div class="toolbar">
      <button
        class="btn"
        type="button"
        data-testid="employees-transfer-check"
        :disabled="loading || !hasSource"
        @click="preview"
      >
        <AppIcon name="check" :size="14" /> Проверить
      </button>
      <button
        class="btn btn-primary"
        type="button"
        data-testid="employees-transfer-apply"
        :disabled="loading || !canApply"
        @click="applyPlan"
      >
        <AppIcon name="upload" :size="14" /> Применить
      </button>
      <span v-if="loading" class="muted" style="font-size: 12px">Считаем план…</span>
    </div>

    <p v-if="error" class="transfer-error" role="alert">{{ error }}</p>
    <p v-if="applied" class="transfer-success" role="status">Перенос применён. Сотрудники обновлены.</p>

    <template v-if="plan">
      <div class="chips" style="margin: 12px 0">
        <span v-for="counter in counters" :key="counter.key" class="chip">
          {{ counter.label }}: {{ counter.value }}
        </span>
      </div>

      <p v-for="(message, index) in plan.errors" :key="`e-${index}`" class="transfer-error">{{ message }}</p>
      <p v-for="(message, index) in plan.warnings" :key="`w-${index}`" class="transfer-warning">{{ message }}</p>

      <div v-if="plan.departments?.length || plan.positions?.length" class="transfer-section">
        <div class="transfer-title">Справочники, которых нет в портале</div>
        <ul class="transfer-list">
          <li v-for="item in plan.departments" :key="`d-${item.key}`">
            Подразделение: {{ item.path }}
          </li>
          <li v-for="item in plan.positions" :key="`p-${item.key}`">
            Должность: {{ item.name }}
          </li>
        </ul>
      </div>

      <div class="transfer-section">
        <div class="transfer-title">Сотрудники</div>

        <div class="toolbar" style="margin: 6px 0">
          <label for="employees-transfer-filter" class="muted" style="font-size: 12px">Показать</label>
          <select id="employees-transfer-filter" v-model="filter" class="input" style="width: auto">
            <option value="all">Все</option>
            <option value="changed">С изменениями</option>
            <option value="conflicts">С расхождениями</option>
            <option value="errors">С ошибками</option>
          </select>
          <button
            class="btn btn-sm"
            type="button"
            data-testid="employees-transfer-bulk-current"
            :disabled="applied"
            @click="bulk('current')"
          >
            Оставить всё
          </button>
          <button
            class="btn btn-sm"
            type="button"
            data-testid="employees-transfer-bulk-incoming"
            :disabled="applied"
            @click="bulk('incoming')"
          >
            Взять всё из файла
          </button>
          <span v-if="stats.conflicts" class="muted" style="font-size: 12px">
            Расхождений: {{ stats.conflicts }}, из файла: {{ stats.incoming }}, своё: {{ stats.custom }}
          </span>
        </div>

        <EmptyState v-if="!page.items.length" icon="users" title="Записей нет" />

        <div v-else class="transfer-entries" data-testid="employees-transfer-plan">
          <article v-for="entry in page.items" :key="entry.key" class="transfer-entry">
            <header class="transfer-entry-head">
              <div>
                <strong>{{ entryTitle(entry) }}</strong>
                <small v-if="entrySubtitle(entry)" class="muted">{{ entrySubtitle(entry) }}</small>
              </div>
              <span class="badge" :class="ACTION_BADGES[entry.action] || 'badge-low'">
                {{ ACTION_LABELS[entry.action] || entry.action }}
              </span>
            </header>

            <ul v-if="entry.errors?.length" class="transfer-messages">
              <li v-for="(message, index) in entry.errors" :key="`ee-${index}`" class="transfer-error">
                {{ message }}
              </li>
            </ul>
            <ul v-if="entry.warnings?.length" class="transfer-messages">
              <li v-for="(message, index) in entry.warnings" :key="`ew-${index}`" class="transfer-warning">
                {{ message }}
              </li>
            </ul>

            <table v-if="entry.fields?.length" class="grid transfer-fields">
              <thead>
                <tr>
                  <th style="width: 150px">Поле</th>
                  <th>В портале</th>
                  <th>В файле</th>
                  <th style="width: 240px">Решение</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="field in entry.fields" :key="field.field">
                  <td style="font-weight: 600">{{ field.label }}</td>
                  <td class="muted">{{ formatValue(field.current) }}</td>
                  <td>{{ formatValue(field.incoming) }}</td>
                  <td>
                    <select
                      class="input transfer-choice"
                      :value="choiceOf(entry, field)"
                      :disabled="applied"
                      :aria-label="`${field.label}: решение`"
                      @change="choose(entry, field, $event.target.value)"
                    >
                      <option v-for="choice in field.choices" :key="choice" :value="choice">
                        {{ CHOICE_LABELS[choice] || choice }}
                      </option>
                    </select>
                    <input
                      v-if="choiceOf(entry, field) === 'custom'"
                      class="input transfer-custom"
                      type="text"
                      :value="valueOf(entry, field)"
                      :disabled="applied"
                      :aria-label="`${field.label}: своё значение`"
                      placeholder="Своё значение"
                      @input="chooseValue(entry, field, $event.target.value)"
                    >
                    <small v-if="field.note" class="muted transfer-note">{{ field.note }}</small>
                  </td>
                </tr>
              </tbody>
            </table>
            <p v-else-if="!entry.errors?.length" class="muted transfer-nothing">Без изменений</p>
          </article>
        </div>

        <div v-if="page.rest" class="toolbar" style="margin-top: 10px">
          <button class="btn btn-sm" type="button" @click="showMore">
            Показать ещё ({{ page.rest }})
          </button>
          <span class="muted" style="font-size: 12px">
            Показано {{ page.shown }} из {{ page.total }}
          </span>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.employees-transfer { max-width: 1080px; }
.transfer-export {
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
  flex-wrap: wrap;
}
.transfer-export-buttons { display: flex; gap: 6px; flex-wrap: wrap; }
.transfer-title {
  font-size: 12px;
  color: var(--color-text-muted);
  margin-bottom: 4px;
}
.transfer-flags {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 8px 0;
}
.transfer-section { margin-top: 14px; }
.transfer-error { color: var(--color-danger); font-size: 12.5px; margin: 6px 0; }
.transfer-warning { color: var(--color-warning); font-size: 12.5px; margin: 6px 0; }
.transfer-success { color: var(--color-success); font-size: 12.5px; margin: 6px 0; }
.transfer-list { margin: 0; padding-left: 18px; font-size: 12.5px; }
.transfer-messages { margin: 4px 0; padding-left: 18px; }
.transfer-messages li { margin: 2px 0; }
.transfer-entries { display: flex; flex-direction: column; gap: 8px; }
.transfer-entry {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  padding: 8px 10px;
}
.transfer-entry-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
}
.transfer-entry-head small { display: block; font-size: 11.5px; }
.transfer-fields { margin-top: 6px; font-size: 12.5px; }
.transfer-choice { width: 100%; padding: 4px 6px; font-size: 12.5px; }
.transfer-custom { width: 100%; margin-top: 4px; padding: 4px 6px; font-size: 12.5px; }
.transfer-note { display: block; margin-top: 3px; font-size: 11px; }
.transfer-nothing { margin: 4px 0 0; font-size: 12px; }
.checkbox-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-text);
}
</style>
