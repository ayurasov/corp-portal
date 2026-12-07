<script setup>
/**
 * Боковое меню портала: разделы, «Что нового», версия и «О программе».
 * Атрибуты (id, aria-label, tabindex) приходят из App.vue — мобильная
 * навигация (паттерн todo-planner).
 */
defineOptions({ inheritAttrs: false })

import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from './common/AppIcon.vue'
import ModalBase from './common/ModalBase.vue'
import WhatsNewModal from './common/WhatsNewModal.vue'
import { ORG_NAME } from '../config/orgName'
import { useAuthStore } from '../stores/authStore'
import { useAppDataStore } from '../stores/appData'
import { useSettingsStore } from '../stores/settingsStore'
import { useUiStore } from '../stores/uiStore'
import { getInitials, getAvatarColor } from '../utils/avatar'
import packageJson from '../../package.json'

const auth = useAuthStore()
const ui = useUiStore()
const appData = useAppDataStore()
const settings = useSettingsStore()

/** Бейдж «новое»: есть невиданная версия релиза */
const hasNewRelease = computed(() => {
  const latest = appData.latestRelease
  return Boolean(latest) && localStorage.getItem('cp.seenRelease') !== latest
})
const route = useRoute()

// «Что нового» — не раздел, а действие внизу меню: модальное окно
const whatsNewOpen = ref(false)
// «О программе» — сведения о версии и продукте
const aboutOpen = ref(false)

// Версия приложения — из package.json (как в docs/guidePdf.js),
// история релизов — в окне «Что нового»
const appVersion = packageJson.version
const orgLabel = computed(() => settings.orgName || ORG_NAME)

// Смена маршрута закрывает открытые окна меню
watch(() => route.fullPath, () => {
  aboutOpen.value = false
})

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
      // Настройки пользователя: тема, плотность таблиц, размер страницы
      { name: 'settings', label: 'Настройки', icon: 'settings' },
    ],
  },
  {
    // Реестры компании: контрагенты, ПО, инфраструктура, СМИ, демо-стенды
    title: 'Справочники',
    items: [
      { name: 'counterparties', label: 'Контрагенты', icon: 'briefcase' },
      { name: 'software', label: 'Программное обеспечение', icon: 'package' },
      // Инфраструктура открыта только с полномочием infra.view
      { name: 'infrastructure', label: 'Инфраструктура', icon: 'server', capability: 'infra.view' },
      { name: 'media', label: 'Контроль СМИ', icon: 'megaphone' },
      { name: 'stands', label: 'Демо-стенды', icon: 'monitor' },
    ],
  },
]

/**
 * Пункты меню, доступные пользователю: у пункта может быть полномочие
 * (capability) — тогда он показывается только тем, кто его имеет.
 */
const visibleSections = computed(() => sections
  .map((section) => ({
    ...section,
    items: section.items.filter((item) => !item.capability || auth.can(item.capability)),
  }))
  .filter((section) => section.items.length))

const adminItems = [
  // Иконка «щит» — чтобы не путать с пользовательскими настройками
  { name: 'admin', label: 'Администрирование', icon: 'shield' },
]
</script>

