<script setup>
/**
 * Форма настроек уведомлений: события, тихие часы, порог напоминаний.
 *
 * Общая форма для двух мест — модального окна колокольчика и вкладки
 * «Уведомления» в настройках: загрузка, проверка и сохранение собраны
 * здесь, повторять их в местах использования не нужно.
 *
 * Проп settings — уже загруженные настройки (ответ GET /notifications/settings).
 * Если проп не задан, форма загружает их сама. Событие saved — настройки
 * сохранены; в нём передаются новые значения.
 */
import { onMounted, ref } from 'vue'

import { repo } from '../../repositories'

const props = defineProps({
  /** Готовые настройки: {types, quietHours, reminderDays, catalogue}. */
  settings: { type: Object, default: null },
})
const emit = defineEmits(['saved'])

/** Значения по умолчанию — как на сервере. */
const DEFAULT_QUIET_HOURS = { enabled: false, from: '22:00', to: '08:00' }
const DEFAULT_REMINDER_DAYS = 3
const REMINDER_DAYS_MIN = 1
const REMINDER_DAYS_MAX = 14
/** Время в формате HH:MM (24 часа). */
const TIME_RE = /^(?:[01]\d|2[0-3]):[0-5]\d$/

const catalogue = ref([])
const types = ref({})
const quietHours = ref({ ...DEFAULT_QUIET_HOURS })
const reminderDays = ref(DEFAULT_REMINDER_DAYS)
const loading = ref(false)
const saving = ref(false)
const saved = ref(false)
const error = ref('')

let savedTimer = null

/** Разложить ответ сервера по полям формы. */
function apply(payload) {
  catalogue.value = payload?.catalogue || []
  types.value = { ...(payload?.types || {}) }
  quietHours.value = { ...DEFAULT_QUIET_HOURS, ...(payload?.quietHours || {}) }
  const days = Number(payload?.reminderDays)
  reminderDays.value = Number.isFinite(days) && days > 0 ? days : DEFAULT_REMINDER_DAYS
}

/** Загрузка настроек (если их не передали пропом). */
async function load() {
  loading.value = true
  error.value = ''
  try {
    apply(await repo.notificationSettings())
  } catch (err) {
    error.value = err?.payload?.message || 'Не удалось загрузить настройки уведомлений'
  } finally {
    loading.value = false
  }
}

/** Проверка полей — те же правила, что на сервере. */
function validate() {
  if (!TIME_RE.test(quietHours.value.from || '')) {
    return 'Время начала тихих часов должно быть в формате HH:MM (24 часа)'
  }
  if (!TIME_RE.test(quietHours.value.to || '')) {
    return 'Время окончания тихих часов должно быть в формате HH:MM (24 часа)'
  }
  if (quietHours.value.from === quietHours.value.to) {
    return 'Начало и конец тихих часов не должны совпадать'
  }
  const days = Number(reminderDays.value)
  if (!Number.isInteger(days) || days < REMINDER_DAYS_MIN || days > REMINDER_DAYS_MAX) {
    return `Порог напоминаний должен быть от ${REMINDER_DAYS_MIN} до ${REMINDER_DAYS_MAX} дней`
  }
  return ''
}

async function save() {
  const message = validate()
  if (message) {
    error.value = message
    return
  }
  saving.value = true
  error.value = ''
  const payload = {
    types: { ...types.value },
    quietHours: { ...quietHours.value },
    reminderDays: Number(reminderDays.value),
  }
  try {
    await repo.updateNotificationSettings(payload)
    saved.value = true
    clearTimeout(savedTimer)
    savedTimer = setTimeout(() => { saved.value = false }, 2000)
    emit('saved', payload)
  } catch (err) {
    error.value = err?.payload?.message || 'Не удалось сохранить настройки уведомлений'
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  if (props.settings) apply(props.settings)
  else load()
})
</script>

