<script setup>
/** Создание/редактирование сотрудника (org.manage): поля карточки + фото. */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import ModalBase from '../common/ModalBase.vue'
import UserMultiSelect from '../common/UserMultiSelect.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'
import { departmentOptions, resolveEmployeeDepartmentId } from '../../utils/departments'

const props = defineProps({
  employee: { type: Object, default: null }, // null — создание
})
const emit = defineEmits(['close', 'saved'])
const toast = useToastStore()
const portal = usePortalStore()

const form = ref({})
const photoFile = ref(null)
const saving = ref(false)
const managerIds = ref([])

function blank() {
  return {
    fullName: '', departmentId: null, position: '', email: '', phone: '', phoneExt: '',
    telegram: '', birthDate: '', workMode: '', location: '', isActive: true,
    managerId: null,
  }
}

/**
 * Подразделение выбирается по идентификатору: в форме лежит departmentId
 * (число или null). Название подразделения в запрос не отправляем — сервер
 * сам знает, как подразделение называется.
 */
function departmentIdOf(value) {
  return resolveEmployeeDepartmentId(value, portal.directories)
}

function fillForm(value) {
  form.value = value
    ? {
        fullName: value.fullName || '', departmentId: departmentIdOf(value),
        position: value.position || '', email: value.email || '',
        phone: value.phone || '', phoneExt: value.phoneExt || '',
        telegram: value.telegram || '',
        birthDate: value.birthDate || '', workMode: value.workMode || '',
        location: value.location || '', isActive: value.isActive !== false,
        managerId: value.managerId ?? null,
      }
    : blank()
}

watch(() => props.employee, (value) => {
  fillForm(value)
  managerIds.value = value?.managerId ? [String(value.managerId)] : []
  photoFile.value = null
}, { immediate: true })

// справочник сотрудников — источник для выбора руководителя
onMounted(async () => {
  if (!portal.employeeDirectory.length) await portal.fetchEmployeeDirectory()
  // справочник подразделений нужен и для списка выбора, и для подстановки
  // подразделения сотрудника по названию (старый ответ сервера).
  if (!portal.directories.departments.length) {
    await portal.fetchDirectories()
    if (props.employee) fillForm(props.employee)
  }
})

/** Опции выбора подразделения: значение — идентификатор, подпись — путь. */
const departmentChoices = computed(() =>
  departmentOptions(portal.directories).map((o) => ({ id: Number(o.id), label: o.label })),
)

/** Тело запроса: только идентификатор подразделения, без названия. */
function buildPayload() {
  const payload = { ...form.value }
  delete payload.department
  return payload
}

function onManagerPick(ids) {
  managerIds.value = ids
  form.value.managerId = ids.length ? Number(ids[ids.length - 1]) : null
}

const title = computed(() => (props.employee ? 'Редактирование сотрудника' : 'Новый сотрудник'))

async function save() {
  saving.value = true
  try {
    if (props.employee) {
      await repo.updateEmployee(props.employee.id, buildPayload())
      if (photoFile.value) {
        const { http } = await import('../../repositories/http/apiClient')
        const fd = new FormData()
        fd.append('photo', photoFile.value)
        await http.postForm(`/employees/${props.employee.id}/photo`, fd)
      }
    } else {
      const created = await repo.createEmployee(buildPayload())
      if (photoFile.value) {
        const { http } = await import('../../repositories/http/apiClient')
        const fd = new FormData()
        fd.append('photo', photoFile.value)
        await http.postForm(`/employees/${created.id}/photo`, fd)
      }
    }
    toast.push(props.employee ? 'Сотрудник обновлён' : 'Сотрудник добавлен')
    emit('saved')
    emit('close')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сохранить', 'error')
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <ModalBase :title="title" wide @close="emit('close')">
    <form @submit.prevent="save">
      <div class="edit-grid">
        <div class="field">
          <label for="e-name">ФИО *</label>
          <input id="e-name" v-model="form.fullName" class="input" maxlength="160" required autofocus>
        </div>
        <div class="field">
          <label for="e-dept">Подразделение</label>
          <select id="e-dept" v-model="form.departmentId" class="input">
            <option :value="null">— не выбрано —</option>
            <option v-for="d in departmentChoices" :key="d.id" :value="d.id">{{ d.label }}</option>
          </select>
        </div>
        <div class="field">
          <label for="e-pos">Должность</label>
          <input id="e-pos" v-model="form.position" class="input" list="e-poss" maxlength="160">
        </div>
        <div class="field">
          <label for="e-email">Email</label>
          <input id="e-email" v-model="form.email" class="input" type="email" maxlength="160">
        </div>
        <div class="field">
          <label for="e-phone">Телефон</label>
          <input id="e-phone" v-model="form.phone" class="input" maxlength="48">
        </div>
        <div class="field">
          <label for="e-ext">Добавочный</label>
          <input id="e-ext" v-model="form.phoneExt" class="input" maxlength="16">
        </div>
        <div class="field">
          <label for="e-tg">Telegram</label>
          <input id="e-tg" v-model="form.telegram" class="input" maxlength="64" placeholder="@username">
        </div>
        <div class="field">
          <label for="e-birth">Дата рождения</label>
          <input id="e-birth" v-model="form.birthDate" class="input" type="date">
        </div>
        <div class="field">
          <label for="e-mode">Режим работы</label>
          <input id="e-mode" v-model="form.workMode" class="input" list="e-modes" maxlength="80" placeholder="Офис, 09:00–18:00">
        </div>
        <div class="field">
          <label for="e-loc">Город</label>
          <input id="e-loc" v-model="form.location" class="input" list="e-locs" maxlength="120">
        </div>
      </div>

      <div class="field">
        <label for="e-manager">Непосредственный руководитель</label>
        <UserMultiSelect
          id="e-manager"
          :model-value="managerIds"
          placeholder="Выберите руководителя"
          empty-hint="Руководитель не назначен"
          @update:model-value="onManagerPick"
        />
      </div>

      <div class="field">
        <label for="e-photo">Фото</label>
        <input id="e-photo" class="input" type="file" accept="image/*" @change="photoFile = $event.target.files[0]">
      </div>

      <label style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin: 4px 0 14px">
        <input v-model="form.isActive" type="checkbox">
        Видим в каталоге (снять — скрыть сотрудника, карточка останется в базе)
      </label>

      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="emit('close')">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving || !form.fullName.trim()">
          <AppIcon v-if="!saving" name="check" :size="14" />
          {{ saving ? 'Сохранение…' : 'Сохранить' }}
        </button>
      </div>
    </form>
  </ModalBase>
</template>

<style scoped>
.edit-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}
@media (max-width: 700px) {
  .edit-grid { grid-template-columns: 1fr; }
}
</style>
