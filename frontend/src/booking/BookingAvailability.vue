<script setup lang="ts">
import { onUnmounted, reactive, ref, watch } from 'vue'
import { campusDate, readAvailability, type WindowQuery, type Availability } from './availability'
import ResourcePeriods from './ResourcePeriods.vue'
import type { Request } from '../m1/workspace'
const props = defineProps<{ request: Request; personal: boolean; wholeRoom: boolean }>()
const form = reactive<WindowQuery>({
  mode: props.personal ? 'seat' : 'room',
  roomId: '',
  seatNumber: '',
  date: campusDate(),
  from: '07:00',
  to: props.personal ? '22:00' : '08:00',
})
const snapshot = ref<Availability>(),
  error = ref(''),
  busy = ref(false)
let current: AbortController | undefined
watch(() => form.mode, mode => {
  if (form.from === '07:00' && form.to === (mode === 'room' ? '22:00' : '08:00'))
    form.to = mode === 'room' ? '08:00' : '22:00'
})
watch(
  form,
  () => {
    current?.abort()
    busy.value = false
    snapshot.value = undefined
    error.value = ''
  },
  { flush: 'sync' },
)
function refreshDemo() {
  if (snapshot.value || busy.value) void search()
}
window.addEventListener('demo-change', refreshDemo)
onUnmounted(() => {
  window.removeEventListener('demo-change', refreshDemo)
  current?.abort()
})
async function search() {
  current?.abort()
  const ctl = new AbortController()
  current = ctl
  busy.value = true
  snapshot.value = undefined
  error.value = ''
  try {
    const result = await readAvailability({ ...form }, ctl.signal, props.request)
    if (!ctl.signal.aborted) snapshot.value = result
  } catch (e) {
    if (!ctl.signal.aborted)
      error.value =
        e instanceof TypeError || e instanceof SyntaxError
          ? '资源服务未返回有效快照，请重试。'
          : (e as Error).message
  } finally {
    if (!ctl.signal.aborted) busy.value = false
  }
}
</script>
<template>
  <p>按教室和时段查询资源状态，查询不会占用座位。</p>
  <form class="panel form booking-query" @submit.prevent="search">
    <div class="filters">
      <label>
        查询范围
        <select v-model="form.mode">
          <option v-if="personal" value="seat">个人座位</option>
          <option v-if="wholeRoom" value="room">整间教室</option>
        </select>
      </label>
      <label>
        教室编号
        <input v-model="form.roomId" required inputmode="numeric" placeholder="如 101" />
      </label>
      <label v-if="form.mode === 'seat'">
        座位号
        <input v-model="form.seatNumber" required inputmode="numeric" placeholder="1～50" />
      </label>
      <label>
        查询日期
        <input v-model="form.date" required type="date" />
      </label>
      <label>
        开始时间
        <input v-model="form.from" required type="time" />
      </label>
      <label>
        结束时间
        <input v-model="form.to" required type="time" />
      </label>
    </div>
    <div class="actions">
      <button class="primary" :disabled="busy">
        {{ busy ? '正在查询…' : error ? '重新查询' : '查询资源' }}
      </button>
    </div>
  </form>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <ResourcePeriods v-if="snapshot" :snapshot="snapshot" />
</template>
