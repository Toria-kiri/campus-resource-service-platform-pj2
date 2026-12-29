<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { orderPath, writeOrder, type Order } from './api'
import { impactChoices, impactCommand, impactLabels, type ImpactForm } from './impact'
import { useOperationProgress, type Operation } from './operationProgress'
const props = defineProps<{ can:(...codes:string[])=>boolean; order: Order }>()
const emit = defineEmits<{ saved: [order: Order, message: string]; pending: [value: boolean] }>()
const form = reactive<ImpactForm>({
  impact: '',
  scope: 'ROOM',
  seatId: props.order.seatId || '',
  publicReason: '',
  start: '',
  end: '',
  discovered: '',
})
const choices = computed(() => impactChoices(props.order).filter(kind =>
  props.can('M3_RESOURCE_CONTROL',kind==='PLANNED_STOP'?'M3_PLAN':'M3_STOP')))
const busy = ref(false)
const { operation, progressText, error, check, signal } = useOperationProgress(
  props.order.workOrderId,
  (order, message) => emit('saved', order, message),
)
async function submit() {
  if (busy.value || operation.value) return
  busy.value = true
  error.value = ''
  emit('pending', true)
  try {
    const body = impactCommand(props.order, form)
    const result = await writeOrder<Order | Operation>(
      orderPath(props.order.workOrderId) + '/resource-impact',
      body,
    )
    if (signal.aborted) return
    form.impact = ''
    form.publicReason = ''
    if ('workOrderId' in result) emit('saved', result, '资源影响已确认。')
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
  <section v-if="choices.length || operation" class="panel form">
    <h2>确认资源影响</h2>
    <template v-if="operation">
      <p role="status">资源影响请求{{ progressText }}。</p>
      <button v-if="error" class="text-btn" @click="check">重查同步结果</button>
    </template>
    <form v-else @submit.prevent="submit">
      <fieldset :disabled="busy">
        <label>
          影响类型
          <select v-model="form.impact" required>
            <option disabled value="">请选择</option>
            <option v-for="kind in choices" :key="kind" :value="kind">
              {{ impactLabels[kind] }}
            </option>
          </select>
        </label>
        <template v-if="form.impact && form.impact !== 'NOTICE_ONLY'">
          <label>
            停用范围
            <select v-model="form.scope">
              <option value="ROOM">整间教室</option>
              <option value="SEAT">单个座位</option>
            </select>
          </label>
          <label v-if="form.scope === 'SEAT'">
            座位编号
            <input
              v-model="form.seatId"
              inputmode="numeric"
              required
              :placeholder="'如 ' + order.roomId + '01'"
            />
          </label>
        </template>
        <template v-if="form.impact === 'PLANNED_STOP'">
          <label>
            计划开始（北京时间）
            <input v-model="form.start" required type="datetime-local" />
          </label>
          <label>
            计划结束（北京时间）
            <input v-model="form.end" required type="datetime-local" />
          </label>
        </template>
        <label v-if="form.impact === 'EMERGENCY_STOP'">
          发现时间（北京时间，选填）
          <input v-model="form.discovered" type="datetime-local" />
        </label>
        <label>
          公开原因
          <textarea
            v-model="form.publicReason"
            rows="3"
            required
            placeholder="将向预约用户展示，请仅填写公开信息"
          ></textarea>
        </label>
        <div class="actions">
          <button class="primary" :disabled="!form.impact || !form.publicReason.trim()">
            {{ form.impact ? '确认' + impactLabels[form.impact] : '确认资源影响' }}
          </button>
        </div>
      </fieldset>
    </form>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
  </section>
</template>
