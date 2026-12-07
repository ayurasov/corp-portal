<script setup>
/**
 * Визуальный редактор текста: панель кнопок форматирования, поле ввода и
 * предпросмотр тем же рендерером (`utils/richText`), который показывает текст
 * в портале. Разметку руками набирать не нужно — кнопки вставляют её сами.
 *
 * Компонент работает с `v-model`: наружу отдаётся строка с разметкой,
 * предпросмотр — только для чтения.
 */
import { computed, nextTick, ref } from 'vue'

import { TOOLBAR, applyAction } from '../../utils/markdownEditor'
import RichText from './RichText.vue'

const props = defineProps({
  modelValue: { type: String, default: '' },
  placeholder: { type: String, default: '' },
  rows: { type: Number, default: 8 },
  disabled: { type: Boolean, default: false },
  label: { type: String, default: 'Текст' },
})

const emit = defineEmits(['update:modelValue'])

const textareaEl = ref(null)
/** Режим: 'write' — правка, 'preview' — как текст будет выглядеть. */
const mode = ref('write')

const previewSource = computed(() => props.modelValue)
const isEmpty = computed(() => !String(props.modelValue || '').trim())

/** Применяет действие панели к текущему выделению и возвращает фокус в поле. */
function run(action) {
  if (props.disabled || mode.value !== 'write') return
  const el = textareaEl.value
  const start = el ? el.selectionStart : props.modelValue.length
  const end = el ? el.selectionEnd : props.modelValue.length
  const result = applyAction(props.modelValue, start, end, action)
  emit('update:modelValue', result.text)
  nextTick(() => {
    if (!el) return
    el.focus()
    el.setSelectionRange(result.start, result.end)
  })
}

/** Горячие клавиши: Ctrl/Cmd + B, I, K. */
function onKeydown(event) {
  if (!(event.ctrlKey || event.metaKey) || event.altKey) return
  const action = { b: 'bold', i: 'italic', k: 'link' }[event.key.toLowerCase()]
  if (!action) return
  event.preventDefault()
  run(action)
}
</script>

<template>
  <div class="md-editor" :class="{ disabled: props.disabled }">
    <div class="md-toolbar" role="toolbar" :aria-label="`Форматирование: ${props.label}`">
      <button
        v-for="item in TOOLBAR"
        :key="item.id"
        class="btn btn-ghost btn-sm md-btn"
        type="button"
        :title="item.title"
        :aria-label="item.title"
        :disabled="props.disabled || mode !== 'write'"
        @click="run(item.id)"
      >
        {{ item.label }}
      </button>
      <span class="md-spacer" />
      <button
        class="btn btn-ghost btn-sm"
        type="button"
        :aria-pressed="mode === 'write'"
        :disabled="props.disabled"
        @click="mode = 'write'"
      >
        Текст
      </button>
      <button
        class="btn btn-ghost btn-sm"
        type="button"
        :aria-pressed="mode === 'preview'"
        :disabled="props.disabled"
        @click="mode = 'preview'"
      >
        Предпросмотр
      </button>
    </div>

    <textarea
      v-if="mode === 'write'"
      ref="textareaEl"
      class="input md-textarea"
      :rows="props.rows"
      :value="props.modelValue"
      :placeholder="props.placeholder"
      :aria-label="props.label"
      :disabled="props.disabled"
      @input="emit('update:modelValue', $event.target.value)"
      @keydown="onKeydown"
    />

    <div v-else class="md-preview">
      <RichText v-if="!isEmpty" :source="previewSource" />
      <p v-else class="muted">Предпросмотр появится, когда в тексте что-то будет.</p>
    </div>
  </div>
</template>

<style scoped>
.md-editor { border: 1px solid var(--color-border); border-radius: var(--radius-sm); background: var(--color-surface); }
.md-editor.disabled { opacity: 0.6; }
.md-toolbar {
  display: flex; flex-wrap: wrap; align-items: center; gap: 4px;
  padding: 6px 8px; border-bottom: 1px solid var(--color-border);
}
.md-btn { min-width: 30px; font-weight: 600; }
.md-btn[aria-pressed='true'],
.md-toolbar .btn[aria-pressed='true'] { background: var(--color-surface-alt, #f1f3f8); }
.md-spacer { flex: 1 1 auto; }
.md-textarea {
  width: 100%; border: 0; border-radius: 0 0 var(--radius-sm) var(--radius-sm);
  resize: vertical; font: inherit; line-height: 1.55;
}
.md-textarea:focus { outline: none; }
.md-preview { padding: 10px 12px; min-height: 96px; }
</style>
