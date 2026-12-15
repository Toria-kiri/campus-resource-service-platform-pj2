<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef, watch } from 'vue'
import BookingAvailability from '../booking/BookingAvailability.vue'
import BookingAction from './BookingAction.vue'
import RoomAdmin from './RoomAdmin.vue'
import AdminReport from './AdminReport.vue'
import SeatHistory from './SeatHistory.vue'
import SeatFinder from './SeatFinder.vue'
import { accessFor, client, currentSection, navigation, type Access, type Request } from './workspace'

const props = defineProps<{ route: string }>()
const account = ref(''), password = ref(''), busy = ref(false), error = ref('')
const session = shallowRef<{ request: Request; access: Access }>()
const links = computed(() => session.value ? navigation(session.value.access) : [])
const active = computed(() => session.value && currentSection(props.route, session.value.access))
const action = ref<InstanceType<typeof BookingAction>>()
const locked = ref(false)
const revision = ref(0)
let disposed = false
watch(active, page => {
  document.title = (page?.title ?? '座位预约') + ' · 校园服务'
}, { immediate: true })

function clear() {
  session.value = undefined
  locked.value = false
  password.value = account.value = ''
}

async function revoke(request: Request) {
  await request('/api/v1/d/sessions/logout', undefined, crypto.randomUUID())
}

async function logout() {
  const current = session.value
  clear()
  if (!current) return
  busy.value = true
  try {
    await revoke(current.request)
  } catch {
    error.value = '本页已退出，未能确认服务器会话是否已结束。'
  } finally {
    busy.value = false
  }
}
onUnmounted(() => {
  disposed = true
  document.title = '校园服务'
  void logout()
})

async function login() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  let request: Request | undefined
  try {
    const result = await client('', () => {})<{ accessToken: string }>(
      '/api/v1/d/sessions', { account: account.value.trim(), password: password.value }, crypto.randomUUID(),
    )
    if (typeof result.accessToken !== 'string' || !result.accessToken.trim())
      throw new Error('未收到有效的登录凭据，请重试。')
    request = client(result.accessToken, () => {
      if (session.value?.request !== request) return
      clear()
      error.value = '登录已失效，请重新登录。'
    })
    const access = await accessFor(request)
    if (disposed) return
    session.value = { request, access }
    password.value = ''
  } catch (e) {
    error.value = e instanceof TypeError ? '无法连接校园服务，请检查网络后重试。' : (e as Error).message
  } finally {
    if (request && !session.value) void revoke(request).catch(() => {})
    password.value = ''
    busy.value = false
  }
}
</script>

