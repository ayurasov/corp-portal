<script setup>
/** Интеграционные ключи продуктовой линейки (ADR-0058). */
import { onMounted, ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import EmptyState from '../common/EmptyState.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'

const toast = useToastStore()

const keys = ref([])
const scopes = ref([])
const createOpen = ref(false)
const issuedToken = ref(null)
const form = ref({ name: '', app: '', scopes: [] })
const saving = ref(false)

const SCOPE_LABELS = {
  'org.read': 'Орг-структура и сотрудники',
  'users.read': 'Пользователи',
  'news.read': 'Извещения',
  'documents.read': 'Документы',
}

async function load() {
  const data = await repo.integrationKeys()
  keys.value = data.items
  scopes.value = data.scopes
}
onMounted(load)

function openCreate() {
  form.value = { name: '', app: '', scopes: ['org.read'] }
  issuedToken.value = null
  createOpen.value = true
}

function toggleScope(s) {
  const i = form.value.scopes.indexOf(s)
  if (i >= 0) form.value.scopes.splice(i, 1)
  else form.value.scopes.push(s)
}

async function create() {
  saving.value = true
  try {
    const data = await repo.createIntegrationKey(form.value)
    issuedToken.value = data.token
    await load()
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось создать ключ', 'error')
  } finally {
    saving.value = false
  }
}

async function revoke(k) {
  try {
    await repo.revokeIntegrationKey(k.id)
    await load()
    toast.push('Ключ отозван')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось отозвать', 'error')
  }
}

async function reissue(k) {
  try {
    const data = await repo.reissueIntegrationKey(k.id)
    issuedToken.value = data.token
    form.value = { name: k.name, app: k.app, scopes: [...k.scopes] }
    await load()
    toast.push('Ключ перевыпущен — старый отозван')
  } catch (e) {
    toast.push(e.payload?.message || 'Не удалось перевыпустить', 'error')
  }
}
</script>

<template>
  <div class="toolbar">
    <span class="muted" style="font-size: 12.5px">Ключи для todo-planner, vacation-planner, дашбордов: Bearer-запросы к /api/integrations/v1/*</span>
    <button class="btn btn-primary" style="margin-left: auto" type="button" @click="openCreate">
      <AppIcon name="plus" :size="14" /> Выдать ключ
    </button>
  </div>

  <div class="card" style="overflow-x: auto">
    <EmptyState v-if="!keys.length" icon="link" title="Ключей пока нет" hint="Выдайте ключ продукту линейки, чтобы он мог читать данные портала" />
    <table v-else class="grid">
      <thead>
        <tr>
          <th>Ключ</th>
          <th>Система</th>
          <th>Скоупы</th>
          <th>Выдан</th>
          <th>Последнее использование</th>
          <th>Статус</th>
          <th style="width: 110px"></th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="k in keys" :key="k.id">
          <td>
            <div style="font-weight: 600; font-family: monospace; font-size: 12.5px">{{ k.keyPrefix }}</div>
            <div class="muted" style="font-size: 12px">{{ k.name }}</div>
          </td>
          <td>{{ k.app }}</td>
          <td><span v-for="s in k.scopes" :key="s" class="tag" style="margin: 1px 3px 1px 0">{{ SCOPE_LABELS[s] || s }}</span></td>
          <td class="muted">{{ new Date(k.issuedAt).toLocaleDateString('ru-RU') }}</td>
          <td class="muted">{{ k.lastUsedAt ? new Date(k.lastUsedAt).toLocaleString('ru-RU') : '—' }}</td>
          <td>
            <span class="badge" :class="k.revokedAt ? 'badge-urgent' : 'badge-success'">
              {{ k.revokedAt ? 'Отозван' : 'Активен' }}
            </span>
          </td>
          <td style="white-space: nowrap; text-align: right">
            <button v-if="!k.revokedAt" class="btn btn-sm btn-danger" type="button" @click="revoke(k)">Отозвать</button>
            <button v-else class="btn btn-sm" type="button" @click="reissue(k)">Перевыпустить</button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>

  <ModalBase v-if="createOpen" title="Новый ключ интеграции" @close="createOpen = false">
    <div v-if="issuedToken" class="card card-pad" style="background: #f0faf4; border-color: #bfe5cf; margin-bottom: 16px">
      <div style="font-weight: 600; margin-bottom: 4px">Ключ выдан — покажите его один раз</div>
      <div style="font-family: monospace; font-size: 14px; word-break: break-all">{{ issuedToken }}</div>
      <div class="muted" style="font-size: 12px; margin-top: 6px">Значение больше не будет доступно: хранится только SHA-256 хэш</div>
      <button class="btn btn-sm" style="margin-top: 10px" type="button" @click="issuedToken = null; createOpen = false">Готово</button>
    </div>
    <form v-else @submit.prevent="create">
      <div class="field">
        <label for="k-name">Название</label>
        <input id="k-name" v-model="form.name" class="input" type="text" placeholder="Планировщик отпусков" autofocus>
      </div>
      <div class="field">
        <label for="k-app">Система (id)</label>
        <input id="k-app" v-model="form.app" class="input" type="text" placeholder="vacation-planner">
      </div>
      <div class="field">
        <label>Скоупы</label>
        <div style="display: flex; flex-direction: column; gap: 6px">
          <label v-for="s in scopes" :key="s" style="display: flex; gap: 8px; align-items: center; font-size: 13px">
            <input type="checkbox" :checked="form.scopes.includes(s)" @change="toggleScope(s)">
            {{ SCOPE_LABELS[s] || s }}
          </label>
        </div>
      </div>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="createOpen = false">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? 'Выдача…' : 'Выдать ключ' }}</button>
      </div>
    </form>
  </ModalBase>
</template>
