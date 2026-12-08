<script setup>
/** Структура компании: отделы и должности.
 *
 * С v1.8.0 в карточке отдела появились тип уровня (kind), порядок (sortOrder)
 * и признак «первое лицо» (reportsToNone), а руководители отдела выведены
 * отдельным блоком: назначения, «сделать основным» и «снять».
 * Полномочие на всё это — org.manage (проверяется на сервере). */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import ConfirmModal from '../common/ConfirmModal.vue'
import EmptyState from '../common/EmptyState.vue'
import ModalBase from '../common/ModalBase.vue'
import StructureImportPanel from './StructureImportPanel.vue'
import EmployeesTransferPanel from './EmployeesTransferPanel.vue'
import StructureTransferPanel from './StructureTransferPanel.vue'
import { repo } from '../../repositories'
import { usePortalStore } from '../../stores/portalStore'
import { useToastStore } from '../../stores/toastStore'

const portal = usePortalStore()
const toast = useToastStore()

const tab = ref('departments')
const deptModal = ref(false)
const deptForm = ref({ id: null, name: '', description: '', parentId: null, kind: 'department', sortOrder: 100, reportsToNone: false })
const deleteTarget = ref(null)
const newPosition = ref('')

/** Назначения руководителей выбранного отдела. */
const deptLeads = ref([])
const leadsLoading = ref(false)
/** Форма назначения: сотрудник и признак основного. */
const leadForm = ref({ employeeId: null, isPrimary: false })

/** Снимок структуры — источник типа уровня, порядка и признака «первое лицо». */
const structureNodes = ref(new Map())

onMounted(async () => {
  await Promise.all([portal.fetchDirectories(), portal.fetchEmployeeDirectory()])
  await loadStructureMeta()
})

/**
 * Загрузить снимок структуры: значения kind/sortOrder/reportsToNone отдела
 * могут не приходить в справочнике, а в дереве структуры они есть.
 */
async function loadStructureMeta() {
  try {
    const data = await repo.structure()
    const map = new Map()
    const walk = (nodes) => {
      for (const node of nodes || []) {
        map.set(node.id, node)
        walk(node.children)
      }
    }
    walk(data.items)
    structureNodes.value = map
  } catch {
    /* без снимка значения останутся теми, что пришли в справочнике */
  }
}

const parentCandidates = computed(() =>
  portal.directories.departments.filter((d) => d.id !== deptForm.value.id))

/** Кандидаты в назначение руководителя: сотрудники, ещё не назначенные в отдел. */
const leadCandidates = computed(() => {
  const assigned = new Set(deptLeads.value.map((l) => l.employeeId))
  return portal.employeeDirectory.filter((e) => !assigned.has(e.id))
})

/** Тип уровня отдела — из справочника, иначе из снимка структуры. */
function deptKind(d) {
  const fromDir = d?.kind
  if (fromDir) return fromDir
  return structureNodes.value.get(d?.id)?.kind || 'department'
}

function deptSortOrder(d) {
  const fromDir = d?.sortOrder
  if (fromDir != null) return fromDir
  return structureNodes.value.get(d?.id)?.sortOrder ?? 100
}

function deptReportsToNone(d) {
  if (d?.reportsToNone != null) return !!d.reportsToNone
  return !!structureNodes.value.get(d?.id)?.reportsToNone
}

function openDept(d = null) {
  deptForm.value = d
    ? {
      id: d.id,
      name: d.name || '',
      description: d.description || '',
      parentId: d.parentId ?? null,
      kind: deptKind(d),
      sortOrder: deptSortOrder(d),
      reportsToNone: deptReportsToNone(d),
    }
    : { id: null, name: '', description: '', parentId: null, kind: 'department', sortOrder: 100, reportsToNone: false }
  deptModal.value = true
  leadForm.value = { employeeId: null, isPrimary: false }
  loadDeptLeads(d?.id)
}

/**
 * Текст ошибки: при 409 (конфликт) показываем сообщение сервера —
 * иначе непонятно, что именно не так (дубликат имени, цикл, глубина).
 */
