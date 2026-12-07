<script setup>
/**
 * Универсальное окно предпросмотра файла портала: pdf — встроенный
 * просмотрщик (оригинал или серверная конвертация Office→PDF),
 * картинки — изображение. Используется в «Документах», «Внутренней
 * политике» и «Корреспонденции», чтобы поведение было одинаковым.
 *
 * props.file: { id, title, fileName, mimeType, size, contentUrl }
 */
import { computed, onBeforeUnmount, ref, watch } from 'vue'

import AppIcon from './AppIcon.vue'
import ModalBase from './ModalBase.vue'

const props = defineProps({
  file: { type: Object, required: true },
})
const emit = defineEmits(['close'])

const PREVIEW_IMAGE = ['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp']
const PREVIEW_OFFICE = ['doc', 'docx', 'rtf', 'odt', 'xls', 'xlsx', 'ods', 'csv',
                        'ppt', 'pptx', 'odp', 'txt']

const ext = (name) => (name || '').split('.').pop().toLowerCase()

const kind = computed(() => {
  if (PREVIEW_IMAGE.includes(props.file.mimeType)) return 'image'
  if (props.file.mimeType === 'application/pdf' || PREVIEW_OFFICE.includes(ext(props.file.fileName))) return 'pdf'
  return 'none'
})

const previewUrl = computed(() => {
  if (kind.value !== 'pdf') return props.file.contentUrl
  if (props.file.mimeType === 'application/pdf') return props.file.contentUrl
  return `/api/documents/${props.file.id}/preview`
})

// Конвертация Office→PDF на сервере занимает время: сначала запрашиваем
// PDF через fetch (виден статус и текст ошибки 422), показываем iframe
// из blob-адреса — без двойной загрузки
const loading = ref(false)
const failed = ref('')
const objectUrl = ref('')
const displayUrl = computed(() => objectUrl.value || previewUrl.value)

async function loadPdf() {
  if (previewUrl.value === props.file.contentUrl) return // оригинальный pdf — сразу
  loading.value = true
  failed.value = ''
  try {
    const { buildApiUrl, resolveApiBaseUrl } = await import('../../config/apiBaseUrl')
    const resp = await fetch(buildApiUrl(resolveApiBaseUrl(), previewUrl.value.replace(/^\/api/, '')), {
      credentials: 'include',
    })
    if (!resp.ok) {
      let message = 'Формат не поддерживается для просмотра — скачайте файл'
      try { message = (await resp.json()).message || message } catch { /* не JSON */ }
      failed.value = message
      return
    }
    const blob = await resp.blob()
    if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
    objectUrl.value = URL.createObjectURL(blob.type === 'application/pdf' ? blob
      : new Blob([blob], { type: 'application/pdf' }))
  } catch {
    failed.value = 'Не удалось загрузить предпросмотр — скачайте файл'
  } finally {
    loading.value = false
  }
}

watch(() => props.file.id, () => {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
  objectUrl.value = ''
  failed.value = ''
  loading.value = false
  if (kind.value === 'pdf') loadPdf()
}, { immediate: true })

onBeforeUnmount(() => {
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
})

function fmtSize(bytes) {
  if (!bytes) return '—'
  if (bytes > 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + ' МБ'
  return Math.round(bytes / 1024) + ' КБ'
}
</script>

<template>
  <ModalBase :title="file.title || file.fileName" wide fill @close="emit('close')">
    <div class="preview-toolbar">
      <span class="muted preview-meta">{{ file.fileName }} · {{ fmtSize(file.size) }}</span>
      <a class="btn btn-sm" :href="file.contentUrl" :download="file.fileName">
        <AppIcon name="download" :size="13" /> Скачать
      </a>
    </div>

    <div v-if="failed || kind === 'none'" class="preview-loading">
      <AppIcon name="alert" :size="20" />
      <span>{{ failed || 'Этот формат не поддерживается для просмотра — скачайте файл' }}</span>
    </div>

    <div v-else-if="kind === 'pdf'" class="pdf-wrap">
      <div v-if="loading" class="preview-overlay">
        <AppIcon name="clock" :size="20" />
        <span>Готовим предпросмотр — конвертируем документ…</span>
      </div>
      <iframe
        v-if="!loading"
        :src="displayUrl"
        :title="file.title || file.fileName"
      />
    </div>
    <div v-else class="image-wrap">
      <img :src="displayUrl" :alt="file.title || file.fileName">
    </div>
  </ModalBase>
</template>

<style scoped>
/* имя файла слева, «Скачать» справа — одна строка вместо двух */
.preview-toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
  flex: none;
}
.preview-meta {
  font-size: 12px;
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* область просмотра занимает всю оставшуюся высоту окна:
 * и в обычном размере, и в развёрнутом на весь экран */
.pdf-wrap {
  position: relative;
  flex: 1;
  min-height: 320px;
  display: flex;
}
.pdf-wrap iframe {
  flex: 1;
  width: 100%;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  background: #525659;
}

.image-wrap {
  flex: 1;
  min-height: 320px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--color-bg);
  border-radius: var(--radius-sm);
  padding: 12px;
  overflow: auto;
}
.image-wrap img {
  max-width: 100%;
  max-height: 100%;
}

.preview-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  flex: 1;
  min-height: 320px;
  padding: 40px 20px;
  color: var(--color-text-muted);
  background: var(--color-bg);
  border-radius: var(--radius-sm);
  font-size: 13.5px;
  text-align: center;
}

.preview-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  background: var(--color-surface);
  border-radius: var(--radius-sm);
  color: var(--color-text-muted);
  font-size: 13.5px;
}
</style>
