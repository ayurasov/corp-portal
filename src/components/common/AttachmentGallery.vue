<script setup>
/**
 * Галерея вложений: изображения и видео — плиткой, остальные файлы — строками.
 * Перенос из todo-planner/src/components/common/AttachmentGallery.vue.
 *
 * Отличия от эталона:
 *  — полноэкранный просмотр берётся из портала (common/Lightbox.vue), а не из
 *    собственного оверлея; видео открывается в новой вкладке (Lightbox показывает
 *    только изображения);
 *  — удаление подтверждается через единый слой подтверждений (common/ConfirmModal.vue),
 *    сама операция выполняет родитель (событие delete);
 *  — тип элемента: { id, name, size?, mimeType?, url | contentUrl?, isImage?, isVideo? }.
 */
import { computed, ref } from 'vue'

import { formatSize } from '../../utils/formatters'
import AppIcon from './AppIcon.vue'
import ConfirmModal from './ConfirmModal.vue'
import FileErrorList from './FileErrorList.vue'
import Lightbox from './Lightbox.vue'

const props = defineProps({
  items: { type: Array, default: () => [] },
  deletable: { type: Boolean, default: true },
  compact: { type: Boolean, default: false },
  deleteMessage: { type: String, default: 'будет удалён из документа.' },
  uploads: { type: Array, default: () => [] },
  errors: { type: Array, default: () => [] },
})
const emit = defineEmits(['delete', 'dismiss-error'])

const viewer = ref(null)
const pendingDelete = ref(null)

/** Адрес файла: contentUrl — основное поле портала, url — запасное. */
function src(item) {
  return item?.contentUrl || item?.url || ''
}

function extensionOf(name) {
  const parts = String(name || '').split('.')
  return parts.length > 1 ? parts.pop().toLowerCase() : ''
}

function isImage(item) {
  if (item?.isImage === true) return true
  if (item?.isImage === false) return false
  const mime = String(item?.mimeType || '')
  if (mime) return mime.startsWith('image/')
  return ['jpg', 'jpeg', 'png', 'gif', 'webp', 'svg', 'bmp'].includes(extensionOf(item?.name))
}

function isVideo(item) {
  if (item?.isVideo === true) return true
  if (item?.isVideo === false) return false
  const mime = String(item?.mimeType || '')
  if (mime) return mime.startsWith('video/')
  return ['mp4', 'webm', 'mov', 'mkv', 'avi'].includes(extensionOf(item?.name))
}

const media = computed(() => props.items.filter((item) => isImage(item) || isVideo(item)))
const files = computed(() => props.items.filter((item) => !isImage(item) && !isVideo(item)))

/** Файл удаляется, если разрешён общий флаг и на элементе нет запрета. */
function canDelete(item) {
  return props.deletable && item?.canDelete !== false
}

/** Изображения — в просмотрщик портала, видео — в новой вкладке. */
function open(item) {
  if (isVideo(item)) {
    window.open(src(item), '_blank', 'noopener')
    return
  }
  viewer.value = item
}

function confirmDelete() {
  const item = pendingDelete.value
  pendingDelete.value = null
  if (!item) return
  if (viewer.value?.id === item.id) viewer.value = null
  emit('delete', item)
}
</script>

<template>
  <div class="attachment-gallery" :class="{ compact }">
    <div v-if="media.length" class="media-grid">
      <div v-for="item in media" :key="item.id" class="media-tile" data-testid="attachment-media">
        <button
          type="button"
          class="media-open"
          :aria-label="`Открыть ${item.name}`"
          @click="open(item)"
        >
          <img
            v-if="isImage(item)"
            :src="src(item)"
            :alt="item.name"
            loading="lazy"
            decoding="async"
          />
          <template v-else>
            <video :src="`${src(item)}#t=0.1`" preload="metadata" muted playsinline tabindex="-1" aria-hidden="true" />
            <span class="play-badge" aria-hidden="true" />
          </template>
        </button>
        <span class="media-caption" :title="item.name">{{ item.name }}</span>
        <button
          v-if="canDelete(item)"
          type="button"
          class="tile-delete"
          :aria-label="`Удалить ${item.name}`"
          title="Удалить"
          @click="pendingDelete = item"
        >
          <AppIcon name="close" :size="11" />
        </button>
      </div>
    </div>

    <ul v-if="files.length" class="file-list">
      <li v-for="item in files" :key="item.id" class="file-row" data-testid="attachment-file">
        <span class="file-ext">{{ extensionOf(item.name) || 'файл' }}</span>
        <div class="file-main">
          <a
            class="file-name"
            :href="src(item)"
            :download="item.name"
            target="_blank"
            rel="noopener"
            :title="item.name"
          >
            {{ item.name }}
          </a>
          <span v-if="item.size" class="file-meta">{{ formatSize(item.size) }}</span>
        </div>
        <a
          class="icon-action"
          :href="src(item)"
          :download="item.name"
          :aria-label="`Скачать ${item.name}`"
          title="Скачать"
        >
          <AppIcon name="download" :size="14" />
        </a>
        <button
          v-if="canDelete(item)"
          type="button"
          class="icon-action danger"
          :aria-label="`Удалить ${item.name}`"
          title="Удалить"
          @click="pendingDelete = item"
        >
          <AppIcon name="trash" :size="14" />
        </button>
      </li>
    </ul>

    <ul v-if="uploads.length" class="upload-list" aria-live="polite">
      <li v-for="item in uploads" :key="item.id" class="upload-row" data-testid="attachment-uploading">
        <span class="upload-name">{{ item.name }}</span>
        <span class="upload-track">
          <span class="upload-fill" :style="{ width: `${Math.round((item.progress || 0) * 100)}%` }" />
        </span>
        <span class="upload-percent">{{ Math.round((item.progress || 0) * 100) }}%</span>
      </li>
    </ul>

    <FileErrorList class="attach-errors" :messages="errors" @dismiss="emit('dismiss-error', $event)" />

    <Lightbox
      v-if="viewer"
      :src="src(viewer)"
      :title="viewer.name"
      :download-name="viewer.name"
      @close="viewer = null"
    />

    <ConfirmModal
      v-if="pendingDelete"
      title="Удалить файл?"
      :message="`«${pendingDelete.name}» ${deleteMessage}`"
      @confirm="confirmDelete"
      @cancel="pendingDelete = null"
    />
  </div>
