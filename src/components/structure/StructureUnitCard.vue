<script setup>
/**
 * Карточка подразделения на оргсхеме (релиз 1.8.0, порция 4).
 *
 * Показывает тип уровня, название, основного руководителя (и «+N», если
 * назначений несколько), счётчики штата и ветки и кнопку раскрытия вложенных
 * подразделений. Цвет полосы и метки типа — стабильный хэш по строке типа:
 * словаря типов в продукте пока нет (он приходит в v1.9.0), а `kind` — любая
 * строка до 32 символов.
 */
import { computed } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import { getAvatarColor, getInitials } from '../../utils/avatar'
import { pluralRu } from '../../utils/structureViews'

const props = defineProps({
  node: { type: Object, required: true },
  expanded: { type: Boolean, default: false },
  onPath: { type: Boolean, default: false },
  selected: { type: Boolean, default: false },
  mine: { type: Boolean, default: false },
})
const emit = defineEmits(['select', 'toggle', 'open-lead'])

const item = computed(() => props.node.item || {})
const lead = computed(() => item.value.lead || null)
const childCount = computed(() => (props.node.children || []).length)
const extraLeads = computed(() => Math.max(0,
  (Array.isArray(item.value.leads) ? item.value.leads.length : 0) - (lead.value ? 1 : 0)))
const kindLabel = computed(() => {
  const kind = typeof item.value.kind === 'string' ? item.value.kind.trim() : ''
  return kind && kind !== 'department' ? kind : ''
})
const kindColor = computed(() => getAvatarColor(item.value.kind || 'department'))
const directCount = computed(() => Number(item.value.directCount) || 0)
const totalCount = computed(() => Number(item.value.totalCount) || 0)
const directReports = computed(() => Number(item.value.directReports) || 0)
const staffWithoutLead = computed(() => Number(item.value.staffWithoutLead) || 0)
</script>

<template>
  <article
    class="unit-card"
    :class="{ 'unit-card--path': onPath, 'unit-card--selected': selected }"
    :style="{ '--kind': kindColor }"
    tabindex="0"
    role="button"
    :aria-label="`${item.name}: подробнее`"
    :data-unit-id="node.id"
    @click="emit('select', node.id)"
    @keydown.enter.self="emit('select', node.id)"
    @keydown.space.self.prevent="emit('select', node.id)"
  >
    <span v-if="mine" class="mine-badge">Вы здесь</span>
    <header class="unit-head">
      <span v-if="kindLabel" class="kind" :title="`Тип уровня: ${kindLabel}`">{{ kindLabel }}</span>
      <h4 :title="item.name">{{ item.name }}</h4>
    </header>

    <button
      v-if="lead"
      type="button"
      class="head"
      :title="`Руководитель: ${lead.fullName}`"
      @click.stop="emit('open-lead', lead.id)"
    >
      <span class="avatar avatar-sm" :style="{ background: getAvatarColor(lead.fullName) }">
        {{ getInitials(lead.fullName) }}
      </span>
      <span class="head-text">
        <span class="head-name">
          {{ lead.fullName }}<span v-if="extraLeads" class="extra">+{{ extraLeads }}</span>
        </span>
        <small v-if="lead.position">{{ lead.position }}</small>
      </span>
    </button>
    <p v-else class="no-head">Руководитель не назначен</p>

    <div class="stats">
      <span class="stat" title="Сотрудников в этом подразделении">
        <b>{{ directCount }}</b> в отделе
      </span>
      <span v-if="childCount" class="stat stat--muted" title="Вместе с вложенными подразделениями">
        {{ totalCount }} с вложенными
      </span>
      <span v-if="directReports > 0" class="stat stat--muted" title="Прямые подчинённые основного руководителя">
        {{ directReports }} прямых
      </span>
      <span v-if="staffWithoutLead > 0" class="stat stat--warn" title="Сотрудники, у которых по правилу руководителя нет">
        {{ staffWithoutLead }} без руководителя
      </span>
    </div>

    <button
      v-if="childCount"
      type="button"
      class="toggle"
      :aria-expanded="expanded"
      @click.stop="emit('toggle', node.id)"
    >
      {{ childCount }} {{ pluralRu(childCount, ['подразделение', 'подразделения', 'подразделений']) }}
      <AppIcon :name="expanded ? 'chevronUp' : 'chevronDown'" :size="12" />
    </button>
  </article>
</template>

<style scoped>
.unit-card {
  position: relative;
  width: 250px;
  display: flex;
  flex-direction: column;
  background: var(--color-surface);
  border: 1.5px solid var(--color-border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-1);
  text-align: left;
  cursor: pointer;
  overflow: visible;
  transition: border-color 0.15s, box-shadow 0.15s;
}
.unit-card::before {
  content: '';
  position: absolute;
  inset: 0 0 auto;
  height: 4px;
  border-radius: 8px 8px 0 0;
  background: var(--kind);
}
.unit-card:hover { box-shadow: var(--shadow-2); }
.unit-card:focus-visible { outline: 2px solid var(--color-primary); outline-offset: 2px; }
.unit-card--path { border-color: var(--color-primary); }
.unit-card--selected {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--color-primary) 22%, transparent);
}
.mine-badge {
  position: absolute;
  top: -10px;
  right: 12px;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--color-primary);
  color: #fff;
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.unit-head { padding: 14px 14px 6px; }
.kind {
  display: inline-block;
  margin-bottom: 4px;
  padding: 1px 7px;
  border-radius: 8px;
  background: color-mix(in srgb, var(--kind) 14%, transparent);
  color: var(--kind);
  font-size: 10.5px;
  font-weight: 700;
}
.unit-head h4 {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.3;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 8px;
  padding: 6px;
  border: 0;
  border-radius: var(--radius-sm);
  background: none;
  text-align: left;
  cursor: pointer;
  color: inherit;
  min-width: 0;
}
.head:hover { background: var(--color-group-bg); }
.head-text { display: flex; flex-direction: column; min-width: 0; flex: 1; }
.head-name {
  font-size: 12.5px;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.head-text small {
  font-size: 11px;
  color: var(--color-text-muted);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.extra { margin-left: 4px; color: var(--color-text-muted); font-weight: 500; }
.no-head { margin: 2px 14px 4px; font-size: 11.5px; color: var(--color-warning); }
.stats { display: flex; flex-wrap: wrap; gap: 6px; padding: 6px 14px 12px; }
.stat {
  padding: 2px 8px;
  border: 1px solid var(--color-border);
  border-radius: 999px;
  font-size: 11.5px;
  color: var(--color-text);
}
.stat b { font-weight: 700; }
.stat--muted { color: var(--color-text-muted); }
.stat--warn { color: var(--color-warning); }
.toggle {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  margin-top: auto;
  padding: 8px;
  border: 0;
  border-top: 1px solid var(--color-border);
  border-radius: 0 0 8px 8px;
  background: var(--color-group-bg);
  color: var(--color-primary-dark);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}
.toggle:hover { background: color-mix(in srgb, var(--color-primary) 12%, transparent); }
</style>
