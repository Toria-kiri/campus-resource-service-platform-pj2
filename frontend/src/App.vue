<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import SeatWorkspace from './m1/SeatWorkspace.vue'
import { seatRoute } from './m1/workspace'
import { orderHref, repairWorkspace } from './m3/workspace'
import ReportForm from './m3/ReportForm.vue'
import OrdersList from './m3/OrdersList.vue'
import DispatchBoard from './m3/DispatchBoard.vue'
import AuditLog from './AuditLog.vue'
import PermissionAdmin from './rbac/PermissionAdmin.vue'
import AccountLogin from './AccountLogin.vue'
import { session, restore, logout, refreshAccess, refreshError, canOpen, pendingLogin } from './session'
import OrderDetail from './m3/OrderDetail.vue'
import RoomApproval from './m2/RoomApproval.vue'

const hash = ref(location.hash || '#/seats')
const submittedId = ref('')
const route = computed(() => hash.value.split('?')[0])
const isHistory = computed(() => seatRoute(route.value))
const isBooking = computed(() => route.value === '#/availability')
const isRoomApproval = computed(() => route.value === '#/room-approval')
const isAudit = computed(() => route.value === '#/audit')
const isPermissions = computed(() => route.value === '#/permissions')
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
const denied = computed(() => !canOpen(route.value,context.value?.permissions ?? [],context.value?.identityAdmin))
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
const isM3 = computed(() => !isHistory.value && !isBooking.value && !isRoomApproval.value && !isAudit.value && !isPermissions.value)
const workspace = computed(() => repairWorkspace(context.value))
const lookupId = ref('')
const hasAccess = computed(() => desk.value && workspace.value.desks[desk.value])
const activeRepair = computed(() => desk.value || (isList.value || detail.value ? 'my' : 'report'))
const repairTitle = computed(() => {
  if (detail.value) return '工单详情'
  if (activeRepair.value === 'report') return '教室故障报修'
  return workspace.value.links.find((link) => link.key === activeRepair.value)?.title ?? '教室故障报修'
})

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
const accessVersion=ref(0)
watch(session,()=>accessVersion.value++)
function syncPermissions(){void refreshAccess()}
function navigate() {
  syncPermissions()
  hash.value = location.hash || '#/seats'
  if (desk.value || detail.value !== submittedId.value) submittedId.value = ''
  window.scrollTo(0, 0)
}
onMounted(() => {
  window.addEventListener('hashchange', navigate)
  window.addEventListener('focus',syncPermissions)
  void recover()
})
onUnmounted(() => {
  window.removeEventListener('hashchange', navigate)
  window.removeEventListener('focus',syncPermissions)
})
</script>
<template>
  <a href="#main" class="skip" @click.prevent="($refs.main as HTMLElement).focus()">跳至正文</a>
  <header class="mast seat-header">
    <div class="bar">
      <a class="brand" :href="isPermissions || isHistory ? '#/seats' : '#/report'" :aria-label="isPermissions || isHistory ? '校园服务，座位预约' : '校园服务，教室报修'">
        <span class="seal" aria-hidden="true">{{ isPermissions || isHistory ? '学' : '修' }}</span>
        校园服务
      </a>
      <nav aria-label="校园服务导航">
        <a href="#/seats" :aria-current="isHistory && !isBooking ? 'page' : undefined">座位预约</a>
        <a href="#/availability" :aria-current="isBooking ? 'page' : undefined">预约资源</a>
        <a href="#/room-approval" :aria-current="isRoomApproval ? 'page' : undefined">整室申请</a>
        <a :href="'#/' + (workspace.entry === 'my' ? 'report' : workspace.entry)"
          :aria-current="isM3 && activeRepair !== 'my' ? 'page' : undefined">故障报修</a>
        <a href="#/my" :aria-current="isM3 && activeRepair === 'my' ? 'page' : undefined">我的报修</a>
      </nav>
    </div>
  </header>
  <main id="main" ref="main" tabindex="-1" :class="{ 'repair-workspace': isM3 }">
    <p v-if="checking" role="status">正在核实登录状态…</p>
    <section v-else-if="failed" class="panel">
      暂时无法读取账号权限。
      <button @click="recover">重试</button>
      <button @click="leave">退出登录</button>
    </section>
    <AccountLogin v-else-if="!session" @retry="failed=true"/>
    <template v-else>
    <p v-if="refreshError" role="alert">{{refreshError}} <button @click="syncPermissions">重试</button></p>
    <div class="account">
      <strong>{{session.account}}</strong>
      <a v-if="context?.identityAdmin === true" href="#/permissions"
        :aria-current="isPermissions ? 'page' : undefined">权限管理</a>
      <a v-if="context?.permissions.includes('D_AUDIT_READ')" href="#/audit"
        :aria-current="isAudit ? 'page' : undefined">公共审计</a>
      <button class="text-btn" @click="leave">切换账号</button>
      <button class="text-btn" @click="leave">退出登录</button>
    </div>
    <p v-if="submittedId && submittedId === detail" role="status" class="success">
      报修已提交。
      <button class="text-btn" @click="submittedId = ''">关闭</button>
    </p>
    <template :key="accessVersion" v-if="session">
    <template v-if="isM3">
      <div v-if="!denied && (!desk || hasAccess)" class="repair-heading">
        <h1>{{ repairTitle }}</h1>
      </div>
      <nav aria-label="报修功能" class="repair-nav">
        <a v-for="link in workspace.links" :key="link.key" :href="'#/' + link.key"
          :aria-current="activeRepair === link.key ? 'page' : undefined">{{ link.title }}</a>
      </nav>
    </template>
    <p v-if="denied || (desk && !hasAccess)" class="error" role="alert">没有访问权限</p>
      <PermissionAdmin v-else-if="isPermissions" :key="session.userId" :request="session.request" />
      <AuditLog v-else-if="isAudit" :key="session.userId" :request="session.request"
        :rooms="session.context.permissionRooms?.D_AUDIT_READ ?? session.context.roomScopes" />
      <template v-else-if="desk">
        <template v-if="context && hasAccess">
          <OrderDetail
            :access="context" v-if="detail"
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
      <OrderDetail v-else-if="detail" :key="detail" :id="detail" :access="session.context"
        :back-href="orderHref('#/my', query)" />
      <OrdersList v-else-if="isList" :query="query" />
    <SeatWorkspace v-else-if="isHistory" :session="session" :route="route" />
    <RoomApproval v-else-if="isRoomApproval" :token="session.token" :context="session.context"/>
    <ReportForm v-else @submitted="submittedId = $event" />
    </template>
    </template>
  </main>
</template>

<style scoped>
.account {display:flex;gap:16px;align-items:center;justify-content:flex-end;flex-wrap:wrap;margin-bottom:16px}
.account strong {overflow-wrap:anywhere}
.account button {font-size:14px;text-decoration:underline}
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
  .seat-header .bar { height:auto; flex-direction:column; align-items:flex-start; padding-block:10px 0 }
  .seat-header .bar nav { width:100%; gap:0 10px; justify-content:space-between; flex-wrap:wrap }
  .seat-header .bar nav a { min-height:44px; font-size:clamp(12px,3.8vw,14px); white-space:nowrap }
}
</style>
