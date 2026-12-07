<script setup>
/** Ветка дерева структуры компании.
 *
 * Рекурсивный компонент: отделы вложены друг в друга (иерархия восстановлена
 * из поля «Руководитель» карточек сотрудников), поэтому уровень вложенности
 * не ограничен двумя. Самоп ссылка разрешается по имени файла. */
import AppIcon from '../common/AppIcon.vue'

const props = defineProps({
  node: { type: Object, required: true },
  collapsed: { type: Set, required: true },
  depth: { type: Number, default: 0 },
})
const emit = defineEmits(['toggle', 'open-department', 'open-lead'])

function isCollapsed() {
  return props.collapsed.has(props.node.id)
}
</script>

<template>
  <div class="structure-node">
    <div
      class="structure-row"
      :class="{ 'structure-row-child': depth > 0 }"
      role="button"
      tabindex="0"
      :style="depth > 0 ? { marginLeft: `${depth * 18}px` } : null"
      @click="emit('open-department', node.name)"
      @keydown.enter="emit('open-department', node.name)"
    >
      <div class="avatar avatar-sm" :style="{ background: 'var(--color-primary)' }">
        <AppIcon name="building" :size="14" />
      </div>
      <div style="min-width: 0; flex: 1">
        <div style="font-weight: 600; font-size: 13.5px">{{ node.name }}</div>
        <div v-if="node.description" class="muted structure-desc">{{ node.description }}</div>
        <div v-if="node.lead" class="structure-lead" @click.stop="emit('open-lead', node.lead)">
          <AppIcon name="user" :size="11" />
          {{ node.lead.fullName }}
          <span v-if="node.lead.position" class="muted">· {{ node.lead.position }}</span>
        </div>
      </div>
      <span class="tag" :title="`Сотрудников: ${node.directCount} своих, ${node.totalCount} с вложенными`">
        {{ node.totalCount }}
      </span>
      <button
        v-if="node.children.length"
        class="btn btn-sm btn-ghost"
        type="button"
        :aria-label="isCollapsed() ? 'Развернуть' : 'Свернуть'"
        :aria-expanded="!isCollapsed()"
        @click.stop="emit('toggle', node.id)"
      >
        <AppIcon name="more" :size="13" :style="{ transform: isCollapsed() ? 'rotate(-90deg)' : 'rotate(90deg)', transition: 'transform .15s' }" />
      </button>
    </div>

    <div v-show="!isCollapsed()" class="structure-children">
      <StructureBranch
        v-for="child in node.children"
        :key="child.id"
        :node="child"
        :collapsed="collapsed"
        :depth="depth + 1"
        @toggle="emit('toggle', $event)"
        @open-department="emit('open-department', $event)"
        @open-lead="emit('open-lead', $event)"
      />
    </div>
  </div>
</template>

<style scoped>
.structure-node + .structure-node { border-top: 1px solid var(--color-border); }
.structure-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 10px;
  border-radius: var(--radius-sm);
  cursor: pointer;
}
.structure-row-child { padding: 6px 10px; }
.structure-row:hover { background: #f0f2f8; }
html[data-theme='dark'] .structure-row:hover { background: #232b37; }
.structure-children { border-left: 2px solid var(--color-border); }
.structure-desc {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 640px;
}
.structure-lead {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
  font-size: 12px;
  color: var(--color-text-muted);
  cursor: pointer;
  border-radius: var(--radius-sm);
}
.structure-lead:hover { color: var(--color-primary); }
</style>
