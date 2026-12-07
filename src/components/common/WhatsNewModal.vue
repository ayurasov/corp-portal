<script setup>
/**
 * «Что нового»: изменения релиз за релизом (источник — RELEASES.md бэкенда).
 * Открывается из нижней зоны бокового меню; бейдж «новое» гаснет
 * после просмотра свежей версии.
 *
 * Пункт релиза приходит с зачином (выделенным жирным) и остатком текста —
 * так читается лучше, чем сплошной абзац (паттерн todo-planner).
 */
import { onMounted, ref } from 'vue'

import AppIcon from './AppIcon.vue'
import ModalBase from './ModalBase.vue'
import { repo } from '../../repositories'

const emit = defineEmits(['close'])

const releases = ref([])
const loading = ref(true)

const SECTION_TITLES = { added: 'Добавлено', changed: 'Изменено', fixed: 'Исправлено', removed: 'Удалено', security: 'Безопасность' }
const SECTION_ICONS = { added: 'plus', changed: 'edit', fixed: 'check', removed: 'trash', security: 'shield' }
const ORDER = ['added', 'changed', 'fixed', 'removed', 'security']

function fmtDate(iso) {
  if (!iso) return ''
  return new Date(iso + 'T00:00:00').toLocaleDateString('ru-RU', { day: 'numeric', month: 'long', year: 'numeric' })
}

onMounted(async () => {
  try {
    const data = await repo.releases()
    releases.value = data.items
    // просмотренную версию запоминаем — бейдж в меню снимается
    if (data.latest) localStorage.setItem('cp.seenRelease', data.latest)
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <ModalBase
    title="Что нового"
    eyebrow="История изменений"
    subtitle="Что изменилось в портале — по версиям."
    wide
    @close="emit('close')"
  >
    <div v-if="loading" class="wn-loading">Загружаем историю изменений…</div>

    <template v-else-if="releases.length">
      <!-- Последний релиз — крупно, как «герой» окна -->
      <div class="wn-hero">
        <div class="wn-hero-side">
          <div class="wn-hero-version">{{ releases[0].version }}</div>
          <div class="wn-hero-date">{{ fmtDate(releases[0].date) }}</div>
        </div>
        <p v-if="releases[0].summary" class="wn-hero-summary">{{ releases[0].summary }}</p>
        <span class="wn-hero-badge"><AppIcon name="star" :size="12" /> Текущий релиз</span>
      </div>

      <div class="wn-release current">
        <template v-for="key in ORDER" :key="key">
          <template v-if="releases[0].sections[key]?.length">
            <div class="wn-section" :data-kind="key">
              <span class="wn-section-icon"><AppIcon :name="SECTION_ICONS[key]" :size="12" /></span>
              {{ SECTION_TITLES[key] }}
            </div>
            <ul class="wn-list">
              <li v-for="(item, i) in releases[0].sections[key]" :key="i">
                <strong v-if="item.lead">{{ item.lead }}</strong>
                <span>{{ item.text }}</span>
              </li>
            </ul>
          </template>
        </template>
      </div>

      <!-- Предыдущие релизы — компактно -->
      <template v-if="releases.length > 1">
        <div class="wn-history-title">Предыдущие версии</div>
        <details v-for="r in releases.slice(1)" :key="r.version" class="wn-release-card">
          <summary>
            <span class="wn-release-version">{{ r.version }}</span>
            <span class="muted wn-release-date">{{ fmtDate(r.date) }}</span>
            <span v-if="r.summary" class="muted wn-release-summary">{{ r.summary }}</span>
            <AppIcon name="chevronDown" :size="14" class="wn-chevron" />
          </summary>
          <div v-for="key in ORDER" :key="key">
            <template v-if="r.sections[key]?.length">
              <div class="wn-section" :data-kind="key">
                <span class="wn-section-icon"><AppIcon :name="SECTION_ICONS[key]" :size="12" /></span>
                {{ SECTION_TITLES[key] }}
              </div>
              <ul class="wn-list">
                <li v-for="(item, i) in r.sections[key]" :key="i">
                  <strong v-if="item.lead">{{ item.lead }}</strong>
                  <span>{{ item.text }}</span>
                </li>
              </ul>
            </template>
          </div>
        </details>
      </template>
    </template>

    <div v-else class="wn-loading">История изменений не найдена</div>
  </ModalBase>
</template>

<style scoped>
.wn-loading {
  padding: 48px 0;
  text-align: center;
  color: var(--color-text-muted);
  font-size: 13.5px;
}

/* Герой: последняя версия крупным планом */
.wn-hero {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 18px 20px;
  border-radius: var(--radius-md);
  background: linear-gradient(135deg, rgba(79, 124, 255, 0.12), rgba(79, 124, 255, 0.03));
  border: 1px solid rgba(79, 124, 255, 0.25);
  margin-bottom: 14px;
}
.wn-hero-side { flex: 0 0 auto; }
.wn-hero-version {
  font-size: 26px;
  font-weight: 800;
  letter-spacing: -0.5px;
  color: var(--color-primary);
  line-height: 1.1;
}
.wn-hero-date { font-size: 12.5px; color: var(--color-text-muted); margin-top: 3px; }
.wn-hero-summary {
  flex: 1 1 auto;
  min-width: 0;
  margin: 0;
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--color-text);
  font-weight: 600;
}
.wn-hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex: 0 0 auto;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--color-primary);
  background: rgba(79, 124, 255, 0.12);
  border-radius: 999px;
  padding: 5px 11px;
  white-space: nowrap;
}

