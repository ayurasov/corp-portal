<script setup>
/** Функциональное подчинение и замещения в карточке сотрудника.
 *
 * Блоки рисуются только если сервер прислал соответствующие поля: старый
 * ответ без полей остаётся без этих блоков. Управление (добавить, снять)
 * доступно пользователю с полномочием org.manage — проверка на сервере тоже.
 */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import UserMultiSelect from '../common/UserMultiSelect.vue'
import { repo } from '../../repositories'
import { useAuthStore } from '../../stores/authStore'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'
import { isPeriodActive, periodLabel } from '../../utils/periods'

const props = defineProps({
  employee: { type: Object, required: true },
})
const emit = defineEmits(['changed'])

const auth = useAuthStore()
const portal = usePortalStore()
const toast = useToastStore()

// Справочник сотрудников — источник для выбора руководителя и замещающего.
onMounted(async () => {
  if (!portal.employeeDirectory.length) await portal.fetchEmployeeDirectory()
})

/** Полномочие на изменение структуры подчинения и замещений. */
const canManage = computed(() => auth.can('org.manage'))

/* Поля приходят только в одиночной карточке — по их наличию решаем,
   рисуем ли блок. */
const hasFunctionalManagers = computed(() => Array.isArray(props.employee?.functionalManagers))
const hasActing = computed(
  () => Array.isArray(props.employee?.actingFor) || Array.isArray(props.employee?.actingBy),
)
const hasFunctionalReports = computed(() => typeof props.employee?.functionalReports === 'number')

const functionalManagers = computed(
  () => (Array.isArray(props.employee?.functionalManagers) ? props.employee.functionalManagers : []),
)
const functionalReports = computed(() => Number(props.employee?.functionalReports) || 0)
const actingFor = computed(() => (Array.isArray(props.employee?.actingFor) ? props.employee.actingFor : []))
const actingBy = computed(() => (Array.isArray(props.employee?.actingBy) ? props.employee.actingBy : []))

/* --- Форма назначения функционального руководителя --- */
const managerFormOpen = ref(false)
const managerIds = ref([])
const managerForm = ref(blankPeriod())
const managerError = ref('')
const saving = ref(false)

/* --- Форма замещения: 'for' — сотрудник замещает другого, 'by' — его замещают --- */
const actingFormOpen = ref(false)
const actingMode = ref('for')
const actingIds = ref([])
const actingForm = ref(blankPeriod())
const actingError = ref('')

/** Пустая форма периода: пустые значения в запрос не отправляются. */
function blankPeriod() {
  return { startsAt: '', endsAt: '', comment: '' }
}

/** Выбранный сотрудник в мультиселекте (последний выбранный). */
function pickedId(ids) {
  return ids.length ? Number(ids[ids.length - 1]) : null
}

function onManagerPick(ids) {
  managerIds.value = ids
}

function onActingPick(ids) {
  actingIds.value = ids
}

/** Текст ошибки сервера: показываем message из ответа (в том числе для 409). */
function errorText(e, fallback) {
  return e?.payload?.message || e?.message || fallback
}

/** Запись действует: сервер отдаёт признак, при его отсутствии считаем по периоду. */
function isActive(item) {
  if (typeof item?.active === 'boolean') return item.active
  return isPeriodActive(item?.startsAt, item?.endsAt)
}

/** Открыть/закрыть форму назначения руководителя. */
function toggleManagerForm() {
  managerFormOpen.value = !managerFormOpen.value
  if (!managerFormOpen.value) {
    managerIds.value = []
    managerForm.value = blankPeriod()
    managerError.value = ''
  }
}

/** Открыть форму замещения в нужном подсписке. */
function openActingForm(mode) {
  actingMode.value = mode
  actingFormOpen.value = true
  actingIds.value = []
  actingForm.value = blankPeriod()
  actingError.value = ''
}

/** Закрыть форму замещения. */
function closeActingForm() {
  actingFormOpen.value = false
  actingIds.value = []
  actingForm.value = blankPeriod()
  actingError.value = ''
}

/**
 * Назначить функционального руководителя: POST /api/reporting-lines.
 * В тело попадают только заполненные поля — пустые не отправляются.
 */
