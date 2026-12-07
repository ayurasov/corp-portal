<script setup>
/** Колокольчик уведомлений: дропдаун со списком + настройки типов. */
import { onMounted, onBeforeUnmount, ref } from 'vue'

import AppIcon from './common/AppIcon.vue'
import ModalBase from './common/ModalBase.vue'
import { repo } from '../repositories'
import { useNotificationsStore } from '../stores/notificationsStore'

const notifications = useNotificationsStore()

const open = ref(false)
const settingsOpen = ref(false)
const catalogue = ref([])
const settings = ref({})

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

onMounted(() => {
  refresh()
  timer = setInterval(() => {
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

/** Клик по уведомлению (мышь или клавиатура) — отмечает его прочитанным. */
function openNotification(n) {
  if (!n.read) notifications.markRead(n.id)
}

function fmt(iso) {
  const d = new Date(iso)
  const today = new Date()
  if (d.toDateString() === today.toDateString()) {
    return d.toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' })
  }
  return d.toLocaleDateString('ru-RU', { day: '2-digit', month: 'short' })
}

async function openSettings() {
  open.value = false
  const data = await repo.notificationSettings()
  catalogue.value = data.catalogue
  settings.value = { ...data.settings }
  settingsOpen.value = true
}

async function saveSettings() {
  await repo.updateNotificationSettings(settings.value)
  settingsOpen.value = false
  await notifications.fetch()
}
</script>

<template>
  <div v-click-outside="() => (open = false)" style="position: relative">
    <button class="btn btn-icon btn-ghost" type="button" aria-label="Уведомления" style="min-width: 36px" @click="toggle">
      <AppIcon name="bell" :size="17" />
      <span v-if="notifications.unread" class="notif-counter">{{ notifications.unread > 99 ? '99+' : notifications.unread }}</span>
    </button>

    <div v-if="open" class="card notif-dropdown scroll-thin">
      <div style="display: flex; align-items: center; gap: 8px; padding: 10px 12px; border-bottom: 1px solid var(--color-border)">
        <strong style="font-size: 13px">Уведомления</strong>
        <span v-if="notifications.unread" class="badge badge-medium">{{ notifications.unread }}</span>
        <div style="margin-left: auto; display: flex; gap: 4px">
          <button class="btn btn-sm btn-ghost" type="button" @click="openSettings" title="Настройки">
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
    <label v-for="c in catalogue" :key="c.type" style="display: flex; gap: 8px; align-items: center; font-size: 13px; padding: 5px 0">
      <input v-model="settings[c.type]" type="checkbox">
      {{ c.label }}
    </label>
    <div style="display: flex; gap: 8px; justify-content: flex-end; margin-top: 12px">
      <button class="btn" type="button" @click="settingsOpen = false">Отмена</button>
      <button class="btn btn-primary" type="button" @click="saveSettings">Сохранить</button>
    </div>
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
@media (max-width: 768px) {
  .notif-dropdown { position: fixed; left: 8px; right: 8px; top: 64px; width: auto; }
}
</style>
