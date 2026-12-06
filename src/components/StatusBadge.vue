<script setup>
import { computed } from 'vue'

const props = defineProps({
  actionStatus: { type: String, required: true },
  approvalStatus: { type: String, default: '' },
})

const actionClass = computed(() =>
  props.actionStatus === 'ДЕЙСТВУЕТ' ? 'badge-success' : 'badge-urgent',
)

const approvalClass = computed(() => {
  if (props.approvalStatus === 'УТВЕРЖДЕН') return 'badge-success'
  if (props.approvalStatus === 'НА УТВЕРЖДЕНИИ') return 'badge-high'
  return 'badge-low'
})
</script>

<template>
  <span class="badge" :class="actionClass">{{ actionStatus }}</span>
  <span v-if="approvalStatus" class="badge" :class="approvalClass">{{ approvalStatus }}</span>
</template>
