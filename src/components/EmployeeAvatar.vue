<script setup>
import { computed } from 'vue'

const props = defineProps({
  fullName: { type: String, required: true },
  photoUrl: { type: String, default: null },
})

// Аватар из инициалов: фото — персональные данные, в демо-стенде не используем
const initials = computed(() =>
  props.fullName
    .split(/\s+/)
    .filter((w) => /[А-ЯA-Z]/.test(w[0] || ''))
    .slice(0, 2)
    .map((w) => w[0])
    .join(''),
)
</script>

<template>
  <img v-if="photoUrl" class="avatar" :src="photoUrl" :alt="fullName" />
  <div v-else class="avatar" :aria-label="fullName">{{ initials }}</div>
</template>
