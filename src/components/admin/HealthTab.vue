<script setup>
/** Вкладка «Состояние системы»: проверки базы данных, миграций, таблиц и диска.
 * Данные отдаёт GET /api/system/health; доступ — по полномочию health.view. */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import { repo } from '../../repositories'
import { useAuthStore } from '../../stores/authStore'
import { useToastStore } from '../../stores/toastStore'
import { formatDateTime } from '../../utils/formatters'

const auth = useAuthStore()
const toast = useToastStore()

/** Есть ли право смотреть состояние системы. */
const canView = computed(() => auth.can('health.view'))

const loading = ref(false)
const error = ref('')
const data = ref(null)
/** Когда последний раз смотрели состояние — показываем рядом с кнопкой обновления. */
const checkedAt = ref(null)

/** Подписи проверок: имена приходят с сервера латиницей. */
const CHECK_LABELS = {
  database: 'База данных',
  database_response_time: 'Время ответа базы',
  migrations: 'Миграции схемы',
  tables: 'Обязательные таблицы',
  disk_space: 'Свободное место на диске',
}

const checks = computed(() => data.value?.checks || [])

const statusLabel = computed(() => {
  if (!data.value) return '—'
  return data.value.status === 'ok' ? 'Всё в порядке' : 'Есть замечания'
})

const failedCount = computed(() => checks.value.filter((c) => !c.ok).length)

async function load() {
  if (loading.value) return
  loading.value = true
  error.value = ''
  try {
    data.value = await repo.systemHealth()
    checkedAt.value = new Date().toISOString()
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось получить состояние системы'
    toast.push(error.value, 'error')
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (canView.value) load()
})
</script>

<template>
  <div v-if="!canView" class="card card-pad health-denied">
    <AppIcon name="shield" :size="18" />
    <div>
      <div style="font-weight: 600">Недостаточно прав</div>
      <div class="muted" style="font-size: 12.5px">Состояние системы доступно по полномочию «Состояние системы».</div>
    </div>
  </div>

  <template v-else>
    <div class="toolbar">
      <span class="muted" style="font-size: 12.5px">
        <template v-if="checkedAt">проверено: {{ formatDateTime(checkedAt) }}</template>
        <template v-else>ещё не проверялось</template>
      </span>
      <button
        class="btn"
        type="button"
        style="margin-left: auto"
        :disabled="loading"
        aria-label="Обновить состояние системы"
        @click="load"
      >
        <AppIcon name="repeat" :size="14" /> {{ loading ? 'Проверяем…' : 'Обновить' }}
      </button>
    </div>

    <div v-if="error" class="card card-pad health-error" role="alert">
      <AppIcon name="alert" :size="16" />
      <span>{{ error }}</span>
    </div>

    <div v-if="data" class="card card-pad health-summary">
      <div class="health-status">
        <AppIcon :name="data.status === 'ok' ? 'check' : 'alert'" :size="18" />
        <div>
          <div class="health-status-title">{{ statusLabel }}</div>
          <div class="muted" style="font-size: 12.5px">
            проверок: {{ checks.length }} · замечаний: {{ failedCount }}
            <template v-if="data.version"> · версия портала {{ data.version }}</template>
          </div>
        </div>
      </div>
      <span class="badge" :class="data.status === 'ok' ? 'badge-success' : 'badge-urgent'">
        {{ data.status === 'ok' ? 'исправно' : 'требует внимания' }}
      </span>
    </div>

    <div v-if="data" class="card" style="padding: 0; overflow-x: auto">
      <table class="grid">
        <thead>
          <tr>
            <th style="width: 44px"></th>
            <th>Проверка</th>
            <th>Результат</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="check in checks" :key="check.name">
            <td>
              <AppIcon :name="check.ok ? 'check' : 'alert'" :size="15" />
            </td>
            <td style="font-weight: 600">{{ CHECK_LABELS[check.name] || check.name }}</td>
            <td class="muted">{{ check.detail || (check.ok ? 'в порядке' : 'есть замечание') }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <p class="muted health-hint">
      Проверки выполняются на сервере в момент запроса: база данных, время её ответа,
      применённые миграции, наличие обязательных таблиц и свободное место на диске.
    </p>
  </template>
</template>

<style scoped>
.health-denied { display: flex; align-items: center; gap: 12px; }
.health-error { display: flex; align-items: center; gap: 8px; color: var(--color-danger); }
.health-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.health-status { display: flex; align-items: center; gap: 10px; }
.health-status-title { font-weight: 600; }
.health-hint { font-size: 12px; margin: 8px 0 0; }
</style>
