<script setup>
/** Создание/редактирование функциональной обязанности (documents.manage). */
import { onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'

const props = defineProps({
  duty: { type: Object, default: null }, // null — создание
})
const emit = defineEmits(['close', 'saved'])

const portal = usePortalStore()
const toast = useToastStore()
const saving = ref(false)
const error = ref('')

const STATUSES = ['ДЕЙСТВУЕТ', 'НЕ ДЕЙСТВУЕТ', 'УТВЕРЖДЕН', 'НА УТВЕРЖДЕНИИ',
  'ГОТОВИТСЯ', 'ТРЕБУЕТ ОБНОВЛЕНИЯ']

const form = ref({
  title: '', department: '', responsiblePosition: '',
  status: 'ДЕЙСТВУЕТ', version: '', description: '',
})

onMounted(async () => {
  if (!portal.directories.departments.length) await portal.fetchDirectories()
  if (props.duty) {
    form.value = {
      title: props.duty.title || '',
      department: props.duty.department || '',
      responsiblePosition: props.duty.responsiblePosition || '',
      status: props.duty.status || 'ДЕЙСТВУЕТ',
      version: props.duty.version || '',
      description: props.duty.description || '',
    }
  }
})

async function save() {
  if (!form.value.title.trim()) {
    error.value = 'Укажите название обязанности'
    return
  }
  saving.value = true
  error.value = ''
  try {
    if (props.duty) await repo.updateDuty(props.duty.id, form.value)
    else await repo.createDuty(form.value)
    toast.push(props.duty ? 'Обязанность обновлена' : 'Обязанность создана')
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
  <ModalBase :title="duty ? 'Редактирование обязанности' : 'Новая обязанность'" wide @close="emit('close')">
    <form @submit.prevent="save">
      <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 0 14px">
        <div class="field">
          <label for="du-dept">Отдел</label>
          <input id="du-dept" v-model="form.department" class="input" type="text" list="du-dept-list">
          <datalist id="du-dept-list">
            <option v-for="d in portal.directories.departments" :key="d.id" :value="d.name" />
          </datalist>
        </div>
        <div class="field">
          <label for="du-resp">Ответственный (должность)</label>
          <input id="du-resp" v-model="form.responsiblePosition" class="input" type="text">
        </div>
        <div class="field">
          <label for="du-status">Статус</label>
          <select id="du-status" v-model="form.status" class="select">
            <option v-for="s in STATUSES" :key="s">{{ s }}</option>
          </select>
        </div>
        <div class="field">
          <label for="du-ver">Версия</label>
          <input id="du-ver" v-model="form.version" class="input" type="text" placeholder="G2">
        </div>
      </div>

      <div class="field">
        <label for="du-title">Обязанность</label>
        <input id="du-title" v-model="form.title" class="input" type="text" maxlength="250" required>
      </div>

      <div class="field">
        <label for="du-desc">Описание</label>
        <textarea id="du-desc" v-model="form.description" class="input" rows="5" style="resize: vertical" />
      </div>

      <p v-if="error" class="login-error">{{ error }}</p>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="emit('close')">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">
          <AppIcon v-if="!saving" name="check" :size="14" />
          {{ saving ? 'Сохранение…' : 'Сохранить' }}
        </button>
      </div>
    </form>
  </ModalBase>
</template>
