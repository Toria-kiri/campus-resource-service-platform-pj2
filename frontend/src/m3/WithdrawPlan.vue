<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { writeOrder, type Order, type Resource } from './api'
import { pendingWithdrawal, withdrawalRequest, withdrawalTarget } from './withdraw'
import { useOperationProgress, type Operation } from './operationProgress'

const props = defineProps<{ order: Order; source: Resource }>()
const emit = defineEmits<{
  saved: [order: Order, message: string]
  pending: [value: boolean]
  close: []
}>()
const reason = ref(''),
  busy = ref(false)
const target = computed(() => withdrawalTarget(props.order, props.source))
const { operation, progressText, error, signal, check } = useOperationProgress(
  props.order.workOrderId,
  (order, message) => emit('saved', order, message),
)
onMounted(() => {
  operation.value = pendingWithdrawal(props.source)
  if (operation.value) check()
})
async function submit() {
  if (busy.value || operation.value) return
  busy.value = true
  error.value = ''
  emit('pending', true)
  try {
    const { path, body } = withdrawalRequest(props.order, props.source.resourceKey, reason.value)
    const result = await writeOrder<Order | Operation>(path, body)
    if (signal.aborted) return
    if ('workOrderId' in result) emit('saved', result, '已撤回所选计划。')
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
    <h2>撤回计划停用</h2>
    <p>{{ order.roomId }} 教室 · {{ source.seatId ? '座位 ' + source.seatId : '整室' }}</p>
    <p class="id">来源编号 {{ source.resourceKey }}</p>
    <p v-if="source.restrictionId" class="id">限制编号 {{ source.restrictionId }}</p>
    <template v-if="operation">
      <p role="status">计划撤回{{ progressText }}。</p>
      <button v-if="error" class="text-btn" @click="check">重查撤回结果</button>
    </template>
    <p
      v-else-if="source.status === 'RELEASED' && source.operation?.operationType === 'M317'"
      role="status"
    >
      本来源计划已撤回。
    </p>
    <form v-else-if="target" @submit.prevent="submit">
      <p class="hint">服务端将核对所选来源是否为尚未生效、从未开工的计划。</p>
      <label>
        撤回原因
        <textarea v-model="reason" required rows="2" :disabled="busy"></textarea>
      </label>
      <button class="primary" :disabled="busy || !reason.trim()">确认撤回此计划</button>
    </form>
    <p v-else>当前来源状态不允许提交撤回。</p>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <button type="button" class="text-btn" :disabled="busy" @click="emit('close')">
      返回资源影响确认
    </button>
  </section>
</template>
