<script setup>
/** Извещения: лента с закреплением и отметками о прочтении.
 * Запись — по полномочию news.manage. */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import MarkdownEditor from '../components/common/MarkdownEditor.vue'
import ModalBase from '../components/common/ModalBase.vue'
import RichText from '../components/common/RichText.vue'
import SkeletonLines from '../components/common/SkeletonLines.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'

const portal = usePortalStore()
const auth = useAuthStore()
const toast = useToastStore()

const items = ref([])
const loading = ref(false)
const unreadOnly = ref(false)
const unreadCount = ref(0)
const editOpen = ref(false)
const deleteTarget = ref(null)
const form = ref({ id: null, title: '', body: '', isImportant: false, isPinned: false })
const saving = ref(false)

// Первая загрузка ленты — скелетон вместо пустого списка
const firstLoad = computed(() => loading.value && !items.value.length)

async function load() {
  loading.value = true
  try {
    const data = await repo.announcements({
      limit: 50,
      unread: unreadOnly.value ? 1 : undefined,
    })
    items.value = data.items || []
    const counter = await repo.announcementsUnreadCount()
    unreadCount.value = counter?.count || 0
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось загрузить извещения', 'error')
  } finally {
    loading.value = false
  }
}

onMounted(load)
watch(unreadOnly, load)

function openCreate() {
  form.value = { id: null, title: '', body: '', isImportant: false, isPinned: false }
  editOpen.value = true
}
function openEdit(a) {
  form.value = {
    id: a.id,
    title: a.title,
    body: a.body,
    isImportant: a.isImportant,
    isPinned: !!a.isPinned,
  }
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
    await load()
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
    await load()
    toast.push('Извещение удалено')
  } catch {
    toast.push('Не удалось удалить', 'error')
  }
}

/** Отметка о прочтении — при открытии извещения. */
async function openAnnouncement(a) {
  if (a.isRead) return
  try {
    await repo.markAnnouncementRead(a.id)
    a.isRead = true
    unreadCount.value = Math.max(0, unreadCount.value - 1)
    // в списке непрочитанных извещение исчезает
    if (unreadOnly.value) await load()
  } catch {
    toast.push('Не удалось отметить извещение', 'error')
  }
}

/** Отметить прочитанными все извещения. */
async function markAllRead() {
  try {
    const res = await repo.markAllAnnouncementsRead()
    toast.push(res?.marked ? `Отмечено прочитанными: ${res.marked}` : 'Непрочитанных нет')
    await load()
  } catch {
    toast.push('Не удалось отметить прочитанными', 'error')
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
    <div style="display: flex; gap: 8px">
      <button v-if="unreadCount" class="btn" type="button" @click="markAllRead">
        <AppIcon name="check" :size="14" /> Прочитать все
      </button>
      <button v-if="auth.can('news.manage')" class="btn btn-primary" type="button" @click="openCreate">
        <AppIcon name="plus" :size="14" /> Новое извещение
      </button>
    </div>
  </div>

  <div class="toolbar">
    <div class="view-toggle">
      <button :class="{ active: !unreadOnly }" type="button" @click="unreadOnly = false">
        <AppIcon name="bell" :size="14" /> Все
      </button>
      <button :class="{ active: unreadOnly }" type="button" @click="unreadOnly = true">
        <AppIcon name="eye" :size="14" /> Непрочитанные
        <span v-if="unreadCount" class="counter">{{ unreadCount }}</span>
      </button>
    </div>
  </div>

  <div class="card card-pad">
    <SkeletonLines v-if="firstLoad" :lines="5" label="Загрузка извещений…" />
    <EmptyState v-else-if="!items.length" icon="bell" title="Извещений пока нет" />
    <div
      v-for="a in items"
      :key="a.id"
      class="announcement"
      :class="{ 'announcement-important': a.isImportant }"
    >
      <div
        class="announcement-title"
        role="button"
        tabindex="0"
        @click="openAnnouncement(a)"
        @keydown.enter.prevent="openAnnouncement(a)"
      >
        <span v-if="!a.isRead" class="unread-dot" title="Не прочитано" />
        <AppIcon v-if="a.isPinned" name="flag" :size="13" style="color: var(--color-primary)" title="Закреплено" />
        <AppIcon v-if="a.isImportant" name="star" :size="13" style="color: var(--color-warning)" />
        {{ a.title }}
      </div>
      <div class="announcement-meta">
        {{ a.authorName }} · {{ formatDate(a.publishedAt) }}
        <template v-if="auth.can('news.manage')">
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
        <MarkdownEditor
          id="ann-body"
          v-model="form.body"
          label="Текст извещения"
          :rows="8"
          placeholder="О чём извещение…"
        />
      </div>
      <label style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 16px">
        <input v-model="form.isImportant" type="checkbox">
        Важное (закрепить звездой)
      </label>
      <label v-if="auth.can('news.manage')" style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 16px">
        <input v-model="form.isPinned" type="checkbox">
        Закрепить (всегда вверху ленты)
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

<style scoped>
/* Точка непрочитанного извещения. */
.unread-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-primary);
  flex-shrink: 0;
}
/* Счётчик непрочитанных в переключателе. */
.counter {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: var(--color-primary);
  color: #fff;
  font-size: 11px;
  line-height: 1;
}
</style>
