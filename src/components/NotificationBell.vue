<script setup>
/** Колокольчик уведомлений: дропдаун со списком + настройки типов. */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './common/AppIcon.vue'
import ModalBase from './common/ModalBase.vue'
import NotificationSettingsForm from './common/NotificationSettingsForm.vue'
import { repo } from '../repositories'
import { useNotificationsStore } from '../stores/notificationsStore'

const notifications = useNotificationsStore()
const router = useRouter()

const open = ref(false)
const settingsOpen = ref(false)
/** Настройки уведомлений пользователя (ответ GET /notifications/settings). */
const settingsPayload = ref(null)
/** Текущее время — для пересчёта тихих часов (обновляется при опросе). */
const now = ref(new Date())

let timer = null
/** Признак активного запроса: две ленты не должны приходить одновременно */
let inFlight = false

/**
 * Обновление ленты уведомлений.
 * Запросы не накладываются друг на друга: пока предыдущий не завершился,
 * новый не стартует — иначе устаревший ответ затирал бы свежий.
 */
async function refresh() {
  if (inFlight) return
  inFlight = true
  try {
    await notifications.fetch()
  } finally {
    inFlight = false
  }
}

/** На скрытой вкладке опрос не нужен — лента обновится при возврате. */
function isTabVisible() {
  return typeof document === 'undefined' || document.visibilityState !== 'hidden'
}

function onVisibilityChange() {
  if (document.visibilityState === 'visible') refresh()
}

function onWindowFocus() {
  refresh()
}

/** Загрузка настроек: из них берутся тихие часы. */
async function loadSettings() {
  try {
    settingsPayload.value = await repo.notificationSettings()
  } catch {
    /* тихие часы просто не применятся — колокольчик работает как раньше */
  }
}

onMounted(() => {
  refresh()
  loadSettings()
  timer = setInterval(() => {
    now.value = new Date()
    if (isTabVisible()) refresh()
  }, 60000)
  document.addEventListener('visibilitychange', onVisibilityChange)
  window.addEventListener('focus', onWindowFocus)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  window.removeEventListener('focus', onWindowFocus)
})

function toggle() {
  open.value = !open.value
  if (open.value) refresh()
}

/** Время «HH:MM» в минутах от полуночи; null — значение не разобрано. */
function parseTime(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || ''))
  if (!match) return null
  const hours = Number(match[1])
  const minutes = Number(match[2])
  if (hours > 23 || minutes > 59) return null
  return hours * 60 + minutes
}

/**
 * Действуют ли тихие часы сейчас (по локальному времени пользователя).
 * Диапазон может переходить через полночь (22:00 → 08:00).
 */
function isQuietNow(quietHours, date) {
  if (!quietHours || !quietHours.enabled) return false
  const from = parseTime(quietHours.from)
  const to = parseTime(quietHours.to)
  if (from === null || to === null || from === to) return false
  const minutes = date.getHours() * 60 + date.getMinutes()
  return from < to
    ? minutes >= from && minutes < to
    : minutes >= from || minutes < to
}

const quietActive = computed(() => isQuietNow(settingsPayload.value?.quietHours, now.value))
/** Пометка в списке уведомлений: до какого времени действуют тихие часы. */
const quietUntil = computed(() => settingsPayload.value?.quietHours?.to || '')
/** Подсказка на кнопке; в тихие часы подсказки не показываются. */
const bellTitle = computed(() => {
  if (quietActive.value) return ''
  return notifications.unread
    ? `Уведомления: ${notifications.unread} непрочитанных`
    : 'Уведомления'
})

/**
 * Клик по уведомлению (мышь или клавиатура).
 * Уведомление со ссылкой ведёт в раздел портала, без ссылки — только
 * отметка прочтения.
 */
function openNotification(n) {
  if (!n.read) notifications.markRead(n.id)
  if (n.link) {
    open.value = false
    router.push(n.link)
  }
}

