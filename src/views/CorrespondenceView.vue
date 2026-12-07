<script setup>
/** Журнал корреспонденции: входящая/исходящая, регистрация, поиск.
 * Сортировка и постраничная выдача — на сервере. */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import AppIcon from '../components/common/AppIcon.vue'
import ContextMenu from '../components/common/ContextMenu.vue'
import CorrespondenceEditModal from '../components/correspondence/CorrespondenceEditModal.vue'
import CounterpartyPicker from '../components/common/CounterpartyPicker.vue'
import IdentifierChip from '../components/common/IdentifierChip.vue'
import FilePreviewModal from '../components/common/FilePreviewModal.vue'
import SortTh from '../components/common/SortTh.vue'
import TablePagination from '../components/common/TablePagination.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'
import { useRegistryTable } from '../composables/useRegistryTable'
import { formatDate as fmtDate } from '../utils/formatters'

const route = useRoute()
const auth = useAuthStore()
const toast = useToastStore()

// Глобальный поиск ведёт в раздел с предзаполненным фильтром (?q=&direction=)
const direction = ref(route.query.direction === 'outgoing' ? 'outgoing' : 'incoming')
const q = ref(typeof route.query.q === 'string' ? route.query.q : '')
const regOpen = ref(false)
const detail = ref(null)
const deleteTarget = ref(null)
const editTarget = ref(null)
const menu = ref(null)   // контекстное меню строки: {x, y, record}
const saving = ref(false)
const form = ref({})

// Журнал: сортировка и постраничная выдача выполняются на сервере
const table = useRegistryTable({
  fetcher: (state) => repo.correspondence({
    direction: direction.value,
    q: q.value || undefined,
    ...state,
  }),
  sortKey: 'regDate',
  sortDir: 'desc',
  buildParams: (state) => state,
})

const records = computed(() => table.items)

watch(() => route.query.q, (value) => {
  if (typeof value === 'string') {
    q.value = value
    table.page = 1
    table.load()
  }
})

watch(direction, () => {
  table.page = 1
  table.load()
})
watch(q, () => {
  table.page = 1
  table.load()
})

// Вложения записи: сканы писем — загрузка (correspondence.manage), просмотр всем
const attachmentPreview = ref(null) // { fileName, mimeType, contentUrl }
const uploading = ref(false)

const PREVIEW_IMAGE = ['image/png', 'image/jpeg', 'image/gif', 'image/webp']

const OFFICE_EXT = ['doc', 'docx', 'rtf', 'odt', 'xls', 'xlsx', 'ods', 'ppt', 'pptx', 'odp', 'txt']
const fileExt = (name) => (name || '').split('.').pop().toLowerCase()

function canPreviewFile(a) {
  return a.mimeType === 'application/pdf' || PREVIEW_IMAGE.includes(a.mimeType)
    || OFFICE_EXT.includes(fileExt(a.fileName))
}

async function uploadAttachment(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (!file) return
  uploading.value = true
  try {
    const { http } = await import('../repositories/http/apiClient')
    const fd = new FormData()
    fd.append('file', file)
    await http.postForm(`/correspondence/${detail.value.id}/attachments`, fd)
    await table.reload()
    const fresh = records.value.find((r) => r.id === detail.value.id)
    if (fresh) detail.value = fresh
    toast.push('Вложение загружено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось загрузить вложение', 'error')
  } finally {
    uploading.value = false
  }
}

async function removeAttachment(a) {
  try {
    await repo.deleteCorrespondenceAttachment(a.id)
    await table.reload()
    const fresh = records.value.find((r) => r.id === detail.value.id)
    if (fresh) detail.value = fresh
    toast.push('Вложение удалено')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить вложение', 'error')
  }
}

/**
 * Контекстное меню строки: правая кнопка мыши (на телефоне — долгое нажатие).
 * Пункты зависят от прав: редактирование и удаление — только администратору.
 */
function openMenu(event, record) {
  event.preventDefault()
  menu.value = { x: event.clientX, y: event.clientY, record }
}

const menuItems = computed(() => {
  const canManage = auth.can('correspondence.manage')
  return [
    { id: 'open', label: 'Открыть карточку', icon: 'search' },
    ...(canManage ? [{ id: 'edit', label: 'Изменить', icon: 'edit' }] : []),
    ...(canManage ? [{ id: 'delete', label: 'Удалить', icon: 'trash', danger: true }] : []),
  ]
})

