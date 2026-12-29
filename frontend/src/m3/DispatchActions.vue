<script setup lang="ts">
import { computed, ref } from 'vue'
import { orderPath, writeOrder, type Order } from './api'
import { campusTimestamp } from './impact'
import { availableActions } from './dispatch'
const props = defineProps<{ can:(...codes:string[])=>boolean; order: Order }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const actions = computed(() => availableActions(props.order).filter(action =>
  props.can('M3_DISPATCH', {
    assessment:'M3_ASSESS', reject:'M3_REJECT', 'stop-corrections':'M3_CORRECTION_REQUEST',
    assignments: props.order.status==='SUBMITTED'?'M3_ASSIGN':'M3_REASSIGN',
  }[action])))
const mode = ref(actions.value.includes('assignments') ? 'assignments' : actions.value[0])
const valid = ref('true'),
  urgency = ref(props.order.urgency),
  reason = ref(''),
  worker = ref(''),
  handover = ref(''),
  estimate = ref(''),
  busy = ref(false),
  error = ref('')
const assignLabel = computed(() => (props.order.status === 'SUBMITTED' ? '派单' : '改派'))
function label(action: string) {
  if (action === 'stop-corrections') return '申请停用更正'
  return action === 'assessment' ? '评估' : action === 'reject' ? '驳回' : assignLabel.value
}
function change(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  const action = actions.value.find((candidate) => candidate === value)
  if (action) {
    mode.value = action
    estimate.value = ''
    reason.value = ''
    error.value = ''
  }
}
async function submit() {
  if (busy.value || !mode.value || !reason.value.trim()) return
  const action = mode.value
  const common = { expectedVersion: props.order.version, reason: reason.value.trim() }
  let payload
  if (action === 'assessment')
    payload = { ...common, valid: valid.value === 'true', urgency: urgency.value }
  else if (action === 'assignments') {
    if (!worker.value.trim() || (props.order.status === 'IN_PROGRESS' && !handover.value.trim()))
      return
    payload = {
      ...common,
      workerId: worker.value.trim(),
      ...(estimate.value ? { estimatedCompletionAt: campusTimestamp(estimate.value) } : {}),
      ...(props.order.status === 'IN_PROGRESS' ? { handoverNote: handover.value.trim() } : {}),
    }
  } else payload = common
  busy.value = true
  error.value = ''
  emit('pending', true)
  try {
    const updated = await writeOrder(orderPath(props.order.workOrderId) + '/' + action, payload)
    emit('saved', updated, action === 'stop-corrections'
      ? '已提交更正申请，等待独立核实。停用仍然有效。'
      : '已' + label(action) + '。')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
    emit('pending', false)
  }
}
</script>
<template>
  <section v-if="actions.length" class="panel form dispatch-actions">
    <h2>调度操作</h2>
    <form @submit.prevent="submit">
      <fieldset :disabled="busy">
        <label>
          操作
          <select :value="mode" @change="change">
            <option v-for="a in actions" :key="a" :value="a">{{ label(a) }}</option>
          </select>
        </label>
        <template v-if="mode === 'assessment'">
          <div class="pair">
            <label>
              有效性
              <select v-model="valid">
                <option value="true">有效报修</option>
                <option value="false">无效报修</option>
              </select>
            </label>
            <label>
              紧急度
              <select v-model="urgency">
                <option value="NORMAL" :disabled="order.impact === 'EMERGENCY_STOP'">普通</option>
                <option value="URGENT">紧急</option>
              </select>
            </label>
          </div>
          <p v-if="order.impact === 'UNASSESSED'" class="hint">
            首次派单还需要资源管理员确认影响。
          </p>
        </template>
        <template v-if="mode === 'assignments'">
          <label>
            维修人编号
            <input v-model="worker" required autocomplete="off" placeholder="输入目标维修人编号" />
          </label>
          <label>
            预计完工时间（北京时间，可选）
            <input v-model="estimate" type="datetime-local" name="estimate" />
            <small v-if="order.estimatedCompletionAt">改派后如未填写，将清除原预估。</small>
          </label>
          <label v-if="order.status === 'IN_PROGRESS'">
            交接说明
            <textarea v-model="handover" required rows="2"></textarea>
          </label>
        </template>
        <label>
          {{ label(mode) }}原因
          <textarea v-model="reason" required rows="2"></textarea>
        </label>
        <p v-if="mode === 'stop-corrections'" class="hint">
          请说明原停用判断哪里有误。申请后须独立核实并确认安全恢复，才可取消或驳回工单。
        </p>
        <p v-if="mode === 'reject'" class="hint">请先确认报修无效。驳回后工单将终结。</p>
        <p v-if="error" role="alert" class="error">{{ error }}</p>
        <div class="actions">
          <button class="primary" :disabled="busy || !reason.trim()">
            {{ busy ? '正在提交…' : mode === 'stop-corrections' ? '提交更正申请' : '确认' + label(mode) }}
          </button>
        </div>
      </fieldset>
    </form>
  </section>
</template>
