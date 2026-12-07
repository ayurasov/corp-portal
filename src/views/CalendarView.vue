<script setup>
/** Корпоративный календарь: месяц-сетка, события, повторы и дни рождения. */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import ModalBase from '../components/common/ModalBase.vue'
import SkeletonLines from '../components/common/SkeletonLines.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'
import { useUiStore } from '../stores/uiStore'

const auth = useAuthStore()
const toast = useToastStore()
const ui = useUiStore()

const cursor = ref(new Date())
const events = ref([])
const birthdays = ref([])
const addOpen = ref(false)
const deleteTarget = ref(null)
const editTarget = ref(null)
const editForm = ref(emptyForm())
const saving = ref(false)
const loading = ref(true)
const form = ref({})

const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
  'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']

/** Варианты правила повтора в формах события. */
const RECURRENCE_OPTIONS = [
  { value: 'none', label: 'Не повторять' },
  { value: 'daily', label: 'Каждый день' },
  { value: 'weekly', label: 'Каждую неделю' },
  { value: 'monthly', label: 'Каждый месяц' },
]

/** Как правило повтора читается в карточке события. */
const RECURRENCE_LABELS = {
  none: 'не повторять',
  daily: 'ежедневно',
  weekly: 'еженедельно',
  monthly: 'ежемесячно',
}

const monthLabel = computed(() => `${MONTHS[cursor.value.getMonth()]} ${cursor.value.getFullYear()}`)
const monthParam = computed(() => {
  const d = cursor.value
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
})

async function load() {
  loading.value = true
  try {
    const data = await repo.calendarEvents(monthParam.value)
    events.value = data.events
    birthdays.value = data.birthdays
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось загрузить календарь', 'error')
  } finally {
    loading.value = false
  }
}
onMounted(load)
watch(monthParam, load)

function shift(delta) {
  cursor.value = new Date(cursor.value.getFullYear(), cursor.value.getMonth() + delta, 1)
}

/** Пустая форма события — общая для создания и правки. */
function emptyForm() {
  return {
    title: '', description: '', startsOn: '', endsOn: '', kind: 'event',
    recurrence: 'none', recurrenceUntil: '',
  }
}

/** Дата ISO в русском виде: 31.12.2026 */
function formatDateRu(iso) {
  if (!iso) return ''
  const [year, month, day] = String(iso).split('-')
  return `${day}.${month}.${year}`
}

const days = computed(() => {
  const first = new Date(cursor.value.getFullYear(), cursor.value.getMonth(), 1)
  const startOffset = (first.getDay() + 6) % 7 // Пн = 0
  const cells = []
  const today = new Date()
  for (let i = 0; i < 42; i++) {
    const d = new Date(first)
    d.setDate(1 - startOffset + i)
    const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
    cells.push({
      date: d,
      iso,
      inMonth: d.getMonth() === cursor.value.getMonth(),
      isToday: d.toDateString() === today.toDateString(),
      events: events.value.filter((e) => iso >= e.startsOn && iso <= (e.endsOn || e.startsOn)),
      birthdays: birthdays.value.filter((b) => b.date === iso),
    })
  }
  return cells.slice(0, Math.ceil((startOffset + new Date(cursor.value.getFullYear(), cursor.value.getMonth() + 1, 0).getDate()) / 7) * 7)
})

function openAdd(iso) {
  form.value = { ...emptyForm(), startsOn: iso }
  addOpen.value = true
}

/**
 * Открыть карточку события. Для повтора в форме показываются даты серии,
 * а не конкретного вхождения, — правка относится ко всей серии.
 */
function openEvent(event) {
  editTarget.value = event
  editForm.value = {
    title: event.title || '',
    description: event.description || '',
    startsOn: event.seriesStartsOn || event.startsOn || '',
    endsOn: event.seriesEndsOn || event.endsOn || '',
    kind: event.kind || 'event',
    recurrence: event.recurrence || 'none',
    recurrenceUntil: event.recurrenceUntil || '',
  }
}

