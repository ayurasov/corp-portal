<script setup>
import { useRouter } from 'vue-router'

import { API_MODE } from './repositories'
import { useAuthStore } from './stores/authStore'

const auth = useAuthStore()
const router = useRouter()

const nav = [
  { name: 'home', label: 'Главная' },
  { name: 'employees', label: 'Сотрудники' },
  { name: 'policies', label: 'Внутренняя политика' },
  { name: 'duties', label: 'Обязанности' },
]

async function logout() {
  await auth.logout()
  router.push({ name: 'login' })
}
</script>

<template>
  <div class="app-shell">
    <aside v-if="auth.isAuthenticated" class="sidebar">
      <div class="brand">Корпоративный портал</div>
      <nav class="nav">
        <RouterLink
          v-for="item in nav"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-link"
          exact-active-class="active"
        >
          {{ item.label }}
        </RouterLink>
      </nav>
      <div class="sidebar-footer">
        <div class="whoami">
          <div class="whoami-name">{{ auth.user?.displayName }}</div>
          <div class="whoami-role">{{ auth.isAdmin ? 'Администратор' : 'Сотрудник' }}</div>
        </div>
        <button class="btn btn-ghost" type="button" @click="logout">Выйти</button>
        <div v-if="API_MODE === 'mock'" class="mode-badge">mock-режим</div>
      </div>
    </aside>
    <main class="content">
      <RouterView />
    </main>
  </div>
</template>
