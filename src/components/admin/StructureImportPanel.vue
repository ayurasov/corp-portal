<script setup>
/**
 * Импорт структуры компании из CSV: план → применение (релиз 1.8.0, порция 3).
 *
 * Файл разбирает сервер: сюда приходит готовый план со счётчиками, списком
 * новых подразделений и строками. Применение — одной транзакцией: если в плане
 * есть ошибки, сервер отвечает 409 и не меняет ничего, поэтому мы показываем
 * тот же план с ошибками и оставляем кнопку «Применить» заблокированной.
 */
import { computed, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'
import {
  ACTION_BADGES, ACTION_LABELS, SAMPLE_CSV, changeText, filterPlanRows,
  planCounters, planErrors, readCsvFile,
} from '../../utils/structureImport'

const emit = defineEmits(['applied'])
const toast = useToastStore()

const text = ref('')
const fileName = ref('')
const createMissing = ref(false)
const plan = ref(null)
const applied = ref(false)
const loading = ref(false)
const error = ref('')
const filter = ref('all')

const counters = computed(() => planCounters(plan.value))
const rows = computed(() => filterPlanRows(plan.value?.rows, filter.value))
const planMessages = computed(() => planErrors(plan.value))
const canApply = computed(() => !!plan.value?.canApply && !applied.value)

/** Сбросить план: текст или флаг изменились — прежний план больше не актуален. */
function resetPlan() {
  plan.value = null
  applied.value = false
  error.value = ''
}

function onTextInput() {
  if (plan.value || applied.value || error.value) resetPlan()
}

function insertSample() {
  text.value = SAMPLE_CSV
  fileName.value = ''
  resetPlan()
}

async function onFile(event) {
  const input = event.target
  const file = input?.files?.[0]
  if (!file) return
  try {
    text.value = await readCsvFile(file)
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

/** Один запрос к серверу: план (`apply=false`) или применение (`apply=true`). */
async function request(apply) {
  if (!text.value.trim() || loading.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await repo.importStructure({
      content: text.value,
      createMissing: createMissing.value,
      apply,
    })
    plan.value = data
    applied.value = !!data?.applied
    if (applied.value) {
      toast.push('Изменения применены. Структура обновлена.')
      emit('applied')
    }
  } catch (e) {
    // 409: сервер вернул план с ошибками и ничего не применил
    if (e?.payload?.rows) {
      plan.value = e.payload
      applied.value = false
      error.value = e.payload.message || 'Исправьте ошибки в файле'
    } else {
      error.value = e?.payload?.message || e?.message || 'Не удалось выполнить импорт'
    }
    toast.push(error.value, 'error')
  } finally {
    loading.value = false
  }
}

const preview = () => request(false)
const applyPlan = () => request(true)
</script>

<template>
  <div class="card card-pad structure-import">
    <div class="field">
      <label for="structure-import-text">Файл CSV: вставьте текст или загрузите файл</label>
      <textarea
        id="structure-import-text"
        v-model="text"
        class="input"
        rows="8"
        placeholder="email;ФИО;Подразделение;Должность;Руководитель;Руководит"
        @input="onTextInput"
      ></textarea>
      <span class="muted" style="font-size: 11px">
        Столбцы: табельный номер, email или логин сотрудника; подразделение (путь от корня через
        «/», «&gt;» или «\»); должность; руководитель (email); признак «руководит».
        Разделитель — «;» или «,», кодировка UTF-8, до 5 МБ и 5000 строк.
        Подразделения и должности, которых нет в системе, будут созданы; существующие не
        переименовываются и не переподчиняются.
      </span>
    </div>

    <div class="toolbar">
      <label class="btn btn-sm">
        <AppIcon name="upload" :size="13" /> Загрузить файл
        <input type="file" accept=".csv,text/csv" style="display: none" @change="onFile">
      </label>
      <button class="btn btn-sm" type="button" @click="insertSample">
        <AppIcon name="file" :size="13" /> Вставить пример
      </button>
      <span v-if="fileName" class="muted" style="font-size: 12px">{{ fileName }}</span>
      <label class="checkbox-row" style="margin-left: auto">
        <input v-model="createMissing" type="checkbox" @change="resetPlan">
        Создавать сотрудников, которых нет в системе
      </label>
    </div>

    <div class="toolbar">
      <button class="btn" type="button" :disabled="loading || !text.trim()" @click="preview">
        <AppIcon name="check" :size="14" /> Проверить
      </button>
      <button class="btn btn-primary" type="button" :disabled="loading || !canApply" @click="applyPlan">
        <AppIcon name="upload" :size="14" /> Применить
      </button>
      <span v-if="loading" class="muted" style="font-size: 12px">Считаем план…</span>
    </div>

    <p v-if="error" class="import-error" role="alert">{{ error }}</p>
    <p v-if="applied" class="import-success" role="status">Изменения применены. Структура обновлена.</p>

    <template v-if="plan">
      <div class="chips" style="margin: 12px 0">
        <span v-for="counter in counters" :key="counter.key" class="chip">
          {{ counter.label }}: {{ counter.value }}
        </span>
      </div>

      <p v-for="(message, index) in planMessages" :key="index" class="import-error">{{ message }}</p>
      <p v-if="plan.cycles?.length" class="import-error">Цикл подчинения: {{ plan.cycles.join(', ') }}</p>

      <div v-if="plan.departments?.length" class="import-new">
        <div class="import-new-title">Новые подразделения</div>
        <ul>
          <li v-for="department in plan.departments" :key="department.path">
            {{ department.path }} <span class="tag">{{ department.kind }}</span>
          </li>
        </ul>
      </div>

      <div v-if="plan.positions?.length" class="import-new">
        <div class="import-new-title">Новые должности</div>
        <div class="chips">
          <span v-for="position in plan.positions" :key="position.name" class="tag">{{ position.name }}</span>
        </div>
      </div>

      <div class="toolbar" style="margin-top: 12px">
        <label for="structure-import-filter" class="muted" style="font-size: 12px">Строки</label>
        <select id="structure-import-filter" v-model="filter" class="input" style="width: auto">
          <option value="all">Все</option>
          <option value="changed">С изменениями</option>
          <option value="errors">С ошибками</option>
        </select>
      </div>

      <EmptyState v-if="!rows.length" icon="file" title="Строк нет" />
      <table v-else class="grid">
        <thead>
          <tr>
            <th style="width: 60px">Стр.</th>
            <th>Сотрудник</th>
            <th>Подразделение</th>
            <th>Руководитель</th>
            <th>Что изменится</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.line">
            <td class="muted">{{ row.line }}</td>
            <td>
              <span class="badge" :class="ACTION_BADGES[row.action] || 'badge-low'">
                {{ ACTION_LABELS[row.action] || row.action }}
              </span>
              <div style="font-weight: 600">{{ row.name || row.email || row.login || row.externalId || '—' }}</div>
              <div v-if="row.email" class="muted" style="font-size: 12px">{{ row.email }}</div>
            </td>
            <td>{{ row.department || '—' }}</td>
            <td>
              {{ row.manager || '—' }}
              <span v-if="row.managerExplicit" class="tag">явный</span>
            </td>
            <td>
              <ul v-if="row.errors?.length" class="import-errors">
                <li v-for="(message, index) in row.errors" :key="index">{{ message }}</li>
              </ul>
              <ul v-else-if="row.changes?.length" class="import-changes">
                <li v-for="(change, index) in row.changes" :key="index">{{ changeText(change) }}</li>
              </ul>
              <span v-else class="muted">без изменений</span>
            </td>
          </tr>
        </tbody>
      </table>
    </template>
  </div>
</template>

<style scoped>
.structure-import { max-width: 980px; }
.import-error { color: var(--color-danger); font-size: 12.5px; margin: 8px 0; }
.import-success { color: var(--color-success); font-size: 12.5px; margin: 8px 0; }
.import-new { margin: 10px 0; }
.import-new-title { font-size: 12px; color: var(--color-text-muted); margin-bottom: 4px; }
.import-new ul { margin: 0; padding-left: 18px; font-size: 12.5px; }
.import-errors, .import-changes { margin: 0; padding-left: 16px; font-size: 12px; }
.import-errors { color: var(--color-danger); }
</style>
