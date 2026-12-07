<script setup>
/** Библиотека документов: поиск, категории, скачивание/просмотр, загрузка (админ). */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import SortTh from '../components/common/SortTh.vue'
import { useTableSort } from '../utils/tableSort'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'

const route = useRoute()
const portal = usePortalStore()
const auth = useAuthStore()
const toast = useToastStore()

// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const category = ref('')
const uploadOpen = ref(false)
const deleteTarget = ref(null)
const uploadForm = ref({ title: '', category: '', file: null })
const uploading = ref(false)

onMounted(() => {
  portal.fetchDocuments()
  portal.fetchDocumentCategories()
})
watch([q, category], () => {
  portal.fetchDocuments({ q: q.value || undefined, category: category.value || undefined })
})
watch(() => route.query.q, (value) => {
  if (typeof value === 'string') q.value = value
})

function fmtSize(bytes) {
  if (!bytes) return '—'
  if (bytes > 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + ' МБ'
  return Math.round(bytes / 1024) + ' КБ'
}
function fmtDate(iso) {
  return new Date(iso).toLocaleDateString('ru-RU')
}
function extClass(fileName) {
  const ext = fileName.split('.').pop().toLowerCase()
  if (ext === 'pdf') return 'badge-urgent'
  if (['doc', 'docx', 'rtf', 'odt'].includes(ext)) return 'badge-medium'
  if (['xls', 'xlsx'].includes(ext)) return 'badge-success'
  if (['ppt', 'pptx'].includes(ext)) return 'badge-high'
  return 'badge-low'
}

async function submitUpload() {
  if (!uploadForm.value.file) {
    toast.push('Выберите файл', 'error')
    return
  }
  uploading.value = true
  try {
    const { http } = await import('../repositories/http/apiClient')
    const fd = new FormData()
    fd.append('file', uploadForm.value.file)
    fd.append('title', uploadForm.value.title)
    fd.append('category', uploadForm.value.category)
    await http.postForm('/documents', fd)
    uploadOpen.value = false
    uploadForm.value = { title: '', category: '', file: null }
    await Promise.all([portal.fetchDocuments(), portal.fetchDocumentCategories()])
    toast.push('Документ загружен')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось загрузить документ', 'error')
  } finally {
    uploading.value = false
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    const { http } = await import('../repositories/http/apiClient')
    await http.delete(`/documents/${id}`)
    await portal.fetchDocuments()
    toast.push('Документ удалён')
  } catch {
    toast.push('Не удалось удалить', 'error')
  }
}

// Предпросмотр: pdf — встроенный просмотрщик, картинки — модалка,
// офисные форматы (Word/Excel/PowerPoint/rtf/odt) — серверная конвертация в PDF
const preview = ref(null) // { doc, kind: 'pdf' | 'image', url }

const PREVIEW_IMAGE = ['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp']
const PREVIEW_OFFICE = ['doc', 'docx', 'rtf', 'odt', 'xls', 'xlsx', 'ods', 'csv',
                        'ppt', 'pptx', 'odp', 'txt']

const ext = (name) => (name || '').split('.').pop().toLowerCase()

function canPreview(d) {
  if (!d.contentUrl) return false
  return d.mimeType === 'application/pdf' || PREVIEW_IMAGE.includes(d.mimeType)
    || PREVIEW_OFFICE.includes(ext(d.fileName))
}

function openPreview(d) {
  if (!canPreview(d)) return
  const kind = PREVIEW_IMAGE.includes(d.mimeType) ? 'image' : 'pdf'
  const url = d.mimeType === 'application/pdf'
    ? d.contentUrl
    : `/api/documents/${d.id}/preview`
  preview.value = { doc: d, kind, url }
}

// сортировка внутри категории по клику на заголовок
const { sortBy, sortDir, toggle, apply } = useTableSort('createdAt', 'desc')
const sortRows = (list) => apply(list, {
  title: (d) => d.title,
  size: (d) => d.size,
  createdAt: (d) => d.createdAt,
})

const grouped = computed(() => {
  const map = new Map()
  for (const d of portal.documents) {
    const key = d.category || 'Без категории'
    if (!map.has(key)) map.set(key, [])
    map.get(key).push(d)
  }
  return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0], 'ru'))
})
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Документы</h2>
      <div class="view-subtitle">Библиотека документов портала: {{ portal.documents.length }}</div>
    </div>
    <div style="display: flex; gap: 8px">
      <a class="btn" href="/api/documents/export" download style="text-decoration: none">
        <AppIcon name="download" :size="14" /> CSV
      </a>
      <button v-if="auth.isAdmin" class="btn btn-primary" type="button" @click="uploadOpen = true">
        <AppIcon name="plus" :size="14" /> Загрузить
      </button>
    </div>
  </div>

  <div class="toolbar">
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" placeholder="Поиск документов…">
    </div>
    <select v-model="category" class="select">
      <option value="">Все категории</option>
      <option v-for="c in portal.documentCategories" :key="c" :value="c">{{ c }}</option>
    </select>
  </div>

  <EmptyState v-if="!portal.documents.length" icon="folder" title="Документов не найдено" hint="Попробуйте изменить запрос" />

  <template v-for="[cat, list] in grouped" :key="cat">
    <div class="group-title"><AppIcon name="folder" :size="13" /> {{ cat }} <span class="tag">{{ list.length }}</span></div>
    <div class="card" style="margin-bottom: 14px; overflow-x: auto">
      <table class="grid">
        <thead>
          <tr>
            <th style="width: 70px">Тип</th>
            <SortTh label="Название" :active="sortBy === 'title'" :dir="sortDir" @sort="toggle('title')" />
            <SortTh label="Размер" :active="sortBy === 'size'" :dir="sortDir" @sort="toggle('size')" />
            <SortTh label="Дата" :active="sortBy === 'createdAt'" :dir="sortDir" @sort="toggle('createdAt')" />
            <th style="width: 110px"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="d in sortRows(list)" :key="d.id">
            <td><span class="badge" :class="extClass(d.fileName)">{{ (d.fileName.split('.').pop() || '').toUpperCase() }}</span></td>
            <td>
              <div style="font-weight: 600">{{ d.title }}</div>
              <div class="muted" style="font-size: 12px">{{ d.fileName }}</div>
            </td>
            <td class="muted">{{ fmtSize(d.size) }}</td>
            <td class="muted">{{ fmtDate(d.createdAt) }}</td>
            <td style="white-space: nowrap; text-align: right">
              <button v-if="canPreview(d)" class="btn btn-sm" type="button" title="Предпросмотр" @click="openPreview(d)">
                <AppIcon name="search" :size="13" /> Открыть
              </button>
              <a v-if="d.contentUrl" class="btn btn-sm" :href="d.contentUrl" :download="d.fileName" title="Скачать">
                <AppIcon name="download" :size="13" />
              </a>
              <button v-if="auth.isAdmin" class="btn btn-sm btn-danger" type="button" title="Удалить" @click="deleteTarget = d">
                <AppIcon name="trash" :size="13" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </template>

  <ModalBase v-if="preview" :title="preview.doc.title" wide @close="preview = null">
    <div class="muted" style="font-size: 12px; margin-bottom: 8px">{{ preview.doc.fileName }} · {{ fmtSize(preview.doc.size) }}</div>
    <div style="display: flex; gap: 8px; justify-content: flex-end; margin-bottom: 10px">
      <a class="btn btn-sm" :href="preview.doc.contentUrl" :download="preview.doc.fileName">
        <AppIcon name="download" :size="13" /> Скачать
      </a>
    </div>
    <iframe
      v-if="preview.kind === 'pdf'"
      :src="preview.url"
      style="width: 100%; height: 70vh; border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: #525659"
      :title="preview.doc.title"
    />
    <div v-else style="text-align: center; background: var(--color-bg); border-radius: var(--radius-sm); padding: 12px">
      <img :src="preview.doc.contentUrl" :alt="preview.doc.title" style="max-width: 100%; max-height: 70vh">
    </div>
  </ModalBase>

  <ModalBase v-if="uploadOpen" title="Загрузка документа" @close="uploadOpen = false">
    <form @submit.prevent="submitUpload">
      <div class="field">
        <label for="doc-title">Название</label>
        <input id="doc-title" v-model="uploadForm.title" class="input" type="text" placeholder="Оставьте пустым — имя файла">
      </div>
      <div class="field">
        <label for="doc-category">Категория (папка)</label>
        <input id="doc-category" v-model="uploadForm.category" class="input" type="text" list="doc-cats">
        <datalist id="doc-cats">
          <option v-for="c in portal.documentCategories" :key="c" :value="c" />
        </datalist>
      </div>
      <div class="field">
        <label for="doc-file">Файл</label>
        <input id="doc-file" class="input" type="file" @change="uploadForm.file = $event.target.files[0]">
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="uploadOpen = false">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="uploading">{{ uploading ? 'Загрузка…' : 'Загрузить' }}</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    :title="`Удалить документ?`"
    :message="`«${deleteTarget.title}» будет удалён из библиотеки.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
