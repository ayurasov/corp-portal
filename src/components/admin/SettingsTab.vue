<script setup>
/** Настройки портала: название организации (runtime), модули, главная. */
import { onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import { useSettingsStore } from '../../stores/settingsStore'
import { useToastStore } from '../../stores/toastStore'

const settingsStore = useSettingsStore()
const toast = useToastStore()

const form = ref({})
const saving = ref(false)
const error = ref('')

const MODULES = [
  { key: 'module_employees', label: 'Сотрудники' },
  { key: 'module_documents', label: 'Документы' },
  { key: 'module_policies', label: 'Внутренняя политика' },
  { key: 'module_duties', label: 'Обязанности' },
]

onMounted(async () => {
  await settingsStore.load()
  form.value = { ...settingsStore.settings }
})

async function save() {
  saving.value = true
  error.value = ''
  try {
    await settingsStore.save({
      org_name: form.value.org_name,
      home_greeting: form.value.home_greeting,
      announcements_page_size: form.value.announcements_page_size,
      org_max_depth: form.value.org_max_depth,
      documents_upload_enabled: form.value.documents_upload_enabled === 'true' || form.value.documents_upload_enabled === true,
      ...Object.fromEntries(MODULES.map((m) => [m.key, form.value[m.key] === 'true' || form.value[m.key] === true])),
    })
    toast.push('Настройки сохранены')
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось сохранить настройки'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="card card-pad" style="max-width: 640px">
    <h3 class="widget-title"><AppIcon name="building" :size="16" /> Организация</h3>
    <div class="field">
      <label for="s-org">Название организации</label>
      <input id="s-org" v-model="form.org_name" class="input" type="text" maxlength="200">
      <span class="muted" style="font-size: 12px">Показывается на экране входа; меняется без пересборки</span>
    </div>
    <div class="field">
      <label for="s-greeting">Подзаголовок главной страницы</label>
      <input id="s-greeting" v-model="form.home_greeting" class="input" type="text" maxlength="200">
    </div>

    <h3 class="widget-title" style="margin-top: 22px"><AppIcon name="layers" :size="16" /> Модули</h3>
    <label v-for="m in MODULES" :key="m.key" style="display: flex; gap: 8px; align-items: center; font-size: 13px; padding: 4px 0">
      <input
        type="checkbox"
        :checked="form[m.key] === 'true' || form[m.key] === true"
        @change="form[m.key] = ($event.target.checked ? 'true' : 'false')"
      >
      {{ m.label }}
    </label>

    <h3 class="widget-title" style="margin-top: 22px"><AppIcon name="list" :size="16" /> Поведение</h3>
    <div class="field">
      <label for="s-pagesize">Извещений на странице</label>
      <input id="s-pagesize" v-model="form.announcements_page_size" class="input" type="number" min="1" max="100" style="max-width: 120px">
    </div>
    <div class="field">
      <label for="s-depth">Глубина структуры</label>
      <input id="s-depth" v-model="form.org_max_depth" class="input" type="number" min="2" max="30" style="max-width: 120px">
      <span class="muted" style="font-size: 12px">Сколько уровней вложенности отделов допускается (от 2 до 30)</span>
    </div>
    <label style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 18px">
      <input
        type="checkbox"
        :checked="form.documents_upload_enabled === 'true' || form.documents_upload_enabled === true"
        @change="form.documents_upload_enabled = ($event.target.checked ? 'true' : 'false')"
      >
      Разрешить загрузку документов
    </label>

    <p v-if="error" class="login-error">{{ error }}</p>
    <button class="btn btn-primary" type="button" :disabled="saving" @click="save">
      {{ saving ? 'Сохранение…' : 'Сохранить настройки' }}
    </button>
  </div>
</template>
