<script setup lang="ts">
import {allowedIn,type Permissions} from '../permissions'
import { businessNow } from '../businessTime'
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { RequestError, type Request } from './workspace'
import { prepare, readSettings, root, saveChange, validDisplay,
  type Change, type DisplayCode, type Edit, type Policy, type Receipt, type Room } from './admin'

const props = defineProps<{request:Request; display:boolean;context:Permissions}>()
const rooms = ref<Room[]>([]), policy = ref<Policy>(), id = ref('')
const room = computed(() => rooms.value.find(item => item.roomId === id.value))
const can=(action:string)=>allowedIn(props.context,id.value,action,'ROOM_MANAGE')
const globalEdit=computed(()=>props.context.permissions.includes('ROOM_POLICY_EDIT')||
  (rooms.value.length===9&&rooms.value.every(r=>allowedIn(props.context,r.roomId,'ROOM_MANAGE'))))
const start = ref(''), end = ref(''), hours = ref(0)
const busy = ref(false), error = ref(''), message = ref('')
const dialog = ref<HTMLDialogElement>(), edit = shallowRef<Edit>(), reason = ref('')
const pending = shallowRef<Change>(), receipt = ref<Receipt>(), code = ref<DisplayCode>()
const feedback = ref<HTMLElement>()
watch([error,message], () => {
  if (error.value || message.value) feedback.value?.scrollIntoView({block:'nearest'})
}, {flush:'post'})
const controller = new AbortController()
const signal = () => AbortSignal.any([controller.signal,AbortSignal.timeout(15000)])
const locked = computed(() => busy.value || !!pending.value)
const timeFormat = new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium'})
function hide() { code.value = undefined }
function visibility() { if (document.hidden) hide() }
const timer = setInterval(() => {
  if (code.value && !validDisplay(code.value,id.value,businessNow())) {
    hide()
    error.value = '签到码已过期，请重新读取。'
  }
}, 500)
onMounted(() => {
  document.addEventListener('visibilitychange',visibility)
  void refresh()
})
onUnmounted(() => {
  controller.abort()
  clearInterval(timer)
  document.removeEventListener('visibilitychange',visibility)
  hide()
})

function select(value:string) {
  hide()
  id.value = value
  const window = room.value?.openingWindows[0]
  start.value = window?.start ?? ''
  end.value = window?.end ?? ''
}

async function load() {
  hide()
  rooms.value = []
  policy.value = undefined
  try {
    if(!props.display && props.context.permissions.includes('ROOM_POLICY_EDIT') &&
      !props.context.permissions.some(p=>['ROOM_MANAGE','ROOM_CONFIG_READ','ROOM_ENABLE','ROOM_DISABLE','ROOM_WINDOW_EDIT','ROOM_STOP_READ'].includes(p))){
      const value=await props.request<Policy>(root+'/reservation-policy',undefined,undefined,signal())
      policy.value=value
      hours.value=value.maxHours
      return
    }
    const data = await readSettings(props.request,props.display,signal())
    rooms.value = data.rooms.filter(r=>props.display
      ? allowedIn(props.context,r.roomId,'ROOM_CODE_DISPLAY')
      : allowedIn(props.context,r.roomId,'ROOM_MANAGE','ROOM_CONFIG_READ','ROOM_ENABLE','ROOM_DISABLE','ROOM_WINDOW_EDIT','ROOM_STOP_READ'))
    policy.value = data.policy
    hours.value = data.policy?.maxHours ?? 0
    if(rooms.value.length)select(room.value ? id.value : rooms.value[0].roomId)
  } catch (e) {
    error.value += ' ' + (e instanceof RequestError ? e.message : '未能读取当前配置，请刷新重试。')
  }
}
async function refresh() {
  if (locked.value) return
  busy.value = true
  error.value = message.value = ''
  await load()
  busy.value = false
}
async function show() {
  if (locked.value || !room.value) return
  hide()
  busy.value = true
  error.value = ''
  const target = id.value
  try {
    const data = await props.request<DisplayCode>(root+'/rooms/'+encodeURIComponent(target)+'/check-in-code',
      undefined,undefined,signal())
    if (!validDisplay(data,target,businessNow())) throw new Error()
    if (!document.hidden && !controller.signal.aborted && target === id.value) code.value = data
  } catch (e) {
    error.value = e instanceof RequestError ? e.message : '无法核实当日签到码，请校准设备时间后重试。'
  } finally { busy.value = false }
}

