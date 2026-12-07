<script setup>
/**
 * История изменений сущности: кто, когда и что именно изменил.
 *
 * Данные: GET /api/history/entity/<entityType>/<entityId> →
 * {items: [{id, at, actorLogin, action, changes: {поле: {from, to}}}],
 *  total, page, perPage, pages}.
 *
 * Список показывает автора, время, действие и блок «было → стало»
 * по каждому изменённому полю. Автора можно отфильтровать,
 * постраничная навигация — общая TablePagination портала.
 */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from './AppIcon.vue'
import EmptyState from './EmptyState.vue'
import ModalBase from './ModalBase.vue'
import TablePagination from './TablePagination.vue'
import { repo } from '../../repositories'
import { formatDateTime } from '../../utils/formatters'

const props = defineProps({
  /** Тип сущности: 'user', 'employee', 'policy'… */
  entityType: { type: String, required: true },
  /** Идентификатор сущности в её разделе. */
  entityId: { type: [String, Number], required: true },
  title: { type: String, default: 'История изменений' },
})
const emit = defineEmits(['close'])

const items = ref([])
const total = ref(0)
const pages = ref(1)
const page = ref(1)
// Размер страницы — из общих вариантов TablePagination (25/50/100/200),
// иначе переключатель показывал бы значение, которого нет в списке.
const perPage = ref(25)
const loading = ref(false)
const error = ref('')
/** Фильтр по автору (логин). */
const actorFilter = ref('')

/** Подписи полей: известные — по-русски, остальные — как прислал сервер. */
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
  phone: 'Телефон',
  managerName: 'Руководитель',
}

/** Подписи действий журнала. */
const ACTION_LABELS = {
  created: 'Создание',
  updated: 'Изменение',
  'users.created': 'Пользователь создан',
  'users.updated': 'Пользователь изменён',
  'users.deleted': 'Пользователь удалён',
  'users.password_reset': 'Сброс пароля',
  'users.access_granted': 'Доступ выдан',
}

function actionLabel(action) {
  return ACTION_LABELS[action] || action || 'Изменение'
}

function fieldLabel(key) {
  return FIELD_LABELS[key] || key
}

/** Значение поля для показа: пустое — тире, список — через запятую. */
function valueLabel(value) {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.length ? value.join(', ') : '—'
  if (typeof value === 'boolean') return value ? 'да' : 'нет'
  return String(value)
}

/** «Было» и «стало» по одному полю: сервер присылает {from, to}. */
function changePair(change) {
  if (!change || typeof change !== 'object') return { from: change, to: undefined }
  if (Array.isArray(change)) return { from: change[0], to: change[1] }
  return { from: change.from, to: change.to }
}

/** Авторы, встречающиеся в загруженной части истории. */
const authors = computed(() => {
  const list = items.value.map((i) => i.actorLogin).filter(Boolean)
  return [...new Set(list)].sort((a, b) => a.localeCompare(b, 'ru'))
})

/**
 * Фильтр по автору применяется к загруженной странице: параметр author
 * отдаём серверу, но дополнительно фильтруем строки на клиенте —
 * так список остаётся корректным, даже если сервер параметр не поддерживает.
 */
const visibleItems = computed(() => (
  actorFilter.value
    ? items.value.filter((i) => i.actorLogin === actorFilter.value)
    : items.value
))

async function load(nextPage = 1) {
  loading.value = true
  error.value = ''
  try {
    const data = await repo.entityHistory(props.entityType, props.entityId, {
      page: nextPage,
      perPage: perPage.value,
      author: actorFilter.value || undefined,
    })
    items.value = data?.items || []
    total.value = data?.total ?? items.value.length
    pages.value = data?.pages ?? 1
    page.value = data?.page ?? nextPage
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось загрузить историю'
    items.value = []
    total.value = 0
    pages.value = 1
  } finally {
    loading.value = false
  }
}

function setPage(next) {
  const target = Math.min(Math.max(1, next), Math.max(1, pages.value))
  if (target === page.value) return
  page.value = target
  load(target)
}

function setPerPage(next) {
  perPage.value = next
  page.value = 1
  load(1)
}

/** Смена фильтра по автору — с первой страницы. */
watch(actorFilter, () => {
  page.value = 1
  load(1)
})

onMounted(() => load(1))
</script>

<template>
  <ModalBase :title="title" wide fill @close="emit('close')">
    <div class="history-toolbar">
      <select v-model="actorFilter" class="select" aria-label="Фильтр по автору">
        <option value="">Все авторы</option>
        <option v-for="a in authors" :key="a" :value="a">{{ a }}</option>
      </select>
      <span class="muted history-count">записей: {{ total }}</span>
    </div>

    <div v-if="error" class="history-error" role="alert">{{ error }}</div>

    <div class="history-list scroll-thin">
      <div v-if="loading" class="history-hint">Загрузка…</div>
      <EmptyState
        v-else-if="!visibleItems.length"
        icon="history"
        title="Изменений пока нет"
        hint="История этой сущности пуста"
      />
      <article v-for="item in visibleItems" :key="item.id" class="history-item">
        <div class="history-item-head">
          <span class="history-action">{{ actionLabel(item.action) }}</span>
          <span class="history-meta">{{ item.actorLogin || 'система' }} · {{ formatDateTime(item.at) }}</span>
        </div>
        <dl v-if="item.changes && Object.keys(item.changes).length" class="history-changes">
          <div v-for="(change, key) in item.changes" :key="key" class="history-change">
            <dt class="history-change-field">{{ fieldLabel(key) }}</dt>
            <dd class="history-change-values">
              <span class="history-from">{{ valueLabel(changePair(change).from) }}</span>
              <AppIcon name="chevronRight" :size="12" />
              <span class="history-to">{{ valueLabel(changePair(change).to) }}</span>
            </dd>
          </div>
        </dl>
      </article>
    </div>

    <TablePagination
      :total="total"
      :page="page"
      :pages="pages"
      :from="total ? (page - 1) * perPage + 1 : 0"
      :to="Math.min(page * perPage, total)"
      :per-page="perPage"
      :loading="loading"
      label="Записей"
      @page="setPage"
      @per-page="setPerPage"
    />
  </ModalBase>
</template>

<style scoped>
.history-toolbar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.history-count { font-size: 12.5px; }
.history-error {
  font-size: 12.5px;
  color: var(--color-danger);
  margin-bottom: 10px;
}

.history-list { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
.history-hint { font-size: 12.5px; color: var(--color-text-muted); text-align: center; padding: 12px 0; }

.history-item {
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  padding: 10px 12px;
  background: var(--color-surface);
}
.history-item-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.history-action { font-size: 13px; font-weight: 600; }
.history-meta { font-size: 11.5px; color: var(--color-text-muted); }

.history-changes { margin: 8px 0 0; display: flex; flex-direction: column; gap: 4px; }
.history-change { display: flex; align-items: baseline; gap: 10px; }
.history-change-field { font-size: 12px; color: var(--color-text-muted); min-width: 130px; }
.history-change-values {
  margin: 0;
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12.5px;
  overflow-wrap: anywhere;
}
.history-from { color: var(--color-text-muted); text-decoration: line-through; }
.history-to { color: var(--color-text); font-weight: 600; }

@media (max-width: 640px) {
  .history-change { flex-direction: column; gap: 2px; }
  .history-change-field { min-width: 0; }
}
</style>
