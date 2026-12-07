<script setup>
/** Библиотека документов: поиск, категории, скачивание/просмотр, архив,
 * загрузка (documents.manage).
 * Сортировка и постраничная выдача — на сервере. */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import DocumentEditModal from '../components/documents/DocumentEditModal.vue'
import FilePreviewModal from '../components/common/FilePreviewModal.vue'
import MarkdownEditor from '../components/common/MarkdownEditor.vue'
import RichText from '../components/common/RichText.vue'
import SortTh from '../components/common/SortTh.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import SkeletonTable from '../components/common/SkeletonTable.vue'
import { useRegistryTable } from '../composables/useRegistryTable'
import { repo } from '../repositories'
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
// Область поиска: title — по названию, content — по содержимому файла,
// all — по всем полям карточки и содержимому
const scope = ref('title')
const category = ref('')
const showArchive = ref(false)
const uploadOpen = ref(false)
const deleteTarget = ref(null)
const editTarget = ref(null)
const uploadForm = ref({ category: '', description: '', files: [] })
const uploading = ref(false)

// Подсказка в поле поиска зависит от области поиска
const searchPlaceholder = computed(() => ({
  title: 'Поиск по названию…',
  content: 'Поиск по содержимому файлов…',
  all: 'Поиск по названию и содержимому…',
}[scope.value] || 'Поиск документов…'))

