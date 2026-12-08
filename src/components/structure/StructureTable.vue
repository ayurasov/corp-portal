<script setup>
/**
 * Таблица подразделений (релиз 1.8.0, порция 4): путь, тип, уровень,
 * руководитель и численность — своя, во всей ветке и у руководителя.
 *
 * Сортировка и фильтры клиентские: строки уже лежат в памяти (снимок
 * структуры), подразделений — десятки. Выгрузка CSV — серверная: ссылка
 * ведёт на `/api/structure/export` с теми же фильтрами, что на экране.
 */
import { computed, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import { repo } from '../../repositories'
import { kindOptions, pluralRu, sortRows } from '../../utils/structureViews'

const props = defineProps({
  rows: { type: Array, required: true },
  needle: { type: String, default: '' },
  selectedId: { type: [String, Number], default: null },
})
const emit = defineEmits(['select', 'open-lead'])

const sortKey = ref('path')
const sortDir = ref('asc')
const kindFilter = ref('')

const columns = [
  { key: 'path', label: 'Подразделение' },
  { key: 'kind', label: 'Тип' },
  { key: 'level', label: 'Уровень', num: true },
  { key: 'leadName', label: 'Руководитель' },
  { key: 'directCount', label: 'В отделе', num: true, hint: 'Сотрудников в этом подразделении' },
  { key: 'totalCount', label: 'С вложенными', num: true, hint: 'Вместе с вложенными подразделениями' },
  { key: 'childCount', label: 'Вложенных', num: true, hint: 'Вложенных подразделений' },
  { key: 'branchUnitCount', label: 'В ветке', num: true, hint: 'Подразделений во всей ветке' },
  { key: 'directReports', label: 'Прямых у рук.', num: true, hint: 'Прямые подчинённые основного руководителя' },
  { key: 'staffWithoutLead', label: 'Без руководителя', num: true, hint: 'Сотрудники, у которых по правилу руководителя нет' },
]

const kinds = computed(() => kindOptions(props.rows))

const filtered = computed(() => {
  const needle = String(props.needle || '').trim().toLocaleLowerCase('ru')
  return props.rows
    .filter((row) => !kindFilter.value || row.kind === kindFilter.value)
    .filter((row) => !needle || [row.path, row.leadName, row.kind]
      .some((value) => String(value || '').toLocaleLowerCase('ru').includes(needle)))
})

const visible = computed(() => sortRows(filtered.value, sortKey.value, sortDir.value))

const totals = computed(() => ({
  units: visible.value.length,
  staff: visible.value.reduce((sum, row) => sum + row.directCount, 0),
}))

/** Отступ по уровню — только в порядке дерева: при сортировке по числам и поиске он сбивает. */
const indent = computed(() => sortKey.value === 'path' && sortDir.value === 'asc'
  && !String(props.needle || '').trim() && !kindFilter.value)

const exportUrl = computed(() => repo.structureExportUrl({
  kind: kindFilter.value,
  q: String(props.needle || '').trim(),
}))

function sortBy(key) {
  if (sortKey.value === key) {
    sortDir.value = sortDir.value === 'asc' ? 'desc' : 'asc'
    return
  }
  sortKey.value = key
  sortDir.value = columns.find((column) => column.key === key)?.num ? 'desc' : 'asc'
}
</script>

<template>
  <div class="structure-table-wrap">
    <div class="table-tools">
      <select v-model="kindFilter" class="select" aria-label="Фильтр по типу уровня">
        <option value="">Все типы</option>
        <option v-for="kind in kinds" :key="kind.value" :value="kind.value">
          {{ kind.label }} ({{ kind.count }})
        </option>
      </select>
      <span class="summary">
        {{ totals.units }} {{ pluralRu(totals.units, ['подразделение', 'подразделения', 'подразделений']) }}
        · {{ totals.staff }} {{ pluralRu(totals.staff, ['сотрудник', 'сотрудника', 'сотрудников']) }}
      </span>
      <a class="btn btn-sm" :href="exportUrl" download data-testid="structure-export-csv">
        <AppIcon name="download" :size="12" /> Выгрузить CSV
      </a>
    </div>

    <div class="scroll">
      <table class="structure-table">
        <thead>
          <tr>
            <th
              v-for="column in columns"
              :key="column.key"
              :class="{ num: column.num }"
              :title="column.hint"
              :aria-sort="sortKey === column.key ? (sortDir === 'asc' ? 'ascending' : 'descending') : 'none'"
            >
              <button type="button" @click="sortBy(column.key)">
                {{ column.label }}
                <AppIcon
                  v-if="sortKey === column.key"
                  :name="sortDir === 'asc' ? 'chevronUp' : 'chevronDown'"
                  :size="11"
                />
              </button>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in visible"
            :key="row.id"
            :class="{ selected: String(row.id) === String(selectedId) }"
            @click="emit('select', row.id)"
          >
            <td class="path-cell" :style="{ '--level': indent ? Math.min(row.level - 1, 8) : 0 }">
              <strong :title="row.name">{{ row.name }}</strong>
              <small v-if="row.parentPath" :title="row.parentPath">{{ row.parentPath }}</small>
            </td>
            <td><span class="kind">{{ row.kind }}</span></td>
            <td class="num">{{ row.level }}</td>
            <td>
              <button
                v-if="row.leadId"
                type="button"
                class="link"
                @click.stop="emit('open-lead', row.leadId)"
              >{{ row.leadName }}</button>
              <span v-else class="muted">—</span>
              <small v-if="row.leadCount > 1" class="muted"> +{{ row.leadCount - 1 }}</small>
            </td>
            <td class="num">{{ row.directCount }}</td>
            <td class="num">{{ row.totalCount }}</td>
            <td class="num">{{ row.childCount || '' }}</td>
            <td class="num">{{ row.branchUnitCount || '' }}</td>
            <td class="num">{{ row.directReports || '' }}</td>
            <td class="num">{{ row.staffWithoutLead || '' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-if="!visible.length" class="muted empty">Ничего не найдено.</p>
    </div>
  </div>
</template>

<style scoped>
.structure-table-wrap { display: flex; flex-direction: column; gap: 10px; min-width: 0; }
.table-tools { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.table-tools .select { padding: 5px 9px; font-size: 12.5px; }
.table-tools .btn { display: inline-flex; align-items: center; gap: 5px; margin-left: auto; }
.summary { font-size: 12.5px; color: var(--color-text-muted); }
.scroll {
  overflow: auto;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  background: var(--color-surface);
  max-height: calc(100vh - 280px);
}
.structure-table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
.structure-table th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--color-group-bg);
  text-align: left;
  border-bottom: 1px solid var(--color-border);
  padding: 0;
  white-space: nowrap;
}
.structure-table th button {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  width: 100%;
  padding: 9px 10px;
  border: 0;
  background: none;
  font: inherit;
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
  color: var(--color-text-muted);
  cursor: pointer;
  text-align: inherit;
}
.structure-table th.num button { justify-content: flex-end; }
.structure-table td {
  padding: 8px 10px;
  border-bottom: 1px solid var(--color-border);
  vertical-align: top;
}
.structure-table tbody tr { cursor: pointer; }
.structure-table tbody tr:hover td { background: var(--color-group-bg); }
.structure-table tbody tr.selected td { background: color-mix(in srgb, var(--color-primary) 12%, transparent); }
.num { text-align: right; font-variant-numeric: tabular-nums; }
.path-cell { padding-left: calc(10px + var(--level) * 14px) !important; min-width: 240px; max-width: 420px; }
.path-cell strong { display: block; font-weight: 600; }
.path-cell small {
  display: block;
  color: var(--color-text-muted);
  font-size: 11px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.kind {
  padding: 1px 7px;
  border-radius: 8px;
  background: var(--color-group-bg);
  color: var(--color-text-muted);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}
.link {
  border: 0;
  background: none;
  padding: 0;
  color: var(--color-primary);
  cursor: pointer;
  font: inherit;
  text-align: left;
}
.link:hover { text-decoration: underline; }
.muted { color: var(--color-text-muted); }
.empty { padding: 20px; text-align: center; }
</style>