function fmt(iso) {
  const d = new Date(iso)
  const today = new Date()
  if (d.toDateString() === today.toDateString()) {
    return d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString('ru-RU', { day: '2-digit', month: 'short' })
}

function openSettings() {
  open.value = false
  settingsOpen.value = true
}

/** Настройки сохранились — тихие часы применяются сразу. */
function onSettingsSaved(next) {
  settingsPayload.value = { ...(settingsPayload.value || {}), ...next }
  settingsOpen.value = false
  // подписи типов зависят от порога напоминаний — обновляем каталог
  loadSettings()
}
</script>

<template>
  <div v-click-outside="() => (open = false)" style="position: relative">
    <button
      class="btn btn-icon btn-ghost"
      type="button"
      aria-label="Уведомления"
      :title="bellTitle"
      style="min-width: 36px"
      @click="toggle"
    >
      <AppIcon name="bell" :size="17" />
      <span v-if="notifications.unread && !quietActive" class="notif-counter">{{ notifications.unread > 99 ? '99+' : notifications.unread }}</span>
    </button>

    <div v-if="open" class="card notif-dropdown scroll-thin">
      <div style="display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-bottom: 1px solid var(--color-border)">
        <strong style="font-size: 13px">Уведомления</strong>
        <span v-if="notifications.unread && !quietActive" class="badge badge-medium">{{ notifications.unread }}</span>
        <span v-if="quietActive" class="notif-quiet">Тихие часы до {{ quietUntil }}</span>
        <div style="margin-left: auto; display: flex; gap: 4px">
          <button class="btn btn-sm btn-ghost" type="button" :title="quietActive ? '' : 'Настройки'" @click="openSettings">
            <AppIcon name="settings" :size="13" />
          </button>
          <button v-if="notifications.unread" class="btn btn-sm btn-ghost" type="button" @click="notifications.markAllRead()">
            Прочитать все
          </button>
        </div>
      </div>
      <div style="max-height: 380px; overflow-y: auto">
        <div v-if="!notifications.items.length" class="empty-state" style="padding: 24px">
          <AppIcon name="bell" :size="26" class="empty-icon" />
          <div class="empty-title">Уведомлений нет</div>
        </div>
        <div
          v-for="n in notifications.items"
          :key="n.id"
          class="notif-item"
          :class="{ unread: !n.read }"
          role="button"
          tabindex="0"
          @click="openNotification(n)"
          @keydown.enter.prevent="openNotification(n)"
          @keydown.space.prevent="openNotification(n)"
        >
          <div class="notif-title">{{ n.title }}</div>
          <div v-if="n.body" class="notif-body">{{ n.body }}</div>
          <div class="muted notif-time">{{ fmt(n.createdAt) }}</div>
        </div>
      </div>
    </div>
  </div>

  <ModalBase v-if="settingsOpen" title="Настройки уведомлений" @close="settingsOpen = false">
    <NotificationSettingsForm :settings="settingsPayload" @saved="onSettingsSaved" />
  </ModalBase>
</template>

<style scoped>
.notif-counter {
  position: absolute; top: -2px; right: -2px;
  background: var(--color-danger); color: #fff;
  font-size: 10px; font-weight: 700;
  border-radius: 999px; padding: 1px 5px; min-width: 16px;
}
.notif-dropdown { position: absolute; top: calc(100% + 8px); right: 0; z-index: 90; width: 360px; padding: 0; }
.notif-item { padding: 10px 12px; border-bottom: 1px solid var(--color-border); cursor: pointer; }
.notif-item:last-child { border-bottom: 0 }
.notif-item:hover { background: #f0f2f8; }
/* Фокус с клавиатуры должен быть виден на элементе ленты */
.notif-item:focus-visible { outline: 2px solid var(--color-primary); outline-offset: -2px; }
.notif-item.unread { background: #eef3ff; }
.notif-item.unread:hover { background: #e4ebfd; }
.notif-title { font-size: 13px; font-weight: 600; }
.notif-body { font-size: 12.5px; color: #4b5568; margin-top: 2px; }
.notif-time { font-size: 11px; margin-top: 3px; }
/* Пометка о тихих часах в шапке списка уведомлений */
.notif-quiet { font-size: 11px; color: var(--color-text-muted); }
@media (max-width: 768px) {
  .notif-dropdown { position: fixed; left: 8px; right: 8px; top: 64px; width: auto; }
}
</style>