const table = useRegistryTable({
  store: portal,
  key: 'documents',
  sortKey: 'title',
  buildParams: (state) => ({
    q: q.value || undefined,
    scope: scope.value,
    category: category.value || undefined,
    archived: showArchive.value ? 1 : undefined,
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
watch(scope, () => {
  table.page = 1
  table.load()
})
watch(showArchive, () => {
  table.page = 1
  table.load()
})
watch(() => route.query.q, (value) => {
  if (typeof value === 'string') q.value = value
})

// Первая загрузка списка — скелетон вместо пустой таблицы
const firstLoad = computed(() => table.loading && !table.items.length)

function extClass(fileName) {
  const ext = fileName.split('.').pop().toLowerCase()
  if (ext === 'pdf') return 'badge-urgent'
  if (['doc', 'docx', 'rtf', 'odt'].includes(ext)) return 'badge-medium'
  if (['xls', 'xlsx'].includes(ext)) return 'badge-success'
  if (['ppt', 'pptx'].includes(ext)) return 'badge-high'
  return 'badge-low'
}

// --- Загрузка файлов: перетаскивание и окно загрузки ---

const dragActive = ref(false)
let dragDepth = 0

function _hasFiles(event) {
  const types = event.dataTransfer?.types
  return types ? Array.from(types).includes('Files') : false
}

function onDragEnter(event) {
  if (!_hasFiles(event)) return
  dragDepth += 1
  dragActive.value = true
}

function onDragOver(event) {
  if (!_hasFiles(event)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'copy'
}

function onDragLeave() {
  dragDepth = Math.max(0, dragDepth - 1)
  if (dragDepth === 0) dragActive.value = false
}

function onDrop(event) {
  dragDepth = 0
  dragActive.value = false
  const files = Array.from(event.dataTransfer?.files || [])
  if (!files.length) return
  addFiles(files)
  uploadOpen.value = true
}

/** Добавить файлы в окно загрузки; название по умолчанию — имя файла. */
function addFiles(fileList) {
  const items = Array.from(fileList || [])
  if (!items.length) return
  const added = items.map((file) => ({
    id: `${file.name}-${file.size}-${file.lastModified}`,
    file,
    title: file.name,
  }))
  uploadForm.value.files = [...uploadForm.value.files, ...added]
  if (!uploadOpen.value) uploadOpen.value = true
}

function removeFile(index) {
  uploadForm.value.files = uploadForm.value.files.filter((_, i) => i !== index)
}

function resetUploadForm() {
  uploadForm.value = { category: '', description: '', files: [] }
}

function closeUpload() {
  uploadOpen.value = false
  resetUploadForm()
}

async function submitUpload() {
  const files = uploadForm.value.files
  if (!files.length) {
    toast.push('Выберите файл', 'error')
    return
  }
  uploading.value = true
  try {
    const { http } = await import('../repositories/http/apiClient')
    let done = 0
    // файлы загружаются по очереди: так ошибка одного не теряет остальные
    for (const item of files) {
      const fd = new FormData()
      fd.append('file', item.file)
      fd.append('title', item.title.trim() || item.file.name)
      fd.append('category', uploadForm.value.category)
      fd.append('description', uploadForm.value.description)
      await http.postForm('/documents', fd)
      done += 1
    }
    uploadOpen.value = false
    resetUploadForm()
    await Promise.all([table.reload(), portal.fetchDocumentCategories()])
    toast.push(done > 1 ? `Загружено документов: ${done}` : 'Документ загружен')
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

/** Архивирование документа или возврат его из архива. */
async function toggleArchive(d) {
  try {
    if (d.archived) await repo.restoreDocument(d.id)
    else await repo.archiveDocument(d.id)
    await table.reload()
    toast.push(d.archived ? 'Документ возвращён из архива' : 'Документ отправлен в архив')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось изменить архив', 'error')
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
  <div
    class="documents-drop"
    :class="{ 'documents-drop-active': dragActive }"
    @dragenter.prevent="onDragEnter"
    @dragover.prevent="onDragOver"
    @dragleave.prevent="onDragLeave"
    @drop.prevent="onDrop"
  >
    <div class="view-header">
      <div>
        <h2>Документы</h2>
        <div class="view-subtitle">
          {{ showArchive ? 'Архив документов' : 'Библиотека документов портала' }}: {{ table.total }}
        </div>
      </div>
      <div style="display: flex; gap: 8px">
        <a class="btn" href="/api/documents/export" download style="text-decoration: none">
          <AppIcon name="download" :size="14" /> CSV
        </a>
        <button v-if="auth.can('documents.manage')" class="btn btn-primary" type="button" @click="uploadOpen = true">
          <AppIcon name="plus" :size="14" /> Загрузить
        </button>
      </div>
    </div>

    <div class="toolbar">
      <div class="view-toggle">
        <button :class="{ active: !showArchive }" type="button" @click="showArchive = false">
          <AppIcon name="folder" :size="14" /> Документы
        </button>
        <button :class="{ active: showArchive }" type="button" @click="showArchive = true">
          <AppIcon name="archive" :size="14" /> Архив
        </button>
      </div>
      <div style="position: relative">
        <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
        <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" :placeholder="searchPlaceholder">
      </div>
      <div class="view-toggle" role="group" aria-label="Область поиска">
        <button :class="{ active: scope === 'title' }" type="button" title="Искать по названию" @click="scope = 'title'">
          Название
        </button>
        <button :class="{ active: scope === 'content' }" type="button" title="Искать по содержимому файлов" @click="scope = 'content'">
          Содержимое
        </button>
        <button :class="{ active: scope === 'all' }" type="button" title="Искать по названию и содержимому" @click="scope = 'all'">
          Везде
        </button>
      </div>
      <select v-model="category" class="select">
        <option value="">Все категории</option>
        <option v-for="c in portal.documentCategories" :key="c" :value="c">{{ c }}</option>
      </select>
    </div>

    <div class="card" style="padding: 0; overflow-x: auto">
      <SkeletonTable v-if="firstLoad" :rows="6" :cols="6" label="Загрузка документов…" />
      <table v-else class="grid">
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
          <tr v-for="d in table.items" :key="d.id" :class="{ 'doc-archived': d.archived }">
            <td><span class="badge" :class="extClass(d.fileName)">{{ (d.fileName.split('.').pop() || '').toUpperCase() }}</span></td>
            <td>
              <div style="font-weight: 600">{{ d.title }}</div>
              <div class="muted" style="font-size: 12px">{{ d.fileName }}</div>
              <RichText v-if="d.description" class="doc-description" :source="d.description" />
              <div v-if="d.snippet" class="doc-snippet">
                <span class="doc-snippet-label">найдено в содержимом</span>
                <span class="doc-snippet-text">{{ d.snippet }}</span>
              </div>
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
              <button v-if="auth.can('documents.manage')" class="btn btn-sm" type="button" title="Изменить" @click="editTarget = d">
                <AppIcon name="edit" :size="13" />
              </button>
              <button
                v-if="auth.can('documents.manage')"
                class="btn btn-sm"
                type="button"
                :title="d.archived ? 'Восстановить из архива' : 'В архив'"
                @click="toggleArchive(d)"
              >
                <AppIcon :name="d.archived ? 'unarchive' : 'archive'" :size="13" />
              </button>
              <button v-if="auth.can('documents.manage')" class="btn btn-sm btn-danger" type="button" title="Удалить" @click="deleteTarget = d">
                <AppIcon name="trash" :size="13" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <EmptyState v-if="!firstLoad && table.isEmpty" icon="folder" title="Документов не найдено" hint="Попробуйте изменить запрос" />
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
      @archived="table.reload()"
    />

    <ModalBase v-if="uploadOpen" title="Загрузка документа" @close="closeUpload">
      <form @submit.prevent="submitUpload">
        <div class="field">
          <label for="doc-file">Файлы</label>
          <input id="doc-file" class="input" type="file" multiple @change="addFiles($event.target.files)">
          <span class="muted" style="font-size: 12px">
            Можно перетащить файлы в окно — они загружаются по очереди
          </span>
        </div>

        <div v-if="uploadForm.files.length" class="field">
          <label>Список файлов ({{ uploadForm.files.length }})</label>
          <div v-for="(item, index) in uploadForm.files" :key="item.id" class="upload-item">
            <input v-model="item.title" class="input" type="text" maxlength="255" placeholder="Название документа">
            <div class="muted" style="font-size: 12px">
              {{ item.file.name }} · {{ fmtSize(item.file.size) }}
            </div>
            <button class="btn btn-sm btn-danger" type="button" title="Убрать файл" @click="removeFile(index)">
              <AppIcon name="trash" :size="12" />
            </button>
          </div>
        </div>

        <div class="field">
          <label for="doc-category">Категория (папка)</label>
          <input id="doc-category" v-model="uploadForm.category" class="input" type="text" list="doc-cats">
          <datalist id="doc-cats">
            <option v-for="c in portal.documentCategories" :key="c" :value="c" />
          </datalist>
        </div>

        <div class="field">
          <label for="doc-description">Описание</label>
          <MarkdownEditor
            id="doc-description"
            v-model="uploadForm.description"
            label="Описание документа"
            :rows="4"
            placeholder="Кратко о содержимом файла"
          />
        </div>

        <div style="display: flex; gap: 8px; justify-content: flex-end">
          <button class="btn" type="button" @click="closeUpload">Отмена</button>
          <button class="btn btn-primary" type="submit" :disabled="uploading || !uploadForm.files.length">
            {{ uploading ? 'Загрузка…' : (uploadForm.files.length > 1 ? `Загрузить (${uploadForm.files.length})` : 'Загрузить') }}
          </button>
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

    <div v-if="dragActive" class="drop-hint">
      <AppIcon name="upload" :size="18" /> Отпустите файлы — они попадут в окно загрузки
    </div>
  </div>
</template>

<style scoped>
/* Зона приёма перетаскиваемых файлов: подсветка на время перетаскивания. */
.documents-drop { position: relative; }
.documents-drop-active { outline: 2px dashed var(--color-primary); outline-offset: 8px; border-radius: 10px; }
.drop-hint {
  position: fixed;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  z-index: 120;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 18px;
  border-radius: 10px;
  background: var(--color-surface, #fff);
  color: var(--color-primary);
  border: 1px dashed var(--color-primary);
  box-shadow: var(--shadow-2, 0 10px 30px rgba(0, 0, 0, 0.18));
  font-size: 13px;
  pointer-events: none;
}
/* Архивные документы приглушены. */
.doc-archived { opacity: 0.6; }
/* Описание документа в списке: не больше двух строк, разметка отрисована. */
.doc-description {
  max-width: 320px;
  font-size: 12px;
  color: var(--color-text-muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.doc-description :deep(p) { margin: 0; }
/* Фрагмент найденного текста содержимого: приглушённый, не больше двух строк. */
.doc-snippet { margin-top: 3px; max-width: 380px; }
.doc-snippet-label { font-size: 11px; color: var(--color-text-muted); }
.doc-snippet-text {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 12px;
  font-style: italic;
  color: var(--color-text-muted);
}
/* Строка файла в окне загрузки. */
.upload-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  margin-bottom: 8px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm, 6px);
}
</style>
