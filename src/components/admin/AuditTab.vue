<script setup>
/** Журнал аудита: кто и когда менял сущности портала.
 * Сортировка и постраничная выдача — на сервере. */
import { onMounted, ref, watch } from 'vue'

import SortTh from '../common/SortTh.vue'
import TablePagination from '../common/TablePagination.vue'
import EmptyState from '../common/EmptyState.vue'
import { repo } from '../../repositories'
import { useRegistryTable } from '../../composables/useRegistryTable'
import { formatDateTime } from '../../utils/formatters'

const action = ref('')

const table = useRegistryTable({
  fetcher: (state) => repo.auditEvents({ action: action.value || undefined, ...state }),
  sortKey: 'ts',
  sortDir: 'desc',
  buildParams: (state) => state,
})

watch(action, () => {
  table.page = 1
  table.load()
})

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

onMounted(() => table.load())

function label(a) {
  return ACTION_LABELS[a] || a
}
</script>

<template>
  <div class="toolbar">
    <select v-model="action" class="select">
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
    <span class="muted" style="font-size: 12.5px">событий: {{ table.total }}</span>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <EmptyState v-if="table.isEmpty" icon="history" title="Событий пока нет" />
    <table v-else class="grid">
      <thead>
        <tr>
          <SortTh label="Время" :active="table.sortBy === 'ts'" :dir="table.sortDir" @sort="table.toggleSort('ts')" />
          <SortTh label="Действие" :active="table.sortBy === 'action'" :dir="table.sortDir" @sort="table.toggleSort('action')" />
          <SortTh label="Кто" :active="table.sortBy === 'who'" :dir="table.sortDir" @sort="table.toggleSort('who')" />
          <SortTh label="Объект" :active="table.sortBy === 'object'" :dir="table.sortDir" @sort="table.toggleSort('object')" />
          <th>Детали</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="e in table.items" :key="e.id">
          <td class="muted" style="white-space: nowrap">{{ formatDateTime(e.at) }}</td>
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

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Событий"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />
</template>
