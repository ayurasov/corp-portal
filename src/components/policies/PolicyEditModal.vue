<script setup>
/** Создание/редактирование положения реестра (documents.manage). */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import MarkdownEditor from '../common/MarkdownEditor.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'

const props = defineProps({
  policy: { type: Object, default: null }, // null — создание
})
const emit = defineEmits(['close', 'saved'])

const portal = usePortalStore()
const toast = useToastStore()
const saving = ref(false)
const error = ref('')

const form = ref({
  number: '', docType: 'Положение', section: '', title: '',
  description: '', actionStatus: 'НЕ ДЕЙСТВУЕТ', approvalStatus: 'ГОТОВИТСЯ',
  focusGroups: [], responsible: '', version: '',
})

onMounted(async () => {
  if (!portal.directories.departments.length) await portal.fetchDirectories()
  if (props.policy) {
    form.value = {
      number: props.policy.number || '',
      docType: props.policy.docType || 'Положение',
      section: props.policy.section || '',
      title: props.policy.title || '',
      description: props.policy.description || '',
      actionStatus: props.policy.actionStatus,
      approvalStatus: props.policy.approvalStatus,
      focusGroups: [...(props.policy.focusGroups || [])],
      responsible: props.policy.responsible || '',
      version: props.policy.version || '',
    }
  }
})

const groupOptions = computed(() => [
  'Вся компания',
  ...portal.directories.departments.map((d) => d.name),
])

function toggleGroup(name) {
  const i = form.value.focusGroups.indexOf(name)
  if (i >= 0) form.value.focusGroups.splice(i, 1)
  else form.value.focusGroups.push(name)
}

async function save() {
  if (!form.value.title.trim()) {
    error.value = 'Укажите название'
    return
  }
  saving.value = true
  error.value = ''
  try {
    if (props.policy) await repo.updatePolicy(props.policy.id, form.value)
    else await repo.createPolicy(form.value)
    toast.push(props.policy ? 'Положение обновлено' : 'Положение создано')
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
  <ModalBase :title="policy ? 'Редактирование положения' : 'Новое положение'" wide @close="emit('close')">
    <form @submit.prevent="save">
      <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 0 14px">
        <div class="field">
          <label for="pl-number">№</label>
          <input id="pl-number" v-model="form.number" class="input" type="text">
        </div>
        <div class="field">
          <label for="pl-type">Тип</label>
          <select id="pl-type" v-model="form.docType" class="select">
            <option>Положение</option>
            <option>Регламент</option>
            <option>Процедура</option>
            <option>Информационная запись</option>
          </select>
        </div>
        <div class="field">
          <label for="pl-section">Раздел</label>
          <input id="pl-section" v-model="form.section" class="input" type="text" placeholder="Общие правила работы">
        </div>
        <div class="field">
          <label for="pl-version">Версия</label>
          <input id="pl-version" v-model="form.version" class="input" type="text" placeholder="G2">
        </div>
        <div class="field">
          <label for="pl-action">Статус действия</label>
          <select id="pl-action" v-model="form.actionStatus" class="select">
            <option>ДЕЙСТВУЕТ</option>
            <option>НЕ ДЕЙСТВУЕТ</option>
          </select>
        </div>
        <div class="field">
          <label for="pl-approval">Статус утверждения</label>
          <select id="pl-approval" v-model="form.approvalStatus" class="select">
            <option>УТВЕРЖДЕН</option>
            <option>НА УТВЕРЖДЕНИИ</option>
            <option>ГОТОВИТСЯ</option>
          </select>
        </div>
        <div class="field">
          <label for="pl-responsible">Ответственный</label>
          <input id="pl-responsible" v-model="form.responsible" class="input" type="text" placeholder="Служба персонала">
        </div>
      </div>

      <div class="field" style="grid-column: 1 / -1">
        <label for="pl-title">Название</label>
        <input id="pl-title" v-model="form.title" class="input" type="text" maxlength="250" required>
      </div>

      <div class="field">
        <label for="pl-description">Описание</label>
        <MarkdownEditor
          id="pl-description"
          v-model="form.description"
          label="Описание положения"
          :rows="6"
          placeholder="О чём положение, кого касается…"
        />
      </div>

      <div class="field">
        <label>Фокус-группы (видимость привязанных документов)</label>
        <div class="chips" style="gap: 6px">
          <button
            v-for="g in groupOptions"
            :key="g"
            class="btn btn-sm"
            :class="{ 'btn-primary': form.focusGroups.includes(g) }"
            type="button"
            @click="toggleGroup(g)"
          >
            {{ g }}
          </button>
        </div>
        <span class="muted" style="font-size: 12px">Пусто или «Вся компания» — видят все; иначе — только указанные подразделения</span>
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
