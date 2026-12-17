<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue'
import { clock, readClock } from './demo'
import { localTime, milestones } from './businessTime'

const expanded = ref(false), password = ref(''), key = ref('')
const busy = ref(false), message = ref(''), offline = ref(false)
const target = ref(''), selected = ref(0)
const bookings = computed(() => clock.value?.bookings ?? [])
const events = computed(() => clock.value?.events ?? [])
const booking = computed(() => bookings.value[selected.value])
const steps = computed(() => booking.value ? milestones(booking.value.starts, booking.value.ends) : [])
const advances = [1,60,300,600,900,3600,86400]
const names:Record<string,string> = {
  BEFORE_START:'开始前提醒', UNCHECKED_REMINDER:'未签到提醒', NO_SHOW:'未签到取消',
  SYSTEM_CANCELLED:'系统取消', VIOLATION_CORRECTED:'违约撤销', THIRD_NO_SHOW:'第三次违约清理',
  RESERVED:'待签到', CHECKED_IN:'已签到', CANCELLED:'已取消', EARLY_FINISHED:'提前结束',
  COMPLETED:'自然结束', PENDING:'待处理', SENT:'已提交通知服务', UNKNOWN:'发送未确认', FAILED:'发送失败',
}
let poll:Promise<void>|undefined
async function refresh() {
  const requestedKey = key.value
  try {
    await readClock(requestedKey)
    if (requestedKey !== key.value) lock()
    offline.value = false
  } catch (e) {
    offline.value = true
    if (e instanceof Error && e.message.includes('口令')) lock()
  }
}
const timer = setInterval(() => {
  if (!busy.value && !poll) poll = refresh().finally(() => { poll = undefined })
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
    await readClock(token, command, revision)
    if (!clock.value?.bookings) throw new Error('请输入时间控制口令。')
    key.value = token
    password.value = ''
    offline.value = false
  } catch (e) {
    message.value = e instanceof Error && e.message && !(e instanceof DOMException) ? e.message : '操作结果未确认，请核对当前时间和任务。'
  } finally { busy.value = false }
}
function lock() {
  password.value = ''
  key.value = ''
  selected.value = 0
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
    <div v-if="expanded" class="body">
      <form v-if="!key" @submit.prevent="submit()">
        <label>后端终端的时间控制口令 <input v-model="password" type="password" required autocomplete="off"></label>
        <button :disabled="busy">解锁面板</button>
      </form>
      <template v-else>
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
