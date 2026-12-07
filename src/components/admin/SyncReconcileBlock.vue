<script setup>
/**
 * Блок «Сверка списков»: отчёт о расхождениях между списками источника
 * и содержимым портала (сколько записей связано, сколько не хватает,
 * сколько лишних).
 *
 * Отчёт формирует воркер: команда «Сверка списков» ставит задание в очередь,
 * а здесь показывается последний готовый отчёт.
 */
import { onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import SkeletonTable from '../common/SkeletonTable.vue'
import { repo } from '../../repositories'
import { formatDateTime } from '../../utils/formatters'

const props = defineProps({
  /** Счётчик обновления: изменился — значит пора перечитать отчёт. */
  refreshToken: { type: Number, default: 0 },
})

const emit = defineEmits(['request'])

const report = ref(null)
const loading = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    report.value = await repo.syncReconcile()
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось получить отчёт сверки'
    report.value = null
  } finally {
    loading.value = false
  }
}

watch(() => props.refreshToken, () => load())

onMounted(load)
</script>

<template>
  <div class="card sync-block">
    <div class="sync-block-head">
      <h3 class="sync-block-title">
        <AppIcon name="table" :size="15" /> Сверка списков
      </h3>
      <div class="sync-block-actions">
        <span class="muted" style="font-size: 12.5px">
          <template v-if="report?.generatedAt">сформировано: {{ formatDateTime(report.generatedAt) }}</template>
          <template v-else>отчёта пока нет</template>
        </span>
        <button class="btn btn-sm" type="button" :disabled="loading" @click="load">
          <AppIcon name="repeat" :size="13" /> Обновить
        </button>
        <button class="btn btn-sm btn-primary" type="button" :disabled="loading" @click="emit('request', 'reconcile')">
          <AppIcon name="send" :size="13" /> Запустить сверку
        </button>
      </div>
    </div>

    <div v-if="error" class="card card-pad sync-error" role="alert">
      <AppIcon name="alert" :size="16" />
      <span>{{ error }}</span>
      <button class="btn btn-sm" type="button" style="margin-left: auto" @click="load">Повторить</button>
    </div>

    <SkeletonTable v-else-if="loading && !report" :rows="3" :cols="8" label="Загрузка отчёта сверки…" />

    <EmptyState
      v-else-if="!report || !report.items?.length"
      icon="table"
      title="Сверка ещё не выполнялась"
      hint="Поставьте задание сверки — отчёт появится после того, как выполнит воркер"
    >
      <button class="btn btn-sm btn-primary" type="button" @click="emit('request', 'reconcile')">
        <AppIcon name="send" :size="13" /> Запустить сверку
      </button>
    </EmptyState>

    <template v-else>
      <p v-if="report.message" class="muted sync-reconcile-message">{{ report.message }}</p>
      <div class="sync-table-wrap">
        <table class="grid">
          <thead>
            <tr>
              <th>Источник</th>
              <th>Список на источнике</th>
              <th title="Все элементы списка источника, включая те, что не попадают в выборку синхронизации">Всего в списке</th>
              <th title="Сколько строк отдала выборка на последнем удачном запуске источника">В выборке</th>
              <th>Связано в портале</th>
              <th>Всего в портале</th>
              <th title="Сколько строк выборки ещё не перенесено в портал">Не хватает</th>
              <th title="Записи портала без ссылки на источник">Лишние</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in report.items" :key="item.source">
              <td>
                <div style="font-weight: 600">{{ item.title || item.source }}</div>
                <div class="muted sync-code">{{ item.source }}</div>
              </td>
              <td>
                <div>{{ item.sourceTitle || '—' }}</div>
                <div class="muted sync-code">{{ item.listName || '—' }}</div>
                <div v-if="item.error" class="sync-error" style="font-size: 12px">{{ item.error }}</div>
              </td>
              <td>
                <div>{{ item.sourceCount ?? '—' }}</div>
                <div v-if="item.notInView" class="muted sync-code">вне выборки: {{ item.notInView }}</div>
              </td>
              <td>{{ item.sourceFetched ?? '—' }}</td>
              <td>{{ item.portalLinked ?? '—' }}</td>
              <td>{{ item.portalTotal ?? '—' }}</td>
              <td>
                <span :class="item.missing ? 'sync-count-warn' : ''">{{ item.missing ?? '—' }}</span>
              </td>
              <td>
                <span :class="item.extra ? 'sync-count-warn' : ''">{{ item.extra ?? '—' }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p class="muted sync-reconcile-note">
        «Всего в списке» — все элементы списка источника, «В выборке» — сколько строк отдаёт
        синхронизация. Разница — элементы вне выборки (другое представление, вложенные папки
        библиотеки): портал их не читает, поэтому «Не хватает» считается по выборке.
      </p>
    </template>
  </div>
</template>
