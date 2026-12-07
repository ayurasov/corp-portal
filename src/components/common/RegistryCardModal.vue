<script setup>
/**
 * Карточка записи реестра и её правка — общее окно для корпоративных реестров
 * (контрагенты, ПО, инфраструктура, СМИ, демо-стенды).
 *
 * Описание полей передаётся массивом fields:
 *   { key, label, type, required?, options?, placeholder?, viewOnly?, format? }
 * type: text | textarea | number | date | email | tel | link | links | select
 *
 * Режимы окна: просмотр карточки (по умолчанию), правка существующей записи,
 * создание новой. Право на правку — registries.manage (проп canManage).
 * Сохранение уходит в репозиторий; ошибка от сервера ({error, message})
 * показывается внутри окна.
 */
import { computed, ref, watch } from 'vue'

import AppIcon from './AppIcon.vue'
import ModalBase from './ModalBase.vue'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'
import { formatDate, formatInteger } from '../../utils/formatters'

/** Реестр → методы репозитория для создания и правки записи. */
const SAVE_METHODS = {
  counterparty: { create: 'createCounterparty', update: 'updateCounterparty' },
  software: { create: 'createSoftware', update: 'updateSoftware' },
  infrastructure: { create: 'createInfrastructure', update: 'updateInfrastructure' },
  media: { create: 'createMedia', update: 'updateMedia' },
  stand: { create: 'createStand', update: 'updateStand' },
}

const props = defineProps({
  /** Реестр: counterparty | software | infrastructure | media | stand */
  entity: { type: String, required: true },
  /** Описание полей записи (см. шапку файла). */
  fields: { type: Array, required: true },
  /** Запись реестра; null — создаётся новая. */
  values: { type: Object, default: null },
  /** Режим при открытии: view | edit | create. Пусто — по наличию записи. */
  initialMode: { type: String, default: '' },
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  /** Есть ли право на правку (registries.manage). */
  canManage: { type: Boolean, default: false },
  createMessage: { type: String, default: 'Запись добавлена' },
  updateMessage: { type: String, default: 'Запись обновлена' },
})
const emit = defineEmits(['close', 'saved', 'delete'])

const toast = useToastStore()
const mode = ref(props.initialMode || (props.values ? 'view' : 'create'))
const saving = ref(false)
const error = ref('')
const form = ref({})

const editableFields = computed(() => props.fields.filter((field) => !field.viewOnly))

/** Значение поля из записи — приведённое к виду карточки. */
function displayValue(field) {
  const raw = props.values ? props.values[field.key] : null
  if (raw === null || raw === undefined || raw === '') return '—'
  if (field.format) return field.format(raw)
  if (field.type === 'date') return formatDate(raw)
  if (field.type === 'number') return formatInteger(raw)
  if (Array.isArray(raw)) return raw.join(', ')
  return String(raw)
}

/** Список ссылок поля: строка со ссылками через запятую или готовый массив. */
function linkList(field) {
  const raw = props.values ? props.values[field.key] : null
  if (!raw) return []
  const items = Array.isArray(raw) ? raw : String(raw).split(',')
  return items.map((link) => String(link).trim()).filter(Boolean)
}

/** Телефон в адресной строке: только цифры и знак плюса. */
function telHref(value) {
  return String(value).replace(/[^\d+]/g, '')
}

/** Дата для поля type="date": из ISO-момента берётся только дата. */
function dateInputValue(value) {
  if (!value) return ''
  const match = String(value).match(/^(\d{4}-\d{2}-\d{2})/)
  return match ? match[1] : ''
}

/** Тип элемента формы по типу поля. */
function inputType(field) {
  if (field.type === 'number') return 'number'
  if (field.type === 'date') return 'date'
  if (field.type === 'email') return 'email'
  if (field.type === 'tel') return 'tel'
  if (field.type === 'link') return 'url'
  return 'text'
}

/** Идентификатор поля — чтобы подпись кликала по нужному полю. */
function fieldId(field) {
  return `reg-${props.entity}-${field.key}`
}

/** Список ссылок приводится к строке через запятую — так поле приходит из импортёра. */
function normalizeLinks(value) {
  return String(value || '')
    .split(',')
    .map((link) => link.trim())
    .filter(Boolean)
    .join(', ')
}

/** Форма заполняется значениями записи (или пустая — при создании). */
function fillForm() {
  const next = {}
  for (const field of editableFields.value) {
    const raw = props.values ? props.values[field.key] : ''
    next[field.key] = field.type === 'links'
      ? normalizeLinks(raw)
      : (field.type === 'date' ? dateInputValue(raw) : (raw ?? ''))
  }
  form.value = next
}

watch(() => props.values, () => {
  mode.value = props.initialMode || (props.values ? 'view' : 'create')
  error.value = ''
  fillForm()
}, { immediate: true })

/** Копирование значения в буфер обмена (с запасным путём без Clipboard API). */
async function copyValue(value, label) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(String(value))
    } else {
      const area = document.createElement('textarea')
      area.value = String(value)
      document.body.appendChild(area)
      area.select()
      document.execCommand('copy')
      document.body.removeChild(area)
    }
    toast.push(`${label} скопирован`)
  } catch {
    toast.push('Не удалось скопировать', 'error')
  }
}

