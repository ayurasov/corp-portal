<script setup>
/**
 * Мультиселект сотрудников с поиском.
 * Перенос из todo-planner/src/components/common/UserMultiSelect.vue.
 *
 * Список рендерится через Teleport в body и позиционируется по экранным
 * координатам кнопки-триггера: открытие списка не меняет размер родительского
 * окна и не вызывает появление скроллбара — список «плавает» поверх интерфейса.
 *
 * Источник списка: если проп users не передан — справочник сотрудников из
 * portalStore (state employeeDirectory: id, fullName, department, position,
 * photoUrl). Явно переданный users всегда важнее справочника.
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import { getActivePinia } from 'pinia'

import { usePortalStore } from '../../stores/portalStore'
import AppIcon from './AppIcon.vue'

const props = defineProps({
  modelValue: { type: Array, default: () => [] },
  /** Список сотрудников; если не передан — берётся из справочника portalStore. */
  users: { type: Array, default: null },
  placeholder: { type: String, default: 'Добавить участника' },
  emptyHint: { type: String, default: 'Никого не выбрано' },
  chipClass: { type: String, default: '' },
  avatarClass: { type: String, default: '' },
})
const emit = defineEmits(['update:modelValue'])

const open = ref(false)
const search = ref('')
const dropdownId = `user-multiselect-${useId()}`
const triggerEl = ref(null)
const dropdownEl = ref(null)
const dropdownPos = ref({ top: 0, left: 0, width: 220 })

/** Имя сотрудника: в справочнике портала — fullName, в произвольных списках — name. */
function userName(user) {
  return user?.fullName || user?.name || user?.login || String(user?.id ?? '')
}

function userInitials(user) {
  return userName(user).trim().charAt(0).toUpperCase() || '?'
}

/** Справочник портала — источник по умолчанию (если users не передан). */
const directory = computed(() => {
  if (props.users) return props.users
  if (!getActivePinia()) return []
  return usePortalStore().employeeDirectory || []
})

function byId(id) {
  return directory.value.find((u) => String(u.id) === String(id))
}

const available = computed(() => {
  const selected = new Set(props.modelValue.map(String))
  const q = search.value.trim().toLowerCase()
  return directory.value
    .filter((u) => !u.is_system)            // скрываем системных пользователей
    .filter((u) => !selected.has(String(u.id)))
    .filter((u) => {
      if (!q) return true
      return [userName(u), u.position, u.department]
        .filter(Boolean)
        .some((part) => String(part).toLowerCase().includes(q))
    })
})

function toggleOpen() {
  if (open.value) {
    open.value = false
    return
  }
  const margin = 8
  const rect = triggerEl.value.getBoundingClientRect()
  const dropdownW = Math.max(rect.width, 240)
  const estimatedH = Math.min(280, 48 + available.value.length * 34)
  let left = rect.left
  left = Math.min(Math.max(margin, left), window.innerWidth - dropdownW - margin)
  let top = rect.bottom + 4
  if (top + estimatedH > window.innerHeight - margin) {
    top = Math.max(margin, rect.top - estimatedH - 4)
  }
  dropdownPos.value = { top, left, width: dropdownW }
  search.value = ''
  open.value = true
  nextTick(() => dropdownEl.value?.querySelector('input')?.focus())
}

function add(userId) {
  emit('update:modelValue', [...props.modelValue, userId])
  search.value = ''
}

function remove(userId) {
  emit('update:modelValue', props.modelValue.filter((id) => String(id) !== String(userId)))
}

// Клик вне списка и вне кнопки-триггера закрывает список. Клик по самой кнопке
// не считается «снаружи» — иначе попап мигает при открытии.
function onDocumentPointerDown(event) {
  if (!open.value) return
  const target = event.target
  if (dropdownEl.value?.contains(target)) return
  if (triggerEl.value?.contains(target)) return
  open.value = false
}

onMounted(() => document.addEventListener('pointerdown', onDocumentPointerDown, true))
onBeforeUnmount(() => document.removeEventListener('pointerdown', onDocumentPointerDown, true))
</script>

