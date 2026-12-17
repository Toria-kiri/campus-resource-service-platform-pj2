<script setup lang="ts">
import { businessNow } from '../businessTime'
import { ref, onMounted, onUnmounted, watch, nextTick } from 'vue'
import { labels, rebook, type RecordItem } from './history'

import type { Request } from './workspace'
import { canAttend, attendanceHint, canCancel, localStamp, type Command, type Intent } from './reservation'
const root = '/api/v1/m1'
const props = defineProps<{ mode: 'my'|'violations'; request: Request; locked: boolean; revision: number }>()
const mode = props.mode
const emit = defineEmits<{ confirm: [intent: Intent]; recover: [command: Command] }>()
const detail = ref<HTMLElement>()
const now = ref(businessNow())
const timer = setInterval(() => now.value = businessNow(),1000)
onUnmounted(() => clearInterval(timer))
const controller = new AbortController()
onUnmounted(() => controller.abort())
const error = ref(''), busy = ref(false)
let refreshQueued = false

const status = ref(''), from = ref(''), to = ref(''), month = ref('')
const page = ref(1), more = ref(false), loaded = ref(false)
const rows = ref<RecordItem[]>([])
interface Violation { violationId:string; reservationId:string; occurredAt:string; corrected:boolean; correctionReason:string|null; correctedAt?:string }
const violations = ref<Violation[]>([])
const selected = ref<RecordItem>()
const day = ref(''), start = ref(''), end = ref('')
const eligibility = ref<{month:string;canCreate:boolean;violationCount:number;cancellationProgress:'NONE'|'PROCESSING'|'COMPLETED'}>()
function request<T>(url:string, body?:object, key?:string) {
  return props.request<T>(url, body, key, controller.signal)
}
async function run(work:()=>Promise<void>) {
  if (busy.value) return
  busy.value=true
  error.value=''
  try { await work() }
  catch(e) { error.value=e instanceof TypeError?'网络异常，请重试。':(e as Error).message }
  finally {
    busy.value=false
    if (refreshQueued && !controller.signal.aborted) {
      refreshQueued=false
      refreshRecords()
    }
  }
}
function reset() {
  rows.value=[]
  violations.value=[]
  selected.value=undefined
  loaded.value=more.value=false
  page.value=1
}
onMounted(() => {
  void run(() => load())
})
async function load(n=1) {
  reset()
  eligibility.value=undefined
  const p=new URLSearchParams({page:String(n),size:'10'})
  if(mode==='violations') {
    if(month.value) p.set('month',month.value)
    const result=await request<{items:Violation[];hasMore:boolean}>(root+'/violations/my?'+p)
    violations.value=result.items
    more.value=result.hasMore
  } else {
    if(from.value) p.set('dateFrom',from.value)
    if(to.value) p.set('dateTo',to.value)
    if(status.value) p.set('status',status.value)
    const result=await request<{items:RecordItem[];hasMore:boolean}>(root+'/reservations/my?'+p)
    rows.value=result.items
    more.value=result.hasMore
  }
  page.value=n
  loaded.value=true
  eligibility.value=await request(root+'/eligibility')
}
async function select(id:string, focus=true) {
  selected.value=undefined
  const row = await request<RecordItem>(root+'/reservations/'+encodeURIComponent(id))
  if (row.reservationId !== id) throw new Error('预约详情与所选记录不一致，请刷新。')
  selected.value=row
  if (!focus) return
  day.value=start.value=end.value=''
  await nextTick()
  detail.value?.focus({preventScroll:true})
  detail.value?.scrollIntoView({block:'start'})
}
function submit() {
  if (!selected.value || props.locked) return
  try {
    emit('confirm',{kind:'M104',seat:rebook(selected.value,day.value,start.value,end.value)})
  } catch(e) {
    error.value=(e as Error).message
  }
}
function refreshRecords() {
  if (busy.value) {
    refreshQueued = true
    return
  }
  const id = selected.value?.reservationId
  void run(async () => {
    await load(page.value)
    if (id) await select(id,false)
  })
}
watch(() => props.revision, refreshRecords)
// 到达操作边界后重新获取后端允许的动作，不靠浏览器时间自行授权。
watch(now, (current, previous) => {
  if (mode !== 'my' || props.locked) return
  const records = selected.value ? [...rows.value,selected.value] : rows.value
  const crossed = records.some(row => {
    if (row.resourceOperation) return false
    const start = Date.parse(row.startAt)
    const edges = row.status === 'RESERVED' ? [start - 900000,start + 900000]
      : row.status === 'CHECKED_IN' ? [start,Date.parse(row.endAt)] : []
    return edges.some(edge => previous < edge && edge <= current)
  })
  if (crossed) refreshRecords()
})
</script>

