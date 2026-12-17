<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { clock, readClock } from './demo'
import { localTime, milestones } from './businessTime'

const expanded = ref(false), password = ref(''), key = ref('')
const busy = ref(false), message = ref(''), offline = ref(false)
const target = ref(''), selected = ref(0)
const scene = ref(0), filter = ref('')
const resetting = ref(false), confirmProfile = ref(''), slowReset = ref(false)
const examples = [
  ['waiting','待签到 · 101 室 15 号','/seats/my'],
  ['studying','已签到 · 提前结束','/seats/my'],
  ['history','已完成 · 历史再约','/seats/my'],
  ['planned','未来预约 · 取消或提醒','/seats/my'],
  ['warning','两次违约 · 第三次清理','/seats/my'],
  ['blocked','三次违约 · 当月限制','/seats/violations'],
]
const scenes = computed(() => [
  ['learner','自由预约','/seats/map'],
  ...(clock.value?.profile==='examples' ? examples : []),
  ['manager','每日签到码','/seats/display'],
  ['manager','教室配置','/seats/settings'],
  ['manager','预约查询','/seats/admin'],
  ['learner','整室申请','/room-approval'],
  ['first','一级审批','/room-approval'],
  ['final','二级审批','/room-approval'],
])
const bookings = computed(() => clock.value?.bookings?.filter(b => !filter.value || b.account===filter.value) ?? [])
const events = computed(() => clock.value?.events?.filter(b => !filter.value || b.account===filter.value) ?? [])
const booking = computed(() => bookings.value[selected.value])
function openScene() {
  const [account, ,route] = scenes.value[scene.value]
  filter.value = route.startsWith('/seats') && account!=='manager' ? account : ''
  selected.value = Math.max(0, bookings.value.findIndex(b => ['RESERVED','CHECKED_IN'].includes(b.status)))
  confirmProfile.value = message.value = ''
  expanded.value = false
  window.dispatchEvent(new CustomEvent('demo-open',{detail:{account,route}}))
}
function confirmReset() {
  const profile = confirmProfile.value
  confirmProfile.value=''
  void submit({action:'reset', profile, confirm:'RESET'})
}
const steps = computed(() => booking.value ? milestones(booking.value.starts, booking.value.ends) : [])
const advances = [1,60,300,600,900,3600,86400]
const names:Record<string,string> = {
  BEFORE_START:'开始前提醒', UNCHECKED_REMINDER:'未签到提醒', NO_SHOW:'未签到取消',
  SYSTEM_CANCELLED:'系统取消', VIOLATION_CORRECTED:'违约撤销', THIRD_NO_SHOW:'第三次违约清理',
  RESERVED:'待签到', CHECKED_IN:'已签到', CANCELLED:'已取消', EARLY_FINISHED:'提前结束',
  COMPLETED:'自然结束', PENDING:'待处理', SENT:'已提交通知服务', UNKNOWN:'发送未确认', FAILED:'发送失败',
}
let resumePolling = 0
let poll:Promise<void>|undefined
async function refresh() {
  try {
    await readClock(key.value)
    offline.value = false
  } catch (e) {
    offline.value = true
    if (e instanceof Error && e.message.includes('口令')) lock()
  }
}
const timer = setInterval(() => {
  if (!busy.value && !poll && performance.now() >= resumePolling) poll = refresh().finally(() => { poll = undefined })
}, 500)
onUnmounted(() => clearInterval(timer))

async function submit(command?:object) {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    const revision = clock.value?.revision
    await poll
    const token = key.value || password.value.trim()
    if (await readClock(token, command, revision)) {
      resetting.value = true
      resumePolling = performance.now() + 3000
      setTimeout(() => { slowReset.value = true }, 45000)
      return
    }
    if (!clock.value?.bookings) throw new Error('请输入时间控制口令。')
    key.value = token
    password.value = ''
    offline.value = false
  } catch (e) {
    message.value = e instanceof Error && e.message && !(e instanceof DOMException) ? e.message : '操作结果未确认，请核对当前时间和任务。'
  } finally { busy.value = false }
}
function lock() {
  key.value = ''
  confirmProfile.value = filter.value = ''
  selected.value = scene.value = 0
  if (clock.value) clock.value = {...clock.value, bookings:undefined, events:undefined}
  message.value = ''
}
</script>

