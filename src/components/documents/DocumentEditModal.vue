<script setup>
/** Правка карточки документа: название, категория, описание, привязка к положению.
 * Файл не заменяется — для этого документ загружают заново. */
import { onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import MarkdownEditor from '../common/MarkdownEditor.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'

const props = defineProps({
  doc: { type: Object, required: true },
})
const emit = defineEmits(['close', 'saved', 'archived'])

const portal = usePortalStore()
const toast = useToastStore()
const saving = ref(false)
const archiving = ref(false)
const error = ref('')

const form = ref({ title: '', category: '', description: '', policyId: '' })

onMounted(async () => {
  if (!portal.documentCategories.length) await portal.fetchDocumentCategories()
  form.value = {
    title: props.doc.title || '',
    category: props.doc.category || '',
    description: props.doc.description || '',
    policyId: props.doc.policyId ? String(props.doc.policyId) : '',
  }
})

async function save() {
  if (!form.value.title.trim()) {
    error.value = 'Укажите название'
    return
  }
  saving.value = true
  error.value = ''
  try {
    await repo.updateDocument(props.doc.id, {
      title: form.value.title,
      category: form.value.category,
      description: form.value.description,
      policyId: form.value.policyId ? Number(form.value.policyId) : null,
    })
    toast.push('Документ обновлён')
    emit('saved')
    emit('close')
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось сохранить'
  } finally {
    saving.value = false
  }
}

/** Убрать документ в архив или вернуть его обратно. */
async function toggleArchive() {
  archiving.value = true
  error.value = ''
  try {
    if (props.doc.archived) await repo.restoreDocument(props.doc.id)
    else await repo.archiveDocument(props.doc.id)
    toast.push(props.doc.archived ? 'Документ возвращён из архива' : 'Документ отправлен в архив')
    emit('archived')
    emit('close')
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось изменить архив'
  } finally {
    archiving.value = false
  }
}
</script>

<template>
  <ModalBase title="Свойства документа" @close="emit('close')">
    <form @submit.prevent="save">
      <div class="field">
        <label for="doc-edit-title">Название</label>
        <input id="doc-edit-title" v-model="form.title" class="input" type="text" maxlength="255" required>
      </div>
      <div class="field">
        <label for="doc-edit-category">Категория (папка)</label>
        <input id="doc-edit-category" v-model="form.category" class="input" type="text" list="doc-edit-cats">
        <datalist id="doc-edit-cats">
          <option v-for="c in portal.documentCategories" :key="c" :value="c" />
        </datalist>
      </div>
      <div class="field">
        <label for="doc-edit-description">Описание</label>
        <MarkdownEditor
          id="doc-edit-description"
          v-model="form.description"
          label="Описание документа"
          :rows="4"
          placeholder="Кратко о содержимом файла"
        />
      </div>
      <div class="field">
        <label for="doc-edit-policy">Связанное положение (ID)</label>
        <input id="doc-edit-policy" v-model="form.policyId" class="input" type="number" min="1" placeholder="не связан">
        <span class="muted" style="font-size: 12px">Номер положения из реестра внутренней политики</span>
      </div>
      <p v-if="error" class="login-error">{{ error }}</p>
      <div style="display: flex; gap: 8px; justify-content: space-between">
        <button class="btn" type="button" :disabled="archiving" @click="toggleArchive">
          <AppIcon :name="doc.archived ? 'unarchive' : 'archive'" :size="14" />
          {{ doc.archived ? 'Восстановить' : 'В архив' }}
        </button>
        <div style="display: flex; gap: 8px">
          <button class="btn" type="button" @click="emit('close')">Отмена</button>
          <button class="btn btn-primary" type="submit" :disabled="saving">
            <AppIcon v-if="!saving" name="check" :size="14" />
            {{ saving ? 'Сохранение…' : 'Сохранить' }}
          </button>
        </div>
      </div>
    </form>
  </ModalBase>
</template>