async function addFunctionalManager() {
  const managerId = pickedId(managerIds.value)
  if (!managerId) {
    managerError.value = 'Выберите руководителя'
    toast.push('Выберите руководителя', 'error')
    return
  }
  const payload = { employeeId: Number(props.employee.id), managerId }
  if (managerForm.value.startsAt) payload.startsAt = managerForm.value.startsAt
  if (managerForm.value.endsAt) payload.endsAt = managerForm.value.endsAt
  const comment = String(managerForm.value.comment || '').trim()
  if (comment) payload.comment = comment
  saving.value = true
  managerError.value = ''
  try {
    await repo.createReportingLine(payload)
    managerFormOpen.value = false
    managerIds.value = []
    managerForm.value = blankPeriod()
    toast.push('Функциональный руководитель назначен')
    emit('changed')
  } catch (e) {
    // Текст ошибки сервера (в том числе для 409) показываем и в форме, и в тосте.
    managerError.value = errorText(e, 'Не удалось назначить функционального руководителя')
    toast.push(managerError.value, 'error')
  } finally {
    saving.value = false
  }
}

/** Снять функционального руководителя: DELETE /api/reporting-lines/<id>. */
async function removeFunctionalManager(line) {
  try {
    await repo.deleteReportingLine(line.lineId ?? line.id)
    toast.push('Функциональный руководитель снят')
    emit('changed')
  } catch (e) {
    toast.push(errorText(e, 'Не удалось снять функционального руководителя'), 'error')
  }
}

/**
 * Добавить замещение: POST /api/acting.
 * В режиме 'for' сотрудник замещает выбранного, в режиме 'by' — наоборот.
 */
async function addActing() {
  const otherId = pickedId(actingIds.value)
  if (!otherId) {
    actingError.value = 'Выберите сотрудника'
    toast.push('Выберите сотрудника', 'error')
    return
  }
  if (!actingForm.value.startsAt) {
    actingError.value = 'Укажите дату начала замещения'
    toast.push('Укажите дату начала замещения', 'error')
    return
  }
  const employeeId = Number(props.employee.id)
  const payload = actingMode.value === 'for'
    ? { actingEmployeeId: employeeId, forEmployeeId: otherId }
    : { actingEmployeeId: otherId, forEmployeeId: employeeId }
  payload.startsAt = actingForm.value.startsAt
  if (actingForm.value.endsAt) payload.endsAt = actingForm.value.endsAt
  const comment = String(actingForm.value.comment || '').trim()
  if (comment) payload.comment = comment
  saving.value = true
  actingError.value = ''
  try {
    await repo.createActing(payload)
    closeActingForm()
    toast.push('Замещение добавлено')
    emit('changed')
  } catch (e) {
    // Текст ошибки сервера (в том числе для 409) показываем и в форме, и в тосте.
    actingError.value = errorText(e, 'Не удалось добавить замещение')
    toast.push(actingError.value, 'error')
  } finally {
    saving.value = false
  }
}

/** Снять замещение: DELETE /api/acting/<id>. */
async function removeActing(item) {
  try {
    await repo.deleteActing(item.id)
    toast.push('Замещение снято')
    emit('changed')
  } catch (e) {
    toast.push(errorText(e, 'Не удалось снять замещение'), 'error')
  }
}
</script>

