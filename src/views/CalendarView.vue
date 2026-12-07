<script setup>
/** Корпоративный календарь: месяц-сетка, события и дни рождения. */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import ModalBase from '../components/common/ModalBase.vue'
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
const saving = ref(false)
const form = ref({})

const WEEKDAYS = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
const MONTHS = ['январь', 'февраль', 'март', 'апрель', 'май', 'июнь',
  'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь']

const monthLabel = computed(() => `${MONTHS[cursor.value.getMonth()]} ${cursor.value.getFullYear()}`)
const monthParam = computed(() => {
  const d = cursor.value
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
})

async function load() {
  const data = await repo.calendarEvents(monthParam.value)
  events.value = data.events
  birthdays.value = data.birthdays
}
onMounted(load)
watch(monthParam, load)

function shift(delta) {
  cursor.value = new Date(cursor.value.getFullYear(), cursor.value.getMonth() + delta, 1)
}

const editForm = computed({
  get: () => (editTarget.value ? {
    title: editTarget.value.title || '',
    description: editTarget.value.description || '',
    startsOn: editTarget.value.startsOn || '',
    endsOn: editTarget.value.endsOn || '',
    kind: editTarget.value.kind || 'event',
  } : { title: '', description: '', startsOn: '', endsOn: '', kind: 'event' }),
  set: (value) => { if (editTarget.value) Object.assign(editTarget.value, value) },
})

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
  form.value = { title: '', description: '', startsOn: iso, endsOn: '', kind: 'event' }
  addOpen.value = true
}

async function save() {
  saving.value = true
  try {
    await repo.createCalendarEvent(form.value)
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
    await repo.updateCalendarEvent(editTarget.value.id, editForm.value)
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
    <div class="cal-grid">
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
          <div v-for="e in cell.events" :key="e.id" class="cal-event" :class="`kind-${e.kind}`" :title="e.title" @click.stop="auth.can('news.manage') && (editTarget = e)">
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
    Событий за месяц: {{ events.length }} · Дней рождения: {{ birthdays.length }}
    <template v-if="auth.can('news.manage')"> · клик по дню — добавить событие, клик по событию — изменить</template>
    <template v-else> · клик по дню рождения — карточка сотрудника</template>
  </div>

  <ModalBase v-if="editTarget" :title="editTarget.title" @close="editTarget = null">
    <form @submit.prevent="saveEdit">
      <div v-if="isExternal" class="notice notice-info" style="margin-bottom: 12px">
        <AppIcon name="info" :size="13" />
        Событие получено из внешнего источника (модуль «Отпуск») — правка недоступна.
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
    title="Удалить событие?"
    :message="`«${deleteTarget.title}» будет удалено из календаря.`"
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
