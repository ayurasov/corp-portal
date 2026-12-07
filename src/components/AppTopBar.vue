<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './common/AppIcon.vue'
import ChangePasswordModal from './ChangePasswordModal.vue'
import NotificationBell from './NotificationBell.vue'
import ProfileModal from './common/ProfileModal.vue'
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
/** Окно профиля пользователя. */
const profileOpen = ref(false)

// Фаза 12: глобальный поиск на сервере (/api/search) — сотрудники, положения,
// извещения, корреспонденция; отклик после 300 мс паузы набора
const searchResults = ref(null)
/** Фокус в поле поиска — по нему показывается выпадающий список */
const searchFocused = ref(false)
/** Идёт ли запрос поиска (показываем «Ищем…») */
const searchLoading = ref(false)
/** Поиск уже выполнялся и результат получен (пусто или нет) */
const searchDone = ref(false)
const searchInputEl = ref(null)
let searchTimer = null
/** Порядковый номер запроса: устаревший ответ не должен затирать свежий */
let searchSeq = 0

watch(query, (value) => {
  clearTimeout(searchTimer)
  const q = value.trim()
  const seq = ++searchSeq
  if (q.length < 2) {
    searchResults.value = null
    searchLoading.value = false
    searchDone.value = false
    return
  }
  // Пока идёт пауза набора — поиск уже «в работе», показываем состояние загрузки
  searchLoading.value = true
  searchDone.value = false
  searchTimer = setTimeout(async () => {
    try {
      const data = await repo.search(q)
      if (seq !== searchSeq) return
      searchResults.value = data
    } catch {
      if (seq !== searchSeq) return
      searchResults.value = null
    } finally {
      if (seq === searchSeq) {
        searchLoading.value = false
        searchDone.value = true
      }
    }
  }, 300)
})

const hasResults = computed(() => {
  const r = searchResults.value
  if (!r) return false
  // Группы поиска: старые реестры и корпоративные реестры v1.5.0.
  // Ключей может не быть (старый бэкенд) — тогда группа считается пустой.
  const groups = [
    'employees', 'policies', 'files', 'duties', 'announcements',
    'correspondence', 'events', 'counterparties', 'software',
    'infrastructure', 'media', 'stands',
  ]
  return groups.some((key) => (r[key] || []).length > 0)
})

/** Выпадающий список поиска раскрыт, пока поле в фокусе и в нём есть текст */
const searchExpanded = computed(() => searchFocused.value && Boolean(query.value))

/** Подпись пустого состояния: подсказка, загрузка или «ничего не найдено» */
const searchHint = computed(() => {
  if (query.value.trim().length < 2) return 'Введите не менее 2 символов'
  if (searchLoading.value) return 'Ищем…'
  if (searchDone.value && !hasResults.value) return `Ничего не найдено по «${query.value.trim()}»`
  return ''
})

function resetSearch() {
  clearTimeout(searchTimer)
  searchSeq++
  query.value = ''
  searchResults.value = null
  searchFocused.value = false
  searchLoading.value = false
  searchDone.value = false
}

/** Очистка поля по крестику: список закрывается, фокус остаётся в поле */
function clearQuery() {
  resetSearch()
  searchInputEl.value?.focus()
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

// --- Меню профиля ---
function toggleUserMenu() {
  menuOpen.value = !menuOpen.value
}

function closeUserMenu() {
  menuOpen.value = false
}

function openPasswordChange() {
  menuOpen.value = false
  passwordOpen.value = true
}

/** Профиль пользователя: данные учётной записи, смена пароля и выход. */
function openProfile() {
  menuOpen.value = false
  profileOpen.value = true
}

async function logout() {
  menuOpen.value = false
  await auth.logout()
  router.push({ name: 'login' })
}

/** Esc закрывает открытое меню профиля, иначе — выпадающий список поиска */
function onKeydown(event) {
  if (event.key !== 'Escape') return
  if (menuOpen.value) {
    menuOpen.value = false
    return
  }
  if (searchFocused.value) searchFocused.value = false
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  clearTimeout(searchTimer)
})
</script>

