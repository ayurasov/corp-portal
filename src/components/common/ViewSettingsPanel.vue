<script setup>
/**
 * Панель настроек вида таблицы (чисто презентационная).
 *
 * Перенос из todo-planner/src/components/common/ViewSettingsPanel.vue. Эталон
 * был привязан к preferencesStore; в портале панель не привязана к стору:
 * текущие значения приходят пропом settings, изменения — событием update:settings.
 *
 * options — описание полей: { key: { label, type: 'select' | 'toggle' | 'segmented',
 * choices: [{ value, label }], note } }; columns — видимость колонок:
 * [{ key, label, visible }]. События: update:settings, update:columns.
 *
 * Пояснения к группам настроек выводятся классом settings-hint: у поля — из
 * options[key].note, у группы колонок — из пропса columnsNote.
 */
import { computed } from 'vue'

const props = defineProps({
  /** Текущие значения настроек: { [key]: value }. */
  settings: { type: Object, default: () => ({}) },
  /** Описания полей: { [key]: { label, type, choices, note } }. */
  options: { type: Object, default: () => ({}) },
  /** Колонки таблицы: [{ key, label, visible }]. */
  columns: { type: Array, default: () => [] },
  /** Пояснение под группой «Видимость колонок». */
  columnsNote: { type: String, default: '' },
})
const emit = defineEmits(['update:settings', 'update:columns'])

const optionEntries = computed(() => Object.entries(props.options || {}))

function setSetting(key, value) {
  emit('update:settings', { ...props.settings, [key]: value })
}

function toggleColumn(key) {
  emit('update:columns', props.columns.map((column) => (
    column.key === key ? { ...column, visible: !column.visible } : { ...column }
  )))
}
</script>

<template>
  <div class="settings-block">
    <div v-for="[key, option] in optionEntries" :key="key" class="settings-group">
      <!-- У переключателя подпись — это сам checkbox: отдельного заголовка нет. -->
      <label v-if="option.type !== 'toggle'" class="settings-label">{{ option.label }}</label>

      <div v-if="option.type === 'segmented'" class="segmented">
        <button
          v-for="choice in option.choices || []"
          :key="choice.value"
          type="button"
          :class="{ active: settings[key] === choice.value }"
          @click="setSetting(key, choice.value)"
        >
          {{ choice.label }}
        </button>
      </div>

      <select
        v-else-if="option.type === 'select'"
        :value="settings[key]"
        @change="setSetting(key, $event.target.value)"
      >
        <option v-for="choice in option.choices || []" :key="choice.value" :value="choice.value">
          {{ choice.label }}
        </option>
      </select>

      <label v-else-if="option.type === 'toggle'" class="checkbox-row">
        <input
          type="checkbox"
          :checked="Boolean(settings[key])"
          @change="setSetting(key, $event.target.checked)"
        />
        {{ option.hint || option.label }}
      </label>

      <!-- Пояснение к группе настроек -->
      <p v-if="option.note" class="settings-hint">{{ option.note }}</p>
    </div>

    <div v-if="columns.length" class="settings-group">
      <label class="settings-label">Видимость колонок</label>
      <div class="checkbox-grid">
        <label v-for="column in columns" :key="column.key" class="checkbox-row">
          <input
            type="checkbox"
            :checked="column.visible !== false"
            @change="toggleColumn(column.key)"
          />
          {{ column.label }}
        </label>
      </div>
      <p v-if="columnsNote" class="settings-hint">{{ columnsNote }}</p>
    </div>
  </div>
</template>

<style scoped>
.settings-block { display: flex; flex-direction: column; gap: 14px; }
.settings-group {
  display: flex; flex-direction: column; gap: 6px;
  padding-bottom: 12px; border-bottom: 1px solid var(--color-border);
}
.settings-group:last-of-type { border-bottom: none; padding-bottom: 0; }
.settings-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.03em; color: var(--color-text-muted); }
.settings-group select {
  border: 1px solid var(--color-border); border-radius: var(--radius-sm);
  padding: 6px 9px; font-size: 13px; max-width: 260px; background: var(--color-surface); color: var(--color-text);
}
.segmented { display: flex; gap: 4px; max-width: 320px; }
.segmented button {
  flex: 1; border: 1px solid var(--color-border); background: var(--color-surface);
  border-radius: var(--radius-sm); padding: 6px 4px; font-size: 12px; cursor: pointer; color: var(--color-text);
}
.segmented button.active { background: var(--color-primary); color: #fff; border-color: var(--color-primary); }
.checkbox-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px 16px; }
.checkbox-row { display: flex; align-items: center; gap: 7px; font-size: 13px; cursor: pointer; }
/* Пояснение к группе настроек */
.settings-hint { font-size: 11.5px; color: var(--color-text-muted); line-height: 1.5; margin: 2px 0 0; }
@media (max-width: 640px) {
  .checkbox-grid { grid-template-columns: 1fr; }
  .settings-group select { max-width: none; }
}
</style>
