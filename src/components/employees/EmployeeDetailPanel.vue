<script setup>
/** Карточка сотрудника: модальное окно с фото, контактами и реквизитами.
 * Загружается по id — карточка открывается из любого раздела,
 * в том числе с другой страницы реестра. */
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from '../common/AppIcon.vue'
import ModalBase from '../common/ModalBase.vue'
import EmployeeAvatar from './EmployeeAvatar.vue'
import EmployeeSubordination from './EmployeeSubordination.vue'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'
import { useUiStore } from '../../stores/uiStore'

const props = defineProps({
  employeeId: { type: Number, required: true },
})

const ui = useUiStore()
const toast = useToastStore()
const router = useRouter()

const employee = ref(null)

/**
 * Загрузка карточки сотрудника. Отдельная функция — карточка перезагружается
 * после изменения линий подчинения и замещений, без смены сотрудника.
 */
async function loadEmployee(id) {
  try {
    employee.value = await repo.employee(id)
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось загрузить карточку сотрудника', 'error')
    ui.closeEmployee()
  }
}

watch(() => props.employeeId, async (id) => {
  employee.value = null
  await loadEmployee(id)
}, { immediate: true })

const years = computed(() => {
  if (!employee.value?.birthDate) return null
  const today = new Date()
  const born = new Date(employee.value.birthDate)
  let age = today.getFullYear() - born.getFullYear()
  const beforeBirthday =
    today.getMonth() < born.getMonth() ||
    (today.getMonth() === born.getMonth() && today.getDate() < born.getDate())
  if (beforeBirthday) age -= 1
  return age
})

const birthdayLabel = computed(() => {
  if (!employee.value?.birthDate) return null
  const d = new Date(employee.value.birthDate)
  return d.toLocaleDateString('ru-RU', { day: 'numeric', month: 'long' })
})

/**
 * Ссылка «Коллеги отдела»: фильтр каталога — по идентификатору подразделения.
 * Если сервер отдал старый ответ (без departmentId), остаётся ссылка по названию.
 */
const colleaguesLink = computed(() => {
  if (employee.value?.departmentId != null) {
    return { name: 'employees', query: { departmentId: employee.value.departmentId } }
  }
  return { name: 'employees', query: { department: employee.value?.department } }
})

async function copy(value, label) {
  try {
    await navigator.clipboard.writeText(value)
    toast.push(`${label} скопирован`)
  } catch {
    toast.push('Не удалось скопировать', 'error')
  }
}

/**
 * Печатная форма карточки — в новой вкладке, чтобы открытая карточка
 * не закрылась. Маршрут /print/employee/:id печатается без оболочки портала,
 * параметр autoprint=1 включает печать сразу после загрузки данных.
 */
function openPrintForm() {
  const target = router.resolve({
    name: 'print-employee',
    params: { id: props.employeeId },
    query: { autoprint: '1' },
  })
  window.open(target.href, '_blank', 'noopener')
}
</script>

