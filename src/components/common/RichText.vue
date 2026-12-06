<script setup>
/** Отрисцовка markdown-текста извещений (sanitized — см. utils/richText). */
import { computed } from 'vue'

import { renderRichText } from '../../utils/richText'

const props = defineProps({
  source: { type: String, default: '' },
})

const html = computed(() => renderRichText(props.source))
</script>

<template>
  <!-- eslint-disable-next-line vue/no-v-html — контент экранируется в renderRichText -->
  <div class="rich-text" v-html="html" />
</template>

<style scoped>
.rich-text :deep(p) { margin: 0 0 6px; }
.rich-text :deep(p:last-child) { margin-bottom: 0; }
.rich-text :deep(ul) { margin: 4px 0 6px; padding-left: 20px; }
.rich-text :deep(li) { margin: 2px 0; }
.rich-text :deep(a) { color: var(--color-primary-dark); }
</style>
