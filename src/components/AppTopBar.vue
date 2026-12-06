<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './common/AppIcon.vue'
import ChangePasswordModal from './ChangePasswordModal.vue'
import NotificationBell from './NotificationBell.vue'
import { API_MODE } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { usePortalStore } from '../stores/portalStore'
import { useUiStore } from '../stores/uiStore'
import { getInitials, getAvatarColor, getShortName } from '../utils/avatar'

const auth = useAuthStore()
const portal = usePortalStore()
const ui = useUiStore()
const router = useRouter()

const query = ref('')
const menuOpen = ref(false)
const passwordOpen = ref(false)

const results = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (q.length < 2) return []
  return portal.employees
    .filter((e) => e.fullName.toLowerCase().includes(q) || (e.department || '').toLowerCase().includes(q))
    .slice(0, 8)
})

watch(query, () => {
  if (query.value.trim()) portal.fetchEmployees()
})

function openEmployee(id) {
  query.value = ''
  ui.openEmployee(id)
}
async function logout() {
  menuOpen.value = false
  await auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <header class="topbar">
    <button
      class="mobile-nav-trigger"
      type="button"
      aria-label="Открыть меню"
      @click="ui.setMobileNavigation(true)"
    >
      <AppIcon name="menu" :size="20" />
    </button>

    <div v-click-outside="() => (query = '')" class="search-wrap">
      <AppIcon class="search-icon" name="search" :size="15" />
      <input v-model="query" class="input" type="search" placeholder="Поиск сотрудника…" aria-label="Глобальный поиск" />
      <div v-if="results.length" class="card search-dropdown scroll-thin">
        <div v-for="e in results" :key="e.id" class="search-result" @click="openEmployee(e.id)">
          <div class="avatar avatar-sm" :style="{ background: getAvatarColor(e.fullName) }">
            <img v-if="e.photoUrl" :src="e.photoUrl" :alt="e.fullName">
            <template v-else>{{ getInitials(e.fullName) }}</template>
          </div>
          <div style="min-width: 0">
            <div style="font-size: 13px; font-weight: 600">{{ e.fullName }}</div>
            <div class="muted" style="font-size: 12px">{{ e.position || e.department }}</div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="API_MODE === 'mock'" class="mode-badge">mock-режим</div>

    <div class="topbar-actions">
      <button class="btn btn-icon btn-ghost" type="button" :aria-label="ui.theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'" :title="ui.theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'" @click="ui.toggleTheme()">
        <AppIcon :name="ui.theme === 'dark' ? 'sun' : 'moon'" :size="16" />
      </button>
      <NotificationBell />
      <div v-click-outside="() => (menuOpen = false)" style="position: relative">
        <div class="current-user" role="button" tabindex="0" @click="menuOpen = !menuOpen" @keydown.enter="menuOpen = !menuOpen">
          <span class="current-user-name">{{ getShortName(auth.user?.displayName) }}</span>
          <div class="avatar avatar-sm" :style="{ background: getAvatarColor(auth.user?.displayName) }">
            {{ getInitials(auth.user?.displayName) }}
          </div>
        </div>
        <div v-if="menuOpen" class="card" style="position: absolute; top: calc(100% + 6px); right: 0; z-index: 80; min-width: 210px; padding: 6px">
          <div class="muted" style="padding: 8px 10px; font-size: 12px">{{ auth.user?.email }}</div>
          <button class="btn btn-ghost" style="width: 100%; justify-content: flex-start" type="button" @click="menuOpen = false; passwordOpen = true">
            <AppIcon name="shield" :size="15" /> Сменить пароль
          </button>
          <button class="btn btn-ghost" style="width: 100%; justify-content: flex-start" type="button" @click="logout">
            <AppIcon name="logout" :size="15" /> Выйти
          </button>
        </div>
      </div>
    </div>
  </header>

  <ChangePasswordModal v-if="passwordOpen" @close="passwordOpen = false" />

  <button
    v-if="ui.mobileNavigationOpen"
    class="mobile-nav-backdrop"
    type="button"
    aria-label="Закрыть меню"
    @click="ui.setMobileNavigation(false)"
  />
</template>
