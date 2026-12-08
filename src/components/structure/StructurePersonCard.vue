<script setup>
/**
 * Карточка сотрудника на схеме «Люди» (релиз 1.8.0, порция 4).
 *
 * Показывает ФИО, должность, подразделение, метку «Вы», признак
 * функционального подчинения и счётчики: прямые подчинённые (из них
 * функциональные — отдельно) и вся ветка.
 */
import { computed } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import { getAvatarColor, getInitials } from '../../utils/avatar'
import { pluralRu } from '../../utils/structureViews'

const props = defineProps({
  node: { type: Object, required: true },
  unitName: { type: String, default: '' },
  expanded: { type: Boolean, default: false },
  onPath: { type: Boolean, default: false },
  selected: { type: Boolean, default: false },
  me: { type: Boolean, default: false },
})
const emit = defineEmits(['select', 'toggle'])

const person = computed(() => props.node.item || {})
const childCount = computed(() => (props.node.children || []).length)
/** «3 прямых + 1 функц.»: функциональные входят в прямых, но показываются отдельно. */
const directLabel = computed(() => {
  const functional = Number(props.node.functionalCount) || 0
  const linear = Math.max(0, (Number(props.node.directCount) || 0) - functional)
  const parts = []
  if (linear) parts.push(`${linear} ${pluralRu(linear, ['прямой', 'прямых', 'прямых'])}`)
  if (functional) parts.push(`${functional} функц.`)
  return parts.join(' + ')
})
const branchCount = computed(() => Number(props.node.branchCount) || 0)
</script>

<template>
  <article
    class="person-node"
    :class="{ 'person-node--path': onPath, 'person-node--selected': selected }"
    tabindex="0"
    role="button"
    :aria-label="`${person.fullName}: подробнее`"
    :data-person-id="node.id"
    @click="emit('select', node.id)"
    @keydown.enter.self="emit('select', node.id)"
  >
    <span v-if="me" class="me-badge">Вы</span>
    <span
      v-if="node.functional"
      class="fn-badge"
      title="Линейного руководителя нет — показан под функциональным"
    >функционально</span>

    <div class="body">
      <span class="avatar" :style="{ background: getAvatarColor(person.fullName) }">
        <img v-if="person.photoUrl" :src="person.photoUrl" :alt="person.fullName">
        <template v-else>{{ getInitials(person.fullName) }}</template>
      </span>
      <div class="text">
        <strong :title="person.fullName">{{ person.fullName }}</strong>
        <small v-if="person.position" :title="person.position">{{ person.position }}</small>
        <small v-if="unitName" class="unit" :title="unitName">{{ unitName }}</small>
      </div>
    </div>

    <div v-if="directLabel" class="counts">
      <span title="Прямые подчинённые"><AppIcon name="users" :size="11" /> {{ directLabel }}</span>
      <span v-if="branchCount > childCount" title="Подчинённые во всей ветке">
        {{ branchCount }} в ветке
      </span>
    </div>

    <button
      v-if="childCount"
      type="button"
      class="toggle"
      :aria-expanded="expanded"
      @click.stop="emit('toggle', node.id)"
    >
      Подчинённые: {{ childCount }}
      <AppIcon :name="expanded ? 'chevronUp' : 'chevronDown'" :size="12" />
    </button>
  </article>
</template>

<style scoped>
.person-node {
  position: relative;
  width: 220px;
  display: flex;
  flex-direction: column;
  background: var(--color-surface);
  border: 1.5px solid var(--color-border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-1);
  cursor: pointer;
}
.person-node:hover { box-shadow: var(--shadow-2); }
.person-node:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.person-node--path { border-color: var(--color-primary); }
.person-node--selected {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--color-primary) 22%, transparent);
}
.fn-badge {
  position: absolute;
  top: -9px;
  left: 10px;
  padding: 0 7px;
  border: 1px dashed var(--color-text-muted);
  border-radius: 999px;
  background: var(--color-surface);
  color: var(--color-text-muted);
  font-size: 10px;
}
.me-badge {
  position: absolute;
  top: -9px;
  right: 10px;
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--color-primary);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
}
.body { display: flex; gap: 10px; align-items: center; padding: 12px 12px 8px; min-width: 0; }
.text { display: flex; flex-direction: column; min-width: 0; }
.text strong {
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.text small {
  font-size: 11px;
  color: var(--color-text-muted);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.text .unit { color: var(--color-primary-dark); -webkit-line-clamp: 1; }
.counts {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  padding: 0 12px 10px;
  font-size: 11px;
  color: var(--color-text-muted);
}
.counts span {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--color-group-bg);
}
.toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  margin-top: auto;
  padding: 7px;
  border: 0;
  border-top: 1px solid var(--color-border);
  border-radius: 0 0 8px 8px;
  background: var(--color-group-bg);
  color: var(--color-primary-dark);
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
}
.toggle:hover { background: color-mix(in srgb, var(--color-primary) 12%, transparent); }
</style>
