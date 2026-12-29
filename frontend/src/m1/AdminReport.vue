<script setup lang="ts">
import { onUnmounted, reactive, ref, shallowRef } from 'vue'
import { campusDate } from '../booking/availability'
import ResourcePeriods from '../booking/ResourcePeriods.vue'
import { labels } from './history'
import { loadReport, shiftDay, type Filters } from './report'
import {allowedIn,type Permissions} from '../permissions'
import type { Request } from './workspace'

const props = defineProps<{request:Request;context:Permissions}>()
const rooms = props.context.roomScopes.filter(room=>allowedIn(props.context,room,'M1_REPORT_READ','M1_SEAT_REPORT','M1_ROOM_REPORT'))
const today = campusDate()
const filters = reactive<Filters>({room:rooms[0]??'',seat:'',from:today,to:today,status:''})
const day = ref(today), busy = ref(false), error = ref('')
const result = shallowRef<Awaited<ReturnType<typeof loadReport>>>()
const controller = new AbortController()
onUnmounted(() => controller.abort())

function refreshDemo() {
  if (result.value) void search(result.value.records.page, day.value)
}
window.addEventListener('demo-change', refreshDemo)
onUnmounted(() => window.removeEventListener('demo-change', refreshDemo))
function clear() {
  result.value = undefined
  error.value = ''
}
async function search(page=1, target=filters.from) {
  if (busy.value) return
  clear()
  busy.value = true
  try {
    result.value = await loadReport(props.request,{...filters},page,target,controller.signal)
    day.value = target
  } catch (e) {
    error.value = e instanceof TypeError || e instanceof DOMException
      ? '请求未完成，请检查网络后重试。' : (e as Error).message
  } finally { busy.value = false }
}
</script>

<template>
  <section class="report">
    <h2>教室预约与资源状态</h2>
    <fieldset :disabled="busy">
      <form class="panel query" @input="clear" @submit.prevent="search()">
        <label>教室编号<select v-model="filters.room" required @change="filters.seat='';clear()"><option v-for="room in rooms" :key="room">{{room}}</option></select></label>
        <label v-if="allowedIn(context,filters.room,'M1_SEAT_REPORT','M1_REPORT_READ')">座位号<input :required="!allowedIn(context,filters.room,'M1_ROOM_REPORT','M1_REPORT_READ')" v-model.trim="filters.seat" inputmode="numeric"  :placeholder="allowedIn(context,filters.room,'M1_ROOM_REPORT','M1_REPORT_READ')?'全部座位':'请输入座位号'"></label>
        <label>开始日期<input type="date" v-model="filters.from" required></label>
        <label>结束日期<input type="date" v-model="filters.to" required></label>
        <label>预约状态<select v-model="filters.status">
          <option value="">全部状态</option>
          <option v-for="(label,status) in labels" :key="status" :value="status">{{label}}</option>
        </select></label>
        <button class="primary">查询</button>
      </form>
    </fieldset>
    <p v-if="busy" role="status">正在核实预约与资源状态…</p>
    <p v-else-if="error" role="alert" class="error">{{error}}</p>
    <template v-else-if="result">
      <section class="panel list">
        <div class="bar">
          <h3>{{filters.room}} 教室 · 个人预约</h3>
          <small>{{filters.from}} 至 {{filters.to}} · 北京时间</small>
        </div>
        <p v-if="!result.records.items.length">没有符合条件的个人预约。整室占用和维修请查看下方时间轴。</p>
        <article v-for="row in result.records.items" :key="row.reservationId">
          <strong>{{row.seatId.slice(-2)}} 号座位</strong>
          <span>{{row.startAt.slice(0,10)}}　{{row.startAt.slice(11,16)}} – {{row.endAt.slice(11,16)}}
            <small v-if="row.actualEndAt">实际结束 {{row.actualEndAt.slice(0,19).replace('T',' ')}}</small>
          </span>
          <b :class="{active:row.status==='RESERVED' || row.status==='CHECKED_IN'}">{{labels[row.status]}}</b>
          <button class="text-btn" @click="filters.seat=row.seatId.slice(-2); search(1,row.startAt.slice(0,10))">查此座位</button>
        </article>
        <div class="pager">
          <button class="text-btn" :disabled="result.records.page===1" @click="search(result.records.page-1,day)">上一页</button>
          第 {{result.records.page}} 页
          <button class="text-btn" :disabled="!result.records.hasMore" @click="search(result.records.page+1,day)">下一页</button>
        </div>
      </section>
      <section class="panel daily">
        <div class="bar">
          <h3>资源时间轴</h3>
          <div class="pager">
            <button class="text-btn" :disabled="day===filters.from" @click="search(result.records.page,shiftDay(day,-1))">前一天</button>
            <input aria-label="时间轴日期" type="date" :min="filters.from" :max="filters.to" :value="day"
              @change="search(result.records.page,($event.target as HTMLInputElement).value)">
            <button class="text-btn" :disabled="day===filters.to" @click="search(result.records.page,shiftDay(day,1))">后一天</button>
          </div>
        </div>
        <p>{{filters.seat?'包含该座位及整室的占用、停用和维修提示。':'仅显示整室状态。输入座位号可查个人占用和单座维修。'}}
          预约状态筛选只影响上方列表。普通维修提示不阻止预约，未发现阻断也需核对开放时间。</p>
        <div v-if="result.warning" role="alert" class="error">{{result.warning}}
          <button class="text-btn" @click="search(result.records.page,day)">重新核实</button>
        </div>
        <ResourcePeriods v-else-if="result.snapshot" :snapshot="result.snapshot" report />
      </section>
    </template>
  </section>
</template>

<style scoped>
.report { display:grid; gap:18px; grid-template-columns:minmax(0,1fr) }
fieldset,h2,h3 { margin:0; padding:0; border:0; min-width:0 }
h2 { font-size:22px }
h3 { font-size:18px }
.query,.list,.daily { padding:clamp(14px,2vw,24px) }
.query { display:grid; grid-template-columns:1fr 1fr 1.5fr 1.5fr 1.2fr auto; gap:12px; align-items:end }
label { display:grid; gap:6px; min-width:0 }
input,select { min-width:0; width:100%; height:44px }
.primary { background:#204d40; color:white; height:44px; padding:0 24px; border:0; border-radius:8px }
.bar,.pager { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap }
.pager input { width:auto }
.list .pager { justify-content:center; margin-top:14px; gap:24px }
article { display:grid; grid-template-columns:1fr 2fr 1fr auto; gap:12px; align-items:center; padding:12px 0; border-bottom:1px solid #dce2d8; font-variant-numeric:tabular-nums }
small { display:block; color:#53665e }
b { font-size:14px; justify-self:start; color:#535f5a; background:#eef0ee; padding:5px 10px; border-radius:6px }
.active { color:#205a43; background:#e0f0e6 }
p { line-height:1.7; font-size:14px }
@media(max-width:1000px) { .query { grid-template-columns:repeat(3,minmax(0,1fr)) } }
@media(max-width:680px) {
  .query { grid-template-columns:repeat(2,minmax(0,1fr)) }
  article { grid-template-columns:1fr auto; gap:6px }
  article span { grid-column:1/-1; grid-row:2 }
  article b { grid-row:1; grid-column:2 }
  article button { justify-self:start }
}
</style>
