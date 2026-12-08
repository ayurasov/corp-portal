<script setup>
/** Ветка дерева структуры компании.
 *
 * Рекурсивный компонент: отделы вложены друг в друга (иерархия восстановлена
 * из поля «Руководитель» карточек сотрудников), поэтому уровень вложенности
 * не ограничен двумя. Самоп ссылка разрешается по имени файла.
 *
 * Счётчики и назначения руководителей пришли в v1.8.0: показываем «в отделе»,
 * «с вложенными», «прямых подчинённых» и «без руководителя», список
 * назначений (основной — первым) и тип уровня. Старый ответ сервера без
 * новых полей тоже должен рисоваться, поэтому все обращения к ним
 * защищенные. */
import { computed } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import { departmentNodePayload } from '../../utils/departments'

const props = defineProps({
  node: { type: Object, required: true },
  collapsed: { type: Set, required: true },
  depth: { type: Number, default: 0 },
})
const emit = defineEmits(['toggle', 'open-department', 'open-lead'])

function isCollapsed() {
  return props.collapsed.has(props.node.id)
}

/** Штат отдела (без вложенных отделов). */
const directCount = computed(() => Number(props.node.directCount) || 0)
/** Штат ветки вместе с вложенными отделами. */
const totalCount = computed(() => Number(props.node.totalCount) || 0)
/** Прямые подчинённые основного руководителя — показываем, только если их есть. */
const directReports = computed(() => Number(props.node.directReports) || 0)
/** Сотрудники, у которых по правилу руководителя нет, — тоже только если их есть. */
const staffWithoutLead = computed(() => Number(props.node.staffWithoutLead) || 0)

/** Тип уровня: показываем, если он задан и отличается от обычного «department». */
const kindLabel = computed(() => {
  const kind = typeof props.node.kind === 'string' ? props.node.kind.trim() : ''
  return kind && kind !== 'department' ? kind : ''
})

/**
 * Назначения руководителей: основной — первым, остальные следом.
 * Если списка назначений нет (старый ответ сервера), берём основного
 * руководителя из поля lead; нет и его — значит руководитель не назначен.
 *
 * Идентификатор сотрудника нужен для перехода к каталогу (фильтр «?manager=»).
 * По контракту в дереве это id назначения; у основного руководителя он же
 * лежит в поле lead (там id — сотрудник), поэтому сверяемся по ФИО и берём
 * сотрудника оттуда. Если сервер отдаёт employeeId — используем его.
 */
const leadList = computed(() => {
  const assignments = Array.isArray(props.node.leads) ? props.node.leads : []
  const sorted = [...assignments].sort((a, b) => Number(!!b.isPrimary) - Number(!!a.isPrimary))
  const primaryLead = props.node.lead || null
  if (!sorted.length) {
    return primaryLead ? [{ ...primaryLead, isPrimary: true, employeeId: primaryLead.id }] : []
  }
  return sorted.map((lead) => {
    const employeeId = lead.employeeId
      ?? (lead.isPrimary && primaryLead && primaryLead.fullName === lead.fullName ? primaryLead.id : lead.id)
    return { ...lead, employeeId: employeeId ?? null }
  })
})

/** Число вложенных отделов — от него зависит кнопка свёртывания. */
const childCount = computed(() => (Array.isArray(props.node.children) ? props.node.children.length : 0))

/**
 * Переход в каталог сотрудников отдела: передаём узел целиком —
 * идентификатор (по нему строится фильтр) и название (для подсказок).
 */
function openDepartment() {
  emit('open-department', departmentNodePayload(props.node))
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
      @click="openDepartment"
      @keydown.enter="openDepartment"
    >
      <div class="avatar avatar-sm" :style="{ background: 'var(--color-primary)' }">
        <AppIcon name="building" :size="14" />
      </div>
      <div style="min-width: 0; flex: 1">
        <div class="structure-title">
          <span style="font-weight: 600; font-size: 13.5px">{{ node.name }}</span>
          <span v-if="kindLabel" class="tag structure-kind" :title="`Тип уровня: ${kindLabel}`">{{ kindLabel }}</span>
        </div>
        <div v-if="node.description" class="muted structure-desc">{{ node.description }}</div>
        <div v-if="leadList.length" class="structure-leads">
          <div
            v-for="lead in leadList"
            :key="lead.id"
            class="structure-lead"
            :class="{ 'structure-lead-plain': !lead.employeeId }"
            @click.stop="lead.employeeId && emit('open-lead', { ...lead, id: lead.employeeId })"
          >
            <AppIcon name="user" :size="11" />
            {{ lead.fullName }}
            <span v-if="lead.position" class="muted">· {{ lead.position }}</span>
            <span v-if="lead.isPrimary" class="tag structure-lead-primary">основной</span>
          </div>
        </div>
        <div v-else class="muted structure-lead-empty">Руководитель не назначен</div>
      </div>
      <div class="structure-counts">
        <span class="tag" title="Сотрудников в этом отделе">{{ directCount }} в отделе</span>
        <span class="tag" title="Сотрудников вместе с вложенными отделами">{{ totalCount }} с вложенными</span>
        <span v-if="directReports > 0" class="tag" title="Прямые подчинённые основного руководителя">{{ directReports }} прямых подчинённых</span>
        <span v-if="staffWithoutLead > 0" class="tag" title="Сотрудники, у которых по правилу руководителя нет">{{ staffWithoutLead }} без руководителя</span>
      </div>
      <button
        v-if="childCount"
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
        v-for="child in node.children || []"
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
/* название отдела и метка типа уровня — в одну строку */
.structure-title {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}
.structure-kind { flex: none; }
.structure-desc {
  font-size: 12px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 640px;
}
.structure-leads {
  display: flex;
  flex-direction: column;
  gap: 1px;
  margin-top: 2px;
}
.structure-lead {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--color-text-muted);
  cursor: pointer;
  border-radius: var(--radius-sm);
}
.structure-lead:hover { color: var(--color-primary); }
/* без известного сотрудника строка не ведёт в каталог */
.structure-lead-plain { cursor: default; }
.structure-lead-plain:hover { color: var(--color-text-muted); }
.structure-lead-primary { flex: none; }
.structure-lead-empty {
  margin-top: 2px;
  font-size: 12px;
  font-style: italic;
}
/* счётчики отдела — компактной группой справа */
.structure-counts {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 4px;
  max-width: 340px;
}
</style>
