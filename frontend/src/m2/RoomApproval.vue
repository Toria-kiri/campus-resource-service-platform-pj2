<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import ResourcePeriods from '../booking/ResourcePeriods.vue'
import type { Availability } from '../booking/availability'
import { call, filters, isoWindow, RequestError } from './api'

type Page<T> = { items: T[]; hasMore: boolean }
type Context = { permissions: string[] }
type Room = { roomId: string; name: string; building: string; effectiveCapacity: number }
type Operation = { requestId: string; status: string; error?: { message: string } }
type Application = {
  applicationId: string
  roomId: string
  startAt: string
  endAt: string
  purpose: string
  participantCount: number
  submittedAt: string
  status: string
  version: number
  currentStage: number | null
  deadlineAt: string | null
  cancelReason: string | null
  resourceOperation?: Operation
  approvalRecords: { stage: number; decision: string; decidedAt: string; comment?: string }[]
}
const root = '/api/v1/m2'
const d = '/api/v1/d'
const token = ref('')
const context = ref<Context>()
const credentials = reactive({ account: '', password: '', email: '' })
const registerMode = ref(false)
const section = ref<'apply' | 'mine' | 'review'>('mine')
const booking = reactive({ roomId: '', date: '', start: '09:00', end: '10:00', purpose: '', count: 1 })
const query = reactive({ dateFrom: '', dateTo: '', status: '', stage: 1, view: 'PENDING', roomId: '' })
const roomList = ref<Room[]>([])
const snapshot = ref<Availability>()
const items = ref<Application[]>([])
const selected = ref<Application>()
const pending = ref<Operation>()
const page = ref(1)
const more = ref(false)
const comment = ref('')
const busy = ref(false)
const message = ref('')
const error = ref('')
const actionKeys = new Map<string, string>()
const mayApply = computed(() => context.value?.permissions.includes('M2_APPLY'))
const reviewerStages = computed(() => [1, 2].filter(i => context.value?.permissions.includes('M2_APPROVE_L' + i)))
const room = computed(() => roomList.value.find(r => r.roomId === booking.roomId))
const statuses: Record<string, string> = {
  PENDING_L1: '待一级审批', PENDING_L2: '待二级审批', CONFIRMING: '最终确认中', APPROVED: '已批准',
  REJECTED: '已驳回', EXPIRED: '已过期', WITHDRAWN: '已撤销', CONFLICT_FAILED: '占用冲突',
  COMPLETED: '已完成', SYSTEM_CANCELLED: '因停用取消',
}
const canWithdraw = computed(() => selected.value && !pending.value && (
  selected.value.status.startsWith('PENDING') ||
  (selected.value.status === 'APPROVED' && Date.now() < Date.parse(selected.value.startAt))
))
function displayTime(value: string) {
  return new Date(value).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false })
}
async function run(work: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  try { await work() } catch (err) { error.value = (err as Error).message } finally { busy.value = false }
}
async function write<T>(path: string, body: object, identity = token.value) {
  const scope = path + (identity ? JSON.stringify(body) : credentials.account)
  const key = actionKeys.get(scope) || crypto.randomUUID()
  actionKeys.set(scope, key)
  const data = await call<T>(path, identity, 'POST', body, key)
  actionKeys.delete(scope)
  return data
}
async function authenticate() {
  if (registerMode.value) {
    await write(d + '/accounts/students', {
      studentNumber: credentials.account, password: credentials.password, email: credentials.email,
    }, '')
    credentials.password = ''
    registerMode.value = false
    message.value = '账号已创建，请登录。'
    return
  }
  const session = await write<{ accessToken: string }>(d + '/sessions', {
    account: credentials.account, password: credentials.password,
  }, '')
  credentials.password = ''
  try {
    context.value = await call<Context>(d + '/context', session.accessToken)
    token.value = session.accessToken
    query.stage = reviewerStages.value[0] || 1
    await switchTo(mayApply.value ? 'apply' : 'mine')
  } catch (err) {
    if (!token.value) await call(d + '/sessions/logout', session.accessToken, 'POST', undefined, crypto.randomUUID()).catch(() => {})
    throw err
  }
}
async function logout() {
  try {
    await call(d + '/sessions/logout', token.value, 'POST', undefined, crypto.randomUUID())
  } catch (err) {
    if (!(err instanceof RequestError) || err.status !== 401) throw err
  }
  token.value = ''
  context.value = undefined
  actionKeys.clear()
  items.value = []
  selected.value = undefined
  pending.value = undefined
  snapshot.value = undefined
}
async function switchTo(target: typeof section.value) {
  section.value = target
  selected.value = undefined
  pending.value = undefined
  items.value = []
  if (target === 'apply') {
    roomList.value = (await call<Page<Room>>(root + '/rooms?size=100', token.value)).items
    booking.roomId = roomList.value[0]?.roomId || ''
  } else await load(1)
}
async function load(next: number) {
  const mine = section.value === 'mine'
  const criteria = { dateFrom: query.dateFrom, dateTo: query.dateTo, page: next }
  const args = mine ? { ...criteria, status: query.status } :
    { ...criteria, stage: query.stage, view: query.view, roomId: query.roomId }
  const path = mine ? '/applications/my' : '/approvals/tasks'
  const result = await call<Page<Application>>(root + path + filters(args as Record<string, string | number>), token.value)
  page.value = next
  items.value = result.items
  more.value = result.hasMore
}
async function open(id: string) {
  const result = await call<Application>(root + '/applications/' + encodeURIComponent(id), token.value)
  selected.value = result
  pending.value = result.resourceOperation
}
async function preview() {
  snapshot.value = undefined
  snapshot.value = await call<Availability>(root + '/availability' + filters({
    roomId: booking.roomId, ...isoWindow(booking.date, booking.start, booking.end),
  }), token.value)
}
async function apply() {
  const value = await write<Application>(root + '/applications', {
    roomId: booking.roomId, ...isoWindow(booking.date, booking.start, booking.end),
    purpose: booking.purpose, participantCount: booking.count,
  })
  section.value = 'mine'
  selected.value = value
  pending.value = undefined
  snapshot.value = undefined
  await load(1)
  message.value = '申请已送审，请在我的申请查看进度。'
}
async function decide(action: 'withdraw' | 'APPROVE' | 'REJECT') {
  if (!selected.value) return
  if (action === 'withdraw' && !window.confirm('撤销后无法恢复原申请。确定撤销？')) return
  const value = selected.value
  const path = root + '/applications/' + encodeURIComponent(value.applicationId)
  const body = { expectedVersion: value.version }
  let result: Application | Operation
  try {
    result = action === 'withdraw' ? await write(path + '/withdraw', body) :
      await write(path + '/decisions', { ...body, stage: value.currentStage, decision: action, comment: comment.value })
  } catch (err) {
    await open(value.applicationId).catch(() => {})
    throw err
  }
  comment.value = ''
  if ('requestId' in result) {
    pending.value = result
    message.value = '操作已受理，正在核实资源结果。'
  } else {
    await open(value.applicationId)
    await load(page.value)
    message.value = '处理结果已更新。'
  }
}
async function refreshOperation() {
  if (!pending.value || !selected.value) return
  const result = await call<Operation>(root + '/operations/' + encodeURIComponent(pending.value.requestId), token.value)
  if (['SUCCEEDED', 'FAILED', 'CANCELLED'].includes(result.status)) {
    await open(selected.value.applicationId)
    await load(page.value)
    message.value = result.error?.message || '操作结果已确认。'
  } else {
    pending.value = result
    message.value = '公共层仍在核实结果。'
  }
}
</script>