<template>
  <div v-if="hasFunctionalManagers || hasActing" class="org-links">
    <!-- Функциональные руководители -->
    <section v-if="hasFunctionalManagers" class="org-block">
      <div class="org-head">
        <span class="org-title">Функциональные руководители</span>
        <button v-if="canManage" class="btn btn-sm" type="button" @click="toggleManagerForm">
          <AppIcon name="plus" :size="12" /> Добавить
        </button>
      </div>

      <form v-if="managerFormOpen" class="org-form" @submit.prevent="addFunctionalManager">
        <div class="field">
          <label for="fn-manager">Руководитель</label>
          <UserMultiSelect
            id="fn-manager"
            :model-value="managerIds"
            placeholder="Выберите руководителя"
            empty-hint="Руководитель не выбран"
            @update:model-value="onManagerPick"
          />
        </div>
        <div class="org-grid">
          <div class="field">
            <label for="fn-from">Начало</label>
            <input id="fn-from" v-model="managerForm.startsAt" class="input" type="date">
          </div>
          <div class="field">
            <label for="fn-to">Окончание</label>
            <input id="fn-to" v-model="managerForm.endsAt" class="input" type="date">
          </div>
        </div>
        <div class="field">
          <label for="fn-comment">Комментарий</label>
          <textarea id="fn-comment" v-model="managerForm.comment" class="input" rows="2" maxlength="500"></textarea>
        </div>
        <div class="org-actions">
          <button class="btn btn-primary btn-sm" type="submit" :disabled="saving">Сохранить</button>
          <button class="btn btn-sm" type="button" @click="toggleManagerForm">Отмена</button>
        </div>
        <p v-if="managerError" class="org-error">{{ managerError }}</p>
      </form>

      <p v-if="!functionalManagers.length" class="muted org-empty">Функциональных руководителей не назначено</p>
      <ul v-else class="org-list">
        <li v-for="line in functionalManagers" :key="line.lineId ?? line.id" class="org-item">
          <div class="org-item-main">
            <div class="org-item-name">{{ line.fullName }}</div>
            <div class="muted">{{ line.position || '—' }}</div>
            <div class="muted">{{ periodLabel(line.startsAt, line.endsAt) }}</div>
            <div v-if="line.comment" class="org-item-comment">{{ line.comment }}</div>
          </div>
          <div class="org-item-side">
            <span class="tag">{{ isActive(line) ? 'действует' : 'завершено' }}</span>
            <button
              v-if="canManage"
              class="btn btn-sm btn-ghost"
              type="button"
              title="Снять функционального руководителя"
              @click="removeFunctionalManager(line)"
            >
              <AppIcon name="trash" :size="12" />
            </button>
          </div>
        </li>
      </ul>
      <div v-if="hasFunctionalReports" class="muted org-count">
        Функциональных подчинённых: {{ functionalReports }}
      </div>
    </section>

    <!-- Замещения -->
    <section v-if="hasActing" class="org-block">
      <div class="org-head">
        <span class="org-title">Замещения</span>
      </div>

      <div class="org-sub">
        <span class="org-sub-title">Замещает</span>
        <button v-if="canManage" class="btn btn-sm btn-ghost" type="button" @click="openActingForm('for')">
          <AppIcon name="plus" :size="12" /> Добавить
        </button>
      </div>

      <form v-if="actingFormOpen && actingMode === 'for'" class="org-form" @submit.prevent="addActing">
        <div class="field">
          <label for="act-for">Кого замещает сотрудник</label>
          <UserMultiSelect
            id="act-for"
            :model-value="actingIds"
            placeholder="Выберите сотрудника"
            empty-hint="Сотрудник не выбран"
            @update:model-value="onActingPick"
          />
        </div>
        <div class="org-grid">
          <div class="field">
            <label for="act-for-from">Начало</label>
            <input id="act-for-from" v-model="actingForm.startsAt" class="input" type="date" required>
          </div>
          <div class="field">
            <label for="act-for-to">Окончание</label>
            <input id="act-for-to" v-model="actingForm.endsAt" class="input" type="date">
          </div>
        </div>
        <div class="field">
          <label for="act-for-comment">Комментарий</label>
          <textarea id="act-for-comment" v-model="actingForm.comment" class="input" rows="2" maxlength="500"></textarea>
        </div>
        <div class="org-actions">
          <button class="btn btn-primary btn-sm" type="submit" :disabled="saving">Сохранить</button>
          <button class="btn btn-sm" type="button" @click="closeActingForm">Отмена</button>
        </div>
        <p v-if="actingError" class="org-error">{{ actingError }}</p>
      </form>

      <p v-if="!actingFor.length" class="muted org-empty">Замещений нет</p>
      <ul v-else class="org-list">
        <li v-for="item in actingFor" :key="item.id" class="org-item">
          <div class="org-item-main">
            <div class="org-item-name">{{ item.fullName }}</div>
            <div class="muted">{{ item.position || '—' }}</div>
            <div class="muted">{{ periodLabel(item.startsAt, item.endsAt) }}</div>
            <div v-if="item.comment" class="org-item-comment">{{ item.comment }}</div>
          </div>
          <div class="org-item-side">
            <span class="tag">{{ isActive(item) ? 'действует' : 'завершено' }}</span>
            <button
              v-if="canManage"
              class="btn btn-sm btn-ghost"
              type="button"
              title="Снять замещение"
              @click="removeActing(item)"
            >
              <AppIcon name="trash" :size="12" />
            </button>
          </div>
        </li>
      </ul>

      <div class="org-sub">
        <span class="org-sub-title">Замещают</span>
        <button v-if="canManage" class="btn btn-sm btn-ghost" type="button" @click="openActingForm('by')">
          <AppIcon name="plus" :size="12" /> Добавить
        </button>
      </div>

      <form v-if="actingFormOpen && actingMode === 'by'" class="org-form" @submit.prevent="addActing">
        <div class="field">
          <label for="act-by">Кто замещает сотрудника</label>
          <UserMultiSelect
            id="act-by"
            :model-value="actingIds"
            placeholder="Выберите сотрудника"
            empty-hint="Сотрудник не выбран"
            @update:model-value="onActingPick"
          />
        </div>
        <div class="org-grid">
          <div class="field">
            <label for="act-by-from">Начало</label>
            <input id="act-by-from" v-model="actingForm.startsAt" class="input" type="date" required>
          </div>
          <div class="field">
            <label for="act-by-to">Окончание</label>
            <input id="act-by-to" v-model="actingForm.endsAt" class="input" type="date">
          </div>
        </div>
        <div class="field">
          <label for="act-by-comment">Комментарий</label>
          <textarea id="act-by-comment" v-model="actingForm.comment" class="input" rows="2" maxlength="500"></textarea>
        </div>
        <div class="org-actions">
          <button class="btn btn-primary btn-sm" type="submit" :disabled="saving">Сохранить</button>
          <button class="btn btn-sm" type="button" @click="closeActingForm">Отмена</button>
        </div>
        <p v-if="actingError" class="org-error">{{ actingError }}</p>
      </form>

      <p v-if="!actingBy.length" class="muted org-empty">Замещений нет</p>
      <ul v-else class="org-list">
        <li v-for="item in actingBy" :key="item.id" class="org-item">
          <div class="org-item-main">
            <div class="org-item-name">{{ item.fullName }}</div>
            <div class="muted">{{ item.position || '—' }}</div>
            <div class="muted">{{ periodLabel(item.startsAt, item.endsAt) }}</div>
            <div v-if="item.comment" class="org-item-comment">{{ item.comment }}</div>
          </div>
          <div class="org-item-side">
            <span class="tag">{{ isActive(item) ? 'действует' : 'завершено' }}</span>
            <button
              v-if="canManage"
              class="btn btn-sm btn-ghost"
              type="button"
              title="Снять замещение"
              @click="removeActing(item)"
            >
              <AppIcon name="trash" :size="12" />
            </button>
          </div>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.org-links { margin-top: 18px; display: flex; flex-direction: column; gap: 18px; }
