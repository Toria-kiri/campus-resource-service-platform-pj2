<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import SeatWorkspace from './m1/SeatWorkspace.vue'
import { seatRoute } from './m1/workspace'
import ReportForm from './m3/ReportForm.vue'
import OrdersList from './m3/OrdersList.vue'
import DispatchBoard from './m3/DispatchBoard.vue'
import AccountLogin from './AccountLogin.vue'
import { session, restore, logout, canOpen, pendingLogin } from './session'
import OrderDetail from './m3/OrderDetail.vue'
import RoomApproval from './m2/RoomApproval.vue'

const hash = ref(location.hash || '#/seats')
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
const context = computed(() => session.value?.context)
const checking = ref(true), failed = ref(false)
const denied = computed(() => !canOpen(route.value,context.value?.permissions ?? []))
async function recover() {
  checking.value = true
  failed.value = false
  try { await restore() } catch { failed.value = pendingLogin() }
  finally { checking.value = false }
}
watch(session, () => {
  submittedId.value = lookupId.value = ''
})
function leave() {
  failed.value = false
  void logout()
}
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
function openOrder() {
  if (lookupId.value.trim())
    location.hash = '#/' + desk.value + '/' + encodeURIComponent(lookupId.value.trim())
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
  hash.value = location.hash || '#/seats'
  if (desk.value || detail.value !== submittedId.value) submittedId.value = ''
  window.scrollTo(0, 0)
}
onMounted(() => {
  window.addEventListener('hashchange', navigate)
  void recover()
})
onUnmounted(() => {
  window.removeEventListener('hashchange', navigate)
})
</script>
<template>
  <a href="#main" class="skip" @click.prevent="($refs.main as HTMLElement).focus()">跳至正文</a>
  <header class="mast seat-header">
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
    <p v-if="checking" role="status">正在核实登录状态…</p>
    <section v-else-if="failed" class="panel">
      暂时无法读取账号权限。
      <button @click="recover">重试</button>
      <button @click="leave">退出登录</button>
    </section>
    <AccountLogin v-else-if="!session" @retry="failed=true"/>
    <template v-else>
    <div class="account">
      <strong>{{session.account}}</strong>
      <button class="text-btn" @click="leave">切换账号</button>
      <button class="text-btn" @click="leave">退出登录</button>
    </div>
    <p v-if="submittedId && submittedId === detail" role="status" class="success">
      报修已提交。
      <button class="text-btn" @click="submittedId = ''">关闭</button>
    </p>
    <p v-if="denied || (desk && !hasAccess)" class="error" role="alert">没有访问权限</p>
    <template v-else-if="desk">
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
    <SeatWorkspace v-else-if="isHistory" :session="session" :route="route" />
    <RoomApproval v-else-if="isRoomApproval" :token="session.token" :context="session.context"/>
    <ReportForm v-else @submitted="submittedId = $event" />
    </template>
  </main>
</template>

<style scoped>
.account {display:flex;gap:16px;align-items:center;justify-content:flex-end;flex-wrap:wrap;margin-bottom:16px}
.account strong {overflow-wrap:anywhere}
.account button {font-size:14px;text-decoration:underline}
@media (max-width: 760px) {
  .seat-header .bar { height:auto; flex-direction:column; align-items:flex-start; padding-block:10px 0 }
  .seat-header .bar nav { width:100%; gap:0 10px; justify-content:space-between; flex-wrap:wrap }
  .seat-header .bar nav a { min-height:44px; font-size:clamp(12px,3.8vw,14px); white-space:nowrap }
}
</style>
