<script setup>
/** Мастер первого запуска (фаза 14, v1.0.0): пустая база → название организации
 * и первый администратор. После создания хоть одного пользователя мастер закрыт. */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import { repo } from '../repositories'
import { useSettingsStore } from '../stores/settingsStore'

const router = useRouter()
const settings = useSettingsStore()

const status = ref(null)
const busy = ref(false)
const done = ref(false)
const error = ref('')
const fieldErrors = ref({})

const orgName = ref('')
const adminName = ref('')
const adminLogin = ref('')
const adminEmail = ref('')
const password = ref('')
const password2 = ref('')

onMounted(async () => {
  try {
    status.value = await repo.setupStatus()
  } catch {
    error.value = 'Не удалось получить состояние настройки'
  }
})

const canSubmit = computed(() =>
  orgName.value.trim() && adminLogin.value.trim() && password.value && password.value === password2.value)

async function submit() {
  error.value = ''
  fieldErrors.value = {}
  if (password.value !== password2.value) {
    fieldErrors.value = { adminPassword: 'Пароли не совпадают' }
    return
  }
  busy.value = true
  try {
    await repo.runSetup({
      orgName: orgName.value.trim(),
      adminName: adminName.value.trim() || 'Администратор',
      adminLogin: adminLogin.value.trim().toLowerCase(),
      adminEmail: adminEmail.value.trim(),
      adminPassword: password.value,
    })
    done.value = true
    settings.loadPublic()
  } catch (e) {
    fieldErrors.value = e.payload?.errors || {}
    error.value = e.payload?.message || 'Не удалось выполнить настройку'
  } finally {
    busy.value = false
  }
}

function toLogin() {
  router.replace({ name: 'login' })
}
</script>

<template>
  <div class="login-wrap">
    <div class="login-logo-row">
      <div class="brand-logo" style="display: flex">П</div>
      <div>
        <div class="login-title">Корпоративный портал</div>
        <div class="login-sub">Первичная настройка</div>
      </div>
    </div>

    <div v-if="done" class="card card-pad">
      <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 10px">
        <AppIcon name="check" :size="18" style="color: var(--color-success, #22b07d)" />
        <strong>Настройка выполнена</strong>
      </div>
      <p style="margin: 0 0 14px">Организация «{{ orgName }}» и администратор <code>{{ adminLogin }}</code> созданы.</p>
      <button class="btn btn-primary" type="button" style="width: 100%; padding: 9px 12px" @click="toLogin">
        Перейти к входу
      </button>
    </div>

    <div v-else class="card card-pad">
      <p class="muted" style="margin-top: 0">
        Портал запускается впервые. Задайте название организации (оно будет в шапке и на экране входа)
        и учётную запись первого администратора.
      </p>
      <form @submit.prevent="submit">
        <div class="field">
          <label for="org">Название организации</label>
          <input id="org" v-model="orgName" class="input" placeholder="Например: ООО «Ромашка»" autofocus>
          <span v-if="fieldErrors.orgName" class="login-error">{{ fieldErrors.orgName }}</span>
        </div>
        <div class="field">
          <label for="aname">Имя администратора</label>
          <input id="aname" v-model="adminName" class="input" placeholder="Как отображать в интерфейсе">
        </div>
        <div class="field">
          <label for="alogin">Логин администратора</label>
          <input id="alogin" v-model="adminLogin" class="input" autocomplete="username" placeholder="латиница, 3–64 символа">
          <span v-if="fieldErrors.adminLogin" class="login-error">{{ fieldErrors.adminLogin }}</span>
        </div>
        <div class="field">
          <label for="aemail">Email (необязательно)</label>
          <input id="aemail" v-model="adminEmail" class="input" type="email" autocomplete="email">
          <span v-if="fieldErrors.adminEmail" class="login-error">{{ fieldErrors.adminEmail }}</span>
        </div>
        <div class="field">
          <label for="apass">Пароль</label>
          <input id="apass" v-model="password" type="password" class="input" autocomplete="new-password">
          <span class="muted" style="font-size: 12px">Минимум 8 символов, 3 из 4 классов символов</span>
          <span v-if="fieldErrors.adminPassword" class="login-error">{{ fieldErrors.adminPassword }}</span>
        </div>
        <div class="field">
          <label for="apass2">Повторите пароль</label>
          <input id="apass2" v-model="password2" type="password" class="input" autocomplete="new-password">
        </div>
        <p v-if="error" class="login-error">{{ error }}</p>
        <button class="btn btn-primary" type="submit" :disabled="busy || !canSubmit" style="width: 100%; padding: 9px 12px; margin-top: 6px">
          <AppIcon v-if="!busy" name="check" :size="15" />
          {{ busy ? 'Настройка…' : 'Настроить портал' }}
        </button>
      </form>
      <p v-if="status?.ldapEnabled" class="muted" style="font-size: 12px; margin-bottom: 0">
        Вход по учётной записи домена включён на уровне развёртывания: {{ status.ldapLoginHint }}
      </p>
    </div>
  </div>
</template>
