<script setup>
import { onMounted, ref } from 'vue'

import { usePortalStore } from '../stores/portalStore'

const portal = usePortalStore()
const failed = ref(false)

const quickLinks = [
  { label: 'Сотрудники', route: 'employees', hint: 'Каталог с отделами и номерами' },
  { label: 'Внутренняя политика', route: 'policies', hint: 'Реестр положений и регламентов' },
  { label: 'Функциональные обязанности', route: 'duties', hint: 'Реестр по отделам' },
]

onMounted(async () => {
  try {
    await portal.fetchAnnouncements()
  } catch {
    failed.value = true
  }
})

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: 'long', year: 'numeric' })
}
</script>

<template>
  <h1 class="page-title">Главная</h1>
  <p class="page-subtitle">Новости и быстрый доступ к разделам портала</p>

  <div class="panel">
    <h2 style="margin: 0 0 14px; font-size: 18px">Извещения</h2>
    <p v-if="failed" class="empty">Не удалось загрузить извещения</p>
    <p v-else-if="!portal.announcements.length" class="empty">Извещений пока нет</p>
    <div
      v-for="a in portal.announcements"
      :key="a.id"
      class="announcement"
      :class="{ 'announcement-important': a.isImportant }"
    >
      <div class="announcement-title">{{ a.title }}</div>
      <div class="announcement-meta">{{ a.authorName }} · {{ formatDate(a.publishedAt) }}</div>
      <div>{{ a.body }}</div>
    </div>
  </div>

  <div class="cards">
    <RouterLink v-for="link in quickLinks" :key="link.route" :to="{ name: link.route }" style="text-decoration: none; color: inherit">
      <div class="panel" style="margin: 0">
        <div style="font-weight: 600; margin-bottom: 4px">{{ link.label }} →</div>
        <div class="muted" style="font-size: 13px">{{ link.hint }}</div>
      </div>
    </RouterLink>
  </div>
</template>
