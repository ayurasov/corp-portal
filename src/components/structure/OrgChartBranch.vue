<script setup>
/**
 * Ветка оргсхемы (рекурсивно): карточка узла через слот и, если ветка раскрыта,
 * дочерние узлы. Линии подчинения рисует CSS в OrgChart.vue.
 *
 * Идентификаторы узлов в портале числовые, поэтому в атрибуте `id` они
 * приводятся к строке — по этому атрибуту холст прокручивает к узлу.
 *
 * Компактная раскладка (свойство `stackLeaves`, только «сверху вниз»): дети
 * без своих детей встают столбиком под родителем, а дети с поддеревьями —
 * в ряд. Так схема растёт вниз, а не в ширину: раньше столбик работал только
 * когда вся группа состояла из листьев, и одна ветвь рядом с листьями
 * разворачивала всю группу в ряд.
 */
import { computed } from 'vue'

defineOptions({ name: 'OrgChartBranch' })

const props = defineProps({
  node: { type: Object, required: true },
  expanded: { type: Object, required: true },
  path: { type: Object, required: true },
  stackLeaves: { type: Boolean, default: false },
})

/** Дети узла, разложенные на ветви (со своими детьми) и листья. */
const groups = computed(() => {
  const kids = props.node.children || []
  return {
    branches: kids.filter((child) => (child.children || []).length),
    leaves: kids.filter((child) => !(child.children || []).length),
  }
})

/** Раскрыта ли ветка: есть дети и узел раскрыт. */
const opened = computed(() => (props.node.children || []).length > 0
  && props.expanded.has(props.node.id))

/** Ветви и листья вместе — каждая группа в своей обёртке. */
const mixed = computed(() => props.stackLeaves
  && groups.value.branches.length > 0
  && groups.value.leaves.length > 0)

/** Только листья, и их больше одного — столбик без обёртки. */
const stacked = computed(() => props.stackLeaves
  && groups.value.branches.length === 0
  && groups.value.leaves.length > 1)
</script>

<template>
  <li
    class="oc-node"
    :class="{ 'oc-node--path': path.has(node.id), 'oc-node--functional': node.functional }"
  >
    <div :id="`org-node-${node.id}`" class="oc-card-slot">
      <slot
        :node="node"
        :expanded="expanded.has(node.id)"
        :on-path="path.has(node.id)"
        :functional="!!node.functional"
      />
    </div>

    <!-- Обычный уровень: ветви в ряд или одинокий лист -->
    <ul
      v-if="opened && !mixed"
      class="oc-level"
      :class="{ 'oc-level--path': path.has(node.id), 'oc-level--stack': stacked }"
    >
      <OrgChartBranch
        v-for="child in node.children"
        :key="child.id"
        :node="child"
        :expanded="expanded"
        :path="path"
        :stack-leaves="stackLeaves"
      >
        <template #default="slotProps"><slot v-bind="slotProps" /></template>
      </OrgChartBranch>
    </ul>

    <!-- Смешанный уровень: ветви в ряд, листья столбиком -->
    <ul
      v-else-if="opened"
      class="oc-level oc-level--mixed"
      :class="{ 'oc-level--path': path.has(node.id) }"
    >
      <li class="oc-node oc-node--group">
        <ul class="oc-level">
          <OrgChartBranch
            v-for="child in groups.branches"
            :key="child.id"
            :node="child"
            :expanded="expanded"
            :path="path"
            :stack-leaves="stackLeaves"
          >
            <template #default="slotProps"><slot v-bind="slotProps" /></template>
          </OrgChartBranch>
        </ul>
      </li>
      <li class="oc-node oc-node--group oc-node--group-leaves">
        <ul class="oc-level oc-level--stack">
          <OrgChartBranch
            v-for="child in groups.leaves"
            :key="child.id"
            :node="child"
            :expanded="expanded"
            :path="path"
            :stack-leaves="stackLeaves"
          >
            <template #default="slotProps"><slot v-bind="slotProps" /></template>
          </OrgChartBranch>
        </ul>
      </li>
    </ul>
  </li>
</template>
