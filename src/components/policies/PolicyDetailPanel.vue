<script setup>
/** Карточка положения: метаданные реестра + прикреплённые файлы документов. */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import FilePreviewModal from '../common/FilePreviewModal.vue'
import ModalBase from '../common/ModalBase.vue'
import StatusBadge from '../StatusBadge.vue'
import { usePortalStore } from '../../stores/portalStore'
import { useUiStore } from '../../stores/uiStore'

const props = defineProps({
  policyId: { type: Number, required: true },
})

const portal = usePortalStore()
const ui = useUiStore()

const policy = computed(() => portal.policies.find((p) => p.id === props.policyId))
const files = ref([])
const previewFile = ref(null)

onMounted(async () => {
  const { repo } = await import('../../repositories')
  try {
    const data = await repo.documents({ policyId: props.policyId })
    files.value = data.items
  } catch {
    files.value = []
  }
})

function fmtSize(bytes) {
  if (bytes > 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + ' МБ'
  return Math.round(bytes / 1024) + ' КБ'
}

const PREVIEW_IMAGE = ['image/png', 'image/jpeg', 'image/gif', 'image/webp', 'image/bmp']
const PREVIEW_OFFICE = ['doc', 'docx', 'rtf', 'odt', 'xls', 'xlsx', 'ods', 'csv',
                        'ppt', 'pptx', 'odp', 'txt']

function canPreview(f) {
  if (!f.contentUrl) return false
  return f.mimeType === 'application/pdf' || PREVIEW_IMAGE.includes(f.mimeType)
    || PREVIEW_OFFICE.includes((f.fileName || '').split('.').pop().toLowerCase())
}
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
      <p style="margin: 0 0 18px; font-size: 13.5px; line-height: 1.55; color: #374151">{{ policy.description || '—' }}</p>

      <h4 style="margin: 0 0 8px; font-size: 14px">Файлы</h4>
      <EmptyState v-if="!files.length" icon="file" title="Файлы не прикреплены" hint="Загрузить файл можно в разделе «Документы»" />
      <div v-else class="card" style="padding: 0">
        <table class="grid">
          <tbody>
            <tr v-for="f in files" :key="f.id">
              <td style="width: 40px"><AppIcon name="file" :size="16" style="color: var(--color-primary)" /></td>
              <td>
                <div style="font-weight: 600">{{ f.title }}</div>
                <div class="muted" style="font-size: 12px">{{ f.fileName }} · {{ fmtSize(f.size) }}</div>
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
  </ModalBase>

  <FilePreviewModal v-if="previewFile" :file="previewFile" @close="previewFile = null" />
</template>