async function save() {
  saving.value = true
  try {
    await repo.createCalendarEvent({
      ...form.value,
      recurrenceUntil: form.value.recurrenceUntil || null,
    })
    addOpen.value = false
    await load()
    toast.push('Событие добавлено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось добавить', 'error')
  } finally {
    saving.value = false
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deleteCalendarEvent(id)
    await load()
    toast.push('Событие удалено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}

/** Удаление из окна правки: сначала запоминаем событие, потом закрываем окно. */
function askDeleteEvent() {
  if (!editTarget.value) return
  deleteTarget.value = editTarget.value
  editTarget.value = null
}

async function saveEdit() {
  saving.value = true
  try {
    await repo.updateCalendarEvent(editTarget.value.id, {
      title: editForm.value.title,
      description: editForm.value.description,
      startsOn: editForm.value.startsOn,
      endsOn: editForm.value.endsOn || null,
      kind: editForm.value.kind,
      recurrence: editForm.value.recurrence,
      recurrenceUntil: editForm.value.recurrenceUntil || null,
    })
    editTarget.value = null
    await load()
    toast.push('Событие обновлено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сохранить', 'error')
  } finally {
    saving.value = false
  }
}

const KIND_ICONS = { event: 'calendar', holiday: 'star', meeting: 'users', vacation: 'clock' }

/** Событие из внешнего источника (vacation-planner) — правке не подлежит. */
const isExternal = computed(() => Boolean(editTarget.value?.external))

/** Подпись в карточке: как повторяется событие и к чему относится правка. */
const seriesNotice = computed(() => {
  const event = editTarget.value
  if (!event || !event.recurrence || event.recurrence === 'none') return ''
  const label = RECURRENCE_LABELS[event.recurrence] || event.recurrence
  const base = event.recurrenceUntil
    ? `Повторяется ${label} до ${formatDateRu(event.recurrenceUntil)}`
    : `Повторяется ${label} без ограничения`
  const occurrence = event.isOccurrence
    ? ` Вхождение от ${formatDateRu(event.occurrenceDate)}.`
    : ''
  return `${base}.${occurrence} Правка и удаление относятся ко всей серии.`
})

/** Удаляется серия — об этом говорит подтверждение. */
const deleteIsSeries = computed(() => Boolean(deleteTarget.value?.recurrence)
  && deleteTarget.value.recurrence !== 'none')
</script>

<template>
  <div class="view-header">
    <div>
      <h2 style="text-transform: capitalize">{{ monthLabel }}</h2>
      <div class="view-subtitle">Корпоративные события и дни рождения</div>
    </div>
    <div style="display: flex; gap: 6px; align-items: center">
      <button class="btn btn-icon" type="button" aria-label="Предыдущий месяц" @click="shift(-1)"><AppIcon name="chevronLeft" :size="16" /></button>
      <button class="btn" type="button" @click="cursor = new Date()">Сегодня</button>
      <button class="btn btn-icon" type="button" aria-label="Следующий месяц" @click="shift(1)"><AppIcon name="chevronRight" :size="16" /></button>
    </div>
  </div>

  <div class="card" style="padding: 10px; overflow-x: auto">
    <SkeletonLines v-if="loading" :lines="8" label="Загрузка календаря…" />
    <div v-else class="cal-grid">
      <div v-for="w in WEEKDAYS" :key="w" class="cal-weekday">{{ w }}</div>
      <div
        v-for="cell in days"
        :key="cell.iso"
        class="cal-cell"
        :class="{ 'out-month': !cell.inMonth, today: cell.isToday }"
        :title="auth.can('news.manage') ? 'Добавить событие' : ''"
        @click="auth.can('news.manage') && openAdd(cell.iso)"
      >
        <div class="cal-daynum">{{ cell.date.getDate() }}</div>
        <div class="cal-items">
          <div
            v-for="e in cell.events"
            :key="`${e.id}-${e.occurrenceDate || e.startsOn}`"
            class="cal-event"
            :class="`kind-${e.kind}`"
            :title="e.title"
            @click.stop="auth.can('news.manage') && openEvent(e)"
          >
            <AppIcon :name="KIND_ICONS[e.kind] || 'calendar'" :size="10" />
            <span class="cal-event-title">{{ e.title }}</span>
          </div>
          <div
            v-for="b in cell.birthdays"
            :key="b.employeeId"
            class="cal-birthday"
            title="День рождения"
            @click.stop="ui.openEmployee(b.employeeId)"
          >
            🎂 <span class="cal-event-title">{{ b.fullName.split(' ')[0] }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="muted" style="font-size: 12px; margin-top: 8px">
    Событий и повторов: {{ events.length }} · Дней рождения: {{ birthdays.length }}
    <template v-if="auth.can('news.manage')"> · клик по дню — добавить событие, клик по событию — изменить</template>
    <template v-else> · клик по дню рождения — карточка сотрудника</template>
  </div>

  <ModalBase v-if="editTarget" :title="editTarget.title" @close="editTarget = null">
    <form @submit.prevent="saveEdit">
      <div v-if="isExternal" class="notice notice-info" style="margin-bottom: 12px">
        <AppIcon name="info" :size="13" />
        Событие получено из внешнего источника (модуль «Отпуск») — правка недоступна.
      </div>
      <div v-else-if="seriesNotice" class="notice notice-info" style="margin-bottom: 12px">
        <AppIcon name="info" :size="13" />
        {{ seriesNotice }}
      </div>
      <div class="field">
        <label for="ed-title">Название</label>
        <input id="ed-title" v-model="editForm.title" class="input" type="text" maxlength="200" required :disabled="isExternal">
      </div>
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px">
        <div class="field">
          <label for="ed-start">Начало</label>
          <input id="ed-start" v-model="editForm.startsOn" class="input" type="date" required :disabled="isExternal">
        </div>
        <div class="field">
          <label for="ed-end">Окончание</label>
          <input id="ed-end" v-model="editForm.endsOn" class="input" type="date" :disabled="isExternal">
        </div>
      </div>
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px">
        <div class="field">
          <label for="ed-rec">Повторять</label>
          <select id="ed-rec" v-model="editForm.recurrence" class="select" :disabled="isExternal">
            <option v-for="opt in RECURRENCE_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
          </select>
        </div>
        <div v-if="editForm.recurrence !== 'none'" class="field">
          <label for="ed-until">Повторять до</label>
          <input id="ed-until" v-model="editForm.recurrenceUntil" class="input" type="date" :disabled="isExternal">
        </div>
      </div>
      <div class="field">
        <label for="ed-kind">Тип</label>
        <select id="ed-kind" v-model="editForm.kind" class="select" :disabled="isExternal">
          <option value="event">Событие</option>
          <option value="meeting">Встреча</option>
          <option value="holiday">Праздник/нерабочий</option>
        </select>
      </div>
      <div class="field">
        <label for="ed-desc">Описание</label>
        <textarea id="ed-desc" v-model="editForm.description" class="input" rows="3" style="resize: vertical" :disabled="isExternal" />
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="editTarget = null">{{ isExternal ? 'Закрыть' : 'Отмена' }}</button>
        <template v-if="!isExternal">
          <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Сохранение…' : 'Сохранить' }}</button>
          <button class="btn btn-danger" type="button" @click="askDeleteEvent" :disabled="saving">
            Удалить
          </button>
        </template>
      </div>
    </form>
  </ModalBase>

  <ModalBase v-if="addOpen" :title="`Событие ${form.startsOn}`" @close="addOpen = false">
    <form @submit.prevent="save">
      <div class="field">
        <label for="ev-title">Название</label>
        <input id="ev-title" v-model="form.title" class="input" type="text" maxlength="200" required autofocus>
      </div>
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px">
        <div class="field">
          <label for="ev-start">Начало</label>
          <input id="ev-start" v-model="form.startsOn" class="input" type="date" required>
        </div>
        <div class="field">
          <label for="ev-end">Окончание</label>
          <input id="ev-end" v-model="form.endsOn" class="input" type="date">
        </div>
      </div>
      <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 0 14px">
        <div class="field">
          <label for="ev-rec">Повторять</label>
          <select id="ev-rec" v-model="form.recurrence" class="select">
            <option v-for="opt in RECURRENCE_OPTIONS" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
          </select>
        </div>
        <div v-if="form.recurrence !== 'none'" class="field">
          <label for="ev-until">Повторять до</label>
          <input id="ev-until" v-model="form.recurrenceUntil" class="input" type="date">
        </div>
      </div>
      <div class="field">
        <label for="ev-kind">Тип</label>
        <select id="ev-kind" v-model="form.kind" class="select">
          <option value="event">Событие</option>
          <option value="meeting">Встреча</option>
          <option value="holiday">Праздник/нерабочий</option>
        </select>
      </div>
      <div class="field">
        <label for="ev-desc">Описание</label>
        <textarea id="ev-desc" v-model="form.description" class="input" rows="3" style="resize: vertical" />
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="addOpen = false">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Сохранение…' : 'Добавить' }}</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    :title="deleteIsSeries ? 'Удалить событие и все повторы?' : 'Удалить событие?'"
    :message="deleteIsSeries
      ? `«${deleteTarget.title}» — серия повторов будет удалена из календаря целиком.`
      : `«${deleteTarget.title}» будет удалено из календаря.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>

<style scoped>
.cal-grid { display: grid; grid-template-columns: repeat(7, minmax(120px, 1fr)); gap: 4px; min-width: 860px; }
.cal-weekday { text-align: center; font-size: 11px; font-weight: 600; color: var(--color-text-muted); text-transform: uppercase; padding: 4px 0; }
.cal-cell { min-height: 86px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); padding: 5px 6px; background: var(--color-surface); display: flex; flex-direction: column; gap: 3px; }
.cal-cell.out-month { opacity: 0.45; }
.cal-cell.today { border-color: var(--color-primary); box-shadow: inset 0 0 0 1px var(--color-primary); }
.cal-cell:not(.out-month) { cursor: pointer; }
.cal-daynum { font-size: 12px; font-weight: 600; color: var(--color-text-muted); }
.cal-cell.today .cal-daynum { color: var(--color-primary-dark); }
.cal-items { display: flex; flex-direction: column; gap: 2px; overflow: hidden; }
.cal-event, .cal-birthday { display: flex; align-items: center; gap: 4px; font-size: 11px; border-radius: 4px; padding: 1px 5px; white-space: nowrap; overflow: hidden; }
.cal-event { background: #e6ecff; color: var(--color-primary-dark); }
.cal-event.kind-holiday { background: #fdeee0; color: #c8711a; }
.cal-event.kind-meeting { background: #e3f4ea; color: #1e7a4a; }
.cal-event.kind-vacation { background: #e9e2f7; color: #6b46b8; }
.cal-birthday { background: #fdf3e7; color: #9a5b13; }
.cal-event-title { overflow: hidden; text-overflow: ellipsis; }
.notice-info {
  display: flex; align-items: center; gap: 7px;
  padding: 8px 10px; border-radius: var(--radius-sm);
  background: var(--color-bg); color: var(--color-text-muted);
  font-size: 12.5px; line-height: 1.4;
}
@media (max-width: 768px) { .cal-cell { min-height: 64px; } }
</style>