</template>

<style scoped>
.media-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; margin-bottom: 8px; }
.media-tile { position: relative; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.media-open {
  position: relative; display: block; width: 100%; aspect-ratio: 4 / 3; padding: 0;
  border: 1px solid var(--color-border); border-radius: var(--radius-md);
  overflow: hidden; background: var(--color-bg); cursor: zoom-in;
}
.media-open:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.media-open img, .media-open video { width: 100%; height: 100%; object-fit: cover; display: block; pointer-events: none; }
/* Значок «play» нарисован CSS-треугольником: в наборе иконок портала нет play. */
.play-badge {
  position: absolute; inset: 0; margin: auto; width: 34px; height: 34px;
  border-radius: 50%; background: rgba(20, 25, 40, 0.6);
}
.play-badge::after {
  content: ''; display: block; margin-left: 3px;
  border-left: 12px solid #fff; border-top: 8px solid transparent; border-bottom: 8px solid transparent;
}
.media-caption { font-size: 11px; color: var(--color-text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.file-list, .upload-list { list-style: none; margin: 0 0 6px; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.file-row { display: flex; align-items: center; gap: 10px; padding: 6px 6px 6px 8px; border-radius: var(--radius-md); }
.file-row:hover { background: var(--color-bg); }
.file-ext {
  flex-shrink: 0; width: 34px; height: 34px; border-radius: var(--radius-sm);
  display: flex; align-items: center; justify-content: center;
  font-size: 9.5px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.02em;
  background: var(--color-bg); color: var(--color-text-muted);
}
.file-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.file-name { font-size: 13px; color: var(--color-text); text-decoration: none; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.file-name:hover { color: var(--color-primary); text-decoration: underline; }
.file-meta { font-size: 11px; color: var(--color-text-muted); }
.icon-action {
  flex-shrink: 0; width: 30px; height: 30px; border-radius: var(--radius-sm); border: none;
  background: transparent; color: var(--color-text-muted);
  display: inline-flex; align-items: center; justify-content: center; cursor: pointer; opacity: 0.7;
}
.file-row:hover .icon-action, .icon-action:focus-visible { opacity: 1; }
.icon-action:hover { background: var(--color-bg); color: var(--color-text); }
.icon-action.danger:hover { background: rgba(229, 72, 77, 0.12); color: var(--color-danger); }

.upload-row { display: grid; grid-template-columns: minmax(0, 1fr) 90px 36px; align-items: center; gap: 8px; font-size: 12px; padding: 4px 8px; }
.upload-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.upload-track { height: 4px; border-radius: 4px; background: var(--color-bg); overflow: hidden; }
.upload-fill { display: block; height: 100%; background: var(--color-primary); transition: width 0.2s; }
.upload-percent { text-align: right; color: var(--color-text-muted); font-variant-numeric: tabular-nums; }

.tile-delete {
  position: absolute; top: 4px; right: 4px; width: 22px; height: 22px; border: none;
  border-radius: 50%; background: rgba(20, 25, 40, 0.55); color: #fff;
  display: none; align-items: center; justify-content: center; cursor: pointer;
}
.media-tile:hover .tile-delete, .tile-delete:focus-visible { display: inline-flex; }
.compact .media-grid { grid-template-columns: repeat(auto-fill, minmax(84px, 1fr)); gap: 6px; }
.compact .file-row { padding: 4px 4px 4px 6px; }
.compact .file-ext { width: 28px; height: 28px; }
.attach-errors { margin: 6px 0 2px; }

@media (max-width: 720px) {
  .media-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
  .icon-action { width: 40px; height: 40px; opacity: 1; }
  .tile-delete { display: inline-flex; width: 28px; height: 28px; }
}
</style>