<template>
<section class="seats">
  <p v-if="error" class="error" role="alert">{{error}}</p>
  <p v-if="busy" role="status">正在读取预约…</p>
    <header>
      <h2>{{ mode==='my'?'我的预约与历史':'违约与更正' }}</h2>
      <button class="text-btn" :disabled="busy" @click="refreshRecords">刷新记录与资格</button>
    </header>
    <div v-if="eligibility" class="panel summary">
      当月资格 ·
      {{eligibility.month}} · 已确认违约 {{eligibility.violationCount}} 次 <strong>
      {{eligibility.canCreate?'可提交预约':'暂不可新约，请核对权限及未签到记录'}}</strong>
      <span v-if="eligibility.cancellationProgress!=='NONE'"> · 预约清理{{eligibility.cancellationProgress==='PROCESSING'?'中':'已完成'}}</span>
      <p v-if="mode==='violations'">当月累计三次未签到，将暂停当月新预约并清理有效预约。自动更正后重新计算资格，已取消的预约不会恢复。</p>
    </div>
    <fieldset :disabled="busy">
      <form class="panel filters" @submit.prevent="run(()=>load())" @input="reset">
        <label v-if="mode==='violations'">记录月份（留空查全部）<input type="month" v-model="month"></label>
        <template v-else>
          <label>开始日期<input type="date" v-model="from"></label>
          <label>结束日期<input type="date" v-model="to"></label>
          <label>状态<select v-model="status"><option value="">全部状态</option>
            <option v-for="(name,value) in labels" :key="value" :value="value">{{name}}</option>
          </select></label>
        </template>
        <button class="primary">查询</button>
      </form>
      <div v-if="loaded" class="panel results">
        <p v-if="!rows.length && !violations.length">没有符合条件的记录。</p>
        <article v-for="row in rows" :key="row.reservationId">
          <strong>{{row.roomId}} 教室 · {{row.seatId.slice(-2)}} 号</strong>
          <span>{{row.startAt.slice(0,16).replace('T',' ')}} – {{row.endAt.slice(11,16)}}<small v-if="row.actualEndAt"> · 实际结束 {{ row.actualEndAt.slice(11,19) }}</small></span>
          <span>{{row.resourceOperation?.operationType==='M107'?'取消处理中':
            row.resourceOperation?.operationType==='M109'?'提前结束处理中':labels[row.status]}}</span>
          <button v-if="mode==='my' && canAttend(row,now)" class="primary" :disabled="locked"
            @click="emit('confirm',{kind:row.status==='RESERVED'?'M108':'M109',seat:row})">
            {{ row.status==='RESERVED'?'签到':'提前结束' }}
          </button>
          <button v-if="mode==='my'" class="text-btn" @click="run(()=>select(row.reservationId))">预约详情</button>
        </article>
        <article v-for="v in violations" :key="v.violationId">
          <span>{{v.occurredAt.slice(0,16).replace('T',' ')}}</span>
          <div v-if="v.corrected" class="correction">
            <strong>已自动更正 · 不计违约</strong>
            <div>{{v.correctionReason}}</div>
            <small v-if="v.correctedAt">更正时间 {{localStamp(Date.parse(v.correctedAt))}}</small>
          </div>
          <strong v-else>未签到取消 · 计入当月</strong>
          <button class="text-btn" @click="run(()=>select(v.reservationId))">关联预约</button>
        </article>
        <div class="pager">
          <button class="text-btn" :disabled="page===1" @click="run(()=>load(page-1))">上一页</button>
          第 {{page}} 页
          <button class="text-btn" :disabled="!more" @click="run(()=>load(page+1))">下一页</button>
        </div>
      </div>
    </fieldset>
    <section v-if="selected" ref="detail" tabindex="-1" class="panel form detail">
      <h2>{{selected.roomId}} 教室 · {{selected.seatId.slice(-2)}} 号座位</h2>
      <strong>{{labels[selected.status]}}</strong>
      <p>预约时间　{{localStamp(Date.parse(selected.startAt))}} – {{selected.endAt.slice(11,16)}}</p>
      <p v-if="selected.checkedInAt">签到时间　{{selected.checkedInAt.slice(0,19).replace('T',' ')}}</p>
      <p v-if="selected.actualEndAt">实际结束　{{selected.actualEndAt.slice(0,19).replace('T',' ')}}</p>
      <p v-if="selected.cancelReason">取消原因　{{ selected.cancelReason==='NO_SHOW'?'未签到取消':selected.cancelReason==='THIRD_NO_SHOW'?'当月累计三次未签到':selected.cancelReason }}</p>
      <small>预约编号　{{selected.reservationId}}</small>
      <p v-if="attendanceHint(selected,now)" class="hint">{{attendanceHint(selected,now)}}</p>
      <div v-if="selected.resourceOperation">
        <button v-if="selected.resourceOperation.operationType==='M109'" class="text-btn" :disabled="locked"
          @click="emit('recover',{kind:'M109',seat:selected,key:selected.resourceOperation.requestId})">核实提前结束结果</button>
        正在处理预约变更，请勿重复提交。
        <button v-if="selected.resourceOperation.operationType==='M107'" class="text-btn" :disabled="locked"
          @click="emit('recover',{kind:'M107',seat:selected,key:selected.resourceOperation.requestId})">核实取消结果</button>
      </div>
      <button v-else-if="canAttend(selected,now)" class="primary" :disabled="locked || busy"
        @click="emit('confirm',{kind:selected.status==='RESERVED'?'M108':'M109',seat:selected})">
        {{ selected.status==='RESERVED'?'签到':'提前结束' }}
      </button>
      <div v-else-if="selected.status==='RESERVED'" class="cancel-row">
        <span>取消须早于 {{localStamp(Date.parse(selected.startAt)-900000)}}</span>
        <button v-if="canCancel(selected,now)" class="cancel" :disabled="locked || busy"
          @click="emit('confirm',{kind:'M107',seat:selected})">取消预约</button>
        <span v-else>当前不可取消</span>
      </div>
      <form @submit.prevent="submit">
        <h3>再约此座位</h3>
        <p>请选择新的整点时段。提交时将重新检查资格和座位，原记录保持不变。</p>
        <div class="filters">
          <label>新日期<input type="date" v-model="day" required></label>
          <label>开始<input type="time" step="3600" v-model="start" required></label>
          <label>结束<input type="time" step="3600" v-model="end" required></label>
          <button class="primary" :disabled="busy || locked || !eligibility?.canCreate">提交新预约</button>
        </div>
      </form>
    </section>