.org-block { border-top: 1px solid var(--color-border); padding-top: 14px; }
.org-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
.org-title { font-size: 13px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; }
.org-sub { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin: 12px 0 6px; }
.org-sub-title { font-size: 12.5px; font-weight: 600; color: var(--color-text-muted); }
.org-form { border: 1px solid var(--color-border); border-radius: var(--radius-md); padding: 12px 12px 0; margin-bottom: 10px; background: var(--color-bg); }
.org-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 12px; }
.org-actions { display: flex; gap: 8px; justify-content: flex-end; margin-bottom: 12px; }
.org-error { color: var(--color-danger); font-size: 12.5px; margin: 0 0 10px; }
.org-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.org-item { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; padding: 8px 10px; border: 1px solid var(--color-border); border-radius: var(--radius-sm); }
.org-item-main { min-width: 0; display: flex; flex-direction: column; gap: 2px; font-size: 13px; }
.org-item-name { font-weight: 600; }
.org-item-comment { font-size: 12px; color: var(--color-text-muted); }
.org-item-side { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.org-empty { font-size: 12.5px; margin: 4px 0 0; }
.org-count { font-size: 12px; margin-top: 8px; }
@media (max-width: 700px) {
  .org-grid { grid-template-columns: 1fr; }
}
</style>