<template>
  <div class="notif-settings">
    <div v-if="loading" class="notif-settings-hint">Загружаем настройки уведомлений…</div>

    <template v-else>
      <section class="notif-settings-group">
        <h4 class="notif-settings-title">События</h4>
        <label v-for="item in catalogue" :key="item.type" class="notif-settings-check">
          <input v-model="types[item.type]" type="checkbox">
          <span>{{ item.label }}</span>
        </label>
        <p v-if="!catalogue.length" class="notif-settings-hint">
          Сервер не вернул список типов уведомлений.
        </p>
      </section>

      <section class="notif-settings-group">
        <h4 class="notif-settings-title">Тихие часы</h4>
        <label class="notif-settings-check">
          <input v-model="quietHours.enabled" type="checkbox">
          <span>Не показывать уведомления в тихие часы</span>
        </label>
        <div class="notif-settings-times">
          <label class="notif-settings-time">
            <span>с</span>
            <input v-model="quietHours.from" type="time" :disabled="!quietHours.enabled">
          </label>
          <label class="notif-settings-time">
            <span>до</span>
            <input v-model="quietHours.to" type="time" :disabled="!quietHours.enabled">
          </label>
        </div>
        <p class="notif-settings-hint">
          В тихие часы счётчик непрочитанных скрыт, всплывающие подсказки не показываются.
          Уведомления приходят в ленту как обычно — ничего не теряется.
        </p>
      </section>

      <section class="notif-settings-group">
        <h4 class="notif-settings-title">Напоминания о днях рождения</h4>
        <label class="notif-settings-time">
          <span>напомнить за</span>
          <input
            v-model.number="reminderDays"
            type="number"
            :min="REMINDER_DAYS_MIN"
            :max="REMINDER_DAYS_MAX"
            step="1"
          >
          <span>дней</span>
        </label>
        <p class="notif-settings-hint">
          Напомним о днях рождения коллег за выбранный срок. Диапазон — от 1 до 14 дней.
        </p>
      </section>

      <div class="notif-settings-actions">
        <button class="btn btn-primary btn-sm" type="button" :disabled="saving" @click="save">
          {{ saving ? 'Сохранение…' : 'Сохранить' }}
        </button>
        <span v-if="saved" class="notif-settings-saved">Сохранено</span>
      </div>

      <p v-if="error" class="notif-settings-error">{{ error }}</p>
    </template>
  </div>
</template>

<style scoped>
.notif-settings { display: flex; flex-direction: column; gap: 16px; }
.notif-settings-group {
  display: flex; flex-direction: column; gap: 7px;
  padding-bottom: 12px; border-bottom: 1px solid var(--color-border);
}
.notif-settings-group:last-of-type { border-bottom: none; padding-bottom: 0; }
.notif-settings-title {
  margin: 0; font-size: 11px; text-transform: uppercase; letter-spacing: 0.03em;
  color: var(--color-text-muted); font-weight: 700;
}
.notif-settings-check {
  display: flex; align-items: center; gap: 8px;
  font-size: 13px; cursor: pointer;
}
.notif-settings-check input { accent-color: var(--color-primary); }
.notif-settings-times { display: flex; gap: 14px; flex-wrap: wrap; padding-left: 24px; }
.notif-settings-time {
  display: inline-flex; align-items: center; gap: 6px; font-size: 13px;
}
.notif-settings-time input {
  border: 1px solid var(--color-border); border-radius: var(--radius-sm);
  padding: 5px 8px; font-size: 13px; font-family: inherit;
  background: var(--color-surface); color: var(--color-text);
}
.notif-settings-hint { font-size: 11.5px; color: var(--color-text-muted); line-height: 1.5; margin: 2px 0 0; }
.notif-settings-actions { display: flex; align-items: center; gap: 10px; }
.notif-settings-saved { color: var(--color-success); font-weight: 600; font-size: 12.5px; }
.notif-settings-error { color: var(--color-danger); font-size: 12.5px; margin: 0; }
</style>
