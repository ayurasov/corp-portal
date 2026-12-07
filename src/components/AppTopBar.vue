<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './common/AppIcon.vue'
import ChangePasswordModal from './ChangePasswordModal.vue'
import NotificationBell from './NotificationBell.vue'
import { API_MODE, repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { useUiStore } from '../stores/uiStore'
import { getInitials, getAvatarColor, getShortName } from '../utils/avatar'

const auth = useAuthStore()
const ui = useUiStore()
const router = useRouter()

const query = ref('')
const menuOpen = ref(false)
const passwordOpen = ref(false)

// Фаза 12: глобальный поиск на сервере (/api/search) — сотрудники, положения,
// извещения, корреспонденция; отклик после 300 мс паузы набора
const searchResults = ref(null)
let searchTimer = null

watch(query, (value) => {
  clearTimeout(searchTimer)
  const q = value.trim()
  if (q.length < 2) {
    searchResults.value = null
    return
  }
  searchTimer = setTimeout(async () => {
    try {
      searchResults.value = await repo.search(q)
    } catch {
      searchResults.value = null
    }
  }, 300)
})

const hasResults = computed(() => {
  const r = searchResults.value
  if (!r) return false
  return Boolean(
    r.employees.length || r.policies.length || r.files.length || r.duties.length
    || r.announcements.length || r.correspondence.length || r.events.length,
  )
})

function resetSearch() {
  clearTimeout(searchTimer)
  query.value = ''
  searchResults.value = null
}

function openEmployee(id) {
  resetSearch()
  ui.openEmployee(id)
}

function goToSection(name, q, extra = {}) {
  resetSearch()
  router.push({ name, query: q ? { q, ...extra } : extra })
}

/** Найденный файл: pdf/картинки — напрямую, офисные — серверный предпросмотр */
const OFFICE_EXT = ['doc', 'docx', 'rtf', 'odt', 'xls', 'xlsx', 'ods', 'ppt', 'pptx', 'odp', 'txt']
function openFile(f) {
  resetSearch()
  const ext = (f.fileName || '').split('.').pop().toLowerCase()
  const url = f.mimeType === 'application/pdf' || !OFFICE_EXT.includes(ext)
    ? f.contentUrl
    : `/api/documents/${f.id}/preview`
  window.open(url, '_blank', 'noopener')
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

    <div v-click-outside="resetSearch" class="search-wrap">
      <AppIcon class="search-icon" name="search" :size="15" />
      <input v-model="query" class="input" type="search" placeholder="Поиск по порталу…" aria-label="Глобальный поиск" />
      <div v-if="hasResults" class="card search-dropdown scroll-thin">
        <template v-if="searchResults.employees.length">
          <div class="search-group-title">Сотрудники</div>
          <div v-for="e in searchResults.employees" :key="`e${e.id}`" class="search-result" @click="openEmployee(e.id)">
            <div class="avatar avatar-sm" :style="{ background: getAvatarColor(e.fullName) }">
              <img v-if="e.photoUrl" :src="e.photoUrl" :alt="e.fullName">
              <template v-else>{{ getInitials(e.fullName) }}</template>
            </div>
            <div style="min-width: 0">
              <div style="font-size: 13px; font-weight: 600">{{ e.fullName }}</div>
              <div class="muted" style="font-size: 12px">{{ e.position || e.department }}</div>
            </div>
          </div>
        </template>
        <template v-if="searchResults.policies.length">
          <div class="search-group-title">Положения</div>
          <div v-for="d in searchResults.policies" :key="`p${d.id}`" class="search-result" @click="goToSection('policies', d.title)">
            <AppIcon name="clipboard" :size="18" />
            <div style="min-width: 0">
              <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ d.title }}</div>
              <div class="muted" style="font-size: 12px">{{ d.docType }}{{ d.number ? ` № ${d.number}` : '' }} · {{ d.actionStatus }}</div>
            </div>
          </div>
        </template>
        <template v-if="searchResults.files.length">
          <div class="search-group-title">Файлы</div>
          <div v-for="f in searchResults.files" :key="`f${f.id}`" class="search-result" @click="openFile(f)">
            <AppIcon name="file" :size="18" />
            <div style="min-width: 0">
              <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ f.title }}</div>
              <div class="muted search-ellipsis" style="font-size: 12px">{{ f.fileName }}</div>
            </div>
          </div>
        </template>
        <template v-if="searchResults.duties.length">
          <div class="search-group-title">Обязанности</div>
          <div v-for="d in searchResults.duties" :key="`du${d.id}`" class="search-result" @click="goToSection('duties', d.title)">
            <AppIcon name="list" :size="18" />
            <div style="min-width: 0">
              <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ d.title }}</div>
              <div v-if="d.department" class="muted" style="font-size: 12px">{{ d.department }}</div>
            </div>
          </div>
        </template>
        <template v-if="searchResults.events.length">
          <div class="search-group-title">Календарь</div>
          <div v-for="ev in searchResults.events" :key="`ev${ev.id}`" class="search-result" @click="goToSection('calendar')">
            <AppIcon name="calendar" :size="18" />
            <div style="min-width: 0">
              <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ ev.title }}</div>
              <div class="muted" style="font-size: 12px">{{ ev.startsOn }} · {{ ev.kind }}</div>
            </div>
          </div>
        </template>
        <template v-if="searchResults.announcements.length">
          <div class="search-group-title">Извещения</div>
          <div v-for="a in searchResults.announcements" :key="`a${a.id}`" class="search-result" @click="goToSection('announcements')">
            <AppIcon name="newspaper" :size="18" />
            <div style="min-width: 0">
              <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ a.title }}</div>
            </div>
          </div>
        </template>
        <template v-if="searchResults.correspondence.length">
          <div class="search-group-title">Корреспонденция</div>
          <div v-for="c in searchResults.correspondence" :key="`c${c.id}`" class="search-result" @click="goToSection('correspondence', c.subject || c.correspondent, { direction: c.direction })">
            <AppIcon name="mail" :size="18" />
            <div style="min-width: 0">
              <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ c.correspondent }}</div>
              <div class="muted search-ellipsis" style="font-size: 12px">{{ c.regNumber }} от {{ c.regDate }}{{ c.subject ? ` — ${c.subject}` : '' }}</div>
            </div>
          </div>
        </template>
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