<template>
  <div class="user-multiselect">
    <button
      ref="triggerEl"
      type="button"
      class="assignee-trigger"
      :aria-expanded="open"
      :aria-controls="dropdownId"
      @click="toggleOpen"
    >
      <span class="assignee-avatar empty"><AppIcon name="plus" :size="10" /></span>
      <span>{{ placeholder }}</span>
      <span class="chevron"><AppIcon name="chevronDown" :size="10" /></span>
    </button>

    <!-- Место под чипы зарезервировано всегда (min-height), чтобы добавление
         первого участника не сдвигало поля формы вниз скачком. -->
    <div class="selected-tags" :class="{ 'is-empty': !modelValue.length }">
      <template v-if="modelValue.length">
        <span v-for="uid in modelValue" :key="uid" class="member-chip" :class="chipClass">
          <span class="mini-avatar" :class="avatarClass">{{ userInitials(byId(uid)) }}</span>
          {{ userName(byId(uid)) || uid }}
          <button
            type="button"
            class="chip-remove"
            :aria-label="`Убрать ${userName(byId(uid)) || uid}`"
            @click="remove(uid)"
          >
            <AppIcon name="close" :size="10" />
          </button>
        </span>
      </template>
      <span v-else class="selected-tags-placeholder">{{ emptyHint }}</span>
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        :id="dropdownId"
        ref="dropdownEl"
        class="assignee-dropdown card scroll-thin"
        :style="{ top: `${dropdownPos.top}px`, left: `${dropdownPos.left}px`, width: `${dropdownPos.width}px` }"
        @click.stop
      >
        <div class="assignee-search-wrap">
          <input
            v-model="search"
            class="assignee-search-input"
            aria-label="Поиск сотрудников"
            placeholder="Поиск сотрудника..."
            @keyup.escape="open = false"
          />
        </div>
        <template v-if="available.length">
          <button
            v-for="u in available"
            :key="u.id"
            type="button"
            class="assignee-option"
            @click="add(u.id)"
          >
            <span class="assignee-avatar">{{ userInitials(u) }}</span>
            <span class="assignee-option-text">
              {{ userName(u) }}
              <small v-if="u.position">{{ u.position }}</small>
            </span>
          </button>
        </template>
        <div v-else class="assignee-no-results">Сотрудники не найдены</div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.user-multiselect { position: relative; display: flex; flex-direction: column; }
.assignee-trigger {
  display: flex; align-items: center; gap: 7px; width: 100%;
  border: 1px solid var(--color-border); background: var(--color-surface);
  border-radius: var(--radius-md); padding: 6px 10px 6px 5px;
  font-size: 12.5px; cursor: pointer;
}
.assignee-trigger:hover { background: var(--color-bg); }
.assignee-avatar {
  width: 22px; height: 22px; border-radius: 50%; background: var(--color-primary); color: #fff;
  display: flex; align-items: center; justify-content: center;
  font-size: 10.5px; font-weight: 700; flex-shrink: 0;
}
.assignee-avatar.empty { background: var(--color-bg); color: var(--color-text-muted); }
.chevron { color: var(--color-text-muted); display: flex; margin-left: auto; }

/* Зарезервированное место под чипы: блок занимает строку по высоте чипа,
   поэтому раскрытие и схлопывание списка не двигает остальную форму. */
.selected-tags { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-top: 8px; min-height: 26px; }
.selected-tags-placeholder { font-size: 12px; color: var(--color-text-muted); }
.member-chip {
  display: inline-flex; align-items: center; gap: 6px;
  background: var(--color-bg); color: var(--color-text);
  border-radius: 20px; padding: 3px 8px 3px 4px; font-size: 12.5px; font-weight: 500;
}
.mini-avatar {
  display: inline-flex; align-items: center; justify-content: center;
  width: 18px; height: 18px; border-radius: 50%;
  background: var(--color-primary); color: #fff; font-size: 10px; font-weight: 700; flex-shrink: 0;
}
.chip-remove {
  display: inline-flex; align-items: center; justify-content: center;
  width: 16px; height: 16px; border: none; border-radius: 50%;
  background: transparent; color: currentColor; cursor: pointer;
}

.assignee-dropdown {
  position: fixed; z-index: 1000; padding: 6px 0 4px; max-height: 280px; overflow-y: auto;
  box-shadow: var(--shadow-2); background: var(--color-surface);
  border-radius: var(--radius-md); border: 1px solid var(--color-border);
}
.assignee-search-wrap { padding: 4px 8px 6px; }
.assignee-search-input {
  width: 100%; border: 1px solid var(--color-border); border-radius: var(--radius-sm);
  padding: 5px 9px; font-size: 12.5px; outline: none; background: var(--color-bg);
}
.assignee-search-input:focus { border-color: var(--color-primary); background: var(--color-surface); }
.assignee-option {
  display: flex; align-items: center; gap: 8px; width: 100%; text-align: left;
  border: none; background: none; padding: 6px 12px; font-size: 12.5px; cursor: pointer;
}
.assignee-option:hover { background: var(--color-bg); }
.assignee-option-text { display: flex; flex-direction: column; align-items: flex-start; min-width: 0; }
.assignee-option-text small { color: var(--color-text-muted); font-size: 11px; }
.assignee-no-results { padding: 6px 12px; font-size: 12px; color: var(--color-text-muted); }

@media (pointer: coarse) {
  .assignee-trigger { min-height: 48px; }
  .assignee-option { min-height: 48px; }
  .chip-remove { width: 32px; height: 32px; }
}
</style>
