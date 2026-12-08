<script setup>
/**
 * Перенос структуры компании между окружениями (релиз 1.8.0, порция 5а).
 *
 * Файл `podelu.org-structure` выгружают на одном стенде и загружают на другом:
 * подразделения сопоставляются по пути от корня, сотрудники — по табельному
 * номеру, email и логину. Разбирает файл сервер: сюда приходит готовый план.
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
  ACTION_BADGES, ACTION_LABELS, SAMPLE_TRANSFER, changeTexts, filterDepartments,
  periodText, readTransferFile, transferCounters,
} from '../../utils/structureTransfer'

const emit = defineEmits(['applied'])
const toast = useToastStore()

const text = ref('')
const fileName = ref('')
const skipMissingEmployees = ref(false)
const replaceLeads = ref(false)
const applySettings = ref(false)
const plan = ref(null)
const applied = ref(false)
const loading = ref(false)
const error = ref('')
const filter = ref('all')

const exportUrl = computed(() => repo.structureTransferExportUrl())
const counters = computed(() => transferCounters(plan.value))
const departments = computed(() => filterDepartments(plan.value?.departments, filter.value))
const canApply = computed(() => !!plan.value?.canApply && !applied.value)

/** Настройка глубины: что в файле и что в портале. */
const settingsText = computed(() => {
  const settings = plan.value?.settings
  if (!settings || settings.orgMaxDepth == null) return ''
  const parts = [`глубина в файле — ${settings.orgMaxDepth}`]
  if (settings.portal != null) parts.push(`в портале — ${settings.portal}`)
  parts.push(settings.changed ? 'будет применена' : 'не применяется')
  return parts.join(', ')
})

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
  text.value = SAMPLE_TRANSFER
  fileName.value = ''
  resetPlan()
}

