<script setup lang="ts">
import {allowedIn} from '../permissions'
import { computed, ref } from 'vue'
import { orderPath, writeOrder, type Order } from './api'
import { useOperationProgress, type Operation } from './operationProgress'
import type { Context } from './dispatch'
import { acceptanceBody, correcting, hasStop, passed, releasePending } from './review'

const props = defineProps<{ order: Order; context: Context }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const can=(...actions:string[])=>allowedIn(props.context,props.order.roomId,...actions)
const decision = ref<'PASS' | 'RETURN'>(can('M3_ACCEPT','M3_ACCEPT_PASS')?'PASS':'RETURN'),
  reason = ref(''),
  confirmSafety = ref(false)
const busy = ref(false)
const correction = computed(() => correcting(props.order))
const review = ref<'verify' | 'decline' | ''>('')
const technical = computed(() => can('M3_ACCEPT','M3_ACCEPT_PASS','M3_ACCEPT_RETURN'))
const safety = computed(() => can('M3_RESOURCE_CONTROL','M3_RESTORE'))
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
    if (correction.value && !recovery) {
      if (!review.value || !reason.value.trim()) throw new Error('请选择核实结论并填写依据。')
      const updated = await writeOrder(
        orderPath(props.order.workOrderId) + '/stop-corrections/review',
        { expectedVersion: props.order.version, approved: review.value === 'verify', reason: reason.value.trim() },
      )
      if (!signal.aborted) {
        reason.value = ''
        emit('saved', updated, review.value === 'verify' ? '已核实更正，仍需资源管理员确认安全恢复。' : '已拒绝更正，停用保持有效。')
      }
      return
    }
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
  <section class="panel form" v-if="order.status === 'PENDING_ACCEPTANCE' || correction || operation">
    <h2 v-if="correction || (operation && order.stopCorrection)">停用更正</h2>
    <h2 v-else>第 {{ order.round }} 轮验收</h2>
    <template v-if="operation">
      <p role="status">资源恢复请求{{ progressText }}。</p>
      <button v-if="error" class="text-btn" @click="check">重查同步结果</button>
    </template>
    <template v-else-if="correction && order.stopCorrection?.state === 'REQUESTED'">
      <p class="hint">请现场核实原停用判断和安全条件。核实通过不会直接开放资源。</p>
      <form v-if="can('M3_ACCEPT','M3_CORRECTION_REVIEW')" @submit.prevent="submit()">
        <fieldset :disabled="busy">
          <label>
            核实结论
            <select v-model="review" required>
              <option value="" disabled>请选择</option>
              <option value="verify">原判断有误，现场安全</option>
              <option value="decline">仍需停用</option>
            </select>
          </label>
          <label>核实依据<textarea v-model="reason" rows="3" required></textarea></label>
          <button class="primary" :disabled="!review || !reason.trim()">提交核实结论</button>
        </fieldset>
      </form>
      <p v-else>等待验收人员独立核实。</p>
    </template>
    <template v-else-if="approved || correction">
      <p v-if="correction">更正已核实。解除限制后，工单仍需另行取消或驳回。</p>
      <p v-else>技术验收已通过。</p>
      <p v-if="releasePending(order) || order.stopCorrection?.state === 'RELEASING'">正在等待 D 确认资源解除。</p>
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
            <option v-if="can('M3_ACCEPT','M3_ACCEPT_PASS')" value="PASS">通过</option>
            <option v-if="can('M3_ACCEPT','M3_ACCEPT_RETURN')" value="RETURN">退回返修</option>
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
