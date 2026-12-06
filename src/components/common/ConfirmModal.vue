<script setup>
/** Подтверждение действия вместо window.confirm (паттерн todo-planner). */
import ModalBase from './ModalBase.vue'

defineProps({
  title: { type: String, default: 'Подтверждение' },
  message: { type: String, required: true },
  confirmText: { type: String, default: 'Подтвердить' },
  cancelText: { type: String, default: 'Отмена' },
  danger: { type: Boolean, default: false },
})
const emit = defineEmits(['confirm', 'cancel'])
</script>

<template>
  <ModalBase :title="title" @close="emit('cancel')">
    <p style="margin: 0 0 4px; font-size: 14px; line-height: 1.5">{{ message }}</p>
    <template #footer>
      <button class="btn" type="button" @click="emit('cancel')">{{ cancelText }}</button>
      <button class="btn" :class="danger ? 'btn-danger' : 'btn-primary'" type="button" @click="emit('confirm')">
        {{ confirmText }}
      </button>
    </template>
  </ModalBase>
</template>
