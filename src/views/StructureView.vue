<script setup>
/**
 * Структура компании: четыре представления и поиск (релиз 1.8.0, порция 4).
 *
 *  - «Дерево» — компактный список подразделений со счётчиками и руководителями
 *    (как было до v1.8.0); сворачивание узлов запоминается в браузере.
 *  - «Оргсхема» — подразделения карточками с линиями подчинения, масштабом,
 *    ориентацией, меткой «Вы здесь» и подсветкой пути к выбранному узлу.
 *  - «Люди» — та же схема, но по непосредственному руководителю: кто кому
 *    подчиняется, включая функциональные линии (пунктир).
 *  - «Таблица» — все подразделения с сортировкой, фильтром по типу и выгрузкой CSV.
 *
 * Данные — один снимок `GET /api/structure`: дерево подразделений и люди с уже
 * вычисленным руководителем. Поиск, сортировка и раскрытие пути считаются на
 * клиенте. Выбранный вид и ориентация схемы хранятся в настройках пользователя
 * (сервер), а `?view=`, `?unit=` и `?person=` дают шардируемую ссылку.
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ViewModeToggle from '../components/common/ViewModeToggle.vue'
import OrgChart from '../components/structure/OrgChart.vue'
import StructureBranch from '../components/structure/StructureBranch.vue'
import StructurePersonCard from '../components/structure/StructurePersonCard.vue'
import StructureTable from '../components/structure/StructureTable.vue'
import StructureUnitCard from '../components/structure/StructureUnitCard.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { usePreferencesStore } from '../stores/preferencesStore'
import { useUiStore } from '../stores/uiStore'
import {
  ancestorsOf,
  clampZoom,
  expandedToLevel,
  forestDepth,
  indexForest,
  myUnitIds,
  peopleForest,
  revealInCollapsed,
  revealInExpanded,
  searchStructure,
  unitForest,
  unitRows,
} from '../utils/structureViews'

/** Четыре представления структуры. */
const VIEWS = [
  { value: 'tree', label: 'Дерево', icon: 'list' },
  { value: 'chart', label: 'Оргсхема', icon: 'layers' },
  { value: 'people', label: 'Люди', icon: 'users' },
  { value: 'table', label: 'Таблица', icon: 'table' },
]

/** Сколько уровней схемы раскрыто по умолчанию. */
const DEFAULT_LEVELS = 3

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const preferences = usePreferencesStore()
const ui = useUiStore()

const items = ref([])
const people = ref([])
const positions = ref(0)
/** Предел глубины структуры — приходит с сервера вместе со снимком. */
const maxDepth = ref(null)
const loading = ref(true)
const loadError = ref('')

// --- вид и ориентация: URL важнее настройки, настройка важнее значения по умолчанию

const view = computed({
  get: () => (VIEWS.some((item) => item.value === route.query.view)
    ? route.query.view
    : preferences.structureView),
  set: (value) => {
    preferences.set('structureView', value)
    router.replace({ query: { ...route.query, view: value } })
  },
})

const orientation = computed({
  get: () => preferences.structureOrientation,
  set: (value) => preferences.set('structureOrientation', value),
})

// --- данные

onMounted(async () => {
  try {
    const data = await repo.structure()
    items.value = data.items || []
    people.value = data.people || []
    positions.value = data.positions
    maxDepth.value = data.maxDepth ?? null
    resetExpansion()
    // Ссылка на подразделение или сотрудника — раскрыть путь до него
    if (selection.value?.type === 'person') revealPerson(selection.value.id)
    else if (selection.value?.type === 'unit') revealUnit(selection.value.id)
    else focusMine()
  } catch (err) {
    loadError.value = err?.payload?.message || 'Не удалось загрузить структуру компании'
  } finally {
    loading.value = false
  }
})

const units = computed(() => unitForest(items.value))
const unitIndex = computed(() => indexForest(units.value))
const rows = computed(() => unitRows(units.value))
const unitById = computed(() => new Map(rows.value.map((row) => [row.id, row])))
const team = computed(() => peopleForest(people.value))
const teamIndex = computed(() => indexForest(team.value))
const personById = computed(() => new Map(people.value.map((person) => [person.id, person])))

/** Сотрудник текущего пользователя: в портале это отдельная от учётной записи сущность. */
const me = computed(() => auth.user?.employeeId ?? null)
const myUnits = computed(() => myUnitIds(items.value, me.value, auth.user?.departmentId ?? null))

