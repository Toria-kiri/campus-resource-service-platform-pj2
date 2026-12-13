<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import ResourcePeriods from '../booking/ResourcePeriods.vue'
import type { Availability } from '../booking/availability'
import { call, filters, isoWindow, readWithServerTime, RequestError } from './api'
import {
  bookingDates, durationMinutes, finalConfirmationDeadline, validateBookingWindow,
  validateParticipantCount, type Room,
} from './booking'

type Page<T> = { items: T[]; hasMore: boolean }
type Context = { permissions: string[] }
type Operation = { requestId: string; status: string; error?: { message: string } }
type Application = {
  applicationId: string
  applicantStudentNumber?: string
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
const building = ref('')
const campusNow = ref(Date.now())
let timeReference: { server: number; observed: number } | undefined
let clockTimer: ReturnType<typeof setInterval> | undefined
function refreshCampusTime() {
  campusNow.value = timeReference
    ? timeReference.server + (performance.now() - timeReference.observed)
    : Date.now()
}
function syncCampusTime(serverTime: number) {
  if (Number.isFinite(serverTime)) {
    timeReference = { server: serverTime, observed: performance.now() }
  }
  refreshCampusTime()
}
onMounted(() => { clockTimer = setInterval(refreshCampusTime, 1000) })
onUnmounted(() => clearInterval(clockTimer))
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
const buildings = computed(() => [...new Set(roomList.value.map(r => r.building))].sort())
const visibleRooms = computed(() => roomList.value.filter(r => !building.value || r.building === building.value))
const room = computed(() => visibleRooms.value.find(r => r.roomId === booking.roomId))
const dates = computed(() => bookingDates(campusNow.value))
const cutoff = computed(() => finalConfirmationDeadline(booking.date))
const duration = computed(() => durationMinutes(booking.start, booking.end))
const durationLabel = computed(() => {
  if (!(duration.value > 0)) return '—'
  const hours = Math.floor(duration.value / 60)
  const remainder = duration.value % 60
  return (hours ? hours + ' 小时' : '') + (remainder ? ' ' + remainder + ' 分钟' : '')
})
const bookingError = computed(() => validateBookingWindow(room.value, booking.date, booking.start, booking.end, dates.value))
const participantError = computed(() => validateParticipantCount(room.value, booking.count))
watch(visibleRooms, rooms => {
  if (!rooms.some(r => r.roomId === booking.roomId)) {
    booking.roomId = rooms.find(r => !r.disabled && !r.archived)?.roomId || rooms[0]?.roomId || ''
  }
})
watch(() => dates.value[0], () => {
  if (!dates.value.includes(booking.date)) booking.date = dates.value[0]
})
watch(() => [booking.roomId, booking.date, booking.start, booking.end], () => {
  snapshot.value = undefined
})
const statuses: Record<string, string> = {
  PENDING_L1: '待一级审批', PENDING_L2: '待二级审批', CONFIRMING: '最终确认中', APPROVED: '已批准',
  REJECTED: '已驳回', EXPIRED: '已过期', WITHDRAWN: '已撤销', CONFLICT_FAILED: '占用冲突',
  COMPLETED: '已完成', SYSTEM_CANCELLED: '因停用取消',
}
const mayDecide = computed(() => selected.value && section.value === 'review' &&
  selected.value.currentStage === query.stage && query.view === 'PENDING' && !pending.value &&
  selected.value.deadlineAt && campusNow.value < Date.parse(selected.value.deadlineAt))
const canWithdraw = computed(() => selected.value && !pending.value && (
  (selected.value.status.startsWith('PENDING') &&
    selected.value.deadlineAt && campusNow.value < Date.parse(selected.value.deadlineAt)) ||
  (selected.value.status === 'APPROVED' && campusNow.value < Date.parse(selected.value.startAt))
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
  roomList.value = []
  building.value = ''
  booking.purpose = ''
  booking.count = 1
  comment.value = ''
}
async function switchTo(target: typeof section.value) {
  section.value = target
  selected.value = undefined
  pending.value = undefined
  items.value = []
  if (target === 'apply') {
    roomList.value = []
    const result = await readWithServerTime<Page<Room>>(root + '/rooms?size=100', token.value)
    syncCampusTime(result.serverTime)
    roomList.value = result.data.items
    if (!dates.value.includes(booking.date)) booking.date = dates.value[0]
  } else await load(1)
}
async function load(next: number) {
  const mine = section.value === 'mine'
  const criteria = { dateFrom: query.dateFrom, dateTo: query.dateTo, page: next }
  const args = mine ? { ...criteria, status: query.status } :
    { ...criteria, stage: query.stage, view: query.view, roomId: query.roomId }
  const path = mine ? '/applications/my' : '/approvals/tasks'
  const result = await readWithServerTime<Page<Application>>(root + path + filters(args), token.value)
  syncCampusTime(result.serverTime)
  page.value = next
  items.value = result.data.items
  more.value = result.data.hasMore
}
async function open(id: string) {
  const result = await call<Application>(root + '/applications/' + encodeURIComponent(id), token.value)
  selected.value = result
  pending.value = result.resourceOperation
}
async function preview() {
  refreshCampusTime()
  if (bookingError.value) throw new Error(bookingError.value)
  snapshot.value = undefined
  snapshot.value = await call<Availability>(root + '/availability' + filters({
    roomId: booking.roomId, ...isoWindow(booking.date, booking.start, booking.end),
  }), token.value)
}
async function apply() {
  refreshCampusTime()
  if (bookingError.value || participantError.value) {
    throw new Error(bookingError.value || participantError.value)
  }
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
  const value = selected.value
  if (action === 'withdraw') {
    const consequence = value.status === 'APPROVED'
      ? '确认释放本申请的整室占用后，撤销才会完成。'
      : '撤销将立即终止审批。'
    if (!window.confirm(consequence + '原申请无法恢复。确定撤销？')) return
  }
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
      <form v-if="section === 'apply'" @submit.prevent="run(apply)">
        <div class="m2-field">
          <label for="m2-building">楼宇</label>
          <select id="m2-building" v-model="building">
            <option value="">全部楼宇</option>
            <option v-for="name in buildings" :key="name" :value="name">{{ name }}</option>
          </select>
        </div>
        <div class="m2-field">
          <label for="m2-room">教室</label>
          <select id="m2-room" v-model="booking.roomId" required>
            <option v-if="!visibleRooms.length" value="">没有可显示的教室</option>
            <option v-for="r in visibleRooms" :key="r.roomId" :value="r.roomId">
              {{ r.building }} · {{ r.name }}（{{ r.roomId }}）
            </option>
          </select>
        </div>
        <dl v-if="room" class="m2-room">
          <div><dt>有效容量</dt><dd>{{ room.effectiveCapacity }} 人</dd></div>
          <div><dt>开放时间</dt><dd>{{ room.openingWindows.map(w => w.start + '–' + w.end).join('、') || '暂无' }}</dd></div>
          <div><dt>教室状态</dt><dd>{{ room.archived || room.disabled ? '当前不可申请' : '可提交申请，时段需查询' }}</dd></div>
        </dl>
        <div class="m2-field">
          <label for="m2-date">使用日期（北京时间）</label>
          <select id="m2-date" v-model="booking.date" required>
            <option v-for="day in dates" :key="day" :value="day">{{ day }}</option>
          </select>
        </div>
        <label>开始时间 <input v-model="booking.start" type="time" step="1800" min="07:00" max="21:00" required></label>
        <label>结束时间 <input v-model="booking.end" type="time" step="1800" min="08:00" max="22:00" required></label>
        <p class="m2-guidance">申请时长：{{ durationLabel }}。每次可申请 1 至 8 小时。</p>
        <p v-if="cutoff" class="m2-guidance">须在 {{ cutoff }} 前完成终审及占用确认。待审期间不占用教室。</p>
        <label>用途 <textarea v-model.trim="booking.purpose" required minlength="5" maxlength="200"></textarea></label>
        <label>预计人数 <input v-model.number="booking.count" type="number" min="1" :max="room?.effectiveCapacity" required></label>
        <p v-if="room && (bookingError || participantError)" class="m2-guidance">{{ bookingError || participantError }}</p>
        <button type="button" :disabled="busy || !!bookingError" @click="run(preview)">查询可用时段</button>
        <button :disabled="busy || !!bookingError || !!participantError">提交申请</button>
      </form>
      <template v-if="section === 'apply' && snapshot">
        <p>这是查询时的可用性，终审还会重新核实。</p>
        <ResourcePeriods :snapshot="snapshot" />
      </template>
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
            <button :disabled="busy" @click="run(() => open(item.applicationId))">{{ item.roomId }} 教室 · {{ statuses[item.status] }}</button>
            <span>{{ item.purpose }} · {{ item.participantCount }} 人</span>
            <small>计划时段：{{ displayTime(item.startAt) }} 至 {{ displayTime(item.endAt) }}</small>
            <small>提交时间：{{ displayTime(item.submittedAt) }}</small>
            <small v-if="section === 'review'">申请人学号：{{ item.applicantStudentNumber ?? '暂不可用' }}</small>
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
        <p v-if="section === 'review'">申请人学号：{{ selected.applicantStudentNumber ?? '暂不可用' }}</p>
        <p v-if="selected.deadlineAt">第 {{ selected.currentStage }} 级截止 {{ displayTime(selected.deadlineAt) }}</p>
        <p v-if="selected.cancelReason">{{ selected.cancelReason }}</p>
        <ul v-if="selected.approvalRecords.length">
          <li v-for="record in selected.approvalRecords" :key="record.stage">
            第 {{ record.stage }} 级 · {{ record.decision === 'APPROVE' ? '通过' : '驳回' }} · {{ displayTime(record.decidedAt) }} {{ record.comment }}
          </li>
        </ul>
        <button v-if="pending" :disabled="busy" @click="run(refreshOperation)">查询操作进度</button>
        <button v-if="section === 'mine' && canWithdraw" :disabled="busy" @click="run(() => decide('withdraw'))">撤销申请</button>
        <div v-if="mayDecide">
          <label>审批意见 <textarea v-model.trim="comment" maxlength="200"></textarea></label>
          <button :disabled="busy" @click="run(() => decide('APPROVE'))">通过</button>
          <button :disabled="busy || 2 > [...comment].length" @click="run(() => decide('REJECT'))">驳回</button>
        </div>
      </section>
    </template>
  </section>
</template>

<style scoped>
.m2-controls { display: flex; flex-wrap: wrap; gap: .5rem; margin-bottom: 1rem; }
form { display: grid; gap: .6rem; max-width: 38rem; }
label, .m2-field { display: grid; gap: .2rem; }
.m2-room, .m2-guidance { margin-block: 0; }
.m2-room div { display: flex; flex-wrap: wrap; gap: .4rem; }
.m2-room dt { font-weight: 600; }
.m2-room dd { margin: 0; }
.m2-items li { margin-block: .45rem; }
.m2-items span, .m2-items small { display: block; }
.m2-detail { margin-top: 1rem; border-top: 1px solid #dce4d9; padding-top: .75rem; }
button { margin-right: .4rem; }
</style>
