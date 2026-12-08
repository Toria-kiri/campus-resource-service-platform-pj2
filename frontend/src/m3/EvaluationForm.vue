<script setup lang="ts">
import { ref } from 'vue'
import { orderPath, writeOrder, type Order } from './api'
import { evaluationBody } from './review'
const props = defineProps<{ order: Order }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const score = ref(0),
  comment = ref(''),
  busy = ref(false),
  error = ref('')
async function submit() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  emit('pending', true)
  try {
    const updated = await writeOrder(
      orderPath(props.order.workOrderId) + '/evaluation',
      evaluationBody(props.order, score.value, comment.value),
    )
    emit('saved', updated, '评价已提交。')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
    emit('pending', false)
  }
}
</script>
<template>
  <section class="panel form">
    <h2>评价本次维修</h2>
    <form @submit.prevent="submit">
      <fieldset :disabled="busy">
        <label>
          评分
          <select v-model.number="score" required>
            <option disabled :value="0">请选择</option>
            <option v-for="n in 5" :key="n" :value="n">{{ n }} 分</option>
          </select>
        </label>
        <label>
          评价内容（选填）
          <textarea rows="3" v-model="comment"></textarea>
        </label>
        <p v-if="error" role="alert" class="error">{{ error }}</p>
        <div class="actions"><button class="primary" :disabled="!score">提交评价</button></div>
      </fieldset>
    </form>
  </section>
</template>
