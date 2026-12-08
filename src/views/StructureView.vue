<script setup>
/** Структура компании: дерево подразделений со счётчиками (из todo-planner).
 * Клик по узлу — каталог сотрудников с фильтром по подразделению (по его
 * идентификатору); сворачивание узлов запоминается.
 * Кнопка «Изменить структуру» ведёт в администрирование (вкладка «Структура»).
 * Иерархия отделов восстановлена из поля «Руководитель» карточек сотрудников.
 *
 * С v1.8.0 сервер отдаёт в узлах дополнительные поля (leads, directReports,
 * staffWithoutLead, kind, sortOrder, reportsToNone) и сортирует дерево по
 * (sortOrder, name) на каждом уровне — клиент это дерево не пересортировывает,
 * а только передаёт узел в StructureBranch как есть. */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import StructureBranch from '../components/structure/StructureBranch.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'

const router = useRouter()
const auth = useAuthStore()
const items = ref([])
const positions = ref(0)
/** Предел глубины структуры — приходит с сервера вместе со снимком. */
const maxDepth = ref(null)
const loading = ref(true)
const collapsed = ref(new Set(JSON.parse(localStorage.getItem('cp.structureCollapsed') || '[]')))

onMounted(async () => {
  try {
    const data = await repo.structure()
    items.value = data.items || []
    positions.value = data.positions
    maxDepth.value = data.maxDepth ?? null
  } finally {
    loading.value = false
  }
})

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

/** Все узлы с вложенными отделами — их можно свернуть. */
const branchIds = computed(() => {
  const ids = []
  const walk = (nodes) => {
    for (const n of nodes) {
      if (n.children?.length) {
        ids.push(n.id)
        walk(n.children)
      }
    }
  }
  walk(items.value)
  return ids
})

const allCollapsed = computed(() => branchIds.value.length > 0
  && branchIds.value.every((id) => collapsed.value.has(id)))

function collapseAll() {
  saveCollapsed(new Set(branchIds.value))
}

function expandAll() {
  saveCollapsed(new Set())
}

/**
 * Клик по отделу — каталог сотрудников с фильтром по подразделению.
 * Фильтр строится по идентификатору отдела, название не передаётся.
 */
function openEmployees(node) {
  router.push({ name: 'employees', query: { departmentId: node?.id } })
}

function openLead(lead) {
  router.push({ name: 'employees', query: { manager: lead.id } })
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Структура компании</h2>
      <div class="view-subtitle">
        Службы и отделы: {{ items.length }} верхнего уровня, {{ positions }} должностей в справочнике<span v-if="maxDepth != null">, глубина не больше {{ maxDepth }}</span>
      </div>
    </div>
    <div style="display: flex; gap: 8px; align-items: center">
      <button v-if="branchIds.length" class="btn btn-sm" type="button" @click="allCollapsed ? expandAll() : collapseAll()">
        <AppIcon :name="allCollapsed ? 'chevronRight' : 'chevronDown'" :size="12" />
        {{ allCollapsed ? 'Развернуть всё' : 'Свернуть всё' }}
      </button>
      <button v-if="auth.can('org.manage')" class="btn btn-sm btn-primary" type="button" @click="router.push({ name: 'admin', query: { tab: 'structure' } })">
        <AppIcon name="edit" :size="12" /> Изменить структуру
      </button>
    </div>
  </div>

  <EmptyState v-if="!loading && !items.length" icon="building" title="Структура не заполнена" hint="Отделы создаётся в администрировании" />

  <div v-else class="card structure-card">
    <StructureBranch
      v-for="node in items"
      :key="node.id"
      :node="node"
      :collapsed="collapsed"
      @toggle="toggle"
      @open-department="openEmployees"
      @open-lead="openLead"
    />
  </div>
</template>

<style scoped>
.structure-card { padding: 6px; }
</style>
