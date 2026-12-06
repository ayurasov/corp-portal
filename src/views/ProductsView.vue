<script setup>
/** Реестр продуктов линейки: карточки-ссылки, редактирование (integrations.manage). */
import { computed, onMounted, ref } from 'vue'

import AppIcon from '../components/common/AppIcon.vue'
import ConfirmModal from '../components/common/ConfirmModal.vue'
import EmptyState from '../components/common/EmptyState.vue'
import ModalBase from '../components/common/ModalBase.vue'
import { repo } from '../repositories'
import { useAuthStore } from '../stores/authStore'
import { useToastStore } from '../stores/toastStore'

const auth = useAuthStore()
const toast = useToastStore()

const products = ref([])
const editOpen = ref(false)
const deleteTarget = ref(null)
const form = ref({})
const saving = ref(false)
const navigating = ref(0)

async function load() {
  const data = await repo.products()
  products.value = data.items
}

const sections = computed(() => [
  { kind: 'product', title: 'Продукты линейки', items: products.value.filter((p) => p.kind !== 'repository') },
  { kind: 'repository', title: 'Репозитории и сервисы', items: products.value.filter((p) => p.kind === 'repository') },
])
onMounted(load)

/** Переход в продукт: для ssoEnabled получаем одноразовый токен и добавляем в URL. */
async function productHref(p, event) {
  if (!p.ssoEnabled || !p.url) return true
  event.preventDefault()
  navigating.value = p.id
  try {
    const { http } = await import('../repositories/http/apiClient')
    const data = await http.get('/auth/sso-token')
    const sep = p.url.includes('?') ? '&' : '?'
    window.open(`${p.url}${sep}cp_sso=${encodeURIComponent(data.token)}`, '_blank', 'noopener')
  } catch {
    window.open(p.url, '_blank', 'noopener')
  } finally {
    navigating.value = 0
  }
  return false
}

function openCreate() {
  form.value = { id: null, name: '', url: '', description: '', icon: 'link', kind: 'product', showOnHome: true, ssoEnabled: false, sortOrder: 100 }
  editOpen.value = true
}
function openEdit(p) {
  form.value = { ...p }
  editOpen.value = true
}

async function save() {
  saving.value = true
  try {
    if (form.value.id) await repo.updateProduct(form.value.id, form.value)
    else await repo.createProduct(form.value)
    editOpen.value = false
    await load()
    toast.push('Продукт сохранён')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось сохранить', 'error')
  } finally {
    saving.value = false
  }
}

async function confirmDelete() {
  const id = deleteTarget.value.id
  deleteTarget.value = null
  try {
    await repo.deleteProduct(id)
    await load()
    toast.push('Продукт удалён')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось удалить', 'error')
  }
}
</script>

<template>
  <div class="view-header">
    <div>
      <h2>Продукты</h2>
      <div class="view-subtitle">Линейка продуктов и стенды</div>
    </div>
    <button v-if="auth.can('integrations.manage')" class="btn btn-primary" type="button" @click="openCreate">
      <AppIcon name="plus" :size="14" /> Добавить
    </button>
  </div>

  <EmptyState v-if="!products.length" icon="layers" title="Реестр продуктов пуст" />

  <template v-for="section in sections" :key="section.kind">
    <div class="group-title">{{ section.title }} <span class="tag">{{ section.items.length }}</span></div>
    <div class="cards">
    <div v-for="p in section.items" :key="p.id" class="card card-pad" style="display: flex; gap: 13px">
      <div class="avatar" style="background: var(--color-primary); width: 44px; height: 44px">
        <AppIcon :name="p.icon || 'link'" :size="20" />
      </div>
      <div style="min-width: 0; flex: 1">
        <a v-if="p.url" :href="p.url" target="_blank" rel="noopener" style="font-weight: 600; color: var(--color-text); text-decoration: none" @click="productHref(p, $event)">
          {{ p.name }}
          <AppIcon :name="p.ssoEnabled ? 'link' : 'external'" :size="11" style="color: var(--color-primary)" />
          <span v-if="p.ssoEnabled" class="tag" style="margin-left: 4px">SSO</span>
        </a>
        <div v-else style="font-weight: 600">{{ p.name }}</div>
        <div class="muted" style="font-size: 12.5px; margin-top: 3px">{{ p.description }}</div>
        <div v-if="auth.can('integrations.manage')" style="margin-top: 8px; display: flex; gap: 6px">
          <button class="btn btn-sm" type="button" @click="openEdit(p)"><AppIcon name="edit" :size="12" /> Изменить</button>
          <button class="btn btn-sm btn-danger" type="button" @click="deleteTarget = p"><AppIcon name="trash" :size="12" /></button>
        </div>
      </div>
    </div>
    </div>
  </template>

  <ModalBase v-if="editOpen" :title="form.id ? 'Редактирование продукта' : 'Новый продукт'" @close="editOpen = false">
    <form @submit.prevent="save">
      <div class="field">
        <label for="p-name">Название</label>
        <input id="p-name" v-model="form.name" class="input" type="text" maxlength="120" autofocus>
      </div>
      <div class="field">
        <label for="p-url">URL стенда</label>
        <input id="p-url" v-model="form.url" class="input" type="url" placeholder="http://…">
      </div>
      <div class="field">
        <label for="p-desc">Описание</label>
        <input id="p-desc" v-model="form.description" class="input" type="text" maxlength="300">
      </div>
      <label style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 6px">
        <input v-model="form.showOnHome" type="checkbox"> Показывать на главной
      </label>
      <label style="display: flex; gap: 8px; align-items: center; font-size: 13px; margin-bottom: 6px">
        <input v-model="form.ssoEnabled" type="checkbox"> Единый вход (SSO-токен в URL)
      </label>
      <div class="field">
        <label for="p-kind">Вид</label>
        <select id="p-kind" v-model="form.kind" class="input">
          <option value="product">Продукт линейки</option>
          <option value="repository">Репозиторий / сервис</option>
        </select>
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="editOpen = false">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Сохранение…' : 'Сохранить' }}</button>
      </div>
    </form>
  </ModalBase>

  <ConfirmModal
    v-if="deleteTarget"
    title="Удалить продукт?"
    :message="`«${deleteTarget.name}» будет удалён из реестра.`"
    confirm-text="Удалить"
    danger
    @confirm="confirmDelete"
    @cancel="deleteTarget = null"
  />
</template>