<template>
  <aside v-bind="$attrs" class="sidebar" :class="{ collapsed: ui.sidebarCollapsed, 'mobile-open': ui.mobileNavigationOpen }">
    <div class="brand">
      <div class="brand-logo">П</div>
      <div class="brand-name">Корпоративный<br>портал</div>
      <!-- Сворачивание меню — в шапке (эталон линейки) -->
      <button
        class="btn btn-ghost collapse-btn"
        type="button"
        :aria-label="ui.sidebarCollapsed ? 'Развернуть меню' : 'Свернуть меню'"
        :title="ui.sidebarCollapsed ? 'Развернуть меню' : 'Свернуть меню'"
        @click="ui.toggleSidebar()"
      >
        <AppIcon :name="ui.sidebarCollapsed ? 'chevronRight' : 'chevronLeft'" :size="16" />
      </button>
    </div>

    <nav class="scroll-thin">
      <template v-for="section in visibleSections" :key="section.title">
        <div class="nav-section-title">{{ section.title }}</div>
        <!-- Активный пункт подсвечивается классом router-link-active (глубокие
             ссылки ?employee= не сбивают подсветку) -->
        <RouterLink
          v-for="item in section.items"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-item"
          :title="item.label"
          @click="ui.closeMobileNavigation()"
        >
          <AppIcon :name="item.icon" :size="17" />
          <span class="nav-label">{{ item.label }}</span>
        </RouterLink>
      </template>
      <template v-if="auth.isAdmin">
        <div class="nav-section-title">Управление</div>
        <RouterLink
          v-for="item in adminItems"
          :key="item.name"
          :to="{ name: item.name }"
          class="nav-item"
          :title="item.label"
          @click="ui.closeMobileNavigation()"
        >
          <AppIcon :name="item.icon" :size="17" />
          <span class="nav-label">{{ item.label }}</span>
        </RouterLink>
      </template>
    </nav>

    <button
      class="btn btn-ghost whats-new-btn"
      type="button"
      title="Что нового"
      @click="whatsNewOpen = true"
    >
      <AppIcon name="history" :size="16" />
      <span v-if="!ui.sidebarCollapsed" class="nav-label">Что нового</span>
      <span v-if="!ui.sidebarCollapsed && hasNewRelease" class="tag nav-badge">новое</span>
      <span v-else-if="hasNewRelease" class="whats-new-dot" />
    </button>

    <!-- Версия приложения и пункт «О программе» -->
    <div class="sidebar-meta">
      <button
        class="nav-item nav-item-btn"
        type="button"
        title="О программе"
        @click="aboutOpen = true"
      >
        <AppIcon name="info" :size="16" />
        <span v-if="!ui.sidebarCollapsed" class="nav-label">О программе</span>
      </button>
      <div v-if="!ui.sidebarCollapsed" class="sidebar-version">Версия {{ appVersion }}</div>
    </div>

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

  <ModalBase
    v-if="aboutOpen"
    title="О программе"
    eyebrow="Корпоративный портал"
    :subtitle="`Версия ${appVersion}`"
    @close="aboutOpen = false"
  >
    <div class="about-card">
      <div class="about-row">
        <span class="muted">Продукт</span>
        <span>Корпоративный портал</span>
      </div>
      <div class="about-row">
        <span class="muted">Организация</span>
        <span>{{ orgLabel }}</span>
      </div>
      <div class="about-row">
        <span class="muted">Версия</span>
        <span>{{ appVersion }}</span>
      </div>
      <p class="muted about-note">
        Корпоративный портал — продукт линейки «По Делу». Состав портала и порядок
        работы описаны в руководстве пользователя.
      </p>
      <RouterLink class="btn btn-sm" :to="{ name: 'guide' }" @click="aboutOpen = false">
        Открыть руководство
      </RouterLink>
    </div>
  </ModalBase>
</template>

<style scoped>
/* «Что нового» — действие в нижней зоне меню */
.whats-new-btn { position: relative; margin: 10px; justify-content: center; }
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
/* Кнопка сворачивания — в шапке меню */
.sidebar .brand .collapse-btn { margin: 0 0 0 auto; padding: 4px; width: 26px; height: 26px; }
/* В свёрнутом меню шапка в столбик: логотип над кнопкой */
.sidebar.collapsed .brand { flex-direction: column; align-items: center; gap: 8px; padding: 14px 8px; }
.sidebar.collapsed .brand .collapse-btn { margin: 0; }
/* Нижний блок: пункт «О программе» и версия */
.sidebar-meta { padding: 0 10px; }
.nav-item-btn { width: 100%; border: 0; background: none; font-family: inherit; text-align: left; cursor: pointer; }
.sidebar-version { font-size: 10.5px; color: var(--color-text-muted); padding: 2px 10px 6px; opacity: .8; }
/* Окно «О программе» */
.about-card { display: flex; flex-direction: column; gap: 10px; }
.about-card .btn { text-decoration: none; align-self: flex-start; }
.about-row { display: flex; justify-content: space-between; gap: 12px; font-size: 13.5px; }
.about-note { margin: 4px 0; font-size: 12.5px; line-height: 1.5; }
</style>