function confirm(item:Edit) {
  if (locked.value) return
  edit.value = item
  reason.value = error.value = message.value = ''
  dialog.value?.showModal()
}
function send() {
  if (!edit.value || locked.value || !reason.value.trim()) return
  dialog.value?.close()
  try {
    pending.value = {...prepare(edit.value,reason.value),key:crypto.randomUUID()}
    void execute()
  } catch (e) { error.value = (e as Error).message }
}
async function execute() {
  if (!pending.value || busy.value) return
  busy.value = true
  error.value = ''
  const change = pending.value
  try {
    const result = await saveChange(props.request,change,signal())
    if (result) receipt.value = result
    pending.value = undefined
    message.value = '已收到保存回执。下方配置以重新读取的结果为准。'
  } catch (e) {
    if (e instanceof RequestError && [400,403,404,409,422].includes(e.status)) {
      pending.value = undefined
      error.value = e.message + (e.status === 409 ? ' 本次未保存，请核对最新配置和已有占用。' : '')
    } else {
      error.value = '保存结果尚未确认，请使用原请求重试。离开页面后请重新核对配置。'
    }
  } finally {
    if (!pending.value && !controller.signal.aborted) {
      await load()
      feedback.value?.scrollIntoView({block:'nearest'})
    }
    busy.value = false
  }
}
</script>

<template>
  <div class="admin">
    <div class="bar">
      <h2>{{ display?'教室签到码':'教室配置' }}</h2>
      <button class="text-btn" :disabled="locked" @click="refresh">刷新教室状态</button>
    </div>
    <div v-if="busy || message || error" ref="feedback">
      <p v-if="busy" role="status">正在连接教室服务…</p>
      <p v-if="message" class="success" role="status">{{message}}</p>
      <div v-if="error" class="error" role="alert">{{error}}
        <button v-if="pending" class="text-btn" :disabled="busy" @click="execute">原请求重试</button>
      </div>
    </div>
    <section v-if="receipt" class="panel receipt">
      <strong>{{receipt.room.roomId}} 教室 · 最近一次{{ receipt.room.disabled?'停用':'启用' }}回执</strong>
      <p>生效时间 {{timeFormat.format(new Date(receipt.effectiveAt))}}（北京）</p>
      <template v-if="receipt.room.disabled">
        <p>停用已生效 · 提交时取消协调{{receipt.coordinationStatus==='PROCESSING'?'处理中':'已完成'}}</p>
        <small>协调编号 {{receipt.coordinationId}} · 此处仅显示提交时的结果，刷新教室状态无法核实后续取消和邮件送达。</small>
      </template>
      <p v-else>本次启用无需取消预约。旧预约不会恢复。</p>
    </section>
    <div v-if="room" class="layout">
      <aside class="panel">
        <h3>选择教室</h3>
        <div class="choices">
          <button v-for="item in rooms" :key="item.roomId" :disabled="locked"
            :aria-pressed="item.roomId===id" @click="select(item.roomId); error=message=''">
            <b>{{item.roomId}}</b><small>{{item.disabled?'已停用':'已启用'}}</small>
          </button>
        </div>
      </aside>
      <section v-if="display" class="panel screen">
        <h3>{{id}} 教室 · 当日签到码</h3>
        <template v-if="code">
          <output>{{ code.code }}</output>
          <p>{{code.validDate}} 有效 · 北京时间次日零点失效</p>
          <button class="primary" @click="hide">隐藏签到码</button>
        </template>
        <template v-else>
          <p>请确认正在本教室展示，切换教室或隐藏页面后需重新读取。</p>
          <button class="primary" :disabled="locked" @click="show">显示当日签到码</button>
        </template>
      </section>
      <div v-else class="cards">
        <section class="panel">
          <div class="bar">
            <h3>{{id}} 教室 · {{room.disabled?'已停用':'已启用'}}</h3>
            <button v-if="can(room.disabled?'ROOM_ENABLE':'ROOM_DISABLE')" :class="room.disabled?'primary':'danger'" :disabled="locked" @click="confirm({kind:'status',room})">
              {{room.disabled?'启用教室':'停用教室'}}
            </button>
          </div>
          <p>{{room.disabled?'启用不会恢复旧预约，也不会解除维修限制。':'停用立即阻止新预约，并发起已有预约的取消处理。'}}</p>
          <form v-if="can('ROOM_WINDOW_EDIT')" @submit.prevent="confirm({kind:'opening',room,start,end})">
            <h3>每日开放时间</h3>
            <p>北京时间 · 当天结束。缩短时间若影响已有占用，系统将拒绝保存。</p>
            <div class="fields">
              <label>开放<input type="time" required v-model="start"></label>
              <label>关闭<input type="time" required v-model="end"></label>
              <button class="primary" :disabled="locked || (start===room.openingWindows[0].start && end===room.openingWindows[0].end)">保存时间</button>
            </div>
          </form>
        </section>

      </div>
    </div>
        <form v-if="policy && globalEdit" class="panel" @submit.prevent="confirm({kind:'hours',policy,hours})">
          <h3>全校个人预约上限</h3>
          <p>此项设置影响全校。只影响之后的新预约，已预约的时长不变。</p>
          <div class="fields">
            <label>每次最多（小时）<input v-model.number="hours" type="number" required min="1" step="1"></label>
            <button class="primary" :disabled="locked || hours===policy.maxHours">保存上限</button>
          </div>
        </form>
    <dialog ref="dialog" aria-labelledby="change-title">
      <form v-if="edit" @submit.prevent="send">
        <h3 id="change-title">确认配置变更</h3>
        <p v-if="edit.kind==='hours'">全校单次预约上限从 {{edit.policy.maxHours}} 改为 {{edit.hours}} 小时，仅影响新预约。</p>
        <p v-else-if="edit.kind==='opening'">{{edit.room.roomId}} 教室从 {{edit.room.openingWindows[0].start}} – {{edit.room.openingWindows[0].end}} 改为 {{edit.start}} – {{edit.end}}。</p>
        <p v-else-if="edit.room.disabled">启用 {{edit.room.roomId}} 教室。已取消的预约不会恢复，维修限制仍然有效。</p>
        <p v-else>立即停用 {{edit.room.roomId}} 教室。受影响的个人和整室预约需取消，并通知学生，不记学生违约。取消和通知可能稍后才完成。</p>
        <label>变更原因<input v-model="reason" required placeholder="请说明本次变更的原因"></label>
        <div class="bar">
          <button type="button" class="text-btn" @click="dialog?.close()">返回修改</button>
          <button :class="edit.kind==='status' && !edit.room.disabled?'danger':'primary'" :disabled="locked || !reason.trim()">确认保存</button>
        </div>
      </form>
    </dialog>
  </div>
