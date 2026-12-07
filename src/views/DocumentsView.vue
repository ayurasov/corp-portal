<script setup>
/** Библиотека документов: поиск, категории, скачивание/просмотр, загрузка (админ).
 * Сортировка и постраничная выдача — на сервере. */
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import DocumentEditModal from '../components/documents/DocumentEditModal.vue'
import FilePreviewModal from '../components/common/FilePreviewModal.vue'
import SortTh from '../components/common/SortTh.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import { useRegistryTable } from '../composables/useRegistryTable'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useToastStore } from '../stores/toastStore'
import { formatDate as fmtDate, formatSize as fmtSize } from '../utils/formatters'

const route = useRoute()
const portal = usePortalStore()
const auth = useAuthStore()
const toast = useToastStore()

// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=)
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const category = ref('')
const uploadOpen = ref(false)
const deleteTarget = ref(null)
const editTarget = ref(null)
const uploadForm = ref({ title: '', category: '', file: null })
const uploading = ref(false)

const table = useRegistryTable({
  store: portal,
  key: 'documents',
  sortKey: 'title',
  buildParams: (state) => ({
    q: q.value || undefined,
    category: category.value || undefined,
    ...state,
  }),
})

onMounted(() => {
  table.reload()
  portal.fetchDocumentCategories()
})
watch([q, category], () => {
  table.page = 1
  table.load()
})
watch(() => route.query.q, (value) => {
  if (typeof value === 'string') q.value = value
})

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
    await Promise.all([table.reload(), portal.fetchDocumentCategories()])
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
    await table.reload()
    toast.push('Документ удалён')
  } catch {
    toast.push('Не удалось удалить', 'error')
  }
}

// Предпросмотр: общий FilePreviewModal (pdf — встроенный просмотрщик,
// картинки — изображение, офисные форматы — серверная конвертация в PDF)
const preview = ref(null)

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
  if (canPreview(d)) preview.value = d
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Документы</h2>
      <div class="view-subtitle">Библиотека документов портала: {{ table.total }}</div>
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

  <div class="card" style="padding: 0; overflow-x: auto">
    <table class="grid">
      <thead>
        <tr>
          <th style="width: 70px">Тип</th>
          <SortTh label="Название" :active="table.sortBy === 'title'" :dir="table.sortDir" @sort="table.toggleSort('title')" />
          <SortTh label="Категория" :active="table.sortBy === 'category'" :dir="table.sortDir" @sort="table.toggleSort('category')" />
          <SortTh label="Размер" :active="table.sortBy === 'size'" :dir="table.sortDir" @sort="table.toggleSort('size')" />
          <SortTh label="Дата" :active="table.sortBy === 'createdAt'" :dir="table.sortDir" @sort="table.toggleSort('createdAt')" />
          <th style="width: 110px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="d in table.items" :key="d.id">
          <td><span class="badge" :class="extClass(d.fileName)">{{ (d.fileName.split('.').pop() || '').toUpperCase() }}</span></td>
          <td>
            <div style="font-weight: 600">{{ d.title }}</div>
            <div class="muted" style="font-size: 12px">{{ d.fileName }}</div>
          </td>
          <td class="muted">{{ d.category || '—' }}</td>
          <td class="muted">{{ fmtSize(d.size) }}</td>
          <td class="muted">{{ fmtDate(d.createdAt) }}</td>
          <td style="white-space: nowrap; text-align: right">
            <button v-if="canPreview(d)" class="btn btn-sm" type="button" title="Предпросмотр" @click="openPreview(d)">
              <AppIcon name="search" :size="13" /> Открыть
            </button>
            <a v-if="d.contentUrl" class="btn btn-sm" :href="d.contentUrl" :download="d.fileName" title="Скачать">
              <AppIcon name="download" :size="13" />
            </a>
            <button v-if="auth.isAdmin" class="btn btn-sm" type="button" title="Изменить" @click="editTarget = d">
              <AppIcon name="edit" :size="13" />
            </button>
            <button v-if="auth.isAdmin" class="btn btn-sm btn-danger" type="button" title="Удалить" @click="deleteTarget = d">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
    <EmptyState v-if="table.isEmpty" icon="folder" title="Документов не найдено" hint="Попробуйте изменить запрос" />
  </div>

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Документов"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <FilePreviewModal v-if="preview" :file="preview" @close="preview = null" />

  <DocumentEditModal
    v-if="editTarget"
    :doc="editTarget"
    @close="editTarget = null"
    @saved="table.reload()"
  />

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
