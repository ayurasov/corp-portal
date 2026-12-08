<script setup>
/**
 * Ветка оргсхемы (рекурсивно): карточка узла через слот и, если ветка раскрыта,
 * дочерние узлы. Линии подчинения рисует CSS в OrgChart.vue.
 *
 * Идентификаторы узлов в портале числовые, поэтому в атрибуте `id` они
 * приводятся к строке — по этому атрибуту холст прокручивает к узлу.
 */
defineOptions({ name: 'OrgChartBranch' })

defineProps({
  node: { type: Object, required: true },
  expanded: { type: Object, required: true },
  path: { type: Object, required: true },
  stackLeaves: { type: Boolean, default: false },
})

/**
 * Дочерние узлы без своих дочерних показываем столбиком под родителем —
 * так схема не растёт в ширину. Работает только в вертикальной ориентации.
 */
const isStack = (node, stack) => stack
  && (node.children || []).length > 1
  && (node.children || []).every((child) => !(child.children || []).length)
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
    <ul
      v-if="(node.children || []).length && expanded.has(node.id)"
      class="oc-level"
      :class="{ 'oc-level--path': path.has(node.id), 'oc-level--stack': isStack(node, stackLeaves) }"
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
  </li>
</template>