<template>
  <header class="topbar">
    <button
      class="mobile-nav-trigger"
      type="button"
      aria-label="Открыть меню"
      aria-controls="mobile-navigation"
      :aria-expanded="ui.mobileNavigationOpen"
      :tabindex="ui.mobileNavigationOpen ? -1 : 0"
      @click="ui.openMobileNavigation()"
    >
      <AppIcon name="menu" :size="20" />
    </button>

    <div v-click-outside="resetSearch" class="search-wrap" role="search">
      <AppIcon class="search-icon" name="search" :size="15" />
      <input
        ref="searchInputEl"
        v-model="query"
        class="input"
        type="search"
        placeholder="Поиск по порталу…"
        aria-label="Глобальный поиск"
        aria-controls="global-search-results"
        :aria-expanded="searchExpanded"
        autocomplete="off"
        @focus="searchFocused = true"
        @keydown.esc="searchFocused = false"
      />
      <button
        v-if="query"
        class="search-clear"
        type="button"
        aria-label="Очистить поиск"
        title="Очистить"
        @click="clearQuery"
      >
        <AppIcon name="close" :size="12" />
      </button>
      <div v-if="searchExpanded" id="global-search-results" class="card search-dropdown scroll-thin">
        <template v-if="searchResults">
          <template v-if="searchResults.employees.length">
            <div class="search-group-title">Сотрудники</div>
            <button
              v-for="e in searchResults.employees"
              :key="`e${e.id}`"
              type="button"
              class="search-result"
              @click="openEmployee(e.id)"
            >
              <div class="avatar avatar-sm" :style="{ background: getAvatarColor(e.fullName) }">
                <img v-if="e.photoUrl" :src="e.photoUrl" :alt="e.fullName">
                <template v-else>{{ getInitials(e.fullName) }}</template>
              </div>
              <div style="min-width: 0">
                <div style="font-size: 13px; font-weight: 600">{{ e.fullName }}</div>
                <div class="muted" style="font-size: 12px">{{ e.position || e.department }}</div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.policies.length">
            <div class="search-group-title">Положения</div>
            <button
              v-for="d in searchResults.policies"
              :key="`p${d.id}`"
              type="button"
              class="search-result"
              @click="goToSection('policies', d.title)"
            >
              <AppIcon name="clipboard" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ d.title }}</div>
                <div class="muted" style="font-size: 12px">{{ d.docType }}{{ d.number ? ` № ${d.number}` : '' }} · {{ d.actionStatus }}</div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.files.length">
            <div class="search-group-title">Файлы</div>
            <button
              v-for="f in searchResults.files"
              :key="`f${f.id}`"
              type="button"
              class="search-result"
              @click="openFile(f)"
            >
              <AppIcon name="file" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ f.title }}</div>
                <div class="muted search-ellipsis" style="font-size: 12px">{{ f.fileName }}</div>
                <div v-if="f.matchedIn?.includes('content')" class="muted search-ellipsis" style="font-size: 12px">
                  <span class="search-content-mark">в содержимом</span>
                  <span v-if="f.snippet">{{ f.snippet }}</span>
                </div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.duties.length">
            <div class="search-group-title">Обязанности</div>
            <button
              v-for="d in searchResults.duties"
              :key="`du${d.id}`"
              type="button"
              class="search-result"
              @click="goToSection('duties', d.title)"
            >
              <AppIcon name="list" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ d.title }}</div>
                <div v-if="d.department" class="muted" style="font-size: 12px">{{ d.department }}</div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.events.length">
            <div class="search-group-title">Календарь</div>
            <button
              v-for="ev in searchResults.events"
              :key="`ev${ev.id}`"
              type="button"
              class="search-result"
              @click="goToSection('calendar')"
            >
              <AppIcon name="calendar" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ ev.title }}</div>
                <div class="muted" style="font-size: 12px">{{ ev.startsOn }} · {{ ev.kind }}</div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.announcements.length">
            <div class="search-group-title">Извещения</div>
            <button
              v-for="a in searchResults.announcements"
              :key="`a${a.id}`"
              type="button"
              class="search-result"
              @click="goToSection('announcements')"
            >
              <AppIcon name="newspaper" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ a.title }}</div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.correspondence.length">
            <div class="search-group-title">Корреспонденция</div>
            <button
              v-for="c in searchResults.correspondence"
              :key="`c${c.id}`"
              type="button"
              class="search-result"
              @click="goToSection('correspondence', c.subject || c.correspondent, { direction: c.direction })"
            >
              <AppIcon name="mail" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ c.correspondent }}</div>
                <div class="muted search-ellipsis" style="font-size: 12px">{{ c.regNumber }} от {{ c.regDate }}{{ c.subject ? ` — ${c.subject}` : '' }}</div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.counterparties?.length">
            <div class="search-group-title">Контрагенты</div>
            <button
              v-for="c in searchResults.counterparties"
              :key="`cp${c.id}`"
              type="button"
              class="search-result"
              @click="goToSection('counterparties', c.name)"
            >
              <AppIcon name="briefcase" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ c.name }}</div>
                <div v-if="c.contactPerson || c.phone" class="muted search-ellipsis" style="font-size: 12px">
                  {{ [c.contactPerson, c.phone].filter(Boolean).join(' · ') }}
                </div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.software?.length">
            <div class="search-group-title">Программное обеспечение</div>
            <button
              v-for="s in searchResults.software"
              :key="`sw${s.id}`"
              type="button"
              class="search-result"
              @click="goToSection('software', s.name)"
            >
              <AppIcon name="package" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ s.name }}</div>
                <div class="muted search-ellipsis" style="font-size: 12px">
                  {{ [s.category, s.status].filter(Boolean).join(' · ') }}
                </div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.infrastructure?.length">
            <div class="search-group-title">Инфраструктура</div>
            <button
              v-for="n in searchResults.infrastructure"
              :key="`srv${n.id}`"
              type="button"
              class="search-result"
              @click="goToSection('infrastructure', n.internalIp || n.purpose)"
            >
              <AppIcon name="server" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ n.internalIp || 'Сервер' }}</div>
                <div class="muted search-ellipsis" style="font-size: 12px">
                  {{ [n.purpose, n.platform].filter(Boolean).join(' · ') }}
                </div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.media?.length">
            <div class="search-group-title">Контроль СМИ</div>
            <button
              v-for="m in searchResults.media"
              :key="`md${m.id}`"
              type="button"
              class="search-result"
              @click="goToSection('media', m.title || m.source)"
            >
              <AppIcon name="megaphone" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ m.title || m.url }}</div>
                <div class="muted search-ellipsis" style="font-size: 12px">
                  {{ [m.source, m.publishedAt].filter(Boolean).join(' · ') }}
                </div>
              </div>
            </button>
          </template>
          <template v-if="searchResults.stands?.length">
            <div class="search-group-title">Демо-стенды</div>
            <button
              v-for="s in searchResults.stands"
              :key="`st${s.id}`"
              type="button"
              class="search-result"
              @click="goToSection('stands', s.product)"
            >
              <AppIcon name="monitor" :size="18" />
              <div style="min-width: 0">
                <div class="search-ellipsis" style="font-size: 13px; font-weight: 600">{{ s.product }}</div>
                <div class="muted search-ellipsis" style="font-size: 12px">{{ s.status || '—' }}</div>
              </div>
            </button>
          </template>
        </template>
        <div v-if="searchHint" class="search-empty" role="status">{{ searchHint }}</div>
      </div>
    </div>

    <div v-if="API_MODE === 'mock'" class="mode-badge">mock-режим</div>

    <div class="topbar-actions">
      <button class="btn btn-icon btn-ghost" type="button" :aria-label="ui.theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'" :title="ui.theme === 'dark' ? 'Светлая тема' : 'Тёмная тема'" @click="ui.toggleTheme()">
        <AppIcon :name="ui.theme === 'dark' ? 'sun' : 'moon'" :size="16" />
      </button>
      <NotificationBell />
      <div v-click-outside="closeUserMenu" style="position: relative">
        <button
          class="current-user"
          type="button"
          aria-haspopup="menu"
          :aria-expanded="menuOpen"
          title="Меню профиля"
          @click="toggleUserMenu"
        >
          <span class="current-user-name">{{ getShortName(auth.user?.displayName) }}</span>
          <div class="avatar avatar-sm" :style="{ background: getAvatarColor(auth.user?.displayName) }">
            <img v-if="auth.user?.photoUrl" :src="auth.user.photoUrl" :alt="auth.user?.displayName || 'Фото профиля'">
            <template v-else>{{ getInitials(auth.user?.displayName) }}</template>
          </div>
        </button>
        <div v-if="menuOpen" class="card user-menu" role="menu" aria-label="Профиль">
          <div class="muted" style="padding: 8px 10px; font-size: 12px">{{ auth.user?.email }}</div>
          <button class="btn btn-ghost" style="width: 100%; justify-content: flex-start" type="button" role="menuitem" aria-label="Открыть профиль" @click="openProfile">
            <AppIcon name="user" :size="15" /> Профиль
          </button>
          <button class="btn btn-ghost" style="width: 100%; justify-content: flex-start" type="button" role="menuitem" aria-label="Сменить пароль" @click="openPasswordChange">
            <AppIcon name="shield" :size="15" /> Сменить пароль
          </button>
          <button class="btn btn-ghost" style="width: 100%; justify-content: flex-start" type="button" role="menuitem" aria-label="Выйти из портала" @click="logout">
            <AppIcon name="logout" :size="15" /> Выйти
          </button>
        </div>
      </div>
    </div>
  </header>

  <ChangePasswordModal v-if="passwordOpen" @close="passwordOpen = false" />
  <ProfileModal v-if="profileOpen" @close="profileOpen = false" />