function errorMessage(e, fallback) {
  if (e?.status === 409) return e.payload?.message || e.message || fallback
  return e.payload?.message || fallback
}

async function saveDept() {
  const rawOrder = deptForm.value.sortOrder
  const payload = {
    name: deptForm.value.name,
    description: deptForm.value.description,
    parentId: deptForm.value.parentId,
    kind: deptForm.value.kind,
    // Порядок — целое число; пустое поле означает значение по умолчанию.
    sortOrder: rawOrder === '' || rawOrder == null || !Number.isFinite(Number(rawOrder)) ? 100 : Number(rawOrder),
    reportsToNone: deptForm.value.reportsToNone,
  }
  try {
    if (deptForm.value.id) await repo.updateDepartment(deptForm.value.id, payload)
    else await repo.createDepartment(payload)
    deptModal.value = false
    await portal.fetchDirectories()
    await loadStructureMeta()
    toast.push('Отдел сохранён')
  } catch (e) {
    toast.push(errorMessage(e, 'Не удалось сохранить'), 'error')
  }
}

/** Назначения руководителей отдела. */
async function loadDeptLeads(deptId) {
  if (!deptId) {
    deptLeads.value = []
    return
  }
  leadsLoading.value = true
  try {
    const data = await repo.departmentLeads(deptId)
    deptLeads.value = data.items || []
  } catch (e) {
    deptLeads.value = []
    toast.push(errorMessage(e, 'Не удалось загрузить руководителей'), 'error')
  } finally {
    leadsLoading.value = false
  }
}

/** Назначить руководителя отдела. */
async function assignLead() {
  const employeeId = leadForm.value.employeeId
  if (!employeeId) {
    toast.push('Выберите сотрудника', 'error')
    return
  }
  try {
    await repo.assignDepartmentLead(deptForm.value.id, {
      employeeId,
      isPrimary: !!leadForm.value.isPrimary,
    })
    leadForm.value = { employeeId: null, isPrimary: false }
    await loadDeptLeads(deptForm.value.id)
    toast.push('Руководитель назначен')
  } catch (e) {
    toast.push(errorMessage(e, 'Не удалось назначить'), 'error')
  }
}

/**
 * Сделать назначение основным.
 *
 * По контракту повторное назначение того же сотрудника сервер отклоняет
 * (409), поэтому основного приходится переназначать: снять старое
 * назначение и назначить заново уже с признаком «основной» (сервер при
 * этом снимает признак с остальных назначений отдела). Сначала пробуем
 * прямое назначение — если сервер всё же умеет менять признак на месте,
 * лишних запросов не будет.
 */
async function makePrimary(lead) {
  const deptId = deptForm.value.id
  const payload = { employeeId: lead.employeeId, isPrimary: true }
  try {
    await repo.assignDepartmentLead(deptId, payload)
  } catch (e) {
    if (e?.status !== 409) {
      toast.push(errorMessage(e, 'Не удалось сделать основным'), 'error')
      return
    }
    try {
      await repo.removeDepartmentLead(deptId, lead.employeeId)
      await repo.assignDepartmentLead(deptId, payload)
    } catch (e2) {
      toast.push(errorMessage(e2, 'Не удалось сделать основным'), 'error')
      return
    }
  }
  await loadDeptLeads(deptId)
  toast.push('Основной руководитель обновлён')
}

/** Снять назначение руководителя. */
async function removeLead(lead) {
  try {
    await repo.removeDepartmentLead(deptForm.value.id, lead.employeeId)
    await loadDeptLeads(deptForm.value.id)
    toast.push('Назначение снято')
  } catch (e) {
    toast.push(errorMessage(e, 'Не удалось снять назначение'), 'error')
  }
}

async function addPosition() {
  const name = newPosition.value.trim()
  if (!name) return
  try {
    await repo.createPosition({ name })
    newPosition.value = ''
    await portal.fetchDirectories()
    toast.push('Должность добавлена')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось добавить', 'error')
  }
}

