<script setup>
/**
 * Вкладка администрирования «Синхронизация» (релиз 1.7.0).
 *
 * Четыре блока: источники, журнал запусков, конфликты, сверка списков.
 * Веб-приложение к источнику не ходит: «Запустить» ставит задание в очередь,
 * выполняет его воркер портала, поэтому результат появляется в журнале позже.
 * Журнал обновляется по кнопке «Обновить» и автоматически — пока есть
 * активные запуски (опрос не чаще раза в 15 секунд, при уходе с вкладки
 * опрос останавливается).
 */
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import SyncConflictsBlock from './SyncConflictsBlock.vue'
import SyncReconcileBlock from './SyncReconcileBlock.vue'
import SyncRunsBlock from './SyncRunsBlock.vue'
import SyncSourcesBlock from './SyncSourcesBlock.vue'
import { repo } from '../../repositories'
import { useAuthStore } from '../../stores/authStore'
import { useToastStore } from '../../stores/toastStore'
import { formatDateTime } from '../../utils/formatters'

const auth = useAuthStore()
const toast = useToastStore()

/** Раздел доступен по полномочию «Интеграции» — как вкладка «Интеграции». */
const canView = computed(() => auth.can('integrations.manage'))

/** Источники и число заданий в очереди. */
const sources = ref([])
const queued = ref(0)
const sourcesLoading = ref(false)
const sourcesError = ref('')
/** Источник, для которого уже отправлен запрос (кнопки заблокированы). */
const busySource = ref('')

/** Счётчик обновления: по нему блоки перечитывают свои данные. */
const refreshToken = ref(0)
/** Счётчик автоопроса: обновляет только журнал запусков. */
const pollToken = ref(0)
/** Когда обновляли вкладку в последний раз. */
const updatedAt = ref(null)
/** Есть ли активные запуски (в очереди или выполняются). */
const hasActiveRuns = ref(false)

/** Как часто опрашивать журнал, пока идут активные запуски. */
const POLL_INTERVAL = 15000
let pollTimer = null

async function loadSources() {
  sourcesLoading.value = true
  sourcesError.value = ''
  try {
    const data = await repo.syncSources()
    sources.value = data.items || []
    queued.value = Number(data.queued || 0)
  } catch (e) {
    sourcesError.value = e.payload?.message || 'Не удалось получить список источников'
  } finally {
    sourcesLoading.value = false
  }
}

/** Обновить все блоки вкладки. */
function refreshAll() {
  refreshToken.value += 1
  updatedAt.value = new Date().toISOString()
  loadSources()
}

/** Автоопрос: обновляем журнал запусков и счётчик очереди. */
function pollJournal() {
  pollToken.value += 1
  loadSources()
}

/**
 * Журнал сообщает, есть ли активные запуски. Когда последний из них
 * завершился, обновляем все блоки: конфликты и сверка могли измениться.
 */
function onActiveChange(value) {
  const wasActive = hasActiveRuns.value
  hasActiveRuns.value = value
  if (wasActive && !value) refreshAll()
}

/** Поставить задание в очередь воркера: источник, все источники или сверка. */
async function requestRun(source) {
  if (busySource.value) return
  busySource.value = source
  try {
    await repo.syncRequestRun(source)
    toast.push('Задание поставлено в очередь — выполнит воркер портала')
    refreshAll()
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось поставить задание в очередь', 'error')
  } finally {
    busySource.value = ''
  }
}

/** Опрашивать журнал, пока есть активные запуски. */
function startPolling() {
  stopPolling()
  pollTimer = setInterval(() => {
    if (!hasActiveRuns.value) return
    pollJournal()
  }, POLL_INTERVAL)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

onMounted(() => {
  if (!canView.value) return
  loadSources()
  startPolling()
})

onBeforeUnmount(stopPolling)
</script>

<template>
  <div v-if="!canView" class="card card-pad sync-denied">
    <AppIcon name="shield" :size="18" />
    <div>
      <div style="font-weight: 600">Недостаточно прав</div>
      <div class="muted" style="font-size: 12.5px">Синхронизация доступна по полномочию «Интеграции».</div>
    </div>
  </div>

  <template v-else>
    <div class="toolbar">
      <span class="muted" style="font-size: 12.5px">
        <template v-if="updatedAt">обновлено: {{ formatDateTime(updatedAt) }}</template>
        <template v-else>данные ещё не загружались</template>
      </span>
      <button class="btn" style="margin-left: auto" type="button" @click="refreshAll">
        <AppIcon name="repeat" :size="14" /> Обновить всё
      </button>
    </div>

    <p class="muted sync-hint">
      Веб-приложение к источнику не обращается: «Запустить» ставит задание в очередь,
      выполняет его воркер портала. Статус запуска и результаты появляются в журнале позже —
      обновить журнал можно кнопкой «Обновить».
    </p>

    <SyncSourcesBlock
      :sources="sources"
      :queued="queued"
      :loading="sourcesLoading"
      :error="sourcesError"
      :busy="busySource"
      @refresh="loadSources"
      @request="requestRun"
    />

    <SyncRunsBlock
      :sources="sources"
      :refresh-token="refreshToken"
      :poll-token="pollToken"
      @active="onActiveChange"
    />

    <SyncConflictsBlock :refresh-token="refreshToken" />

    <SyncReconcileBlock :refresh-token="refreshToken" @request="requestRun('reconcile')" />
  </template>
</template>