async function onFile(event) {
  const input = event.target
  const file = input?.files?.[0]
  if (!file) return
  try {
    text.value = await readTransferFile(file)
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
    const data = await repo.importStructureTransfer({
      content: text.value,
      skipMissingEmployees: skipMissingEmployees.value,
      replaceLeads: replaceLeads.value,
      applySettings: applySettings.value,
      apply,
    })
    plan.value = data
    applied.value = !!data?.applied
    if (applied.value) {
      toast.push('Перенос применён. Структура обновлена.')
      emit('applied')
    }
  } catch (e) {
    // 409: сервер вернул план с ошибками и ничего не применил
    if (e?.payload?.departments) {
      plan.value = e.payload
      applied.value = false
      error.value = e.payload.message || 'Исправьте ошибки в файле'
    } else {
      error.value = e?.payload?.message || e?.message || 'Не удалось выполнить перенос'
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
  <div class="card card-pad structure-transfer">
    <div class="transfer-export">
      <div>
        <div class="transfer-title">Выгрузка</div>
        <div class="muted" style="font-size: 12px">
          Файл со структурой: подразделения по пути от корня, назначения руководителей,
          функциональные линии, замещения и настройка глубины. Сотрудники в файл не попадают —
          только ссылки на них (табельный номер, email, логин).
        </div>
      </div>
      <a class="btn btn-primary" :href="exportUrl" download data-testid="transfer-export">
        <AppIcon name="download" :size="14" /> Выгрузить файл
      </a>
    </div>

    <div class="field" style="margin-top: 16px">
      <label for="structure-transfer-text">Загрузка: вставьте текст файла или выберите файл</label>
      <textarea
        id="structure-transfer-text"
        v-model="text"
        class="input"
        rows="8"
        placeholder='{"format": "podelu.org-structure", "version": 1, "departments": [ … ]}'
        @input="onTextInput"
      ></textarea>
      <span class="muted" style="font-size: 11px">
        Формат — JSON «podelu.org-structure» версии 1, до 5 МБ и 5000 подразделений.
        Подразделения сопоставляются по пути от корня: переименованный отдел выглядит как новый,
        старый остаётся на месте. Отсутствующие в файле подразделения не удаляются.
      </span>
    </div>

    <div class="toolbar">
      <label class="btn btn-sm">
        <AppIcon name="upload" :size="13" /> Загрузить файл
        <input type="file" accept=".json,application/json" style="display: none" @change="onFile">
      </label>
      <button class="btn btn-sm" type="button" @click="insertSample">
        <AppIcon name="file" :size="13" /> Вставить пример
      </button>
      <span v-if="fileName" class="muted" style="font-size: 12px">{{ fileName }}</span>
    </div>

    <div class="transfer-flags">
      <label class="checkbox-row">
        <input v-model="skipMissingEmployees" type="checkbox" @change="resetPlan">
        Пропускать назначения, если сотрудник не найден
      </label>
      <label class="checkbox-row">
        <input v-model="replaceLeads" type="checkbox" @change="resetPlan">
        Снимать руководителей, которых нет в файле
      </label>
      <label class="checkbox-row">
        <input v-model="applySettings" type="checkbox" @change="resetPlan">
        Применить настройку глубины из файла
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

    <p v-if="error" class="transfer-error" role="alert">{{ error }}</p>
    <p v-if="applied" class="transfer-success" role="status">Перенос применён. Структура обновлена.</p>

    <template v-if="plan">
      <div class="chips" style="margin: 12px 0">
        <span v-for="counter in counters" :key="counter.key" class="chip">
          {{ counter.label }}: {{ counter.value }}
        </span>
      </div>

      <p v-for="(message, index) in plan.errors" :key="`e-${index}`" class="transfer-error">{{ message }}</p>
      <p v-for="(message, index) in plan.warnings" :key="`w-${index}`" class="transfer-warning">{{ message }}</p>
      <p v-if="settingsText" class="muted" style="font-size: 12px">Настройки: {{ settingsText }}</p>

      <div class="transfer-section">
        <div class="transfer-title">Подразделения</div>
        <div class="toolbar" style="margin: 6px 0">
          <label for="structure-transfer-filter" class="muted" style="font-size: 12px">Показать</label>
          <select id="structure-transfer-filter" v-model="filter" class="input" style="width: auto">
            <option value="all">Все</option>
            <option value="changed">С изменениями</option>
            <option value="create">Новые</option>
          </select>
        </div>
        <EmptyState v-if="!departments.length" icon="building" title="Подразделений нет" />
        <table v-else class="grid">
          <thead>
            <tr>
              <th>Путь</th>
              <th style="width: 140px">Действие</th>
              <th>Что изменится</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in departments" :key="row.path">
              <td style="font-weight: 600">{{ row.path }}</td>
              <td>
                <span class="badge" :class="ACTION_BADGES[row.action] || 'badge-low'">
                  {{ ACTION_LABELS[row.action] || row.action }}
                </span>
              </td>
              <td>
                <ul v-if="changeTexts(row.changes).length" class="transfer-changes">
                  <li v-for="(text, index) in changeTexts(row.changes)" :key="index">{{ text }}</li>
                </ul>
                <span v-else class="muted">без изменений</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="plan.leads?.length" class="transfer-section">
        <div class="transfer-title">Руководители</div>
        <table class="grid">
          <thead>
            <tr>
              <th>Подразделение</th>
              <th>Сотрудник</th>
              <th style="width: 140px">Действие</th>
              <th style="width: 110px">Основной</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, index) in plan.leads" :key="`${row.path}-${row.employeeId}-${index}`">
              <td>{{ row.path }}</td>
              <td>{{ row.employeeName }}</td>
              <td>
                <span class="badge" :class="ACTION_BADGES[row.action] || 'badge-low'">
                  {{ ACTION_LABELS[row.action] || row.action }}
                </span>
              </td>
              <td>{{ row.isPrimary ? 'да' : 'нет' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div v-if="plan.lines?.length" class="transfer-section">
        <div class="transfer-title">Функциональные линии</div>
        <ul class="transfer-list">
          <li v-for="(row, index) in plan.lines" :key="index">
            {{ row.employeeName }} → {{ row.managerName }}
            <span class="muted">{{ periodText(row.startsAt, row.endsAt) }}</span>
            <span v-if="row.comment" class="tag">{{ row.comment }}</span>
          </li>
        </ul>
      </div>

      <div v-if="plan.acting?.length" class="transfer-section">
        <div class="transfer-title">Замещения</div>
        <ul class="transfer-list">
          <li v-for="(row, index) in plan.acting" :key="index">
            {{ row.actingName }} замещает {{ row.forName }}
            <span class="muted">{{ periodText(row.startsAt, row.endsAt) }}</span>
            <span v-if="row.comment" class="tag">{{ row.comment }}</span>
          </li>
        </ul>
      </div>

      <div v-if="plan.missingInFile?.length" class="transfer-section">
        <div class="transfer-title">Останется в портале вне файла</div>
        <ul class="transfer-list">
          <li v-for="path in plan.missingInFile" :key="path">{{ path }}</li>
        </ul>
      </div>
    </template>
  </div>
</template>

<style scoped>
.structure-transfer { max-width: 980px; }
.transfer-export {
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
}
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
.transfer-changes { margin: 0; padding-left: 16px; font-size: 12px; }
.transfer-list { margin: 0; padding-left: 18px; font-size: 12.5px; }
.checkbox-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-text);
}
</style>
