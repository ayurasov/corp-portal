<script setup>
/**
 * Блок «Журнал запусков»: фильтры по источнику и статусу, постраничный
 * список и раскрытие запуска со списком изменений.
 *
 * Данные читаются напрямую из репозитория (как в других вкладках
 * администрирования); вкладка (SyncPanel.vue) подсказывает обновление
 * через счётчик refreshToken.
 */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import SkeletonTable from '../common/SkeletonTable.vue'
import TablePagination from '../common/TablePagination.vue'
import { RUN_STATUS, actionBadge, actionLabel, entityLabel, sourceLabel, statusBadge, statusLabel, triggerLabel } from './syncLabels'
import { repo } from '../../repositories'
import { formatDateTime } from '../../utils/formatters'

const props = defineProps({
  /** Источники — для фильтра журнала (приходят из вкладки). */
  sources: { type: Array, default: () => [] },
  /** Счётчик обновления: изменился — значит пора перечитать журнал. */
  refreshToken: { type: Number, default: 0 },
  /** Счётчик автоопроса: вкладка обновляет журнал, пока идут активные запуски. */
  pollToken: { type: Number, default: 0 },
})

const emit = defineEmits(['active'])

const runs = ref([])
const total = ref(0)
const page = ref(1)
const perPage = ref(20)
const pages = ref(1)
const loading = ref(false)
const error = ref('')

const sourceFilter = ref('')
const statusFilter = ref('')

/** Раскрытый запуск и его изменения. */
const expandedId = ref(null)
const changes = ref([])
const changesLoading = ref(false)
const changesError = ref('')

const from = computed(() => (total.value ? (page.value - 1) * perPage.value + 1 : 0))
const to = computed(() => Math.min(page.value * perPage.value, total.value))

/** Есть ли активные запуски (в очереди или выполняются) — признак для автоопроса. */
const hasActive = computed(() => runs.value.some((r) => r.status === 'queued' || r.status === 'running'))

/** Источники для фильтра: список источников и служебные запуски (все, сверка). */
const sourceOptions = computed(() => [
  ...props.sources.map((s) => ({ value: s.name, label: s.title || s.name })),
  { value: 'all', label: 'Все источники (запуск)' },
  { value: 'reconcile', label: 'Сверка списков' },
])

watch(hasActive, (value) => emit('active', value), { immediate: true })

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await repo.syncRuns({
      source: sourceFilter.value || undefined,
      status: statusFilter.value || undefined,
      page: page.value,
      perPage: perPage.value,
    })
    runs.value = data.items || []
    total.value = data.total ?? runs.value.length
    pages.value = data.pages ?? 1
    if (data.page) page.value = data.page
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось получить журнал запусков'
    runs.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

/** Изменения раскрытого запуска. */
async function loadChanges(id) {
  changesLoading.value = true
  changesError.value = ''
  changes.value = []
  try {
    const data = await repo.syncRun(id)
    changes.value = data.changes || []
  } catch (e) {
    changesError.value = e.payload?.message || 'Не удалось получить изменения запуска'
  } finally {
    changesLoading.value = false
  }
}

/** Раскрыть или свернуть запуск. */
function toggleExpand(run) {
  if (expandedId.value === run.id) {
    expandedId.value = null
    return
  }
  expandedId.value = run.id
  loadChanges(run.id)
}

function retryChanges() {
  if (expandedId.value !== null) loadChanges(expandedId.value)
}

function setPage(next) {
  page.value = next
  load()
}

function setPerPage(next) {
  perPage.value = next
  page.value = 1
  load()
}

watch([sourceFilter, statusFilter], () => {
  page.value = 1
  load()
})

watch(() => [props.refreshToken, props.pollToken], () => load())

onMounted(load)
</script>

