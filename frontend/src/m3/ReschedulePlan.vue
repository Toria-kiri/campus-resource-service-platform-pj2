<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { formatTime, orderPath, pendingStage, writeOrder, type Order, type Resource } from './api'
import { campusTimestamp } from './impact'
import { useOperationProgress, type Operation } from './operationProgress'

const props = defineProps<{ order: Order; source: Resource; allowed: boolean }>()
const emit = defineEmits<{
  saved: [order: Order, message: string]
  pending: [value: boolean]
  close: []
}>()
const start = ref(''), end = ref(''), reason = ref(''), busy = ref(false)
const { operation, progressText, error, signal, check } = useOperationProgress(props.order.workOrderId,
  (order, message) => emit('saved', order, message),
)

onMounted(() => {
  const current = props.source.operation
  if (current?.operationType === 'M321' && current.requestId && pendingStage(current.status)) {
    operation.value = { requestId: current.requestId, status: current.status }
    void check()
  }
})
async function submit() {
  const restriction = props.source.restrictionId
  if (!props.allowed || busy.value || operation.value || !restriction) return
  busy.value = true
  error.value = ''
  emit('pending', true)
  try {
    const plannedStartAt = campusTimestamp(start.value), plannedEndAt = campusTimestamp(end.value)
    if (Date.parse(plannedStartAt) >= Date.parse(plannedEndAt))
      throw new Error('结束时间须晚于开始时间。')
    const result = await writeOrder<Order | Operation>(
      orderPath(props.order.workOrderId) + '/planned-restrictions/' + encodeURIComponent(restriction) + '/reschedule',
      { expectedVersion: props.order.version, plannedStartAt, plannedEndAt, reason: reason.value.trim() },
    )
    if (signal.aborted) return
    if ('workOrderId' in result) emit('saved', result, '计划已改期。')
    else {
      operation.value = result
      await check()
    }
  } catch (e) {
    if (!signal.aborted) error.value = (e as Error).message
  } finally {
    busy.value = false
    emit('pending', false)
  }
}
</script>

<template>
  <section class="panel form">
    <h2>计划改期</h2>
    <p>{{ order.roomId }} 教室 · {{ source.seatId ? '座位 ' + source.seatId : '整室' }}</p>
    <p v-if="source.plan">
      当前窗口 {{ formatTime(source.plan.startAt) }} ～ {{ formatTime(source.plan.endAt) }}
    </p>
    <template v-if="operation">
      <p role="status">计划改期{{ progressText }}。</p>
      <button v-if="error" class="text-btn" @click="check">重查改期结果</button>
    </template>
    <form v-else-if="allowed" @submit.prevent="submit">
      <label>新开始时间（北京时间）<input v-model="start" type="datetime-local" required :disabled="busy" /></label>
      <label>新结束时间（北京时间）<input v-model="end" type="datetime-local" required :disabled="busy" /></label>
      <label>
        改期原因（预约用户可见）
        <textarea v-model="reason" required maxlength="500" rows="2" :disabled="busy"></textarea>
      </label>
      <button class="primary" :disabled="busy || !reason.trim()">确认改期</button>
    </form>
    <p v-else>当前来源状态不允许改期。</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button type="button" class="text-btn" :disabled="busy" @click="emit('close')">
      返回资源影响确认
    </button>
  </section>
</template>
