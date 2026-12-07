<script setup>
/** Главная страница: извещения, ближайшие дни рождения, продукты линейки. */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import RichText from '../components/common/RichText.vue'
import EmployeeAvatar from '../components/employees/EmployeeAvatar.vue'
import { repo } from '../repositories'
import { usePortalStore } from '../stores/portalStore'
import { useUiStore } from '../stores/uiStore'
import { getAvatarColor } from '../utils/avatar'

const portal = usePortalStore()
const ui = useUiStore()
const products = ref([])
const lineProducts = computed(() => products.value.filter((p) => p.kind !== 'repository'))
const repositories = computed(() => products.value.filter((p) => p.kind === 'repository'))

onMounted(async () => {
  portal.fetchAnnouncements()
  if (!portal.employeeDirectory.length) portal.fetchEmployeeDirectory()
  try {
    const data = await repo.products()
    products.value = data.items.filter((p) => p.showOnHome)
  } catch {
    products.value = []
  }
})

function formatDate(iso) {
  return new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: 'long' })
}

const birthdays = computed(() => {
  const today = new Date()
  const start = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  return portal.employeeDirectory
    .filter((e) => e.birthDate)
    .map((e) => {
      const born = new Date(e.birthDate)
      let next = new Date(start.getFullYear(), born.getMonth(), born.getDate())
      if (next < start) next = new Date(start.getFullYear() + 1, born.getMonth(), born.getDate())
      const days = Math.round((next - start) / 86400000)
      const age = next.getFullYear() - born.getFullYear()
      return { employee: e, days, date: next, age }
    })
    .filter((b) => b.days <= 45)
    .sort((a, b) => a.days - b.days)
    .slice(0, 8)
})

const quickLinks = [
  { label: 'Сотрудники', icon: 'users', route: 'employees', hint: 'каталог' },
  { label: 'Внутренняя политика', icon: 'clipboard', route: 'policies', hint: 'реестр' },
  { label: 'Обязанности', icon: 'list', route: 'duties', hint: 'реестр' },
]
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Главная</h2>
      <div class="view-subtitle">Новости и быстрый доступ к разделам портала</div>
    </div>
  </div>

  <div class="home-grid">
    <div>
      <div class="card card-pad">
        <h3 class="widget-title"><AppIcon name="newspaper" :size="16" /> Извещения</h3>
        <EmptyState v-if="!portal.announcements.length" icon="bell" title="Извещений пока нет" />
        <div
          v-for="a in portal.announcements"
          :key="a.id"
          class="announcement"
          :class="{ 'announcement-important': a.isImportant }"
        >
          <div class="announcement-title">
            <AppIcon v-if="a.isImportant" name="star" :size="13" style="color: var(--color-warning)" />
            {{ a.title }}
          </div>
          <div class="announcement-meta">{{ a.authorName }} · {{ formatDate(a.publishedAt) }}</div>
          <div class="announcement-body"><RichText :source="a.body" /></div>
        </div>
      </div>

      <div class="card card-pad" style="margin-top: 14px">
        <h3 class="widget-title"><AppIcon name="link" :size="16" /> Разделы портала</h3>
        <div class="quick-links">
          <RouterLink v-for="link in quickLinks" :key="link.route" :to="{ name: link.route }" class="quick-link">
            <AppIcon :name="link.icon" :size="15" style="color: var(--color-primary)" />
            {{ link.label }}
            <span class="muted">{{ link.hint }}</span>
            <AppIcon name="chevronRight" :size="14" class="muted" style="margin-left: auto" />
          </RouterLink>
        </div>
      </div>
    </div>

    <div>
      <div class="card card-pad">
        <h3 class="widget-title"><AppIcon name="cake" :size="16" /> Ближайшие дни рождения</h3>
        <EmptyState v-if="!birthdays.length" icon="cake" title="В ближайшее время дней рождения нет" />
        <div v-for="b in birthdays" :key="b.employee.id" class="birthday-row" role="button" tabindex="0" style="cursor: pointer" @click="ui.openEmployee(b.employee.id)">
          <EmployeeAvatar :full-name="b.employee.fullName" :photo-url="b.employee.photoUrl" size="sm" />
          <div style="min-width: 0">
            <div style="font-size: 13px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap">{{ b.employee.fullName }}</div>
            <div class="muted" style="font-size: 11.5px">{{ b.employee.department }}</div>
          </div>
          <div class="birthday-date">
            <div class="birthday-when">{{ b.days === 0 ? '🎂 сегодня' : b.date.toLocaleDateString('ru-RU', { day: 'numeric', month: 'short' }) }}</div>
            <div class="birthday-age">{{ b.days === 0 ? `исполняется ${b.age}` : `${b.days} дн.` }}</div>
          </div>
        </div>
      </div>

      <div v-if="lineProducts.length" class="card card-pad" style="margin-top: 14px">
        <h3 class="widget-title"><AppIcon name="layers" :size="16" /> Продукты линейки</h3>
        <div class="quick-links">
          <a v-for="p in lineProducts" :key="p.id" :href="p.url || '#'" class="quick-link" :target="p.url ? '_blank' : undefined" rel="noopener">
            <AppIcon :name="p.icon || 'link'" :size="15" style="color: var(--color-primary)" />
            {{ p.name }}
            <AppIcon name="chevronRight" :size="14" class="muted" style="margin-left: auto" />
          </a>
        </div>
      </div>

      <div v-if="repositories.length" class="card card-pad" style="margin-top: 14px">
        <h3 class="widget-title"><AppIcon name="folder" :size="16" /> Репозитории и сервисы</h3>
        <div class="quick-links">
          <a v-for="p in repositories" :key="p.id" :href="p.url || '#'" class="quick-link" :target="p.url ? '_blank' : undefined" rel="noopener">
            <AppIcon :name="p.icon || 'link'" :size="15" style="color: var(--color-primary)" />
            {{ p.name }}
            <AppIcon name="chevronRight" :size="14" class="muted" style="margin-left: auto" />
          </a>
        </div>
      </div>

      <div class="card card-pad" style="margin-top: 14px">
        <h3 class="widget-title"><AppIcon name="building" :size="16" /> Организация</h3>
        <div class="birthday-row">
          <div class="avatar avatar-sm" :style="{ background: getAvatarColor('users') }"><AppIcon name="users" :size="14" /></div>
          <div>Сотрудников</div>
          <div class="birthday-date birthday-when">{{ portal.employeeDirectory.length }}</div>
        </div>
        <div class="birthday-row">
          <div class="avatar avatar-sm" :style="{ background: getAvatarColor('building') }"><AppIcon name="building" :size="14" /></div>
          <div>Подразделений</div>
          <div class="birthday-date birthday-when">{{ portal.directories.departments.length }}</div>
        </div>
        <div class="birthday-row">
          <div class="avatar avatar-sm" :style="{ background: getAvatarColor('list') }"><AppIcon name="list" :size="14" /></div>
          <div>Должностей</div>
          <div class="birthday-date birthday-when">{{ portal.directories.positions.length }}</div>
        </div>
      </div>
    </div>
  </div>
</template>
