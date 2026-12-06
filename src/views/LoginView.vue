<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import { ORG_NAME } from '../config/orgName'
import { useAuthStore } from '../stores/authStore'
import { useSettingsStore } from '../stores/settingsStore'

const auth = useAuthStore()
const router = useRouter()
const route = useRoute()
const settings = useSettingsStore()

const loginHint = ref('')

onMounted(async () => {
  settings.loadPublic()
  try {
    const { repo } = await import('../repositories')
    const data = await repo.loginHint()
    if (data?.loginHint) loginHint.value = data.loginHint
  } catch { /* подсказка необязательна */ }
})
const orgLabel = computed(() => settings.orgName || ORG_NAME)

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
    <div class="login-logo-row">
      <div class="brand-logo" style="display: flex">П</div>
      <div>
        <div class="login-title">Корпоративный портал</div>
        <div class="login-sub">{{ orgLabel }} — вход в систему</div>
      </div>
    </div>
    <div class="card card-pad">
      <p v-if="route.query.session === 'expired'" class="login-error">Сессия истекла — войдите заново</p>
      <form @submit.prevent="submit">
        <div class="field">
          <label for="login">Логин</label>
          <input id="login" v-model="login" class="input" autocomplete="username" autofocus>
          <span v-if="loginHint" class="muted" style="font-size: 12px">{{ loginHint }}</span>
        </div>
        <div class="field">
          <label for="password">Пароль</label>
          <input id="password" v-model="password" type="password" class="input" autocomplete="current-password">
        </div>
        <p v-if="error" class="login-error">{{ error }}</p>
        <button class="btn btn-primary" type="submit" :disabled="busy" style="width: 100%; padding: 9px 12px; margin-top: 6px">
          <AppIcon v-if="!busy" name="logout" :size="15" style="transform: rotate(180deg)" />
          {{ busy ? 'Вход…' : 'Войти' }}
        </button>
      </form>
      <div class="hint-cards">Демо-доступы стенда: admin / admin123 · demo / demo123</div>
    </div>
  </div>
</template>