// --- выбор узла: живёт в адресной строке, поэтому ссылкой можно поделиться

const selection = computed(() => {
  const unit = route.query.unit
  const person = route.query.person
  if (unit !== undefined && unit !== null && unit !== '' && unitById.value.has(Number(unit))) {
    return { type: 'unit', id: Number(unit) }
  }
  if (person !== undefined && person !== null && person !== ''
    && personById.value.has(Number(person))) {
    return { type: 'person', id: Number(person) }
  }
  return null
})

const selectedUnit = computed(() => (selection.value?.type === 'unit'
  ? unitById.value.get(selection.value.id) || null
  : null))
const selectedPerson = computed(() => (selection.value?.type === 'person'
  ? personById.value.get(selection.value.id) || null
  : null))

const focusId = ref(null)

function selectUnit(id) {
  router.replace({ query: { ...route.query, unit: String(id), person: undefined } })
  revealUnit(id)
}

function selectPerson(id) {
  router.replace({ query: { ...route.query, person: String(id), unit: undefined } })
  revealPerson(id)
}

function clearSelection() {
  router.replace({ query: { ...route.query, unit: undefined, person: undefined } })
}

// --- раскрытие схем

const levels = ref(DEFAULT_LEVELS)
const unitExpanded = ref(new Set())
const teamExpanded = ref(new Set())

const levelOptions = computed(() => {
  const depth = Math.max(
    forestDepth(view.value === 'people' ? team.value : units.value),
    1,
    Number(levels.value) || 1,
  )
  return Array.from({ length: Math.min(depth, 12) }, (_, index) => index + 1)
})

function resetExpansion() {
  const value = levels.value === 'all' ? null : Number(levels.value) || DEFAULT_LEVELS
  unitExpanded.value = expandedToLevel(units.value, value)
  teamExpanded.value = expandedToLevel(team.value, value)
}
watch(levels, resetExpansion)

