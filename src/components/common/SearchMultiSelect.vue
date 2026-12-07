<script setup>
/** Мультиселект-фильтр с поиском и чипами (по образцу todo-planner). */
import { computed, ref } from 'vue'

import AppIcon from './AppIcon.vue'

const props = defineProps({
  options: { type: Array, required: true }, // [{ id, label }]
  modelValue: { type: Array, default: () => [] },
  placeholder: { type: String, default: 'Выберите значения' },
  searchPlaceholder: { type: String, default: 'Поиск…' },
})
const emit = defineEmits(['update:modelValue'])

const open = ref(false)
const query = ref('')

const selectedIds = computed(() => new Set(props.modelValue.map(String)))
const filtered = computed(() => {
  const q = query.value.trim().toLowerCase()
  return q ? props.options.filter((o) => o.label.toLowerCase().includes(q)) : props.options
})
const selectedOptions = computed(() =>
  props.options.filter((o) => selectedIds.value.has(String(o.id))),
)

function toggle(id) {
  const s = new Set(selectedIds.value)
  const key = String(id)
  if (s.has(key)) s.delete(key)
  else s.add(key)
  emit('update:modelValue', props.options.filter((o) => s.has(String(o.id))).map((o) => o.id))
}
function remove(id) {
  emit('update:modelValue', props.modelValue.filter((v) => String(v) !== String(id)))
}
/** Сброс выбора (кнопка «Очистить» в выпадающем списке). */
function clear() {
  emit('update:modelValue', [])
}
</script>

<template>
  <div v-click-outside="() => (open = false)" class="multiselect">
    <!-- Триггер: клик по полю открывает список, но и сама кнопка доступна с клавиатуры -->
    <div
      class="card multiselect-trigger"
      :class="{ 'has-value': selectedOptions.length }"
      style="padding: 4px 10px"
      @click.prevent="open = !open"
    >
      <template v-if="selectedOptions.length">
        <div class="chips">
          <span v-for="o in selectedOptions" :key="o.id" class="chip">
            {{ o.label }}
            <button type="button" :aria-label="`Убрать ${o.label}`" @click.stop="remove(o.id)">
              <AppIcon name="close" :size="11" />
            </button>
          </span>
        </div>
      </template>
      <button
        type="button"
        class="ms-toggle"
        aria-haspopup="listbox"
        :aria-expanded="open"
        :aria-label="selectedOptions.length ? 'Изменить выбранные значения' : placeholder"
        @click.stop="open = !open"
      >
        <span v-if="!selectedOptions.length" class="muted" style="font-size: 13px">{{ placeholder }}</span>
        <AppIcon name="chevronDown" :size="14" />
      </button>
    </div>
    <div v-if="open" class="card multiselect-dropdown scroll-thin">
      <input v-model="query" class="input multiselect-search" type="text" :placeholder="searchPlaceholder" />
      <div v-if="!filtered.length" class="muted" style="padding: 8px 10px; font-size: 13px">Ничего не найдено</div>
      <div v-else class="multiselect-list" role="listbox" aria-label="Доступные значения">
        <button
          v-for="o in filtered"
          :key="o.id"
          type="button"
          role="option"
          :aria-selected="selectedIds.has(String(o.id))"
          class="multiselect-option"
          @click.prevent="toggle(o.id)"
        >
          <AppIcon :name="selectedIds.has(String(o.id)) ? 'check' : 'plus'" :size="14" :style="{ visibility: selectedIds.has(String(o.id)) ? 'visible' : 'hidden' }" />
          <span>{{ o.label }}</span>
        </button>
      </div>
      <button v-if="modelValue.length" type="button" class="btn btn-sm btn-ghost ms-clear" @click="clear">Очистить</button>
    </div>
  </div>
</template>

<style scoped>
/* Триггер с выбранными значениями — слегка подсвечен (эталон SearchMultiSelect.vue:79) */
.multiselect-trigger.has-value { border-color: #cfd8ff; background: #f5f7ff; }
html[data-theme='dark'] .multiselect-trigger.has-value { border-color: #3a4a7a; background: #24304a; }

/* Кнопка-триггер: доступна с клавиатуры, Enter и Space открывают список */
.ms-toggle {
  margin-left: auto; display: inline-flex; align-items: center; gap: 6px;
  border: none; background: none; padding: 0; font: inherit; color: var(--color-text-muted); cursor: pointer;
}
.ms-toggle:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }

/* Выпадающий список */
.multiselect-dropdown { display: flex; flex-direction: column; gap: 4px; }
.multiselect-list { display: flex; flex-direction: column; }

/* Пункты списка — настоящие кнопки (роль option) */
.multiselect-option {
  width: 100%; border: none; background: none;
  font-family: inherit; font-size: 13px; color: inherit; text-align: left;
}
.multiselect-option:hover { background: #f0f2f8; }
.multiselect-option:focus-visible { outline: 2px solid var(--color-primary); outline-offset: -2px; }
html[data-theme='dark'] .multiselect-option:hover { background: #232b37; }

/* Кнопка сброса выбора */
.ms-clear { align-self: flex-end; }
</style>
