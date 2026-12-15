<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { displayPeriods, type Availability } from '../booking/availability'
import { campusTime, states, status } from './finder'

const props = defineProps<{ snapshot: Availability; from: number; to: number }>()
const periods = computed(() => displayPeriods(props.snapshot))
const ticks = computed(() => {
  const result = []
  const hour = 3600000
  const end = Date.parse(props.snapshot.endAt)
  for (let t = Date.parse(props.snapshot.startAt); t < end; ) {
    const next = Math.min((Math.floor(t/hour)+1)*hour,end)
    result.push({ start:t, end:next, state:status(props.snapshot,t,next) })
    t = next
  }
  return result
})
const focus = ref<number>()
watch(() => [props.snapshot, props.from, props.to], () => { focus.value = undefined })
const visible = computed(() => {
  const tick = ticks.value.find(t => t.start === focus.value)
  return periods.value.filter(p => !tick || (p.start < tick.end && p.end > tick.start))
})
</script>

<template>
  <section class="timeline" aria-label="座位可用时间轴">
    <h3>{{ snapshot.seatId?.slice(-2) }} 号座位 · {{ snapshot.startAt.slice(0,10) }}
      <small>查询于 {{ campusTime(Date.parse(snapshot.asOf)) }}</small>
    </h3>
    <div class="hours">
      <button v-for="t in ticks" :key="t.start" :class="[t.state,{range:t.start < to && t.end > from}]"
        :aria-pressed="focus===t.start" @click="focus = focus===t.start ? undefined : t.start">
        {{ campusTime(t.start).slice(0,5) }}<small>{{ states[t.state] }}</small>
      </button>
    </div>
    <p class="hint">下划线标出所选时段。点击小时查看对应记录，再点一次查看全天。</p>
    <div class="period" v-for="p in visible" :key="p.start">
      <strong>{{ campusTime(p.start) }} – {{ campusTime(p.end) }}</strong>
      <div>
        <span v-if="!p.primary">空闲</span>
        <span v-for="(reason,i) in p.reasons" :key="i">
          {{ reason.kind==='NOTICE' ? '维修提示' : states[reason.kind] }} · {{ reason.publicReason }}
          {{ reason.endAt===null && reason.blocking ? '（结束时间待定）' : '' }}
        </span>
      </div>
    </div>
  </section>
</template>

<style scoped>
.timeline { padding-top:18px; border-top:1px solid #d7dfd4 }
h3 { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap }
.hours { display:grid; grid-template-columns:repeat(auto-fit,minmax(40px,1fr)); gap:4px }
button { color:var(--text,#28463b); background:var(--fill); border:1px solid var(--edge); padding:6px 0; border-radius:5px; font-size:13px }
button.range { border-bottom:3px solid #24594a }
button[aria-pressed=true] { outline:2px solid #24594a }
button small,span { color:inherit; display:block }
.period { display:flex; flex-wrap:wrap; gap:6px 18px; padding:9px 0; border-top:1px solid #e6eae4; font-size:14px }
@media(max-width:760px) { .hours { grid-template-columns:repeat(5,minmax(0,1fr)) } }
</style>
