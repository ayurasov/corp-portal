<script setup>
/** «Что нового»: изменения релиз за релизом (источник — RELEASES.md бэкенда).
 * Бейдж «новое» в меню гаснет после просмотра свежей версии. */
import { onMounted, ref } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import { repo } from '../repositories'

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
  <div class="view-header">
    <div>
      <h2>Что нового</h2>
      <div class="view-subtitle">Изменения портала релиз за релизом</div>
    </div>
  </div>

  <EmptyState v-if="!loading && !releases.length" icon="history" title="История изменений не найдена" />

  <div v-for="r in releases" :key="r.version" class="card release-card">
    <div class="release-head">
      <span class="release-version">{{ r.version }}</span>
      <span class="muted" style="font-size: 12.5px">{{ fmtDate(r.date) }}</span>
    </div>
    <div v-for="key in ORDER" :key="key">
      <template v-if="r.sections[key]?.length">
        <div class="release-section">
          <AppIcon :name="SECTION_ICONS[key]" :size="13" />
          {{ SECTION_TITLES[key] }}
        </div>
        <ul class="release-list">
          <li v-for="(item, i) in r.sections[key]" :key="i">{{ item }}</li>
        </ul>
      </template>
    </div>
  </div>
</template>

<style scoped>
.release-card { padding: 16px 18px; margin-bottom: 12px; }
.release-head { display: flex; align-items: baseline; gap: 10px; margin-bottom: 10px; }
.release-version { font-size: 16px; font-weight: 700; color: var(--color-primary); }
.release-section {
  display: flex; align-items: center; gap: 6px;
  font-size: 11px; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.4px; color: var(--color-text-muted);
  margin: 10px 0 6px;
}
.release-list { margin: 0; padding-left: 20px; }
.release-list li { font-size: 13.5px; line-height: 1.6; margin-bottom: 3px; }
</style>
