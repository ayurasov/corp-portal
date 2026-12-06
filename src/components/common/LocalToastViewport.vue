<script setup>
import AppIcon from './AppIcon.vue'
import { useToastStore } from '../../stores/toastStore'

const toast = useToastStore()
</script>

<template>
  <Teleport to="body">
    <div class="toast-viewport">
      <TransitionGroup name="fade">
        <div v-for="t in toast.items" :key="t.id" class="toast" :class="`toast-${t.kind}`" role="status">
          <AppIcon class="info-icon" :name="t.kind === 'error' ? 'alert' : 'check'" :size="16" />
          <span style="flex: 1">{{ t.message }}</span>
          <button class="btn btn-ghost btn-icon btn-sm" type="button" aria-label="Скрыть" @click="toast.dismiss(t.id)">
            <AppIcon name="close" :size="13" />
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>
