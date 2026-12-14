<script setup lang="ts">
import { ref, onUnmounted } from 'vue'
import ResourcePeriods from '../booking/ResourcePeriods.vue'
import type { Availability } from '../booking/availability'
import { labels, rebook, reportSeat, type RecordItem } from './history'

const root = '/api/v1/m1'
const account = ref(''), password = ref(''), token = ref('')
const error = ref(''), message = ref(''), busy = ref(false)
const mode = ref<'my'|'report'|'violations'>('my')
const room = ref('101'), seat = ref(''), status = ref(''), from = ref(''), to = ref(''), month = ref('')
const page = ref(1), more = ref(false), loaded = ref(false)
const rows = ref<RecordItem[]>([])
interface Violation { violationId:string; reservationId:string; occurredAt:string; corrected:boolean; correctionReason:string|null; correctedAt?:string }
const violations = ref<Violation[]>([])
const snapshot = ref<Availability>()
const selected = ref<RecordItem>()
const day = ref(''), start = ref(''), end = ref('')
const eligibility = ref<{month:string;canCreate:boolean;violationCount:number;cancellationProgress:'NONE'|'PROCESSING'|'COMPLETED'}>()
const admin = ref(false)
const pending = ref<{key:string; body:object}>()
let disposed = false

async function request<T>(url:string, body?:object, key?:string):Promise<T> {
  const headers = new Headers()
  if (token.value) headers.set('Authorization','Bearer '+token.value)
  if (key) headers.set('Idempotency-Key',key)
  if (body) headers.set('Content-Type','application/json')
  const res = await fetch(url,{method:key?'POST':'GET', headers, cache:'no-store', credentials:'omit',
    body:body ? JSON.stringify(body) : undefined})
  const data = await res.json()
  if (!res.ok) {
    if (res.status===401) clear()
    if (key && pending.value?.key===key && res.status<500) pending.value=undefined
    throw new Error(data.message || '请求未完成，请稍后重试。')
  }
  return data
}
async function run(work:()=>Promise<void>) {
  if (busy.value) return
  busy.value=true
  error.value=message.value=''
  try { await work() }
  catch(e) { error.value=e instanceof TypeError?'网络异常，请重试。':(e as Error).message }
  finally { busy.value=false }
}
function reset() {
  snapshot.value=undefined
  rows.value=[]
  violations.value=[]
  selected.value=undefined
  loaded.value=more.value=false
  page.value=1
}
function clear() {
  reset()
  token.value=password.value=account.value=''
  eligibility.value=undefined
  admin.value=false
  pending.value=undefined
  mode.value='my'
  from.value=to.value=seat.value=status.value=month.value=''
}
async function logout() {
  try { if(token.value) await request('/api/v1/d/sessions/logout',undefined,crypto.randomUUID()) }
  finally { clear() }
}
onUnmounted(()=>{disposed=true;void logout().catch(()=>{})})
async function login() {
  const result=await request<{accessToken:string}>('/api/v1/d/sessions',{account:account.value,password:password.value},crypto.randomUUID())
  password.value=''
  token.value=result.accessToken
  if(disposed) return logout()
  const context=await request<{permissions:string[]}>('/api/v1/d/context')
  admin.value=context.permissions.includes('M1_REPORT_READ')
  await load()
}
async function load(n=1) {
  reset()
  const p=new URLSearchParams({page:String(n),size:'10'})
  if(mode.value==='violations') {
    if(month.value) p.set('month',month.value)
    const result=await request<{items:Violation[];hasMore:boolean}>(root+'/violations/my?'+p)
    violations.value=result.items
    more.value=result.hasMore
  } else {
    if(from.value) p.set('dateFrom',from.value)
    if(to.value) p.set('dateTo',to.value)
    if(status.value) p.set('status',status.value)
    const report=mode.value==='report'
    if(report) {
      if(!from.value || !to.value) throw new Error('请选择查询起止日期。')
      p.set('roomId',room.value)
      if(seat.value) p.set('seatId',reportSeat(room.value,seat.value))
    }
    const result=await request<{items:RecordItem[];hasMore:boolean}>(root+(report?'/reports/reservations?':'/reservations/my?')+p)
    rows.value=result.items
    if (report && from.value===to.value) {
      const range = new URLSearchParams({roomId:room.value, startAt:from.value+'T00:00:00+08:00',
        endAt:from.value+'T23:59:59.999+08:00'})
      if (seat.value) range.set('seatId',reportSeat(room.value,seat.value))
      snapshot.value=await request<Availability>('/api/v1/d/availability?'+range)
    }
    more.value=result.hasMore
  }
  page.value=n
  loaded.value=true
  eligibility.value=await request(root+'/eligibility')
}
async function select(id:string) {
  selected.value=await request<RecordItem>(root+'/reservations/'+encodeURIComponent(id))
  day.value=start.value=end.value=''
}
async function submit() {
  if(!selected.value) return
  pending.value ??= {key:crypto.randomUUID(),body:rebook(selected.value,day.value,start.value,end.value)}
  const {key,body}=pending.value
  const result=await request<{reservationId?:string;status:string}>(root+'/reservations',body,key)
  if(!result.reservationId) {
    message.value='预约确认中，请用原请求再次核实。'
    return
  }
  pending.value=undefined
  message.value='新预约已确认，原记录已保留。'
  from.value=to.value=status.value=''
  mode.value='my'
  await load()
}
</script>