</template>

<style scoped>
/* Справа у поля поиска место под кнопку очистки */
.search-wrap .input { padding-right: 30px; }
/* Системный крестик браузера не нужен — своя кнопка очистки */
.search-wrap .input::-webkit-search-cancel-button { -webkit-appearance: none; appearance: none; }

/* Кнопка очистки поиска (эталон AppTopBar.vue:156) */
.search-clear {
  position: absolute; right: 8px; top: 50%; transform: translateY(-50%);
  display: flex; align-items: center; justify-content: center;
  border: none; background: none; padding: 3px; border-radius: 50%;
  color: var(--color-text-muted); cursor: pointer;
}
.search-clear:hover { color: var(--color-text); background: var(--color-bg); }
.search-clear:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 1px; }

/* Результаты поиска — настоящие кнопки: доступны с клавиатуры */
.search-result {
  display: flex; align-items: center; gap: 10px; width: 100%;
  padding: 9px 12px; border: none; background: none;
  font: inherit; color: inherit; text-align: left; cursor: pointer;
}
.search-result:hover { background: #f0f2f8; }
.search-result:focus-visible { outline: 2px solid var(--color-primary); outline-offset: -2px; }

/* Пустое состояние поиска: «ищем…» / «ничего не найдено» */
.search-empty {
  padding: 14px; font-size: 12.5px; color: var(--color-text-muted); text-align: center;
}

/* Пометка файла, найденного по содержимому, и фрагмент совпадения */
.search-content-mark { font-weight: 600; margin-right: 5px; }

/* Профиль — кнопка с выпадающим меню (эталон: aria-haspopup/aria-expanded) */
.current-user { border: none; background: none; font: inherit; color: inherit; }
.current-user:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.user-menu {
  position: absolute; top: calc(100% + 6px); right: 0; z-index: 80;
  min-width: 210px; padding: 6px;
}
</style>