.wn-release.current { margin-bottom: 6px; }

.wn-section {
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: var(--color-text-muted);
  margin: 12px 0 6px;
}
.wn-section-icon {
  display: inline-flex;
  width: 20px;
  height: 20px;
  align-items: center;
  justify-content: center;
  border-radius: 6px;
  background: var(--color-bg);
  color: var(--color-text-muted);
}
.wn-section[data-kind="added"] .wn-section-icon { color: #16a34a; background: rgba(22, 163, 74, 0.1); }
.wn-section[data-kind="changed"] .wn-section-icon { color: #4f7cff; background: rgba(79, 124, 255, 0.1); }
.wn-section[data-kind="fixed"] .wn-section-icon { color: #d97706; background: rgba(217, 119, 6, 0.1); }
.wn-section[data-kind="removed"] .wn-section-icon { color: #dc2626; background: rgba(220, 38, 38, 0.1); }
.wn-section[data-kind="security"] .wn-section-icon { color: #7c3aed; background: rgba(124, 58, 237, 0.1); }

.wn-list { margin: 0 0 4px; padding-left: 10px; list-style: none; }
.wn-list li {
  position: relative;
  font-size: 13.5px;
  line-height: 1.6;
  padding-left: 16px;
  margin-bottom: 5px;
}
.wn-list li::before {
  content: '';
  position: absolute;
  left: 0;
  top: 9px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--color-border-strong, #cbd5e1);
}
.wn-list li strong {
  font-weight: 700;
  color: var(--color-text);
  margin-right: 4px;
}

/* Предыдущие релизы — сворачиваемые карточки */
.wn-history-title {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.4px;
  color: var(--color-text-muted);
  margin: 20px 0 8px;
}
.wn-release-card {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  margin-bottom: 8px;
  overflow: hidden;
}
.wn-release-card summary {
  display: flex;
  align-items: baseline;
  gap: 10px;
  padding: 11px 14px;
  cursor: pointer;
  list-style: none;
  user-select: none;
}
.wn-release-card summary::-webkit-details-marker { display: none; }
.wn-release-card summary:hover { background: var(--color-bg); }
.wn-release-version { font-weight: 700; font-size: 14px; flex: 0 0 auto; }
.wn-release-date { font-size: 12px; flex: 0 0 auto; }
.wn-release-summary {
  flex: 1 1 auto;
  min-width: 0;
  font-size: 12px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.wn-chevron {
  margin-left: auto;
  align-self: center;
  color: var(--color-text-muted);
  transition: transform 0.15s;
}
.wn-release-card[open] .wn-chevron { transform: rotate(180deg); }
.wn-release-card > div { padding: 0 14px 10px; }
</style>
