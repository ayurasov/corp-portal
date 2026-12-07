<script setup>
/** Карточка положения: метаданные реестра + прикреплённые файлы документов.
 * Загружается по id — карточка открывается из любого раздела,
 * в том числе с другой страницы реестра. */
import { computed, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import AttachmentGallery from '../common/AttachmentGallery.vue'
import EmptyState from '../common/EmptyState.vue'
import FilePreviewModal from '../common/FilePreviewModal.vue'
import ModalBase from '../common/ModalBase.vue'
import RichText from '../common/RichText.vue'
import StatusBadge from '../StatusBadge.vue'
import { repo } from '../../repositories'
import { useUiStore } from '../../stores/uiStore'
import { formatSize } from '../../utils/formatters'

const props = defineProps({
  policyId: { type: Number, required: true },
})

const ui = useUiStore()

const policy = ref(null)
const files = ref([])
const previewFile = ref(null)

watch(() => props.policyId, async (id) => {
  policy.value = null
  files.value = []
  try {
    policy.value = await repo.policy(id)
    const data = await repo.documents({ policyId: id, perPage: 200 })
    files.value = data.items
  } catch {
    files.value = []
  }
}, { immediate: true })

const PREVIEW_IMAGE = ['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp']
const PREVIEW_OFFICE = ['doc', 'docx', 'rtf', 'odt', 'xls', 'xlsx', 'ods', 'csv',
                        'ppt', 'pptx', 'odp', 'txt']

function canPreview(f) {
  if (!f.contentUrl) return false
  return f.mimeType === 'application/pdf' || PREVIEW_IMAGE.includes(f.mimeType)
    || PREVIEW_OFFICE.includes((f.fileName || '').split('.').pop().toLowerCase())
}

/**
 * Файлы для галереи: изображения и видео идут плиткой с полноэкранным
 * просмотром, остальные (pdf, офисные документы) — отдельным списком.
 */
const galleryItems = computed(() => files.value.map((f) => ({
  id: f.id,
  name: f.title || f.fileName,
  size: f.size,
  mimeType: f.mimeType,
  contentUrl: f.contentUrl,
  fileName: f.fileName,
  canDelete: false,
})))

const galleryMedia = computed(() => galleryItems.value.filter((f) =>
  f.mimeType?.startsWith('image/') || f.mimeType?.startsWith('video/')))
const galleryDocs = computed(() => galleryItems.value.filter((f) => !galleryMedia.value.includes(f)))
</script>

<template>
  <ModalBase :title="policy?.title || 'Положение'" wide @close="ui.closePolicy()">
    <template v-if="policy">
      <div style="display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 16px">
        <StatusBadge :action-status="policy.actionStatus" :approval-status="policy.approvalStatus" />
        <span class="tag">{{ policy.docType }}</span>
        <span v-if="policy.number" class="tag">№ {{ policy.number }}</span>
        <span class="tag">версия {{ policy.version }}</span>
      </div>

      <div class="info-grid" style="margin-bottom: 16px">
        <div class="info-item">
          <AppIcon class="info-icon" name="folder" :size="16" />
          <div>
            <div class="info-label">Раздел</div>
            <div class="info-value">{{ policy.section || '—' }}</div>
          </div>
        </div>
        <div class="info-item">
          <AppIcon class="info-icon" name="users" :size="16" />
          <div>
            <div class="info-label">Ответственный</div>
            <div class="info-value">{{ policy.responsible || '—' }}</div>
          </div>
        </div>
        <div v-if="policy.focusGroups.length" class="info-item">
          <AppIcon class="info-icon" name="team" :size="16" />
          <div>
            <div class="info-label">Фокус-группы</div>
            <div class="info-value">{{ policy.focusGroups.join(', ') }}</div>
          </div>
        </div>
      </div>

      <h4 style="margin: 0 0 8px; font-size: 14px">Описание</h4>
      <div style="margin: 0 0 18px; font-size: 13.5px; line-height: 1.55; color: #374151">
        <RichText v-if="policy.description" :source="policy.description" />
        <span v-else>—</span>
      </div>

      <h4 style="margin: 0 0 8px; font-size: 14px">Файлы</h4>
      <EmptyState v-if="!files.length" icon="file" title="Файлы не прикреплены" hint="Загрузить файл можно в разделе «Документы»" />
      <template v-else>
      <AttachmentGallery
        v-if="galleryMedia.length"
        :items="galleryMedia"
        :deletable="false"
        delete-message="будет удалён из библиотеки документов."
      />
      <div v-if="galleryDocs.length" class="card" style="padding: 0">
        <table class="grid">
          <tbody>
            <tr v-for="f in galleryDocs" :key="f.id">
              <td style="width: 40px"><AppIcon name="file" :size="16" style="color: var(--color-primary)" /></td>
              <td>
                <div style="font-weight: 600">{{ f.title }}</div>
                <div class="muted" style="font-size: 12px">{{ f.fileName }} · {{ formatSize(f.size) }}</div>
              </td>
              <td style="width: 140px; text-align: right; white-space: nowrap">
                <button v-if="canPreview(f)" class="btn btn-sm" type="button" title="Предпросмотр" @click="previewFile = f">
                  <AppIcon name="search" :size="13" /> Открыть
                </button>
                <a v-if="f.contentUrl" class="btn btn-sm" :href="f.contentUrl" :download="f.fileName" title="Скачать">
                  <AppIcon name="download" :size="13" />
                </a>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      </template>
    </template>
  </ModalBase>

  <FilePreviewModal v-if="previewFile" :file="previewFile" @close="previewFile = null" />
</template>
