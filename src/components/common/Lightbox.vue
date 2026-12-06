<script setup>
/**
 * Полноэкранный просмотрщик изображений (по паттерну viewer-оверлея
 * AttachmentGallery из todo-planner): Esc/фон — закрыть, кнопка скачать.
 */
import { onBeforeUnmount, onMounted } from 'vue'

import AppIcon from './AppIcon.vue'

const props = defineProps({
  src: { type: String, required: true },
  title: { type: String, default: '' },
  downloadName: { type: String, default: '' },
})
const emit = defineEmits(['close'])

function onKey(e) {
  if (e.key === 'Escape') emit('close')
}
onMounted(() => window.addEventListener('keydown', onKey))
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))
</script>

<template>
  <Teleport to="body">
    <div v-backdrop-close="() => emit('close')" class="viewer-overlay">
      <div class="viewer-bar">
        <AppIcon name="file" :size="16" style="opacity: 0.8" />
        <span class="viewer-title">{{ title }}</span>
        <div style="margin-left: auto; display: flex; gap: 8px">
          <a class="btn btn-ghost" style="color: #fff" :href="src" :download="downloadName || title" @click.stop>
            <AppIcon name="download" :size="16" /> Скачать
          </a>
          <button class="btn btn-ghost btn-icon" style="color: #fff" type="button" aria-label="Закрыть" @click="emit('close')">
            <AppIcon name="close" :size="18" />
          </button>
        </div>
      </div>
      <div class="viewer-body" @click="emit('close')">
        <img :src="src" :alt="title" @click.stop>
      </div>
    </div>
  </Teleport>
</template>