<template>
  <section class="panel records" aria-labelledby="m2-title">
    <h1 id="m2-title">整间教室申请</h1>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="message" role="status">{{ message }}</p>
    <form v-if="!token" @submit.prevent="run(authenticate)">
      <label>{{ registerMode ? '学号' : '账号' }} <input v-model="credentials.account" required autocomplete="username"></label>
      <label>密码 <input v-model="credentials.password" required type="password" :autocomplete="registerMode ? 'new-password' : 'current-password'"></label>
      <label v-if="registerMode">通知邮箱 <input v-model="credentials.email" required type="email" autocomplete="email"></label>
      <button :disabled="busy">{{ registerMode ? '注册' : '登录' }}</button>
      <button type="button" :disabled="busy" @click="registerMode = !registerMode">{{ registerMode ? '返回登录' : '注册学生账号' }}</button>
    </form>
    <template v-else>
      <div class="m2-controls">
        <button v-if="mayApply" :disabled="busy" @click="run(() => switchTo('apply'))">申请教室</button>
        <button :disabled="busy" @click="run(() => switchTo('mine'))">我的申请</button>
        <button v-if="reviewerStages.length" :disabled="busy" @click="run(() => switchTo('review'))">审批工作台</button>
        <button :disabled="busy" @click="run(logout)">退出</button>
      </div>
      <form v-if="section === 'apply'" @submit.prevent="run(apply)" @change="snapshot = undefined">
        <label>教室 <select v-model="booking.roomId" required><option v-for="r in roomList" :key="r.roomId" :value="r.roomId">{{ r.building }} · {{ r.name }}</option></select></label>
        <label>使用日期 <input v-model="booking.date" type="date" required></label>
        <label>开始时间 <input v-model="booking.start" type="time" step="1800" min="07:00" max="21:00" required></label>
        <label>结束时间 <input v-model="booking.end" type="time" step="1800" min="08:00" max="22:00" required></label>
        <p>可申请今天之后第 3 至第 7 天。每次 1 至 8 小时，待审期间不占用教室。</p>
        <label>用途 <textarea v-model.trim="booking.purpose" required minlength="5" maxlength="200"></textarea></label>
        <label>预计人数 <input v-model.number="booking.count" type="number" min="1" :max="room?.effectiveCapacity" required></label>
        <button type="button" :disabled="busy || !booking.roomId || !booking.date" @click="run(preview)">查询可用时段</button>
        <button :disabled="busy || !booking.roomId">提交申请</button>
      </form>
      <ResourcePeriods v-if="section === 'apply' && snapshot" :snapshot="snapshot" />
      <template v-if="section !== 'apply'">
        <form @submit.prevent="run(() => load(1))">
          <template v-if="section === 'review'">
            <label>审批级别 <select v-model.number="query.stage"><option v-for="i in reviewerStages" :key="i" :value="i">第 {{ i }} 级</option></select></label>
            <label>范围 <select v-model="query.view"><option value="PENDING">本级待办</option><option value="PROCESSED">本人已处理</option></select></label>
            <label>教室编号 <input v-model.trim="query.roomId"></label>
          </template>
          <label v-else>状态 <select v-model="query.status"><option value="">全部</option><option v-for="(name, key) in statuses" :key="key" :value="key">{{ name }}</option></select></label>
          <label>使用日期起 <input v-model="query.dateFrom" type="date"></label>
          <label>使用日期止 <input v-model="query.dateTo" type="date"></label>
          <button :disabled="busy">查询</button>
        </form>
        <p v-if="!items.length">当前没有符合条件的申请。</p>
        <ul v-else class="m2-items">
          <li v-for="item in items" :key="item.applicationId">
            <button :disabled="busy" @click="run(() => open(item.applicationId))">{{ item.roomId }} · {{ displayTime(item.startAt) }} · {{ statuses[item.status] }}</button>
            <span>{{ item.purpose }} · {{ item.participantCount }} 人</span>
            <small v-if="item.deadlineAt">第 {{ item.currentStage }} 级截止 {{ displayTime(item.deadlineAt) }}</small>
          </li>
        </ul>
        <button :disabled="busy || page <= 1" @click="run(() => load(page - 1))">上一页</button>
        <button :disabled="busy || !more" @click="run(() => load(page + 1))">下一页</button>
      </template>
      <section v-if="selected" class="m2-detail" aria-label="申请详情">
        <h2>{{ selected.roomId }} 教室 · {{ statuses[selected.status] }}</h2>
        <p>{{ displayTime(selected.startAt) }} 至 {{ displayTime(selected.endAt) }}</p>
        <p>用途 {{ selected.purpose }} · 预计 {{ selected.participantCount }} 人</p>
        <p>提交时间 {{ displayTime(selected.submittedAt) }}</p>
        <p v-if="selected.deadlineAt">第 {{ selected.currentStage }} 级截止 {{ displayTime(selected.deadlineAt) }}</p>
        <p v-if="selected.cancelReason">{{ selected.cancelReason }}</p>
        <ul v-if="selected.approvalRecords.length">
          <li v-for="record in selected.approvalRecords" :key="record.stage">
            第 {{ record.stage }} 级 · {{ record.decision === 'APPROVE' ? '通过' : '驳回' }} · {{ displayTime(record.decidedAt) }} {{ record.comment }}
          </li>
        </ul>
        <button v-if="pending" :disabled="busy" @click="run(refreshOperation)">查询操作进度</button>
        <button v-if="section === 'mine' && canWithdraw" :disabled="busy" @click="run(() => decide('withdraw'))">撤销申请</button>
        <div v-if="section === 'review' && selected.currentStage === query.stage && query.view === 'PENDING' && !pending">
          <label>审批意见 <textarea v-model.trim="comment" maxlength="200"></textarea></label>
          <button :disabled="busy" @click="run(() => decide('APPROVE'))">通过</button>
          <button :disabled="busy || comment.length &lt; 2" @click="run(() => decide('REJECT'))">驳回</button>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.m2-controls { display: flex; flex-wrap: wrap; gap: .5rem; margin-bottom: 1rem; }
form { display: grid; gap: .6rem; max-width: 38rem; }
label { display: grid; gap: .2rem; }
.m2-items li { margin-block: .45rem; }
.m2-items span, .m2-items small { display: block; }
.m2-detail { margin-top: 1rem; border-top: 1px solid #dce4d9; padding-top: .75rem; }
button { margin-right: .4rem; }
</style>