<template>
  <aside v-if="clock" class="demo" aria-label="课程演示">
    <div class="bar">
      <strong>课程演示 · 北京时间</strong>
      <time>{{ clock.now.slice(0,19).replace('T',' ') }}</time>
      <span>{{ offline ? '同步中断，显示上次时间' : clock.running ? '正常走时' : '已暂停' }}</span>
      <button :aria-expanded="expanded" @click="expanded=!expanded">{{ expanded ? '收起面板' : '时间控制' }}</button>
    </div>
    <div v-if="resetting" class="body" role="status">
      {{ slowReset ? '重置尚未确认。请检查后端终端，服务就绪后刷新网页。' : '正在重新准备四个服务，完成后会自动刷新，请稍候…' }}
    </div>
    <div v-else-if="expanded" class="body">
      <form v-if="!key" @submit.prevent="submit()">
        <label>后端终端的时间控制口令 <input v-model="password" type="password" required autocomplete="off"></label>
        <button :disabled="busy">解锁面板</button>
      </form>
      <template v-else>
      <section v-if="clock.canReset" class="scenes">
        <div class="row">
          <strong>{{ clock.profile==='examples'?'多账号场景':'自由演示' }}</strong>
          <select v-model="scene" aria-label="演示场景">
            <option v-for="([account,label],i) in scenes" :key="i" :value="i">{{ account }} · {{ label }}</option>
          </select>
          <button :disabled="busy" @click="openScene">切换场景</button>
          <button :disabled="busy" @click="confirmProfile='examples'">重置为多账号场景</button>
          <button :disabled="busy" @click="confirmProfile='empty'">重置为自由演示</button>
        </div>
        <p v-if="!confirmProfile">换账号时需输入临时演示口令，同一账号切换页面保持登录。场景名描述开局，切换不会恢复数据或时间。</p>
        <div v-else class="row warning" role="alert">
          将清空本轮所有临时数据，所有窗口退出登录，重新准备{{ confirmProfile==='examples'?'多账号场景（10:05）':'自由演示（08:00）' }}。无法撤销。
          <button :disabled="busy" @click="confirmProfile=''">保留本轮</button>
          <button :disabled="busy" @click="confirmReset">确认重置</button>
        </div>
      </section>
      <div class="columns">
        <div>
          <p>所有窗口同步。只能向前，跳转后暂停。跳过的提醒不补发。</p>
          <div class="row">
            <button :disabled="busy" @click="submit({action:clock.running?'pause':'run'})">{{ clock.running?'暂停':'正常走时' }}</button>
            <button v-for="(seconds,i) in advances" :key="seconds" :disabled="busy" @click="submit({action:'advance',seconds})">
              +{{ ['1 秒','1 分','5 分','10 分','15 分','1 小时','1 天'][i] }}
            </button>
            <button :disabled="busy" @click="submit({action:'month'})">下月 1 日零点</button>
          </div>
          <form @submit.prevent="submit({action:'jump',target})">
            <input v-model="target" type="datetime-local" step="1" required aria-label="跳转时间" :min="clock.now.slice(0,19)">
            <button :disabled="busy">跳到指定时间</button>
          </form>
          <template v-if="bookings.length">
            <select v-model="selected" aria-label="预约节点">
              <option v-for="(b,i) in bookings" :key="i" :value="i">
                {{ b.account }} · {{ b.room }} 室 {{ b.seat.slice(-2) }} 号 · {{ b.starts.slice(0,16).replace('T',' ') }} · {{ names[b.status] }}
              </option>
            </select>
            <div class="row">
              <button v-for="step in steps" :key="step.label" :disabled="busy || step.at<=Date.parse(clock.now)"
                @click="submit({action:'jump',target:localTime(step.at)})">
                {{ step.label }} · {{ localTime(step.at).slice(11) }}
              </button>
            </div>
          </template>
          <p v-else>创建预约后可直接跳到提醒、签到和结束时间。</p>
        </div>
        <div>
          <div class="row"><strong>预约与后台任务</strong>
            <button :disabled="busy" @click="submit({action:'refresh'})">重新检查</button>
            <button :disabled="busy" @click="lock">锁定</button>
          </div>
          <div v-if="filter" class="row">正在查看 {{filter}} <button @click="filter='';selected=0">查看全部</button></div>
          <div class="results">
            <p v-for="(b,i) in bookings" :key="i">{{ b.account }} · {{ b.starts.slice(5,16).replace('T',' ') }} · {{ b.seat }} ·
              {{ names[b.status] }} {{ b.reason==='THIRD_NO_SHOW'?'（第三次违约清理）':'' }}</p>
            <p v-if="!events.length">暂无提醒或取消通知</p>
            <p v-for="(event,i) in events" :key="i">{{ event.account }} · {{ event.created.slice(5,19).replace('T',' ') }} ·
              {{ event.seat }} · {{ names[event.kind] }} · {{ names[event.state] }}</p>
          </div>
          <small>仅显示演示库记录。通知已提交不代表邮件已送达。</small>
        </div>
      </div>
      </template>
      <p v-if="busy" role="status">正在核对时间和后台任务…</p>
      <p v-if="message" role="alert">{{ message }}</p>
    </div>
  </aside>
</template>

<style scoped>
.demo {background:#153b34;color:#f4fcf8;font-size:14px}
.bar,.body {max-width:1240px;margin:auto;padding:10px 4%}
.bar,.row,form {display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.bar time {font:600 16px monospace;letter-spacing:.03em}
.bar span,small {color:#c4e8d6}
.bar button {margin-left:auto}
.body {border-top:1px solid #ffffff36;padding-bottom:20px}
.scenes {border-bottom:1px solid #ffffff36;margin-bottom:14px;padding:6px 0}
.scenes p {color:#c4e8d6}
.warning {padding:12px;margin:8px 0;background:#52342a;border-radius:8px}
.columns {display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:24px}
button,input,select {max-width:100%;min-width:0;padding:6px 10px;border:1px solid #609083;border-radius:7px;background:#24574c;color:white}
input,select {background:white;color:#183c34}
button:enabled:hover,.bar button,form button {background:#c6efd6;color:#12372f}
button:disabled {opacity:.48}
form,select,p {margin:9px 0}
.results {max-height:210px;overflow:auto;margin:10px 0;background:#102e29;padding:1px 12px;border-radius:8px;font-variant-numeric:tabular-nums}
[role=alert] {color:#ffe499}
@media(max-width:780px){.columns{grid-template-columns:100%;gap:12px}.bar strong{width:100%}}
</style>
