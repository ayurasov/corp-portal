<script setup>
/** Правка реквизитов записи журнала корреспонденции (correspondence.manage).
 * Направление и регистрационный номер не меняются — по ним ведётся учёт. */
import { ref } from 'vue'

import AppIcon from '../common/AppIcon.vue'
import CounterpartyPicker from '../common/CounterpartyPicker.vue'
import ModalBase from '../common/ModalBase.vue'
import { repo } from '../../repositories'
import { useToastStore } from '../../stores/toastStore'

const props = defineProps({
  record: { type: Object, required: true },
})
const emit = defineEmits(['close', 'saved'])

const toast = useToastStore()
const saving = ref(false)
const error = ref('')

const form = ref({
  regDate: props.record.regDate || '',
  correspondent: props.record.correspondent || '',
  counterpartyId: props.record.counterpartyId ?? null,
  counterpartyPerson: props.record.counterpartyPerson || '',
  subject: props.record.subject || '',
  docNumber: props.record.docNumber || '',
  docDate: props.record.docDate || '',
  deliveryMethod: props.record.deliveryMethod || '',
  responsible: props.record.responsible || '',
  executor: props.record.executor || '',
  phone: props.record.phone || '',
})

async function save() {
  if (!form.value.correspondent.trim()) {
    error.value = 'Укажите корреспондента'
    return
  }
  saving.value = true
  error.value = ''
  try {
    await repo.updateCorrespondence(props.record.id, form.value)
    toast.push('Запись обновлена')
    emit('saved')
    emit('close')
  } catch (e) {
    error.value = e.payload?.message || 'Не удалось сохранить'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <ModalBase :title="`Запись № ${record.regNumber}`" wide @close="emit('close')">
    <form @submit.prevent="save">
      <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 0 14px">
        <div class="field">
          <label for="co-reg-date">Дата регистрации</label>
          <input id="co-reg-date" v-model="form.regDate" class="input" type="date" required>
        </div>
        <div class="field">
          <label for="co-correspondent">Корреспондент (организация)</label>
          <CounterpartyPicker
            input-id="co-correspondent"
            v-model="form.correspondent"
            v-model:counterparty-id="form.counterpartyId"
            required
          />
        </div>
        <div class="field">
          <label for="co-person">{{ record.direction === 'incoming' ? 'Автор письма' : 'Получатель' }}</label>
          <input id="co-person" v-model="form.counterpartyPerson" class="input" type="text">
        </div>
        <div class="field">
          <label for="co-doc-number">Исх. №</label>
          <input id="co-doc-number" v-model="form.docNumber" class="input" type="text">
        </div>
        <div class="field">
          <label for="co-doc-date">Дата документа</label>
          <input id="co-doc-date" v-model="form.docDate" class="input" type="date">
        </div>
        <div class="field">
          <label for="co-delivery">Способ</label>
          <select id="co-delivery" v-model="form.deliveryMethod" class="select">
            <option value="">— не указан —</option>
            <option>электронно</option>
            <option>почта</option>
            <option>курьер</option>
            <option>лично</option>
          </select>
        </div>
        <div class="field">
          <label for="co-responsible">Ответственный</label>
          <input id="co-responsible" v-model="form.responsible" class="input" type="text">
        </div>
        <div class="field">
          <label for="co-executor">Исполнитель</label>
          <input id="co-executor" v-model="form.executor" class="input" type="text">
        </div>
        <div class="field">
          <label for="co-phone">Телефон</label>
          <input id="co-phone" v-model="form.phone" class="input" type="text">
        </div>
      </div>
      <div class="field">
        <label for="co-subject">Тема / содержание</label>
        <textarea id="co-subject" v-model="form.subject" class="input" rows="3" style="resize: vertical" />
      </div>
      <p v-if="error" class="login-error">{{ error }}</p>
      <div style="display: flex; gap: 8px; justify-content: flex-end">
        <button class="btn" type="button" @click="emit('close')">Отмена</button>
        <button class="btn btn-primary" type="submit" :disabled="saving">
          <AppIcon v-if="!saving" name="check" :size="14" />
          {{ saving ? 'Сохранение…' : 'Сохранить' }}
        </button>
      </div>
    </form>
  </ModalBase>
</template>
