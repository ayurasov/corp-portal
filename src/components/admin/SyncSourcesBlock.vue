<script setup>
/**
 * Блок «Источники»: список источников синхронизации, состояние включения,
 * последний запуск и постановка заданий в очередь воркера.
 *
 * Блок только показывает данные — загрузкой и запуском занимается вкладка
 * (SyncPanel.vue), чтобы очередь и журнал обновлялись согласованно.
 */
import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import SkeletonTable from '../common/SkeletonTable.vue'
import { entityLabel, statusBadge, statusLabel } from './syncLabels'
import { formatDateTime } from '../../utils/formatters'

defineProps({
  /** Источники: {name, title, entity, rowLimit, enabled, lastRun}. */
  sources: { type: Array, default: () => [] },
  /** Сколько заданий ждут воркера. */
  queued: { type: Number, default: 0 },
  loading: { type: Boolean, default: false },
  error: { type: String, default: '' },
  /** Имя источника, для которого уже отправлен запрос (кнопка заблокирована). */
  busy: { type: String, default: '' },
})

const emit = defineEmits(['refresh', 'request'])
</script>

<template>
  <div class="card sync-block">
    <div class="sync-block-head">
      <h3 class="sync-block-title">
        <AppIcon name="server" :size="15" /> Источники
      </h3>
      <div class="sync-block-actions">
        <span class="badge" :class="queued ? 'badge-medium' : 'badge-low'">в очереди: {{ queued }}</span>
        <button class="btn btn-sm" type="button" :disabled="loading" @click="emit('refresh')">
          <AppIcon name="repeat" :size="13" /> Обновить
        </button>
        <button class="btn btn-sm" type="button" :disabled="loading || busy" @click="emit('request', 'reconcile')">
          <AppIcon name="table" :size="13" /> Сверка списков
        </button>
        <button class="btn btn-sm btn-primary" type="button" :disabled="loading || busy" @click="emit('request', 'all')">
          <AppIcon name="send" :size="13" /> Запустить все
        </button>
      </div>
    </div>

    <div v-if="error" class="card card-pad sync-error" role="alert">
      <AppIcon name="alert" :size="16" />
      <span>{{ error }}</span>
      <button class="btn btn-sm" type="button" style="margin-left: auto" @click="emit('refresh')">Повторить</button>
    </div>

    <SkeletonTable v-else-if="loading && !sources.length" :rows="4" :cols="5" label="Загрузка источников…" />

    <EmptyState
      v-else-if="!sources.length"
      icon="server"
      title="Источников пока нет"
      hint="Список источников задаёт администратор портала"
    />

    <div v-else class="sync-table-wrap">
      <table class="grid">
        <thead>
          <tr>
            <th>Источник</th>
            <th>Сущность</th>
            <th>Лимит строк</th>
            <th>Состояние</th>
            <th>Последний запуск</th>
            <th style="width: 110px"></th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="s in sources" :key="s.name">
            <td>
              <div style="font-weight: 600">{{ s.title || s.name }}</div>
              <div class="muted sync-code">{{ s.name }}</div>
            </td>
            <td>{{ entityLabel(s.entity) }}</td>
            <td>{{ s.rowLimit ?? '—' }}</td>
            <td>
              <span class="badge" :class="s.enabled ? 'badge-success' : 'badge-low'">
                {{ s.enabled ? 'Включён' : 'Выключен' }}
              </span>
            </td>
            <td>
              <template v-if="s.lastRun">
                <div style="white-space: nowrap">{{ formatDateTime(s.lastRun.finishedAt || s.lastRun.createdAt) }}</div>
                <div class="sync-cell-sub">
                  <span class="badge" :class="statusBadge(s.lastRun.status)">{{ statusLabel(s.lastRun.status) }}</span>
                  <span class="muted">
                    создано {{ s.lastRun.created }} · обновлено {{ s.lastRun.updated }} · конфликтов {{ s.lastRun.conflicts }}
                  </span>
                </div>
              </template>
              <span v-else class="muted">ещё не запускался</span>
            </td>
            <td style="text-align: right">
              <button
                class="btn btn-sm"
                type="button"
                :disabled="busy === s.name"
                :aria-label="`Запустить синхронизацию источника ${s.title || s.name}`"
                @click="emit('request', s.name)"
              >
                <AppIcon name="send" :size="13" /> Запустить
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
