<script setup>
/** Выбор корреспондента из справочника контрагентов.
 *
 * Поле остаётся текстовым: корреспондента можно ввести вручную (в журнале
 * встречаются названия, которых нет в справочнике). Как только пользователь
 * выбирает организацию из списка, текст подставляется, а ссылка на контрагента
 * передаётся событием update:counterpartyId. Ручной ввод ссылку сбрасывает.
 */
import { onBeforeUnmount, ref, watch } from 'vue'

import AppIcon from './AppIcon.vue'
import { repo } from '../../repositories'

const props = defineProps({
  /** Текст корреспондента. */
  modelValue: { type: String, default: '' },
  /** Ссылка на контрагента (null — не привязан). */
  counterpartyId: { type: [Number, null], default: null },
  inputId: { type: String, default: '' },
  required: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue', 'update:counterpartyId'])

/** Идентификатор списка — уникальный на странице, чтобы aria-controls не дублировались. */
let pickerSeq = 0
const listId = `counterparty-options-${++pickerSeq}`

const text = ref(props.modelValue)
const options = ref([])
const open = ref(false)
const loading = ref(false)
let timer = null
let requestSeq = 0
let closeTimer = null

watch(() => props.modelValue, (value) => {
  if (value !== text.value) text.value = value
})

function search(value) {
  clearTimeout(timer)
  const query = (value || '').trim()
  if (query.length < 2) {
    options.value = []
    open.value = false
    return
  }
  timer = setTimeout(async () => {
    const current = ++requestSeq
    loading.value = true
    try {
      const data = await repo.counterparties({ q: query, perPage: 8 })
      if (current !== requestSeq) return
      options.value = data.items || []
      open.value = options.value.length > 0
    } catch {
      options.value = []
      open.value = false
    } finally {
      if (current === requestSeq) loading.value = false
    }
  }, 300)
}

function onInput(event) {
  const value = event.target.value
  text.value = value
  emit('update:modelValue', value)
  // Текст изменён вручную — прежняя привязка к справочнику больше не верна.
  emit('update:counterpartyId', null)
  search(value)
}

function pick(item) {
  clearTimeout(closeTimer)
  text.value = item.name
  emit('update:modelValue', item.name)
  emit('update:counterpartyId', item.id)
  options.value = []
  open.value = false
}

/** Закрываем список с задержкой: клик по варианту приходит раньше blur. */
function closeSoon() {
  closeTimer = setTimeout(() => { open.value = false }, 150)
}

onBeforeUnmount(() => {
  clearTimeout(timer)
  clearTimeout(closeTimer)
})
</script>

<template>
  <div class="counterparty-picker">
    <input
      :id="inputId"
      class="input"
      type="text"
      :value="text"
      :required="required"
      autocomplete="off"
      role="combobox"
      aria-autocomplete="list"
      :aria-expanded="open"
      :aria-controls="listId"
      @input="onInput"
      @focus="search(text)"
      @blur="closeSoon"
    >
    <div v-if="open" :id="listId" class="card picker-dropdown scroll-thin" role="listbox">
      <button
        v-for="item in options"
        :key="item.id"
        type="button"
        class="picker-option"
        role="option"
        @mousedown.prevent="pick(item)"
      >
        <span class="picker-name">{{ item.name }}</span>
        <span v-if="item.contactPerson || item.phone" class="muted picker-meta">
          {{ [item.contactPerson, item.phone].filter(Boolean).join(' · ') }}
        </span>
      </button>
    </div>
    <div v-if="counterpartyId" class="picker-linked muted">
      <AppIcon name="link" :size="12" /> привязан к справочнику контрагентов
    </div>
  </div>
</template>

<style scoped>
.counterparty-picker { position: relative; }

.picker-dropdown {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 60;
  max-height: 260px;
  overflow-y: auto;
  padding: 4px;
}

.picker-option {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: 6px 8px;
  border: none;
  background: none;
  text-align: left;
  font: inherit;
  color: inherit;
  border-radius: var(--radius-sm);
  cursor: pointer;
}
.picker-option:hover,
.picker-option:focus-visible { background: var(--color-group-bg); }

.picker-name { font-size: 13px; font-weight: 600; overflow-wrap: anywhere; }
.picker-meta { font-size: 12px; }

.picker-linked {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
  font-size: 11.5px;
}
</style>