function onMenuSelect(id) {
  const record = menu.value?.record
  menu.value = null
  if (!record) return
  if (id === 'open') detail.value = record
  else if (id === 'edit') editTarget.value = record
  else if (id === 'delete') deleteTarget.value = record
}

onMounted(() => table.load())

async function openRegister() {
  form.value = {
    direction: direction.value,
    regNumber: '',
    regDate: new Date().toISOString().slice(0, 10),
    correspondent: '',
    counterpartyId: null,
    counterpartyPerson: '',
    subject: '',
    docNumber: '',
    docDate: '',
    deliveryMethod: 'электронно',
    responsible: '',
    executor: '',
    phone: '',
  }
  regOpen.value = true
  try {
    const data = await repo.nextCorrespondenceNumber(direction.value)
    form.value.regNumber = data.nextNumber
  } catch { /* номер вручную */ }
}

async function save() {
  saving.value = true
  try {
    await repo.createCorrespondence(form.value)
    regOpen.value = false
    await table.reload()
    toast.push('Письмо зарегистрировано')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось зарегистрировать', 'error')
  } finally {
    saving.value = false
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deleteCorrespondence(id)
    await table.reload()
    toast.push('Запись удалена')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Корреспонденция</h2>
      <div class="view-subtitle">Журнал регистрации писем: {{ table.total }} записей</div>
    </div>
    <div style="display: flex; gap: 8px">
      <a class="btn" :href="`/api/correspondence/export?direction=${direction}`" download style="text-decoration: none">
        <AppIcon name="download" :size="14" /> CSV
      </a>
      <button v-if="auth.can('correspondence.manage')" class="btn btn-primary" type="button" @click="openRegister">
        <AppIcon name="plus" :size="14" /> Зарегистрировать
      </button>
    </div>
  </div>

  <div class="toolbar">
    <div class="view-toggle">
      <button :class="{ active: direction === 'incoming' }" type="button" @click="direction = 'incoming'">
        <AppIcon name="download" :size="14" /> Входящая
      </button>
      <button :class="{ active: direction === 'outgoing' }" type="button" @click="direction = 'outgoing'">
        <AppIcon name="send" :size="14" /> Исходящая
      </button>
    </div>
    <div style="position: relative">
      <AppIcon name="search" :size="14" style="position: absolute; left: 10px; top: 9px; color: var(--color-text-muted); pointer-events: none" />
      <input v-model="q" class="input" style="min-width: 260px; padding-left: 30px" type="search" placeholder="Корреспондент, тема, №…">
    </div>
  </div>

  <div class="card" style="padding: 0; overflow-x: auto">
    <EmptyState v-if="table.isEmpty" icon="send" title="Записей нет" hint="Зарегистрируйте письмо или измените фильтр" />
    <table v-else class="grid">
      <thead>
        <tr>
          <SortTh label="Рег. №" :active="table.sortBy === 'regNumber'" :dir="table.sortDir" @sort="table.toggleSort('regNumber')" />
          <SortTh label="Дата" :active="table.sortBy === 'regDate'" :dir="table.sortDir" @sort="table.toggleSort('regDate')" />
          <SortTh label="Корреспондент" :active="table.sortBy === 'correspondent'" :dir="table.sortDir" @sort="table.toggleSort('correspondent')" />
          <SortTh label="Тема / содержание" :active="table.sortBy === 'subject'" :dir="table.sortDir" @sort="table.toggleSort('subject')" />
          <SortTh label="Исполнитель" :active="table.sortBy === 'executor'" :dir="table.sortDir" @sort="table.toggleSort('executor')" />
          <th style="width: 44px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="r in records" :key="r.id" class="row-click" @click="detail = r" @contextmenu="openMenu($event, r)">
          <td style="font-weight: 600; white-space: nowrap">{{ r.regNumber }}</td>
          <td class="muted" style="white-space: nowrap">{{ fmtDate(r.regDate) }}</td>
          <td>
            <div style="font-weight: 600">{{ r.correspondent }}</div>
            <div v-if="r.counterpartyPerson" class="muted" style="font-size: 12px">{{ r.counterpartyPerson }}</div>
          </td>
          <td style="max-width: 380px">
            <div style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap">{{ r.subject || '—' }}</div>
            <div v-if="r.docNumber" class="muted" style="font-size: 12px">исх. {{ r.docNumber }}<template v-if="r.docDate"> от {{ fmtDate(r.docDate) }}</template></div>
          </td>
          <td class="muted">{{ r.executor || '—' }}</td>
          <td>
            <button v-if="auth.can('correspondence.manage')" class="btn btn-sm" type="button" title="Изменить" @click.stop="editTarget = r">
              <AppIcon name="edit" :size="13" />
            </button>
            <button v-if="auth.can('correspondence.manage')" class="btn btn-sm btn-danger" type="button" title="Удалить" @click.stop="deleteTarget = r">
              <AppIcon name="trash" :size="13" />
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <TablePagination
    :total="table.total"
    :page="table.page"
    :pages="table.pages"
    :from="table.from"
    :to="table.to"
    :per-page="table.perPage"
    :loading="table.loading"
    label="Записей"
    @page="table.setPage"
    @per-page="table.setPerPage"
  />

  <ModalBase v-if="detail" :title="`Запись № ${detail.regNumber}`" wide @close="detail = null">
    <div class="info-grid">
      <div class="info-item">
        <AppIcon class="info-icon" name="calendar" :size="16" />
        <div><div class="info-label">Дата регистрации</div><div class="info-value">{{ fmtDate(detail.regDate) }}</div></div>
      </div>
      <div class="info-item">
        <AppIcon class="info-icon" name="clipboard" :size="16" />
        <div><div class="info-label">Идентификатор записи</div><div class="info-value">
          <IdentifierChip :id="String(detail.id)" label="Запись" />
        </div></div>
      </div>
      <div class="info-item">
        <AppIcon class="info-icon" name="building" :size="16" />
        <div>
          <div class="info-label">{{ detail.direction === 'incoming' ? 'От кого' : 'Кому' }}</div>
          <div class="info-value">{{ detail.correspondent }}</div>
          <router-link
            v-if="detail.counterpartyId"
            :to="{ name: 'counterparties', query: { q: detail.correspondent } }"
            style="display: inline-flex; align-items: center; gap: 4px; margin-top: 2px; font-size: 12px"
          >
            <AppIcon name="link" :size="12" /> Открыть в справочнике контрагентов
          </router-link>
        </div>
      </div>
      <div v-if="detail.counterpartyPerson" class="info-item">
        <AppIcon class="info-icon" name="user" :size="16" />
        <div><div class="info-label">{{ detail.direction === 'incoming' ? 'Автор письма' : 'Получатель' }}</div><div class="info-value">{{ detail.counterpartyPerson }}</div></div>
      </div>
      <div v-if="detail.docNumber" class="info-item">
        <AppIcon class="info-icon" name="file" :size="16" />
        <div><div class="info-label">Исх. №</div><div class="info-value">{{ detail.docNumber }}<template v-if="detail.docDate"> от {{ fmtDate(detail.docDate) }}</template></div></div>
      </div>
      <div v-if="detail.deliveryMethod" class="info-item">
        <AppIcon class="info-icon" name="send" :size="16" />
        <div><div class="info-label">Способ</div><div class="info-value">{{ detail.deliveryMethod }}</div></div>
      </div>
      <div v-if="detail.responsible" class="info-item">
        <AppIcon class="info-icon" name="users" :size="16" />
        <div><div class="info-label">Ответственный</div><div class="info-value">{{ detail.responsible }}</div></div>
      </div>
      <div v-if="detail.executor" class="info-item">
        <AppIcon class="info-icon" name="user" :size="16" />
        <div><div class="info-label">Исполнитель</div><div class="info-value">{{ detail.executor }}</div></div>
      </div>
      <div v-if="detail.phone" class="info-item">
        <AppIcon class="info-icon" name="phone" :size="16" />
        <div><div class="info-label">Телефон</div><div class="info-value">{{ detail.phone }}</div></div>
      </div>
    </div>
    <div v-if="detail.subject" style="margin-top: 14px">
      <div class="info-label" style="font-size: 11px; color: var(--color-text-muted); text-transform: uppercase">Тема / содержание</div>
      <p style="margin: 6px 0 0; font-size: 13.5px; line-height: 1.55">{{ detail.subject }}</p>
    </div>

    <div style="margin-top: 16px">
      <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px">
        <div class="info-label" style="font-size: 11px; color: var(--color-text-muted); text-transform: uppercase">Вложения (сканы)</div>
        <label v-if="auth.can('correspondence.manage')" class="btn btn-sm" style="cursor: pointer">
          <AppIcon name="download" :size="12" style="transform: rotate(180deg)" />
          {{ uploading ? 'Загрузка…' : 'Прикрепить скан' }}
          <input type="file" style="display: none" @change="uploadAttachment">
        </label>
      </div>
      <div v-if="detail.attachments?.length" class="card" style="padding: 4px 8px">
        <div v-for="a in detail.attachments" :key="a.id" style="display: flex; align-items: center; gap: 8px; padding: 6px 4px">
          <AppIcon name="file" :size="14" style="color: var(--color-primary)" />
          <span style="flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px">{{ a.fileName }}</span>
          <span class="muted" style="font-size: 12px">{{ Math.max(1, Math.round(a.size / 1024)) }} КБ</span>
          <button v-if="canPreviewFile(a)" class="btn btn-sm btn-ghost" type="button" title="Открыть" @click="attachmentPreview = a">Открыть</button>
          <a class="btn btn-sm btn-ghost" :href="a.contentUrl" :download="a.fileName" title="Скачать"><AppIcon name="download" :size="12" /></a>
          <button v-if="auth.can('correspondence.manage')" class="btn btn-sm btn-ghost" type="button" title="Удалить вложение" @click="removeAttachment(a)"><AppIcon name="trash" :size="12" /></button>
        </div>
      </div>
      <div v-else class="muted" style="font-size: 12.5px">Сканы не прикреплены</div>
    </div>
  </ModalBase>

  <FilePreviewModal v-if="attachmentPreview" :file="attachmentPreview" @close="attachmentPreview = null" />

  <ContextMenu
    v-if="menu"
    :x="menu.x"
    :y="menu.y"
    :items="menuItems"
    label="Действия с записью"
    @select="onMenuSelect"
    @close="menu = null"
  />

  <CorrespondenceEditModal
    v-if="editTarget"
    :record="editTarget"
    @close="editTarget = null"
    @saved="table.reload()"
  />

  <ModalBase v-if="regOpen" title="Регистрация письма" wide @close="regOpen = false">
    <form @submit.prevent="save">
      <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 0 14px">
        <div class="field">
          <label>Направление</label>
          <select v-model="form.direction" class="select">
            <option value="incoming">Входящее</option>
            <option value="outgoing">Исходящее</option>
          </select>
        </div>
        <div class="field">
          <label>Рег. №</label>
          <input v-model="form.regNumber" class="input" type="text" required>
        </div>
        <div class="field">
          <label>Дата регистрации</label>
          <input v-model="form.regDate" class="input" type="date" required>
        </div>
        <div class="field">
          <label for="reg-correspondent">Корреспондент (организация)</label>
          <CounterpartyPicker
            input-id="reg-correspondent"
            v-model="form.correspondent"
            v-model:counterparty-id="form.counterpartyId"
            required
          />
        </div>
        <div class="field">
          <label>{{ form.direction === 'incoming' ? 'Автор письма' : 'Получатель' }}</label>
          <input v-model="form.counterpartyPerson" class="input" type="text">
        </div>
        <div class="field">
          <label>Исх. №</label>
          <input v-model="form.docNumber" class="input" type="text">
        </div>
        <div class="field">
          <label>Дата документа</label>
          <input v-model="form.docDate" class="input" type="date">
        </div>
        <div class="field">
          <label>Способ</label>
          <select v-model="form.deliveryMethod" class="select">
            <option>электронно</option>
            <option>почта</option>
            <option>курьер</option>
            <option>лично</option>
          </select>
        </div>
        <div class="field">
          <label>Ответственный</label>
          <input v-model="form.responsible" class="input" type="text">
        </div>
        <div class="field">
          <label>Исполнитель</label>
          <input v-model="form.executor" class="input" type="text">
        </div>
        <div class="field">
          <label>Телефон</label>
          <input v-model="form.phone" class="input" type="text">
        </div>
      </div>
      <div class="field">
        <label>Тема / содержание</label>
        <textarea v-model="form.subject" class="input" rows="3" style="resize: vertical" />
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="regOpen = false">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Регистрация…' : 'Зарегистрировать' }}</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить запись?"
    :message="`Запись № ${deleteTarget.regNumber} (${deleteTarget.correspondent}) будет удалена.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
