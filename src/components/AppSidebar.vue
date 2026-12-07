<script setup>
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from './common/AppIcon.vue'
import WhatsNewModal from './common/WhatsNewModal.vue'
import { useAuthStore } from '../stores/authStore'
import { useAppDataStore } from '../stores/appData'
import { useUiStore } from '../stores/uiStore'
import { getInitials, getAvatarColor } from '../utils/avatar'

const auth = useAuthStore()
const ui = useUiStore()
const appData = useAppDataStore()

/** Бейдж «новое»: есть невиданная версия релиза */
const hasNewRelease = computed(() => {
  const latest = appData.latestRelease
  return Boolean(latest) && localStorage.getItem('cp.seenRelease') !== latest
})
const route = useRoute()

// «Что нового» — не раздел, а действие внизу меню: модальное окно
const whatsNewOpen = ref(false)

const sections = [
  {
    title: 'Портал',
    items: [
      { name: 'home', label: 'Главная', icon: 'home' },
      { name: 'employees', label: 'Сотрудники', icon: 'users' },
      { name: 'structure', label: 'Структура', icon: 'building' },
      { name: 'announcements', label: 'Извещения', icon: 'newspaper' },
      { name: 'documents', label: 'Документы', icon: 'folder' },
      { name: 'correspondence', label: 'Корреспонденция', icon: 'send' },
      { name: 'calendar', label: 'Календарь', icon: 'calendar' },
      { name: 'policies', label: 'Внутренняя политика', icon: 'clipboard' },
      { name: 'duties', label: 'Обязанности', icon: 'list' },
      { name: 'products', label: 'Продукты', icon: 'layers' },
      { name: 'analytics', label: 'Аналитика', icon: 'grid' },
      { name: 'guide', label: 'Руководство', icon: 'clipboard' },
    ],
  },
]

const adminItems = [
  { name: 'admin', label: 'Администрирование', icon: 'settings' },
]
</script>

<template>
  <aside class="sidebar" :class="{ collapsed: ui.sidebarCollapsed, 'mobile-open': ui.mobileNavigationOpen }">
    <div class="brand">
      <div class="brand-logo">П</div>
      <div class="brand-name">Корпоративный<br>портал</div>
    </div>

    <nav class="scroll-thin">
      <template v-for="section in sections" :key="section.title">
        <div class="nav-section-title">{{ section.title }}</div>
        <RouterLink
          v-for="item in section.items"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-item"
          :class="{ active: route.name === item.name }"
          :title="item.label"
          @click="ui.setMobileNavigation(false)"
        >
          <AppIcon :name="item.icon" :size="17" />
          <span class="nav-label">{{ item.label }}</span>
          <span v-if="item.badge === 'new' && hasNewRelease" class="tag nav-badge">новое</span>
        </RouterLink>
      </template>
      <template v-if="auth.isAdmin">
        <div class="nav-section-title">Управление</div>
        <RouterLink
          v-for="item in adminItems"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-item"
          :class="{ active: route.name === item.name }"
          :title="item.label"
          @click="ui.setMobileNavigation(false)"
        >
          <AppIcon :name="item.icon" :size="17" />
          <span class="nav-label">{{ item.label }}</span>
        </RouterLink>
      </template>
    </nav>

    <button
      class="btn btn-ghost collapse-btn whats-new-btn"
      type="button"
      title="Что нового"
      @click="whatsNewOpen = true"
    >
      <AppIcon name="history" :size="16" />
      <span v-if="!ui.sidebarCollapsed" class="nav-label">Что нового</span>
      <span v-if="!ui.sidebarCollapsed && hasNewRelease" class="tag nav-badge">новое</span>
      <span v-else-if="hasNewRelease" class="whats-new-dot" />
    </button>

    <button class="btn btn-ghost collapse-btn" type="button" :aria-label="ui.sidebarCollapsed ? 'Развернуть меню' : 'Свернуть меню'" @click="ui.toggleSidebar()">
      <AppIcon :name="ui.sidebarCollapsed ? 'chevronRight' : 'chevronLeft'" :size="16" />
      <span v-if="!ui.sidebarCollapsed" class="nav-label">Свернуть</span>
    </button>

    <WhatsNewModal v-if="whatsNewOpen" @close="whatsNewOpen = false" />

    <div class="sidebar-footer">
      <div class="avatar avatar-sm" :style="{ background: getAvatarColor(auth.user?.displayName) }">
        {{ getInitials(auth.user?.displayName) }}
      </div>
      <div class="whoami">
        <div class="whoami-name">{{ auth.user?.displayName }}</div>
        <div class="whoami-role">{{ auth.isAdmin ? 'Администратор' : 'Сотрудник' }}</div>
      </div>
    </div>
  </aside>
</template>

<style scoped>
/* «Что нового» — действие в нижней зоне меню (над «Свернуть») */
.whats-new-btn { position: relative; }
/* в свёрнутом меню бейдж не помещается — точка на иконке */
.whats-new-dot {
  position: absolute;
  top: 7px;
  left: 50%;
  margin-left: 2px;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--color-primary);
  border: 2px solid var(--color-surface);
}
</style>