function toggleUnit(id) {
  const next = new Set(unitExpanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  unitExpanded.value = next
}

function togglePerson(id) {
  const next = new Set(teamExpanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  teamExpanded.value = next
}

/** Раскрыть путь до подразделения и подвести к нему холст. */
function revealUnit(id) {
  unitExpanded.value = revealInExpanded(unitExpanded.value, unitIndex.value, id)
  focusId.value = null
  setTimeout(() => { focusId.value = id }, 0)
}

/** Раскрыть путь до сотрудника; на оргсхеме — до его подразделения. */
function revealPerson(id) {
  teamExpanded.value = revealInExpanded(teamExpanded.value, teamIndex.value, id)
  const unit = personById.value.get(id)?.departmentId ?? null
  if (unit !== null) {
    unitExpanded.value = revealInExpanded(unitExpanded.value, unitIndex.value, unit)
  }
  focusId.value = null
  setTimeout(() => { focusId.value = view.value === 'people' ? id : (unit ?? id) }, 0)
}

/** Показать своё подразделение, а если его нет — корень. */
function focusMine() {
  const first = [...myUnits.value][0]
  if (first !== undefined) {
    revealUnit(first)
  } else if (units.value[0]) {
    focusId.value = null
    setTimeout(() => { focusId.value = units.value[0].id }, 0)
  }
}

// При смене вида показываем себя (или корень), а не пустой угол холста
watch(view, (value) => {
  if (loading.value) return
  if (value === 'people') {
    if (me.value !== null && teamIndex.value.has(me.value)) {
      revealPerson(me.value)
    } else if (team.value[0]) {
      focusId.value = null
      setTimeout(() => { focusId.value = team.value[0].id }, 0)
    }
  } else if (value === 'chart') {
    focusMine()
  }
})

/** Путь от корня до выбранного узла — подсветка линий на схеме. */
const unitPath = computed(() => {
  let id = null
  if (selection.value?.type === 'unit') id = selection.value.id
  else if (selection.value?.type === 'person') {
    id = personById.value.get(selection.value.id)?.departmentId ?? null
  }
  return id !== null ? new Set([...ancestorsOf(unitIndex.value, id), id]) : new Set()
})

const teamPath = computed(() => {
  const id = selection.value?.type === 'person' ? selection.value.id : null
  return id !== null ? new Set([...ancestorsOf(teamIndex.value, id), id]) : new Set()
})

// --- масштаб холста

const chart = ref(null)
const zoom = ref(1)

function zoomBy(step) {
  zoom.value = Math.round(clampZoom(zoom.value + step) * 10) / 10
}

function fitChart() {
  chart.value?.fit()
}

function unitNameOf(person) {
  const id = person?.departmentId
  return id === null || id === undefined ? '' : (unitById.value.get(id)?.name || '')
}

// --- поиск: подразделения и люди, переход к узлу с раскрытием пути

const search = ref('')
const searchOpen = ref(false)
const needle = computed(() => search.value.trim().toLocaleLowerCase('ru'))
const results = computed(() => searchStructure(search.value, rows.value, people.value))

function pick(result) {
  searchOpen.value = false
  search.value = ''
  if (result.type === 'unit') {
    selectUnit(result.id)
    if (view.value === 'tree') revealInTree(result.id)
    return
  }
  selectPerson(result.id)
  if (view.value === 'tree') {
    const unit = personById.value.get(result.id)?.departmentId ?? null
    if (unit !== null) revealInTree(unit)
  }
}

function onSearchEnter() {
  if (results.value[0]) pick(results.value[0])
}

function closeSearchSoon() {
  setTimeout(() => { searchOpen.value = false }, 150)
}

// --- дерево: свёрнутые узлы запоминаются в браузере

const collapsed = ref(new Set(JSON.parse(localStorage.getItem('cp.structureCollapsed') || '[]')))

function saveCollapsed(next) {
  collapsed.value = next
  localStorage.setItem('cp.structureCollapsed', JSON.stringify([...next]))
}

function toggle(id) {
  const next = new Set(collapsed.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  saveCollapsed(next)
}

/** Раскрыть путь до узла в дереве — убрать предков из свёрнутых. */
function revealInTree(id) {
  saveCollapsed(revealInCollapsed(collapsed.value, unitIndex.value, id))
}

/** Все узлы с вложенными отделами — их можно свернуть. */
const branchIds = computed(() => {
  const ids = []
  const walk = (nodes) => {
    for (const node of nodes) {
      if (node.children?.length) {
        ids.push(node.id)
        walk(node.children)
      }
    }
  }
  walk(items.value)
  return ids
})

const allCollapsed = computed(() => branchIds.value.length > 0
  && branchIds.value.every((id) => collapsed.value.has(id)))

function treeCollapseAll() {
  saveCollapsed(new Set(branchIds.value))
}

function treeExpandAll() {
  saveCollapsed(new Set())
}

/** Дерево, отфильтрованное строкой поиска: совпавшие узлы и их предки. */
const treeItems = computed(() => {
  if (!needle.value) return items.value
  const walk = (nodes) => (nodes || []).map((node) => {
    const children = walk(node.children)
    const match = String(node.name || '').toLocaleLowerCase('ru').includes(needle.value)
    if (!match && !children.length) return null
    return children.length ? { ...node, children } : node
  }).filter(Boolean)
  return walk(items.value)
})

// --- переходы

/**
 * Каталог сотрудников с фильтром по подразделению.
 * Фильтр строится по идентификатору отдела, название не передаётся.
 */
function openEmployees(id) {
  if (id === null || id === undefined) return
  router.push({ name: 'employees', query: { departmentId: id } })
}

function openLead(employeeId) {
  if (employeeId === null || employeeId === undefined) return
  router.push({ name: 'employees', query: { manager: employeeId } })
}

function openPersonCard(id) {
  ui.openEmployee(id)
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Структура компании</h2>
      <div class="view-subtitle">
        Подразделений верхнего уровня: {{ items.length }}, должностей в справочнике:
        {{ positions }}, сотрудников: {{ people.length }}<span v-if="maxDepth != null">,
          глубина не больше {{ maxDepth }}</span>
      </div>
    </div>
    <div class="structure-header-actions">
      <ViewModeToggle v-model="view" :modes="VIEWS" />
      <button
        v-if="auth.can('org.manage')"
        class="btn btn-sm btn-primary"
        type="button"
        @click="router.push({ name: 'admin', query: { tab: 'structure' } })"
      >
        <AppIcon name="edit" :size="12" /> Изменить структуру
      </button>
    </div>
  </div>

  <div class="structure-toolbar">
    <div class="structure-search">
      <AppIcon name="search" :size="13" />
      <input
        v-model="search"
        type="search"
        class="input"
        placeholder="Поиск: подразделение или сотрудник"
        aria-label="Поиск по структуре"
        data-testid="structure-search"
        @focus="searchOpen = true"
        @input="searchOpen = true"
        @blur="closeSearchSoon"
        @keydown.enter.prevent="onSearchEnter"
      >
      <div
        v-if="searchOpen && needle"
        class="search-results"
        data-testid="structure-search-results"
      >
        <button
          v-for="result in results"
          :key="`${result.type}-${result.id}`"
          type="button"
          class="search-result"
          data-testid="structure-search-result"
          @mousedown.prevent="pick(result)"
        >
          <AppIcon :name="result.type === 'unit' ? 'building' : 'user'" :size="13" />
          <span class="search-result-text">
            <strong>{{ result.title }}</strong>
            <small v-if="result.subtitle" class="muted">{{ result.subtitle }}</small>
          </span>
        </button>
        <p v-if="!results.length" class="muted search-empty">Ничего не найдено</p>
      </div>
    </div>

    <div v-if="view === 'chart' || view === 'people'" class="structure-controls">
      <button class="btn btn-sm" type="button" title="Уменьшить" data-testid="structure-zoom-out" @click="zoomBy(-0.1)">−</button>
      <button class="btn btn-sm" type="button" title="Масштаб 100 %" data-testid="structure-zoom-reset" @click="zoom = 1">
        {{ Math.round(zoom * 100) }} %
      </button>
      <button class="btn btn-sm" type="button" title="Увеличить" data-testid="structure-zoom-in" @click="zoomBy(0.1)">+</button>
      <button class="btn btn-sm" type="button" data-testid="structure-fit" @click="fitChart">
        <AppIcon name="maximize" :size="12" /> Вписать
      </button>
      <button
        class="btn btn-sm"
        type="button"
        data-testid="structure-orientation"
        @click="orientation = orientation === 'vertical' ? 'horizontal' : 'vertical'"
      >
        <AppIcon :name="orientation === 'vertical' ? 'chevronDown' : 'chevronRight'" :size="12" />
        {{ orientation === 'vertical' ? 'Сверху вниз' : 'Слева направо' }}
      </button>
      <select
        v-model="levels"
        class="select"
        aria-label="Сколько уровней схемы раскрыто"
        data-testid="structure-levels"
      >
        <option v-for="level in levelOptions" :key="level" :value="level">Уровней: {{ level }}</option>
        <option value="all">Все уровни</option>
      </select>
      <button class="btn btn-sm" type="button" data-testid="structure-expand-all" @click="levels = 'all'">
        Развернуть всё
      </button>
      <button class="btn btn-sm" type="button" data-testid="structure-collapse-all" @click="levels = 1">
        Свернуть
      </button>
    </div>

    <div v-else-if="view === 'tree' && branchIds.length" class="structure-controls">
      <button class="btn btn-sm" type="button" @click="allCollapsed ? treeExpandAll() : treeCollapseAll()">
        <AppIcon :name="allCollapsed ? 'chevronRight' : 'chevronDown'" :size="12" />
        {{ allCollapsed ? 'Развернуть всё' : 'Свернуть всё' }}
      </button>
    </div>
  </div>

  <div v-if="loadError" class="structure-error" role="alert">{{ loadError }}</div>

  <div v-if="selectedUnit || selectedPerson" class="structure-selection" data-testid="structure-selection">
    <template v-if="selectedUnit">
      <AppIcon name="building" :size="14" />
      <div class="selection-text">
        <strong>{{ selectedUnit.name }}</strong>
        <small class="muted">{{ selectedUnit.path }}</small>
      </div>
      <span class="tag">{{ selectedUnit.directCount }} в отделе</span>
      <span class="tag">{{ selectedUnit.totalCount }} с вложенными</span>
      <button class="btn btn-sm" type="button" @click="openEmployees(selectedUnit.id)">
        Сотрудники подразделения
      </button>
    </template>
    <template v-else-if="selectedPerson">
      <AppIcon name="user" :size="14" />
      <div class="selection-text">
        <strong>{{ selectedPerson.fullName }}</strong>
        <small class="muted">{{ selectedPerson.position || 'Должность не указана' }}</small>
      </div>
      <button class="btn btn-sm" type="button" @click="openPersonCard(selectedPerson.id)">
        Открыть карточку
      </button>
      <button
        v-if="selectedPerson.departmentId"
        class="btn btn-sm"
        type="button"
        @click="openEmployees(selectedPerson.departmentId)"
      >
        Сотрудники подразделения
      </button>
    </template>
    <button class="btn btn-sm btn-ghost" type="button" @click="clearSelection">Снять выделение</button>
  </div>

  <EmptyState
    v-if="!loading && !items.length"
    icon="building"
    title="Структура не заполнена"
    hint="Отделы создаются в администрировании"
  />

  <template v-else>
    <div v-if="view === 'tree'" class="card structure-card">
      <StructureBranch
        v-for="node in treeItems"
        :key="node.id"
        :node="node"
        :collapsed="collapsed"
        @toggle="toggle"
        @open-department="(node) => openEmployees(node?.id)"
        @open-lead="(lead) => openLead(lead?.id)"
      />
    </div>

    <OrgChart
      v-else-if="view === 'chart'"
      ref="chart"
      v-model:zoom="zoom"
      class="structure-chart"
      :forest="units"
      :expanded="unitExpanded"
      :path="unitPath"
      :orientation="orientation"
      :focus-id="focusId"
    >
      <template #default="{ node, expanded, onPath }">
        <StructureUnitCard
          :node="node"
          :expanded="expanded"
          :on-path="onPath"
          :selected="selection?.type === 'unit' && selection.id === node.id"
          :mine="myUnits.has(node.id)"
          @select="selectUnit"
          @toggle="toggleUnit"
          @open-lead="openLead"
        />
      </template>
    </OrgChart>

    <OrgChart
      v-else-if="view === 'people'"
      ref="chart"
      v-model:zoom="zoom"
      class="structure-chart"
      :forest="team"
      :expanded="teamExpanded"
      :path="teamPath"
      :orientation="orientation"
      :focus-id="focusId"
      compact
    >
      <template #default="{ node, expanded, onPath }">
        <StructurePersonCard
          :node="node"
          :unit-name="unitNameOf(node.item)"
          :expanded="expanded"
          :on-path="onPath"
          :selected="selection?.type === 'person' && selection.id === node.id"
          :me="me !== null && node.id === me"
          @select="selectPerson"
          @toggle="togglePerson"
        />
      </template>
    </OrgChart>

    <StructureTable
      v-else
      :rows="rows"
      :needle="search"
      :selected-id="selection?.type === 'unit' ? selection.id : null"
      @select="selectUnit"
      @open-lead="openLead"
    />
  </template>
</template>

<style scoped>
.structure-header-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.structure-toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.structure-search {
  position: relative;
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 260px;
  flex: 1 1 260px;
  max-width: 420px;
  color: var(--color-text-muted);
}
.structure-search .input { flex: 1; padding: 6px 9px; font-size: 13px; }
.search-results {
  position: absolute;
  top: calc(100% + 4px);
  left: 0;
  right: 0;
  z-index: 20;
  max-height: 320px;
  overflow-y: auto;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  box-shadow: var(--shadow-2);
  padding: 4px;
}
.search-result {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 7px 8px;
  border: 0;
  border-radius: var(--radius-sm);
  background: none;
  text-align: left;
  color: var(--color-text);
  cursor: pointer;
}
.search-result:hover { background: var(--color-group-bg); }
.search-result-text { display: flex; flex-direction: column; min-width: 0; }
.search-result-text strong { font-size: 13px; font-weight: 600; }
.search-result-text small { font-size: 11.5px; }
.search-empty { padding: 10px; text-align: center; font-size: 12.5px; }
.structure-controls { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
.structure-controls .select { padding: 5px 9px; font-size: 12.5px; }
.structure-error {
  margin-bottom: 12px;
  padding: 10px 12px;
  border: 1px solid var(--color-danger);
  border-radius: var(--radius-sm);
  color: var(--color-danger);
  font-size: 13px;
}
.structure-selection {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-bottom: 12px;
  padding: 8px 12px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-1);
}
.selection-text { display: flex; flex-direction: column; min-width: 0; margin-right: 4px; }
.selection-text strong { font-size: 13.5px; }
.selection-text small { font-size: 11.5px; }
.structure-selection .btn-ghost { margin-left: auto; }
.structure-card { padding: 6px; }
.structure-chart { height: calc(100vh - 280px); min-height: 360px; }
</style>
