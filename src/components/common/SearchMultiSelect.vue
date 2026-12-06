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
</script>

<template>
  <div v-click-outside="() => (open = false)" class="multiselect">
    <div class="card multiselect-trigger" style="padding: 4px 10px" @click.prevent="open = !open">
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
      <span v-else class="muted" style="font-size: 13px">{{ placeholder }}</span>
      <AppIcon name="chevronDown" :size="14" style="margin-left: auto; color: var(--color-text-muted)" />
    </div>
    <div v-if="open" class="card multiselect-dropdown">
      <input v-model="query" class="input multiselect-search" type="text" :placeholder="searchPlaceholder" />
      <div v-if="!filtered.length" class="muted" style="padding: 8px 10px; font-size: 13px">Ничего не найдено</div>
      <div
        v-for="o in filtered"
        :key="o.id"
        class="multiselect-option"
        @click.prevent="toggle(o.id)"
      >
        <AppIcon :name="selectedIds.has(String(o.id)) ? 'check' : 'plus'" :size="14" :style="{ visibility: selectedIds.has(String(o.id)) ? 'visible' : 'hidden' }" />
        <span>{{ o.label }}</span>
      </div>
    </div>
  </div>
</template>
