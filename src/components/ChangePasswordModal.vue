<script setup>
/** Смена собственного пароля (для доменных учёток — сообщение о домене). */
import { computed, ref } from 'vue'

import AppIcon from './common/AppIcon.vue'
import ModalBase from './common/ModalBase.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'

const auth = useAuthStore()
const toast = useToastStore()

const currentPassword = ref('')
const newPassword = ref('')
const repeat = ref('')
const error = ref('')
const saving = ref(false)

const isLdap = computed(() => auth.user?.authSource === 'ldap')

async function submit() {
  error.value = ''
  if (newPassword.value !== repeat.value) {
    error.value = 'Новые пароли не совпадают'
    return
  }
  saving.value = true
  try {
    await repo.changePassword({
      currentPassword: currentPassword.value,
      newPassword: newPassword.value,
    })
    toast.push('Пароль изменён')
    currentPassword.value = newPassword.value = repeat.value = ''
    emit('close')
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось изменить пароль'
  } finally {
    saving.value = false
  }
}
const emit = defineEmits(['close'])
</script>

<template>
  <ModalBase title="Смена пароля" @close="emit('close')">
    <div v-if="isLdap" class="card card-pad" style="background: #fdf6ec; border-color: #f0d9b5; margin-bottom: 14px; font-size: 13px">
      <AppIcon name="info" :size="14" style="display: inline-block; vertical-align: -2px; color: var(--color-warning)" />
      Ваша учётная запись управляется доменом — пароль меняется средствами домена.
    </div>
    <form v-else @submit.prevent="submit">
      <div class="field">
        <label for="cp-current">Текущий пароль</label>
        <input id="cp-current" v-model="currentPassword" class="input" type="password" autocomplete="current-password" autofocus>
      </div>
      <div class="field">
        <label for="cp-new">Новый пароль</label>
        <input id="cp-new" v-model="newPassword" class="input" type="password" autocomplete="new-password">
        <span class="muted" style="font-size: 12px">Минимум 8 символов, 3 из 4 классов (строчные, заглавные, цифры, спецсимволы)</span>
      </div>
      <div class="field">
        <label for="cp-repeat">Повторите новый пароль</label>
        <input id="cp-repeat" v-model="repeat" class="input" type="password" autocomplete="new-password">
      </div>
      <p v-if="error" class="login-error">{{ error }}</p>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="emit('close')">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Сохранение…' : 'Сменить пароль' }}</button>
      </div>
    </form>
  </ModalBase>
</template>