</template>

<style scoped>
.admin,.cards { display:grid; gap:18px; min-width:0 }
.layout { display:grid; grid-template-columns:minmax(240px,1fr) minmax(0,2fr); gap:18px; align-items:start }
.bar,.fields { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:14px }
.fields { align-items:end }
.panel,dialog { padding:clamp(16px,2vw,26px); min-width:0 }
h2,h3,p { margin:0 }
h3 { font-size:18px }
p { margin:12px 0; line-height:1.65; font-size:14px }
label { display:grid; gap:6px; min-width:0; flex:1 }
input { width:100%; min-width:0 }
.choices { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:8px; margin-top:16px }
.choices button { display:grid; gap:6px; padding:12px 0; border:1px solid #d5dfd7; border-radius:10px; background:white; color:#365c51 }
.choices b { font-size:18px }
.choices [aria-pressed=true],.primary,.screen { background:#204d40; color:white }
.primary,.danger { padding:11px 16px; border:0; border-radius:8px }
.danger { background:#963c2c; color:white }
section form { border-top:1px solid #dce2d8; padding-top:18px; margin-top:18px }
.screen { text-align:center; padding-block:48px }
.screen button { background:white; color:#204d40 }
output { display:block; font:600 clamp(38px,8vw,92px)/1.6 monospace; letter-spacing:.08em }
.receipt { border-left:4px solid #357663 }
dialog { width:min(420px,92vw); border:0; border-radius:14px; color:#20362f }
dialog::backdrop { background:#102e26a8 }
dialog .bar { margin-top:20px }
@media(max-width:760px) {
  .layout { grid-template-columns:minmax(0,1fr) }
  .fields { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)) }
  .fields button { grid-column:1/-1 }
}
</style>
