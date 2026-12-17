<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import SeatWorkspace from './m1/SeatWorkspace.vue'
import { seatRoute } from './m1/workspace'
import RepairLogin from './m3/RepairLogin.vue'
import ReportForm from './m3/ReportForm.vue'
import OrdersList from './m3/OrdersList.vue'
import DispatchBoard from './m3/DispatchBoard.vue'
import { clearSession, request, setSession } from './m3/api'
import type { Context } from './m3/dispatch'
import { orderHref, repairWorkspace } from './m3/workspace'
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
const workspace = computed(() => repairWorkspace(context.value))
const lookupId = ref('')
const hasAccess = computed(() => desk.value && workspace.value.desks[desk.value])
watch([route, workspace], ([path, current]) => {
  if ((path === '#/report' || !path || path === '#/') && current.entry !== 'report')
    location.replace('#/' + current.entry)
})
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
const activeRepair = computed(() => desk.value || (isList.value || detail.value ? 'my' : 'report'))
const repairTitle = computed(() => {
  if (detail.value) return '工单详情'
  if (activeRepair.value === 'report') return '教室报修'
  return workspace.value.links.find((link) => link.key === activeRepair.value)?.title ?? '教室报修'
})

function navigate() {
  hash.value = location.hash
  if (!isM3.value) password.value = ''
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
  <header class="mast" :class="{ 'compact-header': isHistory || isM3 }">
    <div class="bar">
      <a class="brand" :href="isHistory ? '#/seats' : '#/report'" :aria-label="isHistory ? '校园服务，座位预约' : '校园服务，教室报修'">
        <span class="seal" aria-hidden="true">{{ isHistory ? '学' : '修' }}</span>
        校园服务
      </a>
      <nav aria-label="校园服务导航">
        <a href="#/seats" :aria-current="isHistory && !isBooking ? 'page' : undefined">座位预约</a>
        <a href="#/availability" :aria-current="isBooking ? 'page' : undefined">预约资源</a>
        <a href="#/room-approval" :aria-current="isRoomApproval ? 'page' : undefined">整室申请</a>
        <a :href="'#/' + workspace.entry"
          :aria-current="isM3 && (context || (!isList && !detail)) ? 'page' : undefined">
          故障报修
        </a>
        <a v-if="!isM3 || !context" href="#/my" :aria-current="isM3 && (isList || detail) ? 'page' : undefined">我的报修</a>
      </nav>
    </div>
  </header>
  <main id="main" ref="main" tabindex="-1" :class="{ 'repair-workspace': isM3 }">
    <p v-if="submittedId && submittedId === detail" role="status" class="success">
      报修已提交。
      <button class="text-btn" @click="submittedId = ''">关闭</button>
    </p>
    <RepairLogin
      v-if="isM3 && !context"
      v-model:account="account"
      v-model:password="password"
      :busy="authenticating"
      :error="authError"
      @login="login"
    />
    <template v-else>
      <template v-if="isM3 && context">
        <div class="repair-heading">
          <h1>{{ repairTitle }}</h1>
          <div>{{ account.trim() }} <button class="text-btn" @click="logout">退出登录</button></div>
        </div>
        <nav aria-label="报修功能" class="repair-nav">
          <a v-for="link in workspace.links" :key="link.key" :href="'#/' + link.key"
            :aria-current="activeRepair === link.key ? 'page' : undefined">{{ link.title }}</a>
        </nav>
      </template>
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
            :dispatch-resource-access="desk === 'dispatch' && workspace.desks.resource"
            :resource-mode="desk === 'resource'"
            :review-context="desk === 'acceptance' || desk === 'resource' ? context : undefined"
            :worker-id="desk === 'work' ? context.userId : undefined"
            :back-href="orderHref('#/' + desk, query)"
          />
          <OrdersList v-else-if="desk === 'work'" work :query="query" />
          <OrdersList v-else-if="desk === 'acceptance' && workspace.accept" acceptance :query="query" />
          <section v-else-if="desk === 'acceptance' || desk === 'resource'" class="panel form">
            <h2>{{ desk === 'resource' ? '查询工单资源影响' : '查询待恢复工单' }}</h2>
            <form @submit.prevent="openOrder">
              <label>
                工单编号
                <input v-model="lookupId" required />
              </label>
              <div class="actions">
                <button class="primary" :disabled="!lookupId.trim()">查看工单</button>
              </div>
            </form>
          </section>
          <DispatchBoard v-else :query="query" :rooms="context.roomScopes" />
        </template>
      </template>
      <OrderDetail v-else-if="detail" :key="detail" :id="detail" :can-report="workspace.report"
        :back-href="orderHref('#/my', query)" />
      <OrdersList v-else-if="isList" :query="query" />
      <SeatWorkspace v-else-if="isHistory" :route="route" />
      <RoomApproval v-else-if="isRoomApproval" />
      <ReportForm v-else-if="workspace.report" @submitted="submittedId = $event" />
      <p v-else class="panel state" role="status">当前账号没有提交报修的权限，请从上方选择可用功能。</p>
    </template>
  </main>
</template>

<style scoped>
.repair-workspace { overflow-wrap: anywhere }
.repair-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 32px 0 18px;
  font-size: 14px;
}
.repair-heading h1 { margin: 0; font: 600 clamp(30px, 4vw, 42px)/1.4 'Songti SC', serif; letter-spacing: .06em }
.repair-heading button { margin-left: 12px }
.repair-nav { flex-wrap: wrap; gap: 4px 26px; border-bottom: 1px solid #cad8ce; margin-bottom: 22px }
.repair-nav a { padding: 10px 0; min-height: 44px }
.repair-workspace :deep(.filters label) { min-width: 0 }
@media (max-width: 720px) {
  .repair-heading { margin: 18px 0 10px }
  .repair-nav { gap: 0 16px }
  .repair-workspace :deep(input), .repair-workspace :deep(select), .repair-workspace :deep(textarea) {
    min-width: 0;
    max-width: 100%;
    font-size: 16px;
  }
  .repair-workspace :deep(button) { min-height: 44px }
  .repair-workspace :deep(.buttons) { flex-wrap: wrap }
}
@media (max-width: 480px) {
  .repair-workspace :deep(.filters), .repair-workspace :deep(.pair) { grid-template-columns: minmax(0, 1fr) }
  .repair-workspace :deep(.order-list a) { align-items: flex-start; flex-direction: column; gap: 6px }
}
@media (max-width: 760px) {
  .compact-header .bar { height:auto; flex-direction:column; align-items:flex-start; padding-block:10px 0 }
  .compact-header .bar nav { width:100%; gap:0 10px; justify-content:space-between; flex-wrap:wrap }
  .compact-header .bar nav a { min-height:44px; font-size:clamp(12px,3.8vw,14px); white-space:nowrap }
}
</style>
