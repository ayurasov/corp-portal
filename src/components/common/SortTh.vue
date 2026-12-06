<script setup>
/** Заголовок сортируемой колонки: клик переключает направление, стрелка показывает состояние. */
defineProps({
  label: { type: String, required: true },
  active: { type: Boolean, default: false },
  dir: { type: String, default: 'asc' },
})
const emit = defineEmits(['sort'])
</script>

<template>
  <th class="sortable-th" :class="{ 'sort-active': active }" scope="col" :title="`Сортировать: ${label}`" @click="emit('sort')">
    {{ label }}<span class="sort-mark" aria-hidden="true">{{ active ? (dir === 'asc' ? '▲' : '▼') : '↕' }}</span>
  </th>
</template>

<style scoped>
.sortable-th { cursor: pointer; user-select: none; white-space: nowrap; }
.sortable-th:hover { color: var(--color-primary); }
.sort-mark {
  display: inline-block;
  margin-left: 4px;
  font-size: 9px;
  opacity: 0.35;
  color: var(--color-text-muted);
}
.sort-active .sort-mark { opacity: 1; color: var(--color-primary); }
.sort-active { color: var(--color-primary); }
</style>
