<script setup lang="ts">
import { businessNow } from '../businessTime'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { campusDate, type Availability } from '../booking/availability'
import { allPages, at, campusTime, hours, loadDay, states, status, timeHint, validateSeats,
  type Room, type Seat, type State } from './finder'
import type { Request } from './workspace'
import { rebook } from './history'
import type { Booking } from './reservation'
import SeatTimeline from './SeatTimeline.vue'

const props = defineProps<{ request: Request; locked: boolean; revision: number }>()
const emit = defineEmits<{ book: [seat: Booking] }>()
const rooms = ref<Room[]>([]), seats = ref<Seat[]>([])
const room = ref<Room>(), chosen = ref<Seat>()
const keyword = ref(''), socket = ref('all')
const day = ref(campusDate()), from = ref(''), to = ref(''), limit = ref(0)
const error = ref(''), loading = ref(false)
const snapshots = ref<Record<string,Availability | null>>({})
const now = ref(businessNow())
const timer = setInterval(() => now.value = businessNow(), 30000)
let task: AbortController | undefined
const filtered = computed(() => rooms.value.filter(r =>
  (r.building + r.name + r.roomId).includes(keyword.value.trim())))
const options = computed(() => room.value ? hours(room.value) : [])
const starts = computed(() => options.value.slice(0,-1))
const ends = computed(() => options.value.filter(h => h > from.value))
const start = computed(() => at(day.value,from.value)), end = computed(() => at(day.value,to.value))
const hint = computed(() => timeHint(day.value,from.value,to.value,limit.value,now.value))
const selected = computed(() => chosen.value && snapshots.value[chosen.value.seatId])
const ready = computed(() => !props.locked && !hint.value && !room.value?.disabled &&
  chosen.value && !chosen.value.disabled && selected.value && status(selected.value,start.value,end.value)==='FREE')
function book() {
  now.value = businessNow()
  if (ready.value && chosen.value) emit('book',rebook(chosen.value,day.value,from.value,to.value))
}
watch(() => props.revision, () => {
  now.value = businessNow()
  if (day.value < campusDate()) day.value = campusDate()
  else if (room.value) void refresh()
})
const matches = (s: Seat) => socket.value === 'all' || String(s.hasSocket) === socket.value
const visible = computed(() => seats.value.filter(matches))
const failures = computed(() => seats.value.filter(s => snapshots.value[s.seatId] === null))
const tiles = computed(() => seats.value.map(seat => {
  const info = snapshots.value[seat.seatId]
  const state: State = room.value?.disabled || seat.disabled ? 'DISABLED'
    : info === undefined && loading.value ? 'LOADING' : info ? status(info,start.value,end.value) : 'UNKNOWN'
  return {seat,state}
}))
const notices = computed(() => [...new Set(Object.values(snapshots.value).flatMap(s =>
  s?.segments.filter(p => p.kind === 'NOTICE').map(p => p.publicReason) ?? []))])

function message(e: unknown) {
  return e instanceof Error && !(e instanceof TypeError) ? e.message : '连接失败，请稍后重试。'
}
function begin() {
  task?.abort()
  task = new AbortController()
  loading.value = true
  error.value = ''
  return task.signal
}
async function init() {
  const signal = begin()
  const previous = room.value?.roomId
  room.value = chosen.value = undefined
  rooms.value = []
  seats.value = []
  try {
    const [list, policy] = await Promise.all([
      allPages<Room>(props.request,'/api/v1/m1/rooms',signal),
      props.request<{maxHours:number}>('/api/v1/d/reservation-policy',undefined,undefined,signal),
    ])
    if (signal.aborted) return
    if (!Number.isInteger(policy.maxHours) || policy.maxHours < 1 ||
        list.some(r => r.openingWindows?.length !== 1 || !r.name || !r.building ||
          !/^[123]0[123]$/.test(r.roomId) || !(r.openingWindows[0].start < r.openingWindows[0].end)))
      throw new Error('教室或预约配置不完整，请刷新。')
    rooms.value = list
    limit.value = policy.maxHours
    const results = filtered.value
    choose(results.find(r => r.roomId === previous) ?? results.find(r => !r.disabled) ?? results[0])
  } catch(e) {
    if (!signal.aborted) error.value = message(e)
  } finally {
    if (!signal.aborted) loading.value = false
  }
}
function choose(next?: Room) {
  task?.abort()
  loading.value = false
  error.value = ''
  room.value = next
  seats.value = []
  snapshots.value = {}
  chosen.value = undefined
  if (!next) {
    from.value = to.value = ''
    return
  }
  if (!starts.value.includes(from.value)) {
    from.value = starts.value.find(h => at(day.value,h) > now.value) ?? starts.value[0] ?? ''
    to.value = ''
  }
  if (!ends.value.includes(to.value)) to.value = ends.value[0] ?? ''
  void refresh()
}
async function refresh(retry = false) {
  const current = room.value
  const signal = begin()
  if (!retry) snapshots.value = {}
  try {
    if (!current || !day.value) return
    if (!seats.value.length) {
      const list = await allPages<Seat>(props.request,'/api/v1/m1/rooms/'+current.roomId+'/seats',signal)
      if (signal.aborted) return
      seats.value = validateSeats(current,list)
    }
    const targets = retry ? failures.value : seats.value
    await loadDay(current,targets,day.value,props.request,signal,(seat,s) => {
      snapshots.value[seat.seatId] = s
    })
  } catch(e) {
    if (!signal.aborted) error.value = message(e)
  } finally {
    if (!signal.aborted) loading.value = false
  }
}
watch(keyword, () => {
  if (!room.value || !filtered.value.includes(room.value)) choose(filtered.value[0])
})
watch(socket, () => { if (chosen.value && !matches(chosen.value)) chosen.value = undefined })
watch(from, () => { if (!ends.value.includes(to.value)) to.value = ends.value[0] ?? '' })
watch(day, () => { if (room.value) void refresh() }, {flush:'sync'})
onMounted(init)
onUnmounted(() => { task?.abort(); clearInterval(timer) })
</script>