<template>
  <ModalBase :title="employee?.fullName || 'Сотрудник'" wide @close="ui.closeEmployee()">
    <div v-if="employee" style="display: flex; gap: 20px; align-items: flex-start; margin-bottom: 18px">
      <component
        :is="employee.photoUrl ? 'button' : 'div'"
        :class="employee.photoUrl ? 'photo-btn' : ''"
        type="button"
        :title="employee.photoUrl ? 'Открыть фото' : ''"
        @click="employee.photoUrl && ui.openLightbox({ src: employee.photoUrl, title: employee.fullName, downloadName: `${employee.fullName}.jpg` })"
      >
        <EmployeeAvatar :full-name="employee.fullName" :photo-url="employee.photoUrl" size="lg" />
      </component>
      <div style="min-width: 0; flex: 1">
        <div style="font-size: 18px; font-weight: 700; line-height: 1.3">{{ employee.fullName }}</div>
        <div class="muted" style="margin: 4px 0 10px">{{ employee.position || '—' }}</div>
        <div style="display: flex; gap: 6px; flex-wrap: wrap">
          <span v-if="employee.department" class="tag"><AppIcon name="building" :size="11" /> {{ employee.department }}</span>
          <span v-if="employee.workMode" class="tag"><AppIcon name="clock" :size="11" /> {{ employee.workMode }}</span>
          <span v-if="employee.location" class="tag"><AppIcon name="mapPin" :size="11" /> {{ employee.location }}</span>
        </div>
      </div>
    </div>

    <div v-if="employee" class="info-grid">
      <div v-if="employee.email" class="info-item">
        <AppIcon class="info-icon" name="mail" :size="16" />
        <div style="min-width: 0">
          <div class="info-label">Электронная почта</div>
          <div class="info-value">
            <a :href="`mailto:${employee.email}`" style="color: var(--color-primary-dark)">{{ employee.email }}</a>
            <button class="btn btn-ghost btn-icon btn-sm" type="button" aria-label="Скопировать email" @click="copy(employee.email, 'Email')">
              <AppIcon name="copy" :size="12" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="employee.phone" class="info-item">
        <AppIcon class="info-icon" name="phone" :size="16" />
        <div style="min-width: 0">
          <div class="info-label">Телефон</div>
          <div class="info-value">
            <a :href="`tel:${employee.phone.replace(/[^+\d]/g, '')}`" style="color: var(--color-primary-dark)">{{ employee.phone }}</a>
            <button class="btn btn-ghost btn-icon btn-sm" type="button" aria-label="Скопировать телефон" @click="copy(employee.phone, 'Телефон')">
              <AppIcon name="copy" :size="12" />
            </button>
          </div>
        </div>
      </div>

      <div v-if="employee.phoneExt" class="info-item">
        <AppIcon class="info-icon" name="briefcase" :size="16" />
        <div>
          <div class="info-label">Внутренний номер</div>
          <div class="info-value">вн. {{ employee.phoneExt }}</div>
        </div>
      </div>

      <div v-if="employee.telegram" class="info-item">
        <AppIcon class="info-icon" name="send" :size="16" />
        <div>
          <div class="info-label">Telegram</div>
          <div class="info-value">
            <a :href="`https://t.me/${employee.telegram.replace('@', '')}`" target="_blank" rel="noopener" style="color: var(--color-primary-dark)">
              {{ employee.telegram }}
            </a>
          </div>
        </div>
      </div>

      <div v-if="birthdayLabel" class="info-item">
        <AppIcon class="info-icon" name="cake" :size="16" />
        <div>
          <div class="info-label">День рождения</div>
          <div class="info-value">{{ birthdayLabel }}<span v-if="years"> · {{ years }}</span></div>
        </div>
      </div>

      <div v-if="employee.workMode" class="info-item">
        <AppIcon class="info-icon" name="clock" :size="16" />
        <div>
          <div class="info-label">Режим работы</div>
          <div class="info-value">{{ employee.workMode }}</div>
        </div>
      </div>

      <div v-if="employee.location" class="info-item">
        <AppIcon class="info-icon" name="mapPin" :size="16" />
        <div>
          <div class="info-label">Локация</div>
          <div class="info-value">{{ employee.location }}</div>
        </div>
      </div>
    </div>

    <!-- Функциональное подчинение и замещения: блоки появляются, только если
         сервер прислал соответствующие поля карточки. -->
    <EmployeeSubordination
      v-if="employee"
      :employee="employee"
      @changed="loadEmployee(props.employeeId)"
    />

    <div style="margin-top: 16px; display: flex; gap: 8px; flex-wrap: wrap; align-items: center">
      <button
        class="btn"
        type="button"
        title="Открыть печатную форму карточки"
        @click="openPrintForm"
      >
        <AppIcon name="file" :size="14" /> Печатная форма
      </button>
      <RouterLink
        v-if="employee?.department"
        :to="colleaguesLink"
        class="btn"
        style="text-decoration: none"
        @click="ui.closeEmployee()"
      >
        <AppIcon name="team" :size="14" /> Коллеги отдела «{{ employee.department }}»
      </RouterLink>
    </div>
  </ModalBase>
</template>

<style scoped>
.photo-btn {
  border: 0; padding: 0; background: transparent; cursor: zoom-in; border-radius: 50%;
  line-height: 0;
}
.info-value { display: flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.info-value .btn { margin-left: 2px; }
</style>
