<script setup lang="ts">
import { ref, watchEffect } from 'vue'
import { orderPath, pendingStage, writeOrder, type Order } from './api'
import { useOperationProgress, type Operation } from './operationProgress'
import { repairCommand, type RepairAction } from './work'
const props = defineProps<{ can:(...codes:string[])=>boolean; order: Order; userId: string }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const { operation, progressText, check, error } = useOperationProgress(
  props.order.workOrderId,
  (updated, message) => emit('saved', updated, message),
)
watchEffect(() => {
  const pending = props.order.resourceSync.find((source) =>
    source.operation?.operationType === 'M310' && pendingStage(source.operation.status),
  )?.operation
  if (!operation.value && pending?.requestId) {
    operation.value = { ...pending, requestId: pending.requestId }
    void check()
  }
})
const content = ref(''),
  result = ref(''),
  estimate = ref(''),
  clearEstimate = ref(false),
  busy = ref(false)
const messages = {
  start: '已开始维修。',
  progress: '维修进度已保存。',
  finish: '完工结果已提交，工单进入待验收。',
}
async function submit(action: RepairAction) {
  if (busy.value || operation.value) return
  error.value = ''
  busy.value = true
  emit('pending', true)
  try {
    const body = repairCommand(
      action,
      props.order,
      props.userId,
      action === 'progress' ? content.value : result.value,
      clearEstimate.value ? null : estimate.value,
    )
    const updated = await writeOrder<Order | Operation>(
      orderPath(props.order.workOrderId) + '/' + action, body,
    )
    if ('workOrderId' in updated) {
      if (action === 'progress') {
        content.value = estimate.value = ''
        clearEstimate.value = false
      }
      emit('saved', updated, messages[action])
    } else {
      operation.value = updated
      await check()
    }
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
    <p v-if="operation" role="status">计划开工{{ progressText }}。</p>
    <button v-if="operation && error" type="button" class="text-btn" @click="check">重查开工进度</button>
    <p v-if="order.status === 'ASSIGNED' && order.impact === 'PLANNED_STOP' && !order.plannedWorkEnabled">
      当前环境仅开放计划申请和撤回。
    </p>
    <fieldset :disabled="busy || !!operation || (order.status === 'ASSIGNED' && order.impact === 'PLANNED_STOP' && !order.plannedWorkEnabled)">
      <button v-if="order.status === 'ASSIGNED'" class="primary" :disabled="!can('M3_START','M3_WORK')" @click="submit('start')">
        开始维修
      </button>
      <template v-else>
        <form v-if="can('M3_PROGRESS','M3_WORK')" @submit.prevent="submit('progress')">
          <label>
            维修进度
            <textarea v-model="content" rows="3" required></textarea>
          </label>
          <label>
            预计完工时间（北京时间，可选）
            <input v-model="estimate" type="datetime-local" name="estimate" :disabled="clearEstimate" />
            <small v-if="order.estimatedCompletionAt && !clearEstimate">留空保留当前预估。</small>
          </label>
          <label v-if="order.estimatedCompletionAt" class="check">
            <input v-model="clearEstimate" type="checkbox" />
            撤回原预估，改为待确认
          </label>
          <div class="actions"><button class="primary">追加进度</button></div>
        </form>
        <hr />
        <form v-if="can('M3_FINISH','M3_WORK')" @submit.prevent="submit('finish')">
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