<template>
  <div class="card sync-block">
    <div class="sync-block-head">
      <h3 class="sync-block-title">
        <AppIcon name="history" :size="15" /> Журнал запусков
      </h3>
      <div class="sync-block-actions">
        <select v-model="sourceFilter" class="select" aria-label="Фильтр журнала по источнику">
          <option value="">Все источники</option>
          <option v-for="s in sourceOptions" :key="s.value" :value="s.value">{{ s.label }}</option>
        </select>
        <select v-model="statusFilter" class="select" aria-label="Фильтр журнала по статусу">
          <option value="">Все статусы</option>
          <option v-for="(s, key) in RUN_STATUS" :key="key" :value="key">{{ s.label }}</option>
        </select>
        <span class="muted" style="font-size: 12.5px">запусков: {{ total }}</span>
        <button class="btn btn-sm" type="button" :disabled="loading" @click="load">
          <AppIcon name="repeat" :size="13" /> Обновить
        </button>
      </div>
    </div>

    <div v-if="error" class="card card-pad sync-error" role="alert">
      <AppIcon name="alert" :size="16" />
      <span>{{ error }}</span>
      <button class="btn btn-sm" type="button" style="margin-left: auto" @click="load">Повторить</button>
    </div>

    <SkeletonTable v-else-if="loading && !runs.length" :rows="5" :cols="6" label="Загрузка журнала…" />

    <EmptyState
      v-else-if="!runs.length"
      icon="history"
      title="Запусков пока нет"
      hint="Поставьте задание кнопкой «Запустить» в блоке «Источники»"
    />

    <div v-else class="sync-table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th style="width: 40px"></th>
            <th>Запуск</th>
            <th>Источник</th>
            <th>Статус</th>
            <th>Счётчики</th>
            <th>Повод</th>
            <th style="width: 120px"></th>
          </tr>
        </thead>
        <tbody>
          <template v-for="run in runs" :key="run.id">
            <tr>
              <td>
                <button
                  class="btn btn-sm btn-ghost sync-expand"
                  type="button"
                  :aria-expanded="expandedId === run.id"
                  :aria-label="expandedId === run.id ? 'Свернуть изменения запуска' : 'Показать изменения запуска'"
                  @click="toggleExpand(run)"
                >
                  <AppIcon :name="expandedId === run.id ? 'chevronUp' : 'chevronDown'" :size="14" />
                </button>
              </td>
              <td>
                <div style="font-weight: 600">№{{ run.id }}</div>
                <div class="muted" style="font-size: 12px; white-space: nowrap">{{ formatDateTime(run.createdAt) }}</div>
              </td>
              <td>{{ sourceLabel(run.source) }}</td>
              <td>
                <span class="badge" :class="statusBadge(run.status)">{{ statusLabel(run.status) }}</span>
                <div v-if="run.message" class="muted sync-cell-sub">{{ run.message }}</div>
              </td>
              <td>
                <div class="sync-counters">
                  <span>получено {{ run.fetched }}</span>
                  <span>создано {{ run.created }}</span>
                  <span>обновлено {{ run.updated }}</span>
                  <span>без изменений {{ run.unchanged }}</span>
                  <span>конфликтов {{ run.conflicts }}</span>
                  <span>ошибок {{ run.errors }}</span>
                </div>
              </td>
              <td>
                <div>{{ triggerLabel(run.trigger) }}</div>
                <div v-if="run.requestedBy" class="muted" style="font-size: 12px">{{ run.requestedBy }}</div>
              </td>
              <td style="text-align: right">
                <button class="btn btn-sm" type="button" @click="toggleExpand(run)">
                  {{ expandedId === run.id ? 'Свернуть' : 'Изменения' }}
                </button>
              </td>
            </tr>
            <tr v-if="expandedId === run.id">
              <td colspan="7" class="sync-changes-cell">
                <div v-if="changesLoading" class="muted" style="font-size: 12.5px">Загрузка изменений…</div>
                <div v-else-if="changesError" class="sync-error">
                  <AppIcon name="alert" :size="15" />
                  <span>{{ changesError }}</span>
                  <button class="btn btn-sm" type="button" @click="retryChanges">Повторить</button>
                </div>
                <EmptyState v-else-if="!changes.length" icon="list" title="Изменений нет" />
                <table v-else class="grid sync-changes">
                  <thead>
                    <tr>
                      <th>Действие</th>
                      <th>Сущность</th>
                      <th>Содержание</th>
                      <th style="width: 150px">Время</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="ch in changes" :key="ch.id">
                      <td><span class="badge" :class="actionBadge(ch.action)">{{ actionLabel(ch.action) }}</span></td>
                      <td>{{ entityLabel(ch.entity) }}</td>
                      <td>{{ ch.summary || '—' }}</td>
                      <td class="muted" style="white-space: nowrap">{{ formatDateTime(ch.createdAt) }}</td>
                    </tr>
                  </tbody>
                </table>
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <div class="sync-pagination">
      <TablePagination
        :total="total"
        :page="page"
        :pages="pages"
        :from="from"
        :to="to"
        :per-page="perPage"
        :loading="loading"
        label="запусков"
        @page="setPage"
        @per-page="setPerPage"
      />
    </div>
  </div>
</template>
