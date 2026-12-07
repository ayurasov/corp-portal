<script setup>
/**
 * Раздел «Настройки»: вид портала (тема, плотность таблиц, размер страницы),
 * уведомления (тот же серверный механизм, что у колокольчика) и сведения о программе.
 *
 * Настройки вида хранятся в профиле (preferencesStore): применяются сразу и
 * сохраняются на сервере — переносятся между устройствами.
 */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import ViewSettingsPanel from '../components/common/ViewSettingsPanel.vue'
import WhatsNewModal from '../components/common/WhatsNewModal.vue'
import { ORG_NAME } from '../config/orgName'
import { repo } from '../repositories'
import { usePreferencesStore } from '../stores/preferencesStore'
import { useSettingsStore } from '../stores/settingsStore'
import packageJson from '../../package.json'

const preferences = usePreferencesStore()
const settings = useSettingsStore()

const TABS = [
  { id: 'view', label: 'Вид', icon: 'sun' },
  { id: 'notifications', label: 'Уведомления', icon: 'bell' },
  { id: 'about', label: 'О программе', icon: 'info' },
]
const tab = ref('view')

/** Версия приложения — из package.json (как в боковом меню). */
const appVersion = packageJson.version
const orgLabel = computed(() => settings.orgName || ORG_NAME)

/* --- Индикатор сохранения --- */
const savedVisible = ref(false)
let savedTimer = null
watch(() => preferences.lastSavedAt, () => {
  savedVisible.value = true
  clearTimeout(savedTimer)
  savedTimer = setTimeout(() => { savedVisible.value = false }, 2000)
})

/* --- Вкладка «Вид» --- */
const VIEW_OPTIONS = {
  theme: {
    label: 'Тема',
    type: 'segmented',
    choices: [
      { value: 'light', label: 'Светлая' },
      { value: 'dark', label: 'Тёмная' },
      { value: 'system', label: 'Системная' },
    ],
    note: '«Системная» следует за темой операционной системы и переключается вместе с ней.',
  },
  density: {
    label: 'Плотность таблиц',
    type: 'segmented',
    choices: [
      { value: 'normal', label: 'Обычная' },
      { value: 'compact', label: 'Компактная' },
    ],
    note: 'Компактная плотность уменьшает высоту строк — на экране помещается больше записей.',
  },
  perPage: {
    label: 'Записей на странице',
    type: 'select',
    choices: [
      { value: 25, label: '25' },
      { value: 50, label: '50' },
      { value: 100, label: '100' },
      { value: 200, label: '200' },
    ],
    note: 'Размер страницы по умолчанию для всех разделов. Его можно изменить и в самом разделе — выбор сохранится.',
  },
}

const viewSettings = computed(() => ({
  theme: preferences.theme,
  density: preferences.density,
  perPage: preferences.perPage,
}))

/** Сохраняем изменённую настройку в профиле (сохранение — сразу). */
function saveViewSettings(next) {
  if (!next) return
  if (next.theme !== preferences.theme) preferences.set('theme', next.theme)
  if (next.density !== preferences.density) preferences.set('density', next.density)
  if (Number(next.perPage) !== Number(preferences.perPage)) preferences.set('perPage', next.perPage)
}

/* --- Вкладка «Уведомления» --- */
/* Тот же серверный механизм, что у колокольчика (GET/PUT /notifications/settings). */
const notificationCatalogue = ref([])
const notificationSettings = ref({})
const notificationsLoading = ref(false)
const notificationsSaving = ref(false)
const notificationsSaved = ref(false)
const notificationsError = ref('')

async function loadNotificationSettings() {
  notificationsLoading.value = true
  notificationsError.value = ''
  try {
    const data = await repo.notificationSettings()
    notificationCatalogue.value = data?.catalogue || []
    notificationSettings.value = { ...(data?.settings || {}) }
  } catch (err) {
    notificationsError.value = err?.payload?.message || 'Не удалось загрузить настройки уведомлений'
  } finally {
    notificationsLoading.value = false
  }
}

async function saveNotificationSettings() {
  notificationsSaving.value = true
  notificationsError.value = ''
  try {
    await repo.updateNotificationSettings(notificationSettings.value)
    notificationsSaved.value = true
    setTimeout(() => { notificationsSaved.value = false }, 2000)
  } catch (err) {
    notificationsError.value = err?.payload?.message || 'Не удалось сохранить настройки уведомлений'
  } finally {
    notificationsSaving.value = false
  }
}

/* --- Вкладка «О программе» --- */
const whatsNewOpen = ref(false)

