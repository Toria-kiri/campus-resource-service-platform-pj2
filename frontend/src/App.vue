<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import SeatWorkspace from './m1/SeatWorkspace.vue'
import { seatRoute } from './m1/workspace'
import ReportForm from './m3/ReportForm.vue'
import OrdersList from './m3/OrdersList.vue'
import DispatchBoard from './m3/DispatchBoard.vue'
import { clearSession, request, setSession } from './m3/api'
import type { Context } from './m3/dispatch'
import OrderDetail from './m3/OrderDetail.vue'
import RoomApproval from './m2/RoomApproval.vue'

const hash = ref(location.hash)
const submittedId = ref('')
const route = computed(() => hash.value.split('?')[0])
const isHistory = computed(() => seatRoute(route.value))
const isBooking = computed(() => route.value === '#/availability')
const isRoomApproval = computed(() => route.value === '#/room-approval')
const isList = computed(() => route.value === '#/my')
const desk = computed(() => {
  const section = route.value.split('/')[1]
  return section === 'dispatch' ||
    section === 'work' ||
    section === 'acceptance' ||
    section === 'resource'
    ? section
    : ''
})
const query = computed(() => hash.value.split('?')[1] || '')
const context = ref<Context>()
const account = ref(''), password = ref(''), authError = ref('')
const authenticating = ref(false)
const isM3 = computed(() => !isHistory.value && !isBooking.value && !isRoomApproval.value)
const canDispatch = computed(() => context.value?.permissions.includes('M3_DISPATCH'))
const canWork = computed(
  () => context.value?.permissions.includes('M3_WORK') && Boolean(context.value.userId),
)
const canAccept = computed(() => context.value?.permissions.includes('M3_ACCEPT'))
const canRecover = computed(() => context.value?.permissions.includes('M3_RESOURCE_CONTROL'))
const canReport = computed(() => context.value?.permissions.includes('M3_REPORT'))
const lookupId = ref('')
const deskPermissions = computed(() => ({
  resource: canRecover.value,
  acceptance: canAccept.value || canRecover.value,
  dispatch: canDispatch.value,
  work: canWork.value,
}))
const hasAccess = computed(() => desk.value && deskPermissions.value[desk.value])
const permissionLabels = {
  resource: '资源管控',
  acceptance: '验收或资源恢复',
  dispatch: '调度',
  work: '维修',
}
function openOrder() {
  if (lookupId.value.trim())
    location.hash = '#/' + desk.value + '/' + encodeURIComponent(lookupId.value.trim())
}
const controller = new AbortController()

function clear() {
  clearSession()
  context.value = undefined
  submittedId.value = ''
  lookupId.value = ''
}

async function revoke() {
  await request('/api/v1/d/sessions/logout', {
    method: 'POST',
    headers: { 'Idempotency-Key': crypto.randomUUID() },
  })
}

async function login() {
  if (authenticating.value) return
  authenticating.value = true
  authError.value = ''
  try {
    const identity = await request<{ accessToken: string; userId: string }>('/api/v1/d/sessions', {
      method: 'POST',
      body: JSON.stringify({ account: account.value.trim(), password: password.value }),
      headers: { 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() },
      signal: controller.signal,
    })
    if (controller.signal.aborted) return
    if (typeof identity.accessToken !== 'string' || !identity.accessToken.trim())
      throw new Error('未收到有效的登录凭据，请重试。')
    if (typeof identity.userId !== 'string' || !identity.userId.trim())
      throw new Error('登录账号信息不完整，请重新登录。')
    setSession(identity.accessToken, () => {
      clear()
      authError.value = '登录已失效，请重新登录。'
    }, identity.userId)
    try {
      const profile = await request<Context>('/api/v1/d/context', { signal: controller.signal })
      if (profile.userId !== identity.userId) throw new Error('登录账号不一致，请重新登录。')
      if (!controller.signal.aborted) context.value = profile
    } catch (e) {
      await revoke().catch(() => {})
      throw e
    }
  } catch (e) {
    clear()
    if (!controller.signal.aborted) authError.value = (e as Error).message
  } finally {
    password.value = ''
    authenticating.value = false
  }
}

