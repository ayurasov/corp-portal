<script setup>
/** Журнал аудита: кто и когда менял сущности портала. */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import SortTh from '../common/SortTh.vue'
import { useTableSort } from '../../utils/tableSort'
import EmptyState from '../common/EmptyState.vue'
import { repo } from '../../repositories'

const events = ref([])

// сортировка по клику на заголовок
const { sortBy, sortDir, toggle, apply } = useTableSort('ts', 'desc')
const sortedEvents = computed(() => apply(events.value, {
  ts: (e) => e.ts || e.createdAt,
  action: (e) => e.action,
  who: (e) => e.who || e.userLogin,
  object: (e) => e.object,
}))
const action = ref('')

const ACTION_LABELS = {
  'auth.login': 'Вход',
  'auth.password_changed': 'Смена пароля',
  'settings.updated': 'Настройки',
  'users.created': 'Пользователь создан',
  'users.updated': 'Пользователь изменён',
  'users.password_reset': 'Сброс пароля',
  'users.deleted': 'Пользователь удалён',
  'news.created': 'Извещение создано',
  'news.updated': 'Извещение изменено',
  'news.deleted': 'Извещение удалено',
  'documents.uploaded': 'Документ загружен',
  'documents.deleted': 'Документ удалён',
}

async function load() {
  const data = await repo.auditEvents({ action: action.value || undefined, limit: 200 })
  events.value = data.items
}
onMounted(load)

function fmt(iso) {
  return new Date(iso).toLocaleString('ru-RU')
}
function label(a) {
  return ACTION_LABELS[a] || a
}
</script>

<template>
  <div class="toolbar">
    <select v-model="action" class="select" @change="load">
      <option value="">Все действия</option>
      <optgroup label="Аутентификация">
        <option value="auth">Вход и пароли</option>
      </optgroup>
      <optgroup label="Контент">
        <option value="news">Извещения</option>
        <option value="documents">Документы</option>
      </optgroup>
      <optgroup label="Администрирование">
        <option value="users">Пользователи</option>
        <option value="settings">Настройки</option>
      </optgroup>
    </select>
    <span class="muted" style="font-size: 12.5px">{{ events.length }} событий</span>
  </div>

  <div class="card" style="overflow-x: auto">
    <EmptyState v-if="!events.length" icon="history" title="Событий пока нет" />
    <table v-else class="grid">
      <thead>
        <tr>
          <SortTh label="Время" :active="sortBy === 'ts'" :dir="sortDir" @sort="toggle('ts')" />
          <SortTh label="Действие" :active="sortBy === 'action'" :dir="sortDir" @sort="toggle('action')" />
          <SortTh label="Кто" :active="sortBy === 'who'" :dir="sortDir" @sort="toggle('who')" />
          <SortTh label="Объект" :active="sortBy === 'object'" :dir="sortDir" @sort="toggle('object')" />
          <th>Детали</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in sortedEvents" :key="e.id">
          <td class="muted" style="white-space: nowrap">{{ fmt(e.at) }}</td>
          <td><span class="tag">{{ label(e.action) }}</span></td>
          <td style="font-weight: 600">{{ e.actorLogin || '—' }}</td>
          <td class="muted">{{ e.entity }}<template v-if="e.entityId"> #{{ e.entityId }}</template></td>
          <td class="muted" style="font-size: 12px; max-width: 380px; overflow: hidden; text-overflow: ellipsis">
            {{ e.details ? JSON.stringify(e.details) : '' }}
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