async function confirmDelete() {
  const t = deleteTarget.value
  deleteTarget.value = null
  try {
    if (t.kind === 'dept') await repo.deleteDepartment(t.id)
    else await repo.deletePosition(t.id)
    await portal.fetchDirectories()
    await loadStructureMeta()
    toast.push('Удалено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}

/** Импорт структуры применён: справочник и снимок структуры устарели. */
async function onImported() {
  await portal.fetchDirectories()
  await loadStructureMeta()
}
</script>

<template>
  <div class="toolbar">
    <div class="view-toggle">
      <button :class="{ active: tab === 'departments' }" type="button" @click="tab = 'departments'">
        <AppIcon name="building" :size="14" /> Отделы
      </button>
      <button :class="{ active: tab === 'positions' }" type="button" @click="tab = 'positions'">
        <AppIcon name="briefcase" :size="14" /> Должности
      </button>
      <button :class="{ active: tab === 'import' }" type="button" @click="tab = 'import'">
        <AppIcon name="upload" :size="14" /> Импорт CSV
      </button>
      <button :class="{ active: tab === 'transfer' }" type="button" @click="tab = 'transfer'">
        <AppIcon name="download" :size="14" /> Перенос
      </button>
      <button :class="{ active: tab === 'employees' }" type="button" @click="tab = 'employees'">
        <AppIcon name="users" :size="14" /> Перенос сотрудников
      </button>
    </div>
    <button v-if="tab === 'departments'" class="btn btn-primary" style="margin-left: auto" type="button" @click="openDept()">
      <AppIcon name="plus" :size="14" /> Новый отдел
    </button>
  </div>

  <div v-if="tab === 'departments'" class="card" style="overflow-x: auto">
    <EmptyState v-if="!portal.directories.departments.length" icon="building" title="Отделов нет" />
    <table v-else class="grid">
      <thead>
        <tr><th>Отдел</th><th>Тип</th><th>Описание</th><th style="width: 110px"></th></tr>
      </thead>
      <tbody>
        <tr v-for="d in portal.directories.departments" :key="d.id">
          <td style="font-weight: 600">{{ d.name }}</td>
          <td><span class="tag">{{ deptKind(d) }}</span></td>
          <td class="muted">{{ d.description || '—' }}</td>
          <td style="white-space: nowrap; text-align: right">
            <button class="btn btn-sm" type="button" @click="openDept(d)"><AppIcon name="edit" :size="13" /></button>
            <button class="btn btn-sm btn-danger" type="button" @click="deleteTarget = { kind: 'dept', id: d.id, name: d.name }">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <div v-else-if="tab === 'positions'" class="card card-pad" style="max-width: 640px">
    <div class="toolbar" style="margin-bottom: 10px">
      <input v-model="newPosition" class="input" style="flex: 1" type="text" placeholder="Название должности…" @keydown.enter="addPosition">
      <button class="btn" type="button" @click="addPosition"><AppIcon name="plus" :size="14" /> Добавить</button>
    </div>
    <div class="chips" style="gap: 6px">
      <span v-for="p in portal.directories.positions" :key="p.id" class="chip">
        {{ p.name }}
        <button type="button" :aria-label="`Удалить ${p.name}`" @click="deleteTarget = { kind: 'pos', id: p.id, name: p.name }">
          <AppIcon name="close" :size="11" />
        </button>
      </span>
    </div>
    <EmptyState v-if="!portal.directories.positions.length" icon="briefcase" title="Должностей нет" />
  </div>

  <StructureImportPanel v-else-if="tab === 'import'" @applied="onImported" />

  <StructureTransferPanel v-else-if="tab === 'transfer'" @applied="onImported" />

  <EmployeesTransferPanel v-else-if="tab === 'employees'" @applied="onImported" />

  <ModalBase v-if="deptModal" :title="deptForm.id ? 'Редактирование отдела' : 'Новый отдел'" @close="deptModal = false">
    <form @submit.prevent="saveDept">
      <div class="field">
        <label for="d-name">Название</label>
        <input id="d-name" v-model="deptForm.name" class="input" type="text" maxlength="160" autofocus>
      </div>
      <div class="field">
        <label for="d-kind">Тип уровня</label>
        <input id="d-kind" v-model="deptForm.kind" class="input" type="text" maxlength="32" placeholder="department">
        <span class="muted" style="font-size: 11px">Свободная строка до 32 символов: «служба», «отдел», «управление»…</span>
      </div>
      <div class="field">
        <label for="d-order">Порядок</label>
        <input id="d-order" v-model.number="deptForm.sortOrder" class="input" type="number" step="1">
        <span class="muted" style="font-size: 11px">Чем меньше значение, тем выше отдел в списке</span>
      </div>
      <div class="field">
        <label for="d-parent">Входит в (уровень выше)</label>
        <select id="d-parent" v-model="deptForm.parentId" class="input">
          <option :value="null">— верхний уровень —</option>
          <option v-for="d in parentCandidates" :key="d.id" :value="d.id">{{ d.name }}</option>
        </select>
      </div>
      <div class="field">
        <label for="d-desc">Описание</label>
        <input id="d-desc" v-model="deptForm.description" class="input" type="text">
      </div>
      <div class="field">
        <label class="checkbox-row">
          <input v-model="deptForm.reportsToNone" type="checkbox">
          Первое лицо — руководитель никому не подчиняется
        </label>
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="deptModal = false">Отмена</button>
        <button class="btn btn-primary" type="submit">Сохранить</button>
      </div>
    </form>

    <!-- Руководители отдела: только у существующего отдела -->
    <div v-if="deptForm.id" class="dept-leads">
      <h4 class="dept-leads-title">Руководители отдела</h4>
      <div v-if="leadsLoading" class="muted" style="font-size: 12px">Загрузка…</div>
      <div v-else-if="!deptLeads.length" class="muted" style="font-size: 12px">Руководитель не назначен</div>
      <ul v-else class="dept-leads-list">
        <li v-for="lead in deptLeads" :key="lead.id" class="dept-leads-item">
          <div style="min-width: 0; flex: 1">
            <div style="font-weight: 600; font-size: 13px">{{ lead.fullName }}</div>
            <div class="muted" style="font-size: 12px">
              {{ lead.position || '—' }}
              <span v-if="lead.isPrimary" class="tag" style="margin-left: 4px">основной</span>
            </div>
          </div>
          <button
            v-if="!lead.isPrimary"
            class="btn btn-sm"
            type="button"
            @click="makePrimary(lead)"
          >
            Сделать основным
          </button>
          <button class="btn btn-sm btn-danger" type="button" @click="removeLead(lead)">
            <AppIcon name="trash" :size="13" /> Снять
          </button>
        </li>
      </ul>

      <form class="dept-leads-form" @submit.prevent="assignLead">
        <div class="field" style="margin-bottom: 8px">
          <label for="l-employee">Назначить руководителя</label>
          <select id="l-employee" v-model="leadForm.employeeId" class="input">
            <option :value="null">— выберите сотрудника —</option>
            <option v-for="e in leadCandidates" :key="e.id" :value="e.id">
              {{ e.fullName }}{{ e.position ? ` · ${e.position}` : '' }}{{ e.department ? ` · ${e.department}` : '' }}
            </option>
          </select>
        </div>
        <label class="checkbox-row" style="margin-bottom: 8px">
          <input v-model="leadForm.isPrimary" type="checkbox">
          Основной руководитель
        </label>
        <button class="btn btn-primary" type="submit">Назначить</button>
      </form>
    </div>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить?"
    :message="deleteTarget.kind === 'dept' ? `Отдел «${deleteTarget.name}» будет удалён (если в нём нет сотрудников).` : `Должность «${deleteTarget.name}» будет удалена (если не занята).`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>

<style scoped>
/* блок руководителей отдела — под формой отдела, отдельной полосой */
.dept-leads {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--color-border);
}
.dept-leads-title {
  margin: 0 0 8px;
  font-size: 13px;
}
.dept-leads-list {
  list-style: none;
  margin: 0 0 12px;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.dept-leads-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
}
.dept-leads-form { margin-top: 4px; }
.checkbox-row {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--color-text);
}
</style>