async function save() {
  const methods = SAVE_METHODS[props.entity]
  if (!methods) return
  saving.value = true
  error.value = ''
  try {
    const payload = {}
    for (const field of editableFields.value) {
      payload[field.key] = field.type === 'links'
        ? normalizeLinks(form.value[field.key])
        : form.value[field.key]
    }
    if (props.values && props.values.id) await repo[methods.update](props.values.id, payload)
    else await repo[methods.create](payload)
    toast.push(props.values ? props.updateMessage : props.createMessage)
    emit('saved')
    emit('close')
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось сохранить'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <ModalBase :title="title" :subtitle="subtitle" wide @close="emit('close')">
    <form v-if="mode !== 'view'" @submit.prevent="save">
      <div class="registry-form-grid">
        <div v-for="field in editableFields" :key="field.key" class="field">
          <label :for="fieldId(field)">{{ field.label }}</label>
          <select
            v-if="field.type === 'select'"
            :id="fieldId(field)"
            v-model="form[field.key]"
            class="select"
          >
            <option v-for="option in field.options || []" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
          <textarea
            v-else-if="field.type === 'textarea'"
            :id="fieldId(field)"
            v-model="form[field.key]"
            class="input"
            rows="3"
            style="resize: vertical"
          />
          <input
            v-else
            :id="fieldId(field)"
            v-model="form[field.key]"
            class="input"
            :type="inputType(field)"
            :required="field.required"
            :placeholder="field.placeholder || ''"
          >
        </div>
      </div>
      <p v-if="error" class="login-error">{{ error }}</p>
    </form>

    <dl v-else class="registry-card">
      <template v-for="field in fields" :key="field.key">
        <dt>{{ field.label }}</dt>
        <dd>
          <template v-if="field.type === 'email' && displayValue(field) !== '—'">
            <a :href="`mailto:${displayValue(field)}`" class="registry-link">{{ displayValue(field) }}</a>
            <button
              class="btn btn-ghost btn-icon btn-sm"
              type="button"
              :aria-label="`Скопировать ${field.label.toLowerCase()}`"
              :title="`Скопировать ${field.label.toLowerCase()}`"
              @click="copyValue(displayValue(field), field.label)"
            >
              <AppIcon name="copy" :size="12" />
            </button>
          </template>
          <template v-else-if="field.type === 'tel' && displayValue(field) !== '—'">
            <a :href="`tel:${telHref(displayValue(field))}`" class="registry-link">{{ displayValue(field) }}</a>
            <button
              class="btn btn-ghost btn-icon btn-sm"
              type="button"
              :aria-label="`Скопировать ${field.label.toLowerCase()}`"
              :title="`Скопировать ${field.label.toLowerCase()}`"
              @click="copyValue(displayValue(field), field.label)"
            >
              <AppIcon name="copy" :size="12" />
            </button>
          </template>
          <template v-else-if="field.type === 'links'">
            <a
              v-for="(link, index) in linkList(field)"
              :key="index"
              :href="link"
              class="registry-link"
              target="_blank"
              rel="noopener noreferrer"
            >
              {{ link }} <AppIcon name="external" :size="12" />
            </a>
          </template>
          <template v-else-if="field.type === 'link' && displayValue(field) !== '—'">
            <a :href="displayValue(field)" class="registry-link" target="_blank" rel="noopener noreferrer">
              {{ displayValue(field) }} <AppIcon name="external" :size="12" />
            </a>
          </template>
          <template v-else>{{ displayValue(field) }}</template>
        </dd>
      </template>
    </dl>

    <template #footer>
      <button class="btn" type="button" @click="emit('close')">{{ mode === 'view' ? 'Закрыть' : 'Отмена' }}</button>
      <button v-if="mode === 'view' && canManage" class="btn" type="button" @click="mode = 'edit'">
        <AppIcon name="edit" :size="13" /> Изменить
      </button>
      <button v-if="mode === 'view' && canManage" class="btn btn-danger" type="button" @click="emit('delete')">
        <AppIcon name="trash" :size="13" /> Удалить
      </button>
      <button v-if="mode !== 'view'" class="btn btn-primary" type="button" :disabled="saving" @click="save">
        <AppIcon v-if="!saving" name="check" :size="14" />
        {{ saving ? 'Сохранение…' : 'Сохранить' }}
      </button>
    </template>
  </ModalBase>
</template>

<style scoped>
/* Форма правки: поля в две колонки на широком экране */
.registry-form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 0 14px;
}
/* Карточка записи: подпись слева, значение справа */
.registry-card {
  display: grid;
  grid-template-columns: minmax(140px, 220px) 1fr;
  gap: 6px 16px;
  margin: 0;
  font-size: 13.5px;
}
.registry-card dt {
  color: var(--color-text-muted);
  font-size: 12px;
}
.registry-card dd {
  margin: 0;
  word-break: break-word;
  white-space: pre-wrap;
}
.registry-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--color-primary-dark);
  margin-right: 8px;
}
@media (max-width: 640px) {
  .registry-card { grid-template-columns: 1fr; gap: 2px; }
  .registry-card dd { margin-bottom: 8px; }
}
</style>
