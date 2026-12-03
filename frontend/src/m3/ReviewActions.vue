<script setup lang="ts">
import { computed, ref } from 'vue'
import { orderPath, writeOrder, type Order } from './api'
import { useOperationProgress, type Operation } from './operationProgress'
import type { Context } from './dispatch'
import { acceptanceBody, hasStop, passed, releasePending } from './review'

const props = defineProps<{ order: Order; context: Context }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const decision = ref<'PASS' | 'RETURN'>('PASS'),
  reason = ref(''),
  confirmSafety = ref(false)
const busy = ref(false)
const technical = computed(() => props.context.permissions.includes('M3_ACCEPT'))
const safety = computed(() => props.context.permissions.includes('M3_RESOURCE_CONTROL'))
const approved = computed(() => passed(props.order))
const stopped = computed(() => hasStop(props.order))
const { operation, progressText, error, check, signal } = useOperationProgress(
  props.order.workOrderId,
  (order, message) => emit('saved', order, message),
)
async function submit(recovery = false) {
  if (busy.value || operation.value) return
  busy.value = true
  error.value = ''
  emit('pending', true)
  try {
    const body = recovery
      ? { expectedVersion: props.order.version, reason: reason.value.trim() }
      : acceptanceBody(
          props.order,
          decision.value,
          reason.value,
          confirmSafety.value && safety.value,
        )
    if (recovery && !body.reason) throw new Error('请填写安全恢复依据。')
    const result = await writeOrder<Order | Operation>(
      orderPath(props.order.workOrderId) + (recovery ? '/recovery' : '/acceptance'),
      body,
    )
    if (signal.aborted) return
    reason.value = ''
    confirmSafety.value = false
    if ('workOrderId' in result)
      emit(
        'saved',
        result,
        recovery
          ? '安全恢复确认已提交。'
          : decision.value === 'RETURN'
            ? '已退回返修。'
            : '已记录技术验收通过。',
      )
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
  <section class="panel form" v-if="order.status === 'PENDING_ACCEPTANCE' || operation">
    <h2>第 {{ order.round }} 轮验收</h2>
    <template v-if="operation">
      <p role="status">资源恢复请求{{ progressText }}。</p>
      <button v-if="error" class="text-btn" @click="check">重查同步结果</button>
    </template>
    <template v-else-if="approved">
      <p>技术验收已通过。</p>
      <p v-if="releasePending(order)">正在等待 D 确认资源解除。</p>
      <form v-else-if="stopped && safety" @submit.prevent="submit(true)">
        <label>
          安全恢复依据
          <textarea v-model="reason" rows="3" required :disabled="busy"></textarea>
        </label>
        <button class="primary" :disabled="busy || !reason.trim()">确认安全恢复</button>
      </form>
      <p v-else-if="stopped">请由本教室的资源管理员核实安全恢复。</p>
    </template>
    <p v-else-if="!technical">等待独立验收人提交技术结论。</p>
    <p v-else-if="order.workerId === context.userId">本轮维修人不能验收本工单。</p>
    <form v-else @submit.prevent="submit()">
      <fieldset :disabled="busy">
        <label>
          验收决定
          <select v-model="decision">
            <option value="PASS">通过</option>
            <option value="RETURN">退回返修</option>
          </select>
        </label>
        <label>
          {{ decision === 'PASS' ? '验收说明（选填）' : '退回原因（5～500 字）' }}
          <textarea v-model="reason" rows="3" :required="decision === 'RETURN'"></textarea>
        </label>
        <label v-if="decision === 'PASS' && stopped && safety" class="check">
          <input type="checkbox" v-model="confirmSafety" />
          同时确认本工单已具备安全恢复条件
        </label>
        <div class="actions">
          <button class="primary">
            {{ decision === 'PASS' ? '提交验收通过' : '确认退回返修' }}
          </button>
        </div>
      </fieldset>
    </form>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </section>
</template>
