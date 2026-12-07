<script setup>
/**
 * Панель массовых операций реестра (релиз 1.6.0).
 *
 * Появляется, когда выбраны записи: сколько выбрано, выгрузка выбранных
 * (CSV и XLSX), печать выбранных (релиз 1.6.1), смена статуса — только у
 * реестров со статусом, удаление и снятие выделения. Удаление подтверждает
 * вызывающий раздел: здесь только сам запрос действия.
 *
 * Ссылки на выгрузку ведут на /<реестр>/export с ids выбранных записей;
 * без выделения выгружается весь отфильтрованный список — за это отвечают
 * кнопки выгрузки в панели инструментов раздела.
 */
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import AppIcon from './AppIcon.vue'
import ModalBase from './ModalBase.vue'

const props = defineProps({
  /** Число выбранных записей. */
  count: { type: Number, default: 0 },
  /** Ссылка на выгрузку выбранных записей в CSV. */
  csvUrl: { type: String, default: '' },
  /** Ссылка на выгрузку выбранных записей в XLSX. */
  xlsxUrl: { type: String, default: '' },
  /** Допустимые статусы реестра (пустой список — смена статуса недоступна). */
  statuses: { type: Array, default: () => [] },
  /** Идёт операция — кнопки временно заблокированы. */
  busy: { type: Boolean, default: false },
  /** Имя реестра для печатной формы (пусто — печать недоступна). */
  registry: { type: String, default: '' },
  /** Идентификаторы выбранных записей — что печатать. */
  selectedIds: { type: Array, default: () => [] },
})
const emit = defineEmits(['delete', 'status', 'clear'])

const router = useRouter()

const statusOpen = ref(false)

function openStatus() {
  statusOpen.value = true
}

function closeStatus() {
  statusOpen.value = false
}

function applyStatus(value) {
  statusOpen.value = false
  emit('status', value)
}

/**
 * Печать выбранных записей: печатный лист открывается в новой вкладке.
 * Записей может быть много — ограничение по количеству задаёт сервер,
 * а ошибку покажет сам лист.
 */
function printSelected() {
  const ids = (props.selectedIds || [])
    .filter((id) => id !== null && id !== undefined && id !== '')
  if (!props.registry || !ids.length) return
  const href = router.resolve({
    name: 'print-registry',
    params: { name: props.registry },
    query: { ids: ids.join(','), autoprint: '1' },
  }).href
  window.open(href, '_blank', 'noopener')
}
</script>

<template>
  <div class="bulk-bar" role="region" aria-label="Массовые операции над записями">
    <span class="bulk-count">Выбрано {{ props.count }}</span>
    <a
      class="btn btn-sm"
      :href="props.csvUrl"
      target="_blank"
      rel="noopener"
      title="Выгрузить выбранные записи в CSV"
    >
      <AppIcon name="download" :size="13" /> Выгрузить CSV
    </a>
    <a
      class="btn btn-sm"
      :href="props.xlsxUrl"
      target="_blank"
      rel="noopener"
      title="Выгрузить выбранные записи в XLSX"
    >
      <AppIcon name="download" :size="13" /> Выгрузить XLSX
    </a>
    <button
      v-if="props.registry"
      class="btn btn-sm"
      type="button"
      title="Печатать выбранные записи"
      @click="printSelected"
    >
      Печать
    </button>
    <button
      v-if="props.statuses.length"
      class="btn btn-sm"
      type="button"
      title="Сменить статус у выбранных записей"
      @click="openStatus"
    >
      Сменить статус…
    </button>
    <button
      class="btn btn-sm btn-danger"
      type="button"
      :disabled="props.busy"
      title="Удалить выбранные записи"
      @click="emit('delete')"
    >
      <AppIcon name="trash" :size="13" /> Удалить
    </button>
    <button class="btn btn-sm btn-ghost" type="button" @click="emit('clear')">
      Снять выделение
    </button>
  </div>

  <ModalBase
    v-if="statusOpen"
    title="Смена статуса"
    :subtitle="`Новый статус получат записи: ${props.count}`"
    @close="closeStatus"
  >
    <ul class="status-list">
      <li v-for="value in props.statuses" :key="value">
        <button class="btn" type="button" @click="applyStatus(value)">
          {{ value }}
        </button>
      </li>
    </ul>
    <p v-if="!props.statuses.length" class="muted">
      В реестре нет записей со статусом — менять нечего.
    </p>
    <template #footer>
      <button class="btn btn-ghost" type="button" @click="closeStatus">Отмена</button>
    </template>
  </ModalBase>
</template>

<style scoped>
/* Панель операций: выделение заметно, но не перекрывает таблицу. */
.bulk-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
  padding: 8px 12px;
  margin-bottom: 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md, 8px);
  background: var(--color-surface-alt, #f1f3f8);
}
.bulk-count {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--color-text);
  margin-right: 4px;
}
/* Список допустимых статусов в окне смены статуса. */
.status-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.status-list .btn {
  width: 100%;
  justify-content: flex-start;
  text-align: left;
}
</style>