<template>
  <section class="finder" aria-label="自习室与座位查询">
    <div class="toolbar panel">
      <label>使用日期<input type="date" v-model="day"></label>
      <label>开始<select v-model="from"><option v-for="h in starts" :key="h">{{ h }}</option></select></label>
      <label>结束<select v-model="to"><option v-for="h in ends" :key="h">{{ h }}</option></select></label>
      <label>插座<select v-model="socket" class="socket">
        <option value="all">全部座位</option><option value="true">有插座</option><option value="false">无插座</option>
      </select></label>
      <button class="primary" @click="init">刷新状态</button>
    </div>
    <div v-if="error" class="error" role="alert">{{ error }} <button class="text-btn" @click="init">重试</button></div>
    <div class="plan">
      <aside class="panel">
        <h2>自习室 <small>{{ filtered.length }} 间</small></h2>
        <input type="search" aria-label="按位置或教室编号搜索" v-model="keyword" :disabled="!rooms.length" placeholder="搜索楼层、教室编号">
        <div class="rooms">
          <button v-for="r in filtered" :key="r.roomId" class="room" :aria-pressed="room?.roomId===r.roomId" @click="choose(r)">
            <strong>{{ r.name }}</strong><span>{{ r.disabled ? '已停用' : r.capacity+' 席' }}</span>
            <small>{{ r.building }} · {{ r.openingWindows[0].start }}–{{ r.openingWindows[0].end }}</small>
          </button>
        </div>
        <p v-if="!filtered.length && !error" role="status">{{ loading ? '正在读取教室…' : '没有匹配的教室' }}</p>
      </aside>
      <div v-if="room" class="panel floor">
        <div class="title">
          <h2>{{ room.name }}</h2>
          <span role="status">{{ loading ? '正在查询座位…' : '符合筛选 '+visible.length+' 席' }}</span>
        </div>
        <p v-if="room.disabled" class="error">管理员已停用该教室，无法预约。</p>
        <p v-if="!starts.length" class="error">开放时间内没有完整的整点时段。</p>
        <p v-else-if="hint" class="hint">{{ hint }}</p>
        <p v-if="start < end" class="hint">{{ (end-start)/3600000 }} 小时 · {{ from === '00:00' ? '前一天' : '' }}{{ campusTime(start-900000).slice(0,5) }} 前可取消 · 单次最多 {{ limit }} 小时</p>
        <p v-for="notice in notices" :key="notice" class="notice">维修提示 · {{ notice }}（不影响预约）</p>
        <p v-if="failures.length && !loading" class="error" role="alert">
          {{ failures.length }} 席状态未知。<button class="text-btn" @click="refresh(true)">重试失败座位</button>
        </p>
        <div class="legend">
          <span v-for="key in (['FREE','PERSONAL','WHOLE_ROOM','RESTRICTION','DISABLED'] as const)" :key="key">
            <i :class="key"></i>{{ states[key] }}
          </span>
          <span>⚡ 有插座</span>
        </div>
        <div class="grid" aria-label="座位图">
          <template v-for="{seat,state} in tiles" :key="seat.seatId">
            <button v-if="matches(seat)" :class="['seat',state]" :aria-pressed="chosen?.seatId===seat.seatId"
              :aria-label="seat.code+'号，'+(seat.hasSocket?'有插座':'无插座')+'，'+states[state]" @click="chosen=seat">
              <b>{{ seat.code }}</b><span v-if="seat.hasSocket" aria-hidden="true">⚡</span>
              <small>{{ states[state] }}</small>
            </button>
            <div v-else class="excluded" aria-hidden="true"></div>
          </template>
        </div>
        <p class="hint">合成演示布局 · 点击座位查看全天时段。空闲仅表示所选时段没有占用或停用。</p>
        <template v-if="chosen">
          <div class="selection">
            <strong>{{ room.roomId }} 教室 · {{ chosen.code }} 号 · {{ from }} – {{ to }}</strong>
            <button class="primary" :disabled="!ready" @click="book">预约此座位</button>
          </div>
          <SeatTimeline v-if="selected" :snapshot="selected" :key="chosen.seatId" :from="start" :to="end"/>
          <p v-else role="status">{{ chosen.code }} 号 · {{ loading ? '正在读取时间轴…' : '暂无可靠的时段信息' }}</p>
        </template>
      </div>
    </div>
  </section>
