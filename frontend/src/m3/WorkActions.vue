<script setup lang="ts">
import { ref } from 'vue'
import { orderPath, writeOrder, type Order } from './api'
import { repairCommand, type RepairAction } from './work'
const props = defineProps<{ order: Order; userId: string }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const content = ref(''),
  result = ref(''),
  busy = ref(false),
  error = ref('')
const messages = {
  start: '已开始维修。',
  progress: '维修进度已保存。',
  finish: '完工结果已提交，工单进入待验收。',
}
async function submit(action: RepairAction) {
  if (busy.value) return
  error.value = ''
  busy.value = true
  emit('pending', true)
  try {
    const body = repairCommand(
      action,
      props.order,
      props.userId,
      action === 'progress' ? content.value : result.value,
    )
    const updated = await writeOrder(orderPath(props.order.workOrderId) + '/' + action, body)
    if (action === 'progress') content.value = ''
    emit('saved', updated, messages[action])
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
    emit('pending', false)
  }
}
</script>
<template>
  <section
    v-if="
      order.workerId === userId && (order.status === 'ASSIGNED' || order.status === 'IN_PROGRESS')
    "
    class="panel form"
  >
    <h2>维修操作</h2>
    <fieldset :disabled="busy">
      <button v-if="order.status === 'ASSIGNED'" class="primary" @click="submit('start')">
        开始维修
      </button>
      <template v-else>
        <form @submit.prevent="submit('progress')">
          <label>
            维修进度
            <textarea v-model="content" rows="3" required></textarea>
          </label>
          <div class="actions"><button class="primary">追加进度</button></div>
        </form>
        <hr />
        <form @submit.prevent="submit('finish')">
          <label>
            处理结果
            <small>5～1000 字</small>
            <textarea v-model="result" rows="3" required></textarea>
          </label>
          <div class="actions"><button class="primary">提交完工</button></div>
        </form>
      </template>
    </fieldset>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
  </section>
</template>
