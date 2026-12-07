<script setup>
/** Отрисцовка markdown-текста извещений и описаний (sanitized — см. utils/richText). */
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
.rich-text :deep(ul),
.rich-text :deep(ol) { margin: 4px 0 6px; padding-left: 20px; }
.rich-text :deep(li) { margin: 2px 0; }
.rich-text :deep(a) { color: var(--color-primary-dark); }
.rich-text :deep(h3),
.rich-text :deep(h4),
.rich-text :deep(h5) { margin: 10px 0 4px; font-size: 1.05em; }
.rich-text :deep(blockquote) {
  margin: 6px 0; padding: 4px 10px;
  border-left: 3px solid var(--color-border); color: var(--color-text-muted);
}
.rich-text :deep(code) {
  padding: 1px 4px; border-radius: var(--radius-sm);
  background: var(--color-surface-alt, #f1f3f8); font-size: 0.95em;
}
.rich-text :deep(hr) { border: 0; border-top: 1px solid var(--color-border); margin: 10px 0; }
</style>