</template>

<style scoped>
.finder { --ink:#24594a; --line:#d7dfd4 }
.selection { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; padding:14px; background:#edf5ef; margin-bottom:16px; border-radius:9px }
.toolbar,.plan { display:grid; gap:16px; margin-bottom:18px }
.toolbar { padding:16px 20px; align-items:end; grid-template-columns:1.35fr 1fr 1fr 1.2fr auto }
.toolbar label { font-size:14px; font-weight:600; min-width:0 }
.toolbar input,.toolbar select { min-width:0; font-size:16px }
.toolbar button { height:48px }
.plan { grid-template-columns:260px minmax(0,1fr); align-items:start }
aside,.floor { padding:20px; min-width:0 }
h2 { font-size:20px; margin:0 }
aside h2,.title { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap }
.rooms { margin-top:12px; max-height:530px; overflow:auto; padding:3px }
.room { display:grid; grid-template-columns:1fr auto; border:1px solid transparent; background:white; color:inherit; padding:12px 8px; width:100%; text-align:left; border-radius:7px; gap:4px; font-size:15px }
.room small { grid-column:1/-1; font-size:12px }
.room span,.title span { color:var(--ink); font-size:13px }
.room[aria-pressed=true] { border-color:#85ad95; background:#eaf4ec }
.room:hover,.seat:hover { outline:2px solid #528267; outline-offset:-2px }
.legend,.legend span { display:flex; gap:6px; align-items:center; flex-wrap:wrap }
.legend { gap:8px 16px; font-size:13px; margin:18px 0 12px }
.legend i { width:14px; height:14px; border-radius:4px; border:1px solid var(--edge); background:var(--fill) }
.grid { display:grid; grid-template-columns:repeat(10,minmax(0,1fr)); gap:9px }
.seat,.excluded { min-height:55px; border-radius:7px; position:relative }
.seat { background:var(--fill); color:var(--text,#28463b); border:1px solid var(--edge); padding:4px 0; font-size:16px }
.seat small { display:block; font-size:11px; color:inherit }
.seat span { position:absolute; right:5%; top:0; color:#865500; font-weight:bold; font-size:14px }
.seat[aria-pressed=true] { outline:3px solid var(--ink); outline-offset:1px }
.excluded { background:#f4f5f2 }
:deep(.FREE) { --fill:#fff; --edge:#acbcb2 }
:deep(.PERSONAL) { --fill:#dcedff; --edge:#87b2df; --text:#214e82 }
:deep(.WHOLE_ROOM) { --fill:#fff0bd; --edge:#d5ad46; --text:#775014 }
:deep(.RESTRICTION),:deep(.DISABLED) { --fill:#ffe4dd; --edge:#df9991; --text:#8a332b }
:deep(.UNKNOWN),:deep(.LOADING) { --fill:#eef0ed; --edge:#ced4d0; --text:#59665e }
.notice { border-left:3px solid #ae771b; background:#fff8e4; padding:9px 12px; font-size:14px }
@media(max-width:960px) {
  .plan { grid-template-columns:minmax(0,1fr) }
  .rooms { display:flex; max-height:none; gap:8px }
  .room { flex:0 0 200px }
}
@media(max-width:760px) {
  .toolbar { grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px }
  .toolbar label:first-child { grid-column:1/-1 }
  .toolbar button { width:100% }
  .grid { grid-template-columns:repeat(5,minmax(0,1fr)); gap:8px }
  aside,.floor,.toolbar { padding:12px }
  .seat span { right:1%; font-size:12px }
}
</style>
