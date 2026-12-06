<script setup>
import { computed } from 'vue'

const props = defineProps({
  actionStatus: { type: String, required: true },
  approvalStatus: { type: String, default: '' },
})

const actionClass = computed(() => {
  if (props.actionStatus === 'ДЕЙСТВУЕТ') return 'badge-ok'
  return 'badge-danger'
})

const approvalClass = computed(() => {
  if (props.approvalStatus === 'УТВЕРЖДЕН') return 'badge-ok'
  if (props.approvalStatus === 'НА УТВЕРЖДЕНИИ') return 'badge-warn'
  return 'badge-muted'
})
</script>

<template>
  <span class="badge" :class="actionClass">{{ actionStatus }}</span>
  <span v-if="approvalStatus" class="badge" :class="approvalClass">{{ approvalStatus }}</span>
</template>