async function logout() {
  if (authenticating.value) return
  authenticating.value = true
  authError.value = ''
  // Start revocation with the current credential before clearing the local session.
  const pending = revoke()
  clear()
  account.value = ''
  try {
    await pending
  } catch {
    authError.value = '本页已退出，未能确认服务器会话是否已结束。'
  } finally {
    authenticating.value = false
  }
}
const detail = computed(() => {
  const prefix = '#/' + (desk.value || 'my') + '/'
  if (!route.value.startsWith(prefix)) return ''
  try {
    return decodeURIComponent(route.value.slice(prefix.length))
  } catch {
    return ''
  }
})
function navigate() {
  hash.value = location.hash
  if (desk.value || detail.value !== submittedId.value) submittedId.value = ''
  window.scrollTo(0, 0)
}
onMounted(() => {
  window.addEventListener('hashchange', navigate)
})
onUnmounted(() => {
  window.removeEventListener('hashchange', navigate)
  controller.abort()
  clear()
})
</script>
<template>
  <a href="#main" class="skip" @click.prevent="($refs.main as HTMLElement).focus()">跳至正文</a>
  <header class="mast" :class="{ 'seat-header': isHistory }">
    <div class="bar">
      <a class="brand" :href="isHistory ? '#/seats' : '#/report'" :aria-label="isHistory ? '校园服务，座位预约' : '校园服务，教室报修'">
        <span class="seal" aria-hidden="true">{{ isHistory ? '学' : '修' }}</span>
        校园服务
      </a>
      <nav aria-label="校园服务导航">
        <a href="#/seats" :aria-current="isHistory && !isBooking ? 'page' : undefined">座位预约</a>
        <a href="#/availability" :aria-current="isBooking ? 'page' : undefined">预约资源</a>
        <a href="#/room-approval" :aria-current="isRoomApproval ? 'page' : undefined">整室申请</a>
        <a
          href="#/report"
          :aria-current="!desk && !isHistory && !isBooking && !isRoomApproval && !isList && !detail ? 'page' : undefined"
        >
          故障报修
        </a>
        <a href="#/my" :aria-current="!desk && (isList || detail) ? 'page' : undefined">我的报修</a>
        <a
          v-if="canDispatch"
          href="#/dispatch"
          :aria-current="desk === 'dispatch' ? 'page' : undefined"
        >
          调度工作台
        </a>
        <a v-if="canWork" href="#/work" :aria-current="desk === 'work' ? 'page' : undefined">
          维修工作台
        </a>
        <a
          v-if="canAccept || canRecover"
          href="#/acceptance"
          :aria-current="desk === 'acceptance' ? 'page' : undefined"
        >
          验收与恢复
        </a>
        <a
          v-if="canRecover"
          href="#/resource"
          :aria-current="desk === 'resource' ? 'page' : undefined"
        >
          资源影响
        </a>
      </nav>
    </div>
  </header>
  <main id="main" ref="main" tabindex="-1">
    <p v-if="submittedId && submittedId === detail" role="status" class="success">
      报修已提交。
      <button class="text-btn" @click="submittedId = ''">关闭</button>
    </p>
    <form v-if="isM3 && !context" class="panel form" @submit.prevent="login">
      <h1>教室报修登录</h1>
      <fieldset :disabled="authenticating">
        <label>账号 <input v-model="account" autocomplete="username" required /></label>
        <label>密码 <input v-model="password" type="password" autocomplete="current-password" required /></label>
        <button class="primary">{{ authenticating ? '正在处理…' : '登录' }}</button>
      </fieldset>
      <p v-if="authError" class="error" role="alert">{{ authError }}</p>
    </form>
    <template v-else>
      <div v-if="isM3 && context" class="actions">
        <button class="text-btn" @click="logout">退出报修系统</button>
      </div>
      <template v-if="desk">
        <p v-if="context && !hasAccess" class="error" role="alert">
          当前账号没有{{ permissionLabels[desk] }}权限。
        </p>
        <template v-if="context && hasAccess">
          <OrderDetail
            v-if="detail"
            :key="desk + detail"
            :id="detail"
            :dispatch-rooms="desk === 'dispatch' ? context.roomScopes : undefined"
            :dispatch-resource-access="desk === 'dispatch' && canRecover"
            :resource-mode="desk === 'resource'"
            :review-context="desk === 'acceptance' || desk === 'resource' ? context : undefined"
            :worker-id="desk === 'work' ? context.userId : undefined"
            :back-href="'#/' + desk + (query ? '?' + query : '')"
          />
          <OrdersList v-else-if="desk === 'work'" work :query="query" />
          <OrdersList v-else-if="desk === 'acceptance' && canAccept" acceptance :query="query" />
          <section v-else-if="desk === 'acceptance' || desk === 'resource'" class="panel form">
            <h1>{{ desk === 'resource' ? '资源影响确认' : '安全恢复' }}</h1>
            <form @submit.prevent="openOrder">
              <label>
                工单编号
                <input v-model="lookupId" required />
              </label>
              <button class="primary">查看工单</button>
            </form>
          </section>
          <DispatchBoard v-else :query="query" :rooms="context.roomScopes" />
        </template>
      </template>
      <OrderDetail v-else-if="detail" :key="detail" :id="detail" :can-report="canReport" />
      <OrdersList v-else-if="isList" :query="query" />
      <SeatWorkspace v-else-if="isHistory" :route="route" />
      <RoomApproval v-else-if="isRoomApproval" />
      <ReportForm v-else @submitted="submittedId = $event" />
    </template>
  </main>
</template>

<style scoped>
@media (max-width: 760px) {
  .seat-header .bar { height:auto; flex-direction:column; align-items:flex-start; padding-block:10px 0 }
  .seat-header .bar nav { width:100%; gap:0 10px; justify-content:space-between; flex-wrap:wrap }
  .seat-header .bar nav a { min-height:44px; font-size:clamp(12px,3.8vw,14px); white-space:nowrap }
}
</style>
