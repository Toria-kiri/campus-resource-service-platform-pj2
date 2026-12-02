<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import ReportForm from './m3/ReportForm.vue'
import MyOrders from './m3/MyOrders.vue'
import DispatchBoard from './m3/DispatchBoard.vue'
import { request } from './m3/api'
import type { Context } from './m3/dispatch'
import OrderDetail from './m3/OrderDetail.vue'

const hash = ref(location.hash)
const submittedId = ref('')
const route = computed(() => hash.value.split('?')[0])
const isList = computed(() => route.value === '#/my')
const dispatch = computed(
  () => route.value === '#/dispatch' || route.value.startsWith('#/dispatch/'),
)
const query = computed(() => hash.value.split('?')[1] || '')
const context = ref<Context>()
const contextError = ref('')
const canDispatch = computed(() => context.value?.permissions.includes('M3_DISPATCH'))
const controller = new AbortController()
async function loadContext() {
  contextError.value = ''
  try {
    context.value = await request<Context>('/api/v1/d/context', { signal: controller.signal })
  } catch (e) {
    if (!controller.signal.aborted) contextError.value = (e as Error).message
  }
}
const detail = computed(() => {
  const prefix = dispatch.value ? '#/dispatch/' : '#/my/'
  if (!route.value.startsWith(prefix)) return ''
  try {
    return decodeURIComponent(route.value.slice(prefix.length))
  } catch {
    return ''
  }
})
function navigate() {
  hash.value = location.hash
  if (dispatch.value || detail.value !== submittedId.value) submittedId.value = ''
  window.scrollTo(0, 0)
}
onMounted(() => {
  window.addEventListener('hashchange', navigate)
  loadContext()
})
onUnmounted(() => {
  window.removeEventListener('hashchange', navigate)
  controller.abort()
})
</script>
<template>
  <a href="#main" class="skip" @click.prevent="($refs.main as HTMLElement).focus()">跳至正文</a>
  <header class="mast">
    <div class="bar">
      <a class="brand" href="#/report" aria-label="校园服务，教室报修">
        <span class="seal" aria-hidden="true">修</span>
        校园服务
      </a>
      <nav aria-label="报修导航">
        <a href="#/report" :aria-current="!dispatch && !isList && !detail ? 'page' : undefined">
          故障报修
        </a>
        <a href="#/my" :aria-current="!dispatch && (isList || detail) ? 'page' : undefined">
          我的报修
        </a>
        <a v-if="canDispatch" href="#/dispatch" :aria-current="dispatch ? 'page' : undefined">
          调度工作台
        </a>
      </nav>
    </div>
  </header>
  <main id="main" ref="main" tabindex="-1">
    <p v-if="submittedId && submittedId === detail" role="status" class="success">
      报修已提交。
      <button class="text-btn" @click="submittedId = ''">关闭</button>
    </p>
    <div v-if="contextError" class="error" role="alert">
      读取工作台权限失败。{{ contextError }}
      <button class="text-btn" @click="loadContext">重试</button>
    </div>
    <template v-if="dispatch">
      <p v-if="!context && !contextError" class="state" role="status">正在查询调度权限…</p>
      <p v-else-if="context && !canDispatch" class="error" role="alert">当前账号没有调度权限。</p>
      <template v-if="context && canDispatch">
        <OrderDetail
          v-if="detail"
          :key="'dispatch/' + detail"
          :id="detail"
          :dispatch-rooms="context.roomScopes"
          :back-href="'#/dispatch' + (query ? '?' + query : '')"
        />
        <DispatchBoard v-else :query="query" :rooms="context.roomScopes" />
      </template>
    </template>
    <OrderDetail v-else-if="detail" :key="detail" :id="detail" />
    <MyOrders v-else-if="isList" />
    <ReportForm v-else @submitted="submittedId = $event" />
  </main>
</template>
