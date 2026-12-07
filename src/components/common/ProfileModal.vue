<script setup>
/**
 * Профиль пользователя: аватар, основные данные (ФИО, роль, должность,
 * подразделение, руководитель, почта, телефон) и действия — смена пароля
 * и выход. Открывается из меню пользователя в шапке.
 *
 * Данные берутся из auth.user: ответ /api/auth/me содержит employeeId,
 * position, department, managerName, phone, photoUrl, когда учётная запись
 * привязана к сотруднику справочника.
 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './AppIcon.vue'
import ChangePasswordModal from '../ChangePasswordModal.vue'
import ModalBase from './ModalBase.vue'
import { useAuthStore } from '../../stores/authStore'
import { getInitials, getAvatarColor } from '../../utils/avatar'

const emit = defineEmits(['close'])

const auth = useAuthStore()
const router = useRouter()

/** Окно смены пароля — переиспользуем готовое окно портала. */
const passwordOpen = ref(false)
/** Идёт выход из учётной записи. */
const loggingOut = ref(false)
/** Фото не загрузилось — показываем инициалы. */
const photoFailed = ref(false)

const ROLE_LABEL = { admin: 'Администратор', manager: 'Руководитель', user: 'Пользователь' }

const user = computed(() => auth.user || {})

/** Строки «подпись — значение»; пустые значения заменяем на тире. */
const rows = computed(() => [
  { key: 'login', label: 'Логин', value: user.value.login },
  { key: 'role', label: 'Роль', value: ROLE_LABEL[user.value.role] || user.value.role },
  { key: 'position', label: 'Должность', value: user.value.position },
  { key: 'department', label: 'Подразделение', value: user.value.department },
  { key: 'managerName', label: 'Руководитель', value: user.value.managerName },
  { key: 'email', label: 'Почта', value: user.value.email },
  { key: 'phone', label: 'Телефон', value: user.value.phone },
])

/** Фото профиля: при ошибке загрузки показываем инициалы. */
function onPhotoError() {
  photoFailed.value = true
}

async function logout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    await auth.logout()
    emit('close')
    await router.push({ name: 'login' })
  } finally {
    loggingOut.value = false
  }
}
</script>

<template>
  <ModalBase title="Профиль" @close="emit('close')">
    <div class="profile-hero">
      <div class="avatar avatar-lg profile-avatar" :style="{ background: getAvatarColor(user.displayName) }">
        <img v-if="user.photoUrl && !photoFailed" :src="user.photoUrl" alt="Фото профиля" @error="onPhotoError">
        <template v-else>{{ getInitials(user.displayName) }}</template>
      </div>
      <div class="profile-heading">
        <div class="profile-name">{{ user.displayName || user.login || 'Пользователь' }}</div>
        <span class="badge" :class="user.role === 'admin' ? 'badge-medium' : 'badge-low'">
          {{ ROLE_LABEL[user.role] || user.role || 'Пользователь' }}
        </span>
      </div>
    </div>

    <dl class="profile-rows">
      <div v-for="row in rows" :key="row.key" class="profile-row">
        <dt class="profile-label">{{ row.label }}</dt>
        <dd class="profile-value">{{ row.value || '—' }}</dd>
      </div>
    </dl>

    <div class="profile-actions">
      <button class="btn" type="button" @click="passwordOpen = true">
        <AppIcon name="shield" :size="15" /> Сменить пароль
      </button>
      <button class="btn btn-danger" type="button" :disabled="loggingOut" @click="logout">
        <AppIcon name="logout" :size="15" /> {{ loggingOut ? 'Выход…' : 'Выйти' }}
      </button>
    </div>

    <ChangePasswordModal v-if="passwordOpen" @close="passwordOpen = false" />
  </ModalBase>
</template>

<style scoped>
/* Аватар: фото вписывается в круг, инициалы — по центру. */
.profile-avatar { flex-shrink: 0; }
.profile-hero { display: flex; align-items: center; gap: 14px; margin-bottom: 16px; }
.profile-heading { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.profile-name { font-size: 16px; font-weight: 700; overflow-wrap: anywhere; }
/* Значок роли — по содержимому, а не на всю ширину колонки. */
.profile-heading .badge { align-self: flex-start; }

/* Строки «подпись — значение»: подпись слева, значение справа. */
.profile-rows {
  display: grid;
  gap: 0;
  margin: 0 0 16px;
  border-top: 1px solid var(--color-border);
}
.profile-row {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--color-border);
}
.profile-label { font-size: 12px; color: var(--color-text-muted); }
.profile-value {
  margin: 0;
  font-size: 13px;
  color: var(--color-text);
  text-align: right;
  overflow-wrap: anywhere;
}

.profile-actions { display: flex; gap: 8px; justify-content: flex-end; flex-wrap: wrap; }
</style>
