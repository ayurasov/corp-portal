<script setup>
/** Структура компании: дерево подразделений со счётчиками (из todo-planner).
 * Клик по узлу — каталог сотрудников с фильтром; сворачивание узлов запоминается. */
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import EmptyState from '../components/common/EmptyState.vue'
import { repo } from '../repositories'

const router = useRouter()
const items = ref([])
const positions = ref(0)
const loading = ref(true)
const collapsed = ref(new Set(JSON.parse(localStorage.getItem('cp.structureCollapsed') || '[]')))

onMounted(async () => {
  try {
    const data = await repo.structure()
    items.value = data.items
    positions.value = data.positions
  } finally {
    loading.value = false
  }
})

function toggle(id) {
  const next = new Set(collapsed.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  collapsed.value = next
  localStorage.setItem('cp.structureCollapsed', JSON.stringify([...next]))
}

function openEmployees(name) {
  router.push({ name: 'employees', query: { department: name } })
}

function count(node) {
  return node.totalCount
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Структура компании</h2>
      <div class="view-subtitle">Службы и отделы: {{ items.length }} верхнего уровня, {{ positions }} должностей в справочнике</div>
    </div>
  </div>

  <EmptyState v-if="!loading && !items.length" icon="building" title="Структура не заполнена" hint="Отделы создаётся в администрировании" />

  <div v-else class="card structure-card">
    <div
      v-for="node in items"
      :key="node.id"
      class="structure-node"
      :style="{ marginLeft: 0 }"
    >
      <div class="structure-row" role="button" tabindex="0" @click="openEmployees(node.name)" @keydown.enter="openEmployees(node.name)">
        <div class="avatar avatar-sm" :style="{ background: 'var(--color-primary)' }">
          <AppIcon name="building" :size="14" />
        </div>
        <div style="min-width: 0; flex: 1">
          <div style="font-weight: 600; font-size: 13.5px">{{ node.name }}</div>
          <div v-if="node.description" class="muted structure-desc">{{ node.description }}</div>
        </div>
        <span class="tag" title="Сотрудников (с вложенными)">{{ count(node) }}</span>
        <button
          v-if="node.children.length"
          class="btn btn-sm btn-ghost"
          type="button"
          :aria-label="collapsed.has(node.id) ? 'Развернуть' : 'Свернуть'"
          :aria-expanded="!collapsed.has(node.id)"
          @click.stop="toggle(node.id)"
        >
          <AppIcon name="more" :size="13" :style="{ transform: collapsed.has(node.id) ? 'rotate(-90deg)' : 'rotate(90deg)', transition: 'transform .15s' }" />
        </button>
      </div>
      <div v-show="!collapsed.has(node.id)" class="structure-children">
        <div
          v-for="child in node.children"
          :key="child.id"
          class="structure-row structure-row-child"
          role="button"
          tabindex="0"
          @click="openEmployees(child.name)"
          @keydown.enter="openEmployees(child.name)"
        >
          <AppIcon name="folder" :size="14" style="color: var(--color-text-muted)" />
          <div style="min-width: 0; flex: 1">
            <div style="font-size: 13px">{{ child.name }}</div>
            <div v-if="child.description" class="muted structure-desc">{{ child.description }}</div>
          </div>
          <span class="tag" :title="Сотрудников">{{ child.totalCount }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.structure-card { padding: 6px; }
.structure-node + .structure-node { border-top: 1px solid var(--color-border); }
.structure-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border-radius: var(--radius-sm);
  cursor: pointer;
}
.structure-row:hover { background: #f0f2f8; }
html[data-theme='dark'] .structure-row:hover { background: #232b37; }
.structure-children { margin-left: 26px; border-left: 2px solid var(--color-border); }
.structure-row-child { padding: 6px 10px; }
.structure-desc {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 640px;
}
</style>