</section>
</template>

<style scoped>
header { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px; margin-bottom:14px }
header h2 { font-size:20px; margin:0 }
.summary { margin-bottom:16px; line-height:1.7 }
.summary p { margin:6px 0 0; font-size:14px }
.correction,.hint { color:#24594a; line-height:1.6; background:#eef5ee; border-radius:8px; padding:10px 14px }
.detail small { overflow-wrap:anywhere }
.cancel-row { display:flex; flex-wrap:wrap; justify-content:space-between; gap:12px; align-items:center; margin:16px 0 }
.cancel { border:1px solid #a64734; background:white; color:#923928; border-radius:6px; padding:8px 16px }
.detail form { border-top:1px solid #dce2d8; padding-top:18px; margin-top:20px }
.detail .filters { padding:0 }
.detail p { margin:8px 0 }
.detail { scroll-margin-top:16px }
fieldset { border:0; padding:0; min-width:0; margin:0 }

.summary strong { display:inline-block; margin-inline-start:10px; color:#24594a }
@media(max-width:520px) { .summary strong { display:block; margin:4px 0 0 } }
.summary,.results { padding:16px 22px }
.filters,article,.pager { display:flex; flex-wrap:wrap; gap:16px; align-items:end }
.filters { padding:18px }
label { display:grid; gap:5px; flex:1; min-width:136px }
article,.pager { align-items:center; justify-content:space-between; padding:14px 0 }
article { border-bottom:1px solid #dce2d8 }
.results,.form { margin-top:18px }
.primary { background:#24594a; color:white; padding:10px 18px; border:0; border-radius:8px }
</style>
