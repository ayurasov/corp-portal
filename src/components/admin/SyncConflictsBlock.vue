<script setup>
/**
 * Блок «Конфликты»: расхождения между порталом и источником.
 *
 * По умолчанию показываются неразрешённые конфликты; переключатель
 * «неразрешённые / разрешённые / все» меняет выборку. Решение принимает
 * человек: в конфликте видно, что лежит в портале и что лежит в источнике,
 * и только после нажатия кнопки значение фиксируется.
 */
import { computed, onMounted, ref, watch } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import SkeletonTable from '../common/SkeletonTable.vue'
import TablePagination from '../common/TablePagination.vue'
import { entityLabel, fieldLabel, fieldValue, resolutionLabel, sourceLabel } from './syncLabels'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'
import { formatDateTime } from '../../utils/formatters'

const props = defineProps({
  /** Счётчик обновления: изменился — значит пора перечитать конфликты. */
  refreshToken: { type: Number, default: 0 },
})

const toast = useToastStore()

/** Выборка конфликтов: неразрешённые (по умолчанию), разрешённые, все. */
const resolved = ref('0')
const RESOLVED_OPTIONS = [
  { value: '0', label: 'Неразрешённые' },
  { value: '1', label: 'Разрешённые' },
  { value: 'all', label: 'Все' },
]

const conflicts = ref([])
const total = ref(0)
const page = ref(1)
const perPage = ref(20)
const pages = ref(1)
const loading = ref(false)
const error = ref('')
/** Конфликт, который сейчас решается (кнопки заблокированы). */
const busyId = ref(null)

const from = computed(() => (total.value ? (page.value - 1) * perPage.value + 1 : 0))
const to = computed(() => Math.min(page.value * perPage.value, total.value))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await repo.syncConflicts({
      resolved: resolved.value,
      page: page.value,
      perPage: perPage.value,
    })
    conflicts.value = data.items || []
    total.value = data.total ?? conflicts.value.length
    pages.value = data.pages ?? 1
    if (data.page) page.value = data.page
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось получить конфликты'
    conflicts.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

/** Разрешить конфликт: взять значение источника или оставить портальное. */
async function resolve(conflict, choice) {
  if (busyId.value) return
  busyId.value = conflict.id
  try {
    await repo.syncResolveConflict(conflict.id, choice)
    toast.push(choice === 'source' ? 'Принято значение источника' : 'Оставлено значение портала')
    await load()
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось разрешить конфликт', 'error')
  } finally {
    busyId.value = null
  }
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

watch(resolved, () => {
  page.value = 1
  load()
})

watch(() => props.refreshToken, () => load())

onMounted(load)
</script>

<template>
  <div class="card sync-block">
    <div class="sync-block-head">
      <h3 class="sync-block-title">
        <AppIcon name="alert" :size="15" /> Конфликты
      </h3>
      <div class="sync-block-actions">
        <div class="view-toggle" role="tablist" aria-label="Выборка конфликтов">
          <button
            v-for="opt in RESOLVED_OPTIONS"
            :key="opt.value"
            type="button"
            role="tab"
            :aria-selected="resolved === opt.value"
            :class="{ active: resolved === opt.value }"
            @click="resolved = opt.value"
          >
            {{ opt.label }}
          </button>
        </div>
        <span class="muted" style="font-size: 12.5px">конфликтов: {{ total }}</span>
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

    <SkeletonTable v-else-if="loading && !conflicts.length" :rows="3" :cols="3" label="Загрузка конфликтов…" />

    <EmptyState
      v-else-if="!conflicts.length"
      icon="check"
      :title="resolved === '0' ? 'Неразрешённых конфликтов нет' : 'Конфликтов нет'"
      hint="Расхождения появятся, когда источник и портал будут хранить разные значения одного поля"
    />

    <div v-else class="sync-conflicts">
      <div v-for="c in conflicts" :key="c.id" class="sync-conflict">
        <div class="sync-conflict-head">
          <div style="min-width: 0">
            <div class="sync-conflict-title">{{ c.summary || 'Расхождение в данных' }}</div>
            <div class="muted sync-conflict-meta">
              {{ sourceLabel(c.source) }} · {{ entityLabel(c.entity) }}
              <template v-if="c.entityId"> · запись №{{ c.entityId }}</template>
              · {{ formatDateTime(c.createdAt) }}
            </div>
          </div>
          <span class="badge badge-high" style="margin-left: auto">Конфликт</span>
        </div>

        <div class="sync-table-wrap">
          <table class="grid sync-diff">
            <thead>
              <tr>
                <th>Поле</th>
                <th>В портале</th>
                <th>В источнике</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(values, key) in c.fields" :key="key">
                <td>{{ fieldLabel(key) }}</td>
                <td>{{ fieldValue(Array.isArray(values) ? values[0] : values) }}</td>
                <td>{{ fieldValue(Array.isArray(values) ? values[1] : '') }}</td>
              </tr>
              <tr v-if="!c.fields || !Object.keys(c.fields).length">
                <td colspan="3" class="muted">Сервер не указал, какие поля расходятся</td>
              </tr>
            </tbody>
          </table>
        </div>

        <div v-if="c.resolution" class="sync-conflict-actions">
          <span class="badge badge-success">{{ resolutionLabel(c.resolution) }}</span>
          <span class="muted" style="font-size: 12px">
            <template v-if="c.resolvedBy">{{ c.resolvedBy }}</template>
            <template v-if="c.resolvedAt"> · {{ formatDateTime(c.resolvedAt) }}</template>
          </span>
        </div>
        <div v-else class="sync-conflict-actions">
          <button
            class="btn btn-sm btn-primary"
            type="button"
            :disabled="busyId === c.id"
            @click="resolve(c, 'source')"
          >
            Взять из источника
          </button>
          <button
            class="btn btn-sm"
            type="button"
            :disabled="busyId === c.id"
            @click="resolve(c, 'portal')"
          >
            Оставить портальное
          </button>
          <span v-if="busyId === c.id" class="muted" style="font-size: 12px">Сохраняем решение…</span>
        </div>
      </div>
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
        label="конфликтов"
        @page="setPage"
        @per-page="setPerPage"
      />
    </div>
  </div>
</template>