onMounted(() => {
  loadNotificationSettings()
})
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Настройки</h2>
      <div class="view-subtitle">Вид портала, уведомления и сведения о программе</div>
    </div>
    <div class="settings-status" aria-live="polite">
      <span v-if="preferences.saving" class="status-saving">Сохранение…</span>
      <span v-else-if="savedVisible" class="status-saved">Сохранено</span>
      <span v-else-if="preferences.error" class="status-error">{{ preferences.error }}</span>
      <span v-else-if="preferences.loadError" class="status-error">{{ preferences.loadError }}</span>
    </div>
  </div>

  <div class="settings-tabs" role="tablist" aria-label="Разделы настроек">
    <button
      v-for="item in TABS"
      :id="`settings-tab-${item.id}`"
      :key="item.id"
      type="button"
      role="tab"
      class="settings-tab"
      :class="{ active: tab === item.id }"
      :aria-selected="tab === item.id"
      :aria-controls="`settings-panel-${item.id}`"
      @click="tab = item.id"
    >
      <AppIcon :name="item.icon" :size="14" /> {{ item.label }}
    </button>
  </div>

  <!-- Вкладка «Вид» -->
  <section
    v-if="tab === 'view'"
    id="settings-panel-view"
    role="tabpanel"
    aria-labelledby="settings-tab-view"
    class="card settings-section"
  >
    <h3>Вид портала</h3>
    <p class="settings-hint">
      Настройки сохраняются в вашем профиле и действуют на всех устройствах,
      где вы вошли в портал.
    </p>
    <ViewSettingsPanel
      :settings="viewSettings"
      :options="VIEW_OPTIONS"
      @update:settings="saveViewSettings"
    />
  </section>

  <!-- Вкладка «Уведомления» -->
  <section
    v-else-if="tab === 'notifications'"
    id="settings-panel-notifications"
    role="tabpanel"
    aria-labelledby="settings-tab-notifications"
    class="card settings-section"
  >
    <h3>Уведомления</h3>
    <p class="settings-hint">
      Какие события приходят в колокольчик. Настройки хранятся в профиле
      и действуют на всех устройствах.
    </p>

    <div v-if="notificationsLoading" class="muted">Загружаем настройки уведомлений…</div>

    <template v-else>
      <label
        v-for="item in notificationCatalogue"
        :key="item.type"
        class="notification-row"
      >
        <input v-model="notificationSettings[item.type]" type="checkbox">
        {{ item.label }}
      </label>

      <p v-if="!notificationCatalogue.length && !notificationsError" class="muted">
        Сервер не вернул список типов уведомлений.
      </p>

      <div class="settings-actions">
        <button
          class="btn btn-primary btn-sm"
          type="button"
          :disabled="notificationsSaving"
          @click="saveNotificationSettings"
        >
          {{ notificationsSaving ? 'Сохранение…' : 'Сохранить' }}
        </button>
        <span v-if="notificationsSaved" class="status-saved">Сохранено</span>
      </div>

      <p v-if="notificationsError" class="settings-error">{{ notificationsError }}</p>
    </template>
  </section>

  <!-- Вкладка «О программе» -->
  <section
    v-else
    id="settings-panel-about"
    role="tabpanel"
    aria-labelledby="settings-tab-about"
    class="card settings-section"
  >
    <h3>О программе</h3>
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
    <p class="settings-hint">
      Корпоративный портал — продукт линейки «По Делу». Состав портала и порядок
      работы описаны в руководстве пользователя.
    </p>
    <div class="settings-actions">
      <RouterLink class="btn btn-sm" :to="{ name: 'guide' }">Открыть руководство</RouterLink>
      <button class="btn btn-sm" type="button" @click="whatsNewOpen = true">Что нового</button>
    </div>
  </section>

  <WhatsNewModal v-if="whatsNewOpen" @close="whatsNewOpen = false" />
</template>

<style scoped>
.settings-tabs {
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.settings-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-text);
  border-radius: var(--radius-sm);
  padding: 6px 12px;
  font-size: 13px;
  font-family: inherit;
  cursor: pointer;
}
.settings-tab.active {
  background: var(--color-primary);
  border-color: var(--color-primary);
  color: #fff;
  font-weight: 600;
}
.settings-section { padding: 16px 18px; }
.settings-section h3 { font-size: 15px; margin-bottom: 4px; }
/* Пояснение к группе настроек */
.settings-hint { font-size: 12px; color: var(--color-text-muted); line-height: 1.5; margin: 0 0 12px; }
.settings-actions { display: flex; align-items: center; gap: 10px; margin-top: 14px; flex-wrap: wrap; }
.settings-actions .btn { text-decoration: none; }
.notification-row {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  padding: 5px 0;
  cursor: pointer;
}
.notification-row input { accent-color: var(--color-primary); }
/* Индикаторы состояния */
.settings-status { font-size: 12.5px; min-height: 18px; }
.status-saving { color: var(--color-text-muted); }
.status-saved { color: var(--color-success); font-weight: 600; }
.status-error, .settings-error { color: var(--color-danger); font-size: 12.5px; }
.settings-error { margin: 10px 0 0; }
/* Сведения о программе */
.about-row { display: flex; justify-content: space-between; gap: 12px; font-size: 13.5px; padding: 4px 0; }
@media (max-width: 640px) {
  .settings-section { padding: 14px; }
  .settings-tabs { gap: 6px; }
  .settings-tab { flex: 1 1 auto; justify-content: center; padding: 8px 10px; }
  .about-row { flex-direction: column; gap: 2px; }
}
</style>
