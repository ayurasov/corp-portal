<script setup>
import { computed } from 'vue'

import { getAvatarColor, getInitials } from '../../utils/avatar'

const props = defineProps({
  fullName: { type: String, required: true },
  photoUrl: { type: String, default: null },
  size: { type: String, default: '' }, // '', 'sm', 'lg'
})

const initials = computed(() => getInitials(props.fullName))
const color = computed(() => getAvatarColor(props.fullName))
</script>

<template>
  <div class="avatar" :class="size ? `avatar-${size}` : ''" :style="{ background: color }" :aria-label="fullName">
    <img v-if="photoUrl" :src="photoUrl" :alt="fullName" loading="lazy">
    <template v-else>{{ initials }}</template>
  </div>
</template>