<template>
  <section class="workspace">
    <div v-if="!session" class="login panel">
      <div class="intro">
        <p>校园服务　/　自习空间</p>
        <h1>座位预约</h1>
        <span>查询自习室空闲时段，管理你的预约。</span>
        <svg viewBox="0 0 480 240" aria-hidden="true">
          <circle cx="350" cy="84" r="47" fill="#efd391"/>
          <path d="M0 168Q85 81 213 153T480 114V240H0" fill="#608b73"/>
          <path d="M0 189Q122 110 245 180T480 152V240H0" fill="#42735e"/>
          <g fill="#f6f1dc">
            <path d="M66 210V123H178V210M296 210V123H414V210M166 210V91L240 53L314 91V210"/>
            <path d="M150 93L240 46L330 93" fill="none" stroke="#f6f1dc" stroke-width="5"/>
          </g>
          <g fill="#265545">
            <path d="M212 210V154a28 28 0 0 1 56 0V210"/>
            <circle cx="240" cy="88" r="13"/>
            <path v-for="x in [82,110,138,326,354,382]" :key="x" :d="`M${x} 142h16v19h-16z m0 31h16v19h-16z`"/>
            <path v-for="x in [178,280]" :key="x" :d="`M${x} 115h22v78h-22z`"/>
          </g>
          <path d="M240 79v9l6 4M50 210h380m-357 8h334m-310 8h286" stroke="#f6f1dc" stroke-width="3" fill="none"/>
        </svg>
      </div>
      <form class="credentials" @submit.prevent="login">
        <h2>登录校园账号</h2>
        <label>账号<input v-model="account" required autocomplete="username" placeholder="学号或工作人员账号"></label>
        <label>密码<input v-model="password" required type="password" autocomplete="current-password" placeholder="请输入密码"></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="primary" :disabled="busy">{{ busy ? '正在连接…' : '登录' }}</button>
        <small>学生和管理员共用此入口。</small>
      </form>
    </div>
    <template v-else>
      <div class="heading">
        <h1>座位预约</h1>
        <div>{{ account }} <button class="text-btn" @click="logout">退出登录</button></div>
      </div>
      <nav aria-label="座位预约功能">
        <a v-for="link in links" :key="link.href" :href="link.href"
          :aria-current="active?.mode === link.mode ? 'page' : undefined">{{ link.title }}</a>
      </nav>
      <BookingAction ref="action" :request="session.request" :route="route"
        @lock="locked = $event" @refresh="revision++" />
      <p v-if="!active" class="error" role="alert">
        当前账号无权使用此功能，或页面不存在。
        <a v-if="links.length" href="#/seats">返回已授权页面</a>
      </p>
      <SeatFinder v-else-if="active.mode === 'map'" :request="session.request"
        :locked="locked" :revision="revision" @book="action?.confirm({kind:'M104',seat:$event})" />
      <BookingAvailability v-else-if="active.mode === 'availability'" :request="session.request"
        :personal="session.access.personal" :whole-room="session.access.wholeRoom"/>
      <RoomAdmin v-else-if="active.mode==='settings' || active.mode==='display'"
        :key="active.mode" :display="active.mode==='display'" :request="session.request" />
      <AdminReport v-else-if="active.mode==='report'" :request="session.request" />
      <SeatHistory v-else :key="active.mode" :mode="active.mode" :request="session.request"
        :locked="locked" :revision="revision" @confirm="action?.confirm($event)" @recover="action?.recover($event)"/>
    </template>
  </section>
</template>

<style scoped>
.workspace { overflow-wrap:anywhere }
.login { margin:clamp(28px,8vh,88px) auto; max-width:910px; display:grid; grid-template-columns:1fr 1fr; overflow:hidden; box-shadow:0 16px 48px #20362f0c }
.intro { position:relative; padding:46px 10% 220px; background:#204d40; color:#fff; overflow:hidden }
.intro p { color:#cdded0; font-size:14px; letter-spacing:.12em }
.intro svg { position:absolute; bottom:0; left:0; width:100% }
h1 { margin:0; font:600 clamp(30px,4vw,42px)/1.4 'Songti SC',serif; letter-spacing:.06em }
.intro h1 { margin:20px 0 8px }
.credentials { display:grid; align-content:center; gap:20px; padding:clamp(24px,5vw,58px); min-width:0 }
.credentials h2,.credentials p { margin:0 }
.credentials label { font-size:15px; font-weight:600; min-width:0 }
.credentials input { font-size:16px; font-weight:400 }
.heading { margin:32px 0 18px; display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:8px }
.heading div { font-size:14px }
.heading button { margin-left:12px; text-decoration:underline; text-underline-offset:4px }
nav { display:flex; flex-wrap:wrap; gap:4px 26px; border-bottom:1px solid #cad8ce; margin-bottom:22px }
nav a { padding:10px 0; min-height:44px }
.workspace :deep(.filters label) { min-width:0 }
@media(max-width:720px) {
  .login { margin:28px auto; grid-template-columns:minmax(0,1fr) }
  .intro { padding:20px 24px 24px }
  .intro p { margin:0 }
  .intro h1 { margin:8px 0 0 }
  .intro span { display:none }
  .intro svg { width:min(42%,190px); left:auto; right:0 }
  .heading { margin:18px 0 10px }
  nav { gap:0 16px }
  .workspace :deep(.filters) { display:grid; grid-template-columns:minmax(0,1fr) }
  .workspace :deep(input),.workspace :deep(select) { min-width:0; max-width:100%; font-size:16px }
  .workspace :deep(button) { min-height:44px }
}
</style>
