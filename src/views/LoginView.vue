<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ORG_NAME } from '../config/orgName'
import { useAuthStore } from '../stores/authStore'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()

const login = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    await auth.login(login.value.trim(), password.value)
    router.push(route.query.redirect ? String(route.query.redirect) : { name: 'home' })
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось войти'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <div class="panel">
      <div class="login-logo">Корпоративный портал</div>
      <div class="login-sub">{{ ORG_NAME }} — вход в систему</div>
      <p v-if="route.query.session === 'expired'" class="login-error">Сессия истекла — войдите заново</p>
      <form @submit.prevent="submit">
        <div class="field">
          <label for="login">Логин</label>
          <input id="login" v-model="login" class="input" autocomplete="username" autofocus />
        </div>
        <div class="field">
          <label for="password">Пароль</label>
          <input id="password" v-model="password" type="password" class="input" autocomplete="current-password" />
        </div>
        <p v-if="error" class="login-error">{{ error }}</p>
        <button class="btn" type="submit" :disabled="busy" style="width: 100%">
          {{ busy ? 'Вход…' : 'Войти' }}
        </button>
      </form>
      <div class="hint-cards">
        <span>Демо: admin / admin123 · demo / demo123</span>
      </div>
    </div>
  </div>
</template>
