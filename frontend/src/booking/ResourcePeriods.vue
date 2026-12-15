<script setup lang="ts">
import { computed } from 'vue'
import { displayPeriods, kinds, type Availability } from './availability'
const props = defineProps<{ snapshot: Availability; report?: boolean }>()
const periods = computed(() => displayPeriods(props.snapshot))
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})
function time(ms: number) {
  const fraction = ms % 1000
  return clock.format(ms) + (fraction ? '.' + String(fraction).padStart(3, '0') : '')
}
</script>
<template>
  <section class="panel records period-results" aria-labelledby="period-heading">
    <h2 id="period-heading">
      {{ snapshot.roomId }} 教室 ·
      {{ snapshot.seatId ? '座位 ' + snapshot.seatId.slice(-2) : '整室' }}
    </h2>
    <p>
      <strong v-if="report">{{ snapshot.available ? '未发现阻断时段' : '存在阻断时段' }}</strong>
      <strong v-else>所查时段{{ snapshot.available ? '可用' : '不可用' }}</strong>
      <small>
        快照时间
        {{ new Date(snapshot.asOf).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) }}
      </small>
    </p>
    <div class="ribbon" aria-hidden="true">
      <span
        v-for="p in periods"
        :key="p.start"
        :data-kind="p.primary"
        :style="{ flexGrow: p.end - p.start }"
      ></span>
    </div>
    <ol class="periods">
      <li v-for="p in periods" :key="p.start">
        <div>
          <time>{{ time(p.start) }} – {{ report && p.end === Date.parse(snapshot.endAt) ? '24:00:00' : time(p.end) }}</time>
          <strong class="state-label" :data-kind="p.primary">
            {{ p.primary ? kinds[p.primary] : snapshot.seatId ? '无座位阻断' : '无整室阻断' }}
          </strong>
        </div>
        <ul v-if="p.reasons.length">
          <li v-for="(r, i) in p.reasons" :key="i">
            {{ r.scope === 'SEAT' ? '座位 ' + r.seatId?.slice(-2) : '整室' }} ·
            {{ kinds[r.kind] }} · {{ r.publicReason }}
            <span v-if="r.endAt === null">（结束时间待定）</span>
          </li>
        </ul>
      </li>
    </ol>
  </section>
</template>
<style scoped>
.period-results {
  margin-top: 18px;
}
.period-results h2 {
  margin-bottom: 6px;
}
.period-results p small {
  display: inline-block;
  margin-left: 8px;
}
.ribbon {
  display: flex;
  height: 14px;
  border-radius: 4px;
  overflow: hidden;
  border: 1px solid #bdc7c0;
}
.ribbon span {
  flex-basis: 0;
  background: #fff;
}
[data-kind='PERSONAL'] {
  --shade: #b3d8f5;
  --ink: #184d73;
}
[data-kind='WHOLE_ROOM'] {
  --shade: #f4d981;
  --ink: #624800;
}
[data-kind='RESTRICTION'],
[data-kind='DISABLED'] {
  --shade: #efaaa3;
  --ink: #71291e;
}
.ribbon span[data-kind],
.state-label[data-kind] {
  background: var(--shade);
  color: var(--ink);
}
.periods {
  list-style: none;
  padding: 0;
  margin: 18px 0 0;
}
.periods > li {
  padding: 12px 0;
  border-top: 1px solid #dce4d9;
}
.periods > li > div {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}
.periods time {
  font-variant-numeric: tabular-nums;
}
.state-label {
  padding: 2px 8px;
  border: 1px solid #aebcb2;
  border-radius: 4px;
  font-size: 14px;
}
.periods ul {
  margin: 5px 0 0;
  padding-left: 20px;
  overflow-wrap: anywhere;
}
</style>
