<script setup>
/** Журнал аудита: кто и когда менял сущности портала.
 * Доступ — по полномочию audit.view (не только по роли администратора).
 * Сортировка и постраничная выдача — на сервере. */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import SortTh from '../common/SortTh.vue'
import TablePagination from '../common/TablePagination.vue'
import { repo } from '../../repositories'
import { useAuthStore } from '../../stores/authStore'
import { useRegistryTable } from '../../composables/useRegistryTable'
import { formatDateTime } from '../../utils/formatters'

const auth = useAuthStore()

const action = ref('')

/** Есть ли право видеть журнал. */
const canView = computed(() => auth.can('audit.view'))

const table = useRegistryTable({
  fetcher: (state) => repo.auditEvents({ action: action.value || undefined, ...state }),
  sortKey: 'ts',
  sortDir: 'desc',
  buildParams: (state) => state,
  // Загрузка — только при наличии полномочия audit.view:
  // иначе сервер ответит отказом (auto-загрузка была бы лишним запросом).
  auto: false,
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
  'users.access_granted': 'Доступ выдан',
  'news.created': 'Извещение создано',
  'news.updated': 'Извещение изменено',
  'news.deleted': 'Извещение удалено',
  'documents.uploaded': 'Документ загружен',
  'documents.deleted': 'Документ удалён',
}

/** Подписи полей, которые сервер кладёт в details. */
const FIELD_LABELS = {
  displayName: 'Отображаемое имя',
  login: 'Логин',
  email: 'Email',
  role: 'Роль',
  isActive: 'Активность',
  capabilities: 'Полномочия',
  employeeId: 'Сотрудник',
  department: 'Подразделение',
  position: 'Должность',
}

onMounted(() => {
  if (canView.value) table.load()
})

function label(a) {
  return ACTION_LABELS[a] || a
}

/** Значение поля: пустое — тире, список — через запятую. */
function valueLabel(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—'
  if (typeof value === 'boolean') return value ? 'да' : 'нет'
  return String(value)
}

/**
 * Разбор details в понятный diff «было → стало».
 * Сервер может прислать {changes: {поле: {from, to}}} или {fields: [...]};
 * если изменений нет — показываем содержимое details одной строкой.
 */
function detailsRows(details) {
  if (!details || typeof details !== 'object') return []
  const changes = details.changes || details.diff
  if (changes && typeof changes === 'object' && !Array.isArray(changes)) {
    return Object.entries(changes).map(([key, value]) => {
      const pair = (value && typeof value === 'object' && !Array.isArray(value))
        ? value
        : { from: undefined, to: undefined }
      return {
        field: FIELD_LABELS[key] || key,
        from: valueLabel(pair.from),
        to: valueLabel(pair.to),
      }
    })
  }
  if (Array.isArray(details.fields) && details.fields.length) {
    return details.fields.map((f) => ({
      field: FIELD_LABELS[f] || f,
      from: '—',
      to: '—',
    }))
  }
  return []
}

/** Текст изменений для выгрузки в CSV. */
function detailsText(details) {
  const rows = detailsRows(details)
  if (rows.length) {
    return rows.map((r) => `${r.field}: ${r.from} → ${r.to}`).join('; ')
  }
  if (!details) return ''
  if (typeof details === 'object') {
    const entries = Object.entries(details)
    if (!entries.length) return ''
    return entries.map(([k, v]) => `${k}: ${valueLabel(v)}`).join('; ')
  }
  return String(details)
}

/** Ссылка на серверную выгрузку журнала в CSV с тем же фильтром по действию. */
const exportUrl = computed(() => repo.auditExportUrl({ action: action.value || undefined }))
</script>

<template>
  <div v-if="!canView" class="card card-pad audit-denied">
    <AppIcon name="shield" :size="18" />
    <div>
      <div style="font-weight: 600">Недостаточно прав</div>
      <div class="muted" style="font-size: 12.5px">Журнал аудита доступен по полномочию «audit.view».</div>
    </div>
  </div>

  <template v-else>
    <div class="toolbar">
      <select v-model="action" class="select" aria-label="Фильтр по действию">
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
      <a
        class="btn export-btn"
        :href="exportUrl"
        style="margin-left: auto"
        target="_blank"
        rel="noopener"
        aria-label="Выгрузить журнал аудита в CSV"
        title="Выгрузить отфильтрованный журнал в CSV"
      >
        <AppIcon name="download" :size="14" /> Экспорт CSV
      </a>
    </div>

    <div v-if="table.loading" class="audit-loading" role="status">Загрузка журнала…</div>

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
            <td class="audit-details">
              <template v-if="detailsRows(e.details).length">
                <div v-for="row in detailsRows(e.details)" :key="row.field" class="audit-diff">
                  <span class="audit-diff-field">{{ row.field }}</span>
                  <span class="audit-diff-from">{{ row.from }}</span>
                  <span class="audit-diff-arrow" aria-hidden="true">→</span>
                  <span class="audit-diff-to">{{ row.to }}</span>
                </div>
              </template>
              <span v-else class="muted">{{ detailsText(e.details) }}</span>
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
</template>

<style scoped>
.audit-denied { display: flex; align-items: center; gap: 12px; }
.audit-loading { font-size: 12.5px; color: var(--color-text-muted); margin-bottom: 8px; }

/* Ссылка-экспорт: подчёркивание ссылки не нужно. */
.export-btn { text-decoration: none; }

/* Детали события: «было → стало» по каждому полю. */
.audit-details { font-size: 12px; max-width: 420px; }
.audit-diff { display: flex; align-items: baseline; gap: 6px; flex-wrap: wrap; }
.audit-diff-field { color: var(--color-text-muted); }
.audit-diff-from { color: var(--color-text-muted); text-decoration: line-through; }
.audit-diff-arrow { color: var(--color-text-muted); }
.audit-diff-to { color: var(--color-text); font-weight: 600; overflow-wrap: anywhere; }
</style>
