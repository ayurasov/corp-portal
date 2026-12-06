<script setup>
import AppIcon from './AppIcon.vue'

defineProps({
  icon: { type: String, default: 'info' },
  title: { type: String, default: 'Здесь пока ничего нет' },
  hint: { type: String, default: '' },
})
</script>

<template>
  <div class="empty-state">
    <AppIcon class="empty-icon" :name="icon" :size="34" />
    <div class="empty-title">{{ title }}</div>
    <div v-if="hint" class="empty-hint">{{ hint }}</div>
    <slot />
  </div>
</template>