<template>
<section class="seats">
  <div class="page-title"><h1>座位预约</h1>
    <button v-if="token" class="text-btn" :disabled="busy" @click="run(logout)">退出登录</button>
  </div>
  <p v-if="error" class="error" role="alert">{{error}}</p>
  <p v-if="message" class="success" role="status">{{message}}</p>
  <form v-if="!token" class="panel form signin" @submit.prevent="run(login)">
    <h2>登录后查看预约</h2>
    <label>账号<input v-model="account" required autocomplete="username"></label>
    <label>密码<input v-model="password" type="password" required autocomplete="current-password"></label>
    <button class="primary" :disabled="busy">登录</button>
  </form>
  <template v-else>
    <p v-if="eligibility && mode!=='report'" class="panel summary">
      {{eligibility.month}} · 已确认违约 {{eligibility.violationCount}} 次 ·
      {{eligibility.canCreate?'可提交预约':'暂不可新约，请核对权限及未签到记录'}}
      <span v-if="eligibility.cancellationProgress!=='NONE'"> · 预约清理{{eligibility.cancellationProgress==='PROCESSING'?'中':'已完成'}}</span>
    </p>
    <fieldset :disabled="busy || !!pending">
      <form class="panel filters" @submit.prevent="run(()=>load())" @input="reset">
        <label>查询内容<select v-model="mode" @change="reset">
          <option value="my">我的预约</option><option value="violations">违约与更正</option>
          <option v-if="admin" value="report">教室预约记录</option>
        </select></label>
        <label v-if="mode==='violations'">月份<input type="month" v-model="month"></label>
        <template v-else>
          <template v-if="mode==='report'">
            <label>教室<input v-model="room" required pattern="[123]0[123]"></label>
            <label>座位号<input v-model="seat" placeholder="全部座位"></label>
          </template>
          <label>开始日期<input type="date" v-model="from" :required="mode==='report'"></label>
          <label>结束日期<input type="date" v-model="to" :required="mode==='report'"></label>
          <label>状态<select v-model="status"><option value="">全部状态</option>
            <option v-for="(name,value) in labels" :key="value" :value="value">{{name}}</option>
          </select></label>
        </template>
        <button class="primary">查询</button>
      </form>
      <p v-if="mode==='report'">选择同一天可同时查看 D 的占用和停用时间轴。未填写座位号时，时间轴只显示整室限制和占用。</p>
      <ResourcePeriods v-if="snapshot" :snapshot="snapshot" />
      <div v-if="loaded" class="panel results">
        <p v-if="!rows.length && !violations.length">没有符合条件的记录。</p>
        <article v-for="row in rows" :key="row.reservationId">
          <strong>{{row.roomId}} 教室 · {{row.seatId.slice(-2)}} 号</strong>
          <span>{{row.startAt.slice(0,16).replace('T',' ')}} – {{row.endAt.slice(11,16)}}<small v-if="row.actualEndAt"> · 实际结束 {{ row.actualEndAt.slice(11,19) }}</small></span>
          <span>{{labels[row.status]}}</span>
          <button v-if="mode==='my'" class="text-btn" @click="run(()=>select(row.reservationId))">详情与再约</button>
        </article>
        <article v-for="v in violations" :key="v.violationId">
          <span>{{v.occurredAt.slice(0,16).replace('T',' ')}}</span>
          <span>{{v.corrected?'已更正 · '+v.correctionReason:'未签到取消'}}</span>
          <button class="text-btn" @click="run(()=>select(v.reservationId))">关联预约</button>
        </article>
        <div class="pager">
          <button class="text-btn" :disabled="page===1" @click="run(()=>load(page-1))">上一页</button>
          第 {{page}} 页
          <button class="text-btn" :disabled="!more" @click="run(()=>load(page+1))">下一页</button>
        </div>
      </div>
    </fieldset>
    <form v-if="selected" class="panel form" @submit.prevent="run(submit)">
      <h2>再约 {{selected.roomId}} 教室 {{selected.seatId.slice(-2)}} 号座位</h2>
      <p>{{labels[selected.status]}} · {{selected.startAt.slice(0,16).replace('T',' ')}} – {{selected.endAt.slice(11,16)}} {{selected.cancelReason}}</p>
      <p v-if="selected.actualEndAt">实际结束 {{selected.actualEndAt.slice(0,16).replace('T',' ')}}</p>
      <div class="filters">
        <label>新日期<input type="date" v-model="day" required :disabled="!!pending"></label>
        <label>开始<input type="time" step="3600" v-model="start" required :disabled="!!pending"></label>
        <label>结束<input type="time" step="3600" v-model="end" required :disabled="!!pending"></label>
        <button class="primary" :disabled="busy || (!pending && !eligibility?.canCreate)">{{pending?'核实原请求':'提交新预约'}}</button>
      </div>
    </form>
  </template>
</section>
</template>

<style scoped>
fieldset { border:0; padding:0; min-width:0; margin:0 }
.signin { max-width:440px; margin:3rem auto }
.summary,.results { padding:16px 22px }
.filters,article,.pager { display:flex; flex-wrap:wrap; gap:16px; align-items:end }
.filters { padding:18px }
label { display:grid; gap:5px; flex:1; min-width:136px }
article,.pager { align-items:center; justify-content:space-between; padding:14px 0 }
article { border-bottom:1px solid #dce2d8 }
.results,.form { margin-top:18px }
.primary { background:#24594a; color:white; padding:10px 18px; border:0; border-radius:8px }
</style>
