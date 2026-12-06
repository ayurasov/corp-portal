<script setup>
/** Извещения: лента + редактирование для администратора. */
import { nextTick, onMounted, ref } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import RichText from '../components/common/RichText.vue'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'

const portal = usePortalStore()
const auth = useAuthStore()
const toast = useToastStore()

const editOpen = ref(false)
const deleteTarget = ref(null)
const form = ref({ id: null, title: '', body: '', isImportant: false })
const saving = ref(false)

onMounted(() => portal.fetchAnnouncements())

const bodyInput = ref(null)

function wrap(before, after = before, placeholder = 'текст') {
  const el = bodyInput.value
  if (!el) return
  const { selectionStart: s, selectionEnd: e, value } = el
  const selected = value.slice(s, e)
  form.value.body = value.slice(0, s) + before + (selected || placeholder) + after + value.slice(e)
  nextTick(() => {
    el.focus()
    el.selectionStart = s + before.length
    el.selectionEnd = s + before.length + (selected || placeholder).length
  })
}

function insertLine(prefix) {
  const el = bodyInput.value
  if (!el) return
  const { selectionStart: s, value } = el
  const lineStart = value.lastIndexOf('\n', s - 1) + 1
  form.value.body = value.slice(0, lineStart) + prefix + value.slice(lineStart)
  nextTick(() => { el.focus(); el.selectionStart = el.selectionEnd = s + prefix.length })
}

function openCreate() {
  form.value = { id: null, title: '', body: '', isImportant: false }
  editOpen.value = true
}
function openEdit(a) {
  form.value = { id: a.id, title: a.title, body: a.body, isImportant: a.isImportant }
  editOpen.value = true
}

async function save() {
  if (!form.value.title.trim()) {
    toast.push('Введите заголовок', 'error')
    return
  }
  saving.value = true
  try {
    if (form.value.id) await portal.updateAnnouncement(form.value.id, form.value)
    else await portal.createAnnouncement(form.value)
    editOpen.value = false
    toast.push(form.value.id ? 'Извещение обновлено' : 'Извещение опубликовано')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сохранить', 'error')
  } finally {
    saving.value = false
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await portal.deleteAnnouncement(id)
    toast.push('Извещение удалено')
  } catch {
    toast.push('Не удалось удалить', 'error')
  }
}

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: 'long', year: 'numeric' })
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Извещения</h2>
      <div class="view-subtitle">Новости и объявления портала</div>
    </div>
    <button v-if="auth.isAdmin" class="btn btn-primary" type="button" @click="openCreate">
      <AppIcon name="plus" :size="14" /> Новое извещение
    </button>
  </div>

  <div class="card card-pad">
    <EmptyState v-if="!portal.announcements.length" icon="bell" title="Извещений пока нет" />
    <div
      v-for="a in portal.announcements"
      :key="a.id"
      class="announcement"
      :class="{ 'announcement-important': a.isImportant }"
    >
      <div class="announcement-title">
        <AppIcon v-if="a.isImportant" name="star" :size="13" style="color: var(--color-warning)" />
        {{ a.title }}
      </div>
      <div class="announcement-meta">
        {{ a.authorName }} · {{ formatDate(a.publishedAt) }}
        <template v-if="auth.isAdmin">
          <button class="btn btn-sm btn-ghost" type="button" style="margin-left: 10px" @click="openEdit(a)">
            <AppIcon name="edit" :size="12" /> Изменить
          </button>
          <button class="btn btn-sm btn-ghost btn-danger" type="button" @click="deleteTarget = a">
            <AppIcon name="trash" :size="12" /> Удалить
          </button>
        </template>
      </div>
      <div class="announcement-body"><RichText :source="a.body" /></div>
    </div>
  </div>

  <ModalBase v-if="editOpen" :title="form.id ? 'Редактирование извещения' : 'Новое извещение'" @close="editOpen = false">
    <form @submit.prevent="save">
      <div class="field">
        <label for="ann-title">Заголовок</label>
        <input id="ann-title" v-model="form.title" class="input" type="text" maxlength="200" autofocus>
      </div>
      <div class="field">
        <label for="ann-body">Текст</label>
        <div class="toolbar" style="margin-bottom: 6px; gap: 4px">
          <button class="btn btn-sm" type="button" title="Жирный" @click="wrap('**')"><strong>Ж</strong></button>
          <button class="btn btn-sm" type="button" title="Курсив" @click="wrap('*')"><em>К</em></button>
          <button class="btn btn-sm" type="button" title="Список" @click="insertLine('- ')">• Список</button>
          <button class="btn btn-sm" type="button" title="Ссылка" @click="wrap('[', '](https://)', 'текст')">🔗 Ссылка</button>
        </div>
        <textarea id="ann-body" ref="bodyInput" v-model="form.body" class="input" rows="7" style="resize: vertical" />
        <span class="muted" style="font-size: 12px">**жирный**, *курсив*, - список, [текст](https://…)</span>
      </div>
      <label style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 16px">
        <input v-model="form.isImportant" type="checkbox">
        Важное (закрепить звездой)
      </label>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="editOpen = false">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Сохранение…' : 'Опубликовать' }}</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить извещение?"
    :message="`«${deleteTarget.title}» будет удалено.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
