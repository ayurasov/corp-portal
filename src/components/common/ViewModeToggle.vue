<script setup>
/** Переключатель режима представления (карточки/таблица/…). */
import AppIcon from './AppIcon.vue'

defineProps({
  modes: { type: Array, required: true }, // [{ value, label, icon }]
  modelValue: { type: String, required: true },
})
const emit = defineEmits(['update:modelValue'])
</script>

<template>
  <div class="view-toggle" role="tablist">
    <button
      v-for="m in modes"
      :key="m.value"
      type="button"
      role="tab"
      :aria-selected="modelValue === m.value"
      :class="{ active: modelValue === m.value }"
      @click="emit('update:modelValue', m.value)"
    >
      <AppIcon :name="m.icon" :size="14" />
      <span class="view-toggle-label">{{ m.label }}</span>
    </button>
  </div>
</template>
