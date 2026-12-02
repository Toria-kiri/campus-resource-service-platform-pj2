<script setup lang="ts">
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import {
  base,
  categories,
  detailHref,
  formatTime,
  request,
  statuses,
  type Order,
  type Page,
} from './api'
const filters = reactive({ status: '', roomId: '', dateFrom: '', dateTo: '' })
const orders = ref<Order[]>([]),
  page = ref(1),
  more = ref(false),
  busy = ref(true),
  error = ref('')
let active: AbortController | undefined
function search() {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(filters)) if (value.trim()) query.set(key, value.trim())
  const hash = '#/my' + (query.size ? '?' + query : '')
  if (location.hash === hash) load()
  else location.hash = hash
}
function turnPage(next: number) {
  const query = new URLSearchParams(location.hash.split('?')[1])
  query.set('page', String(next))
  location.hash = '#/my?' + query
}
function reset() {
  Object.assign(filters, { status: '', roomId: '', dateFrom: '', dateTo: '' })
  search()
}
async function load() {
  if (location.hash.split('?')[0] !== '#/my') return
  active?.abort()
  const controller = new AbortController()
  active = controller
  const query = new URLSearchParams(location.hash.split('?')[1])
  for (const key of Object.keys(filters) as (keyof typeof filters)[])
    filters[key] = query.get(key) || ''
  page.value = Math.max(1, Number(query.get('page')) || 1)
  query.set('page', String(page.value))
  query.set('size', '10')
  error.value = ''
  busy.value = true
  try {
    const result = await request<Page<Order>>(base + '/work-orders/my?' + query, {
      signal: controller.signal,
    })
    if (!controller.signal.aborted) {
      orders.value = result.items
      more.value = result.hasMore
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = (e as Error).message
  } finally {
    if (!controller.signal.aborted) busy.value = false
  }
}
onMounted(() => {
  load()
  window.addEventListener('hashchange', load)
})
onUnmounted(() => {
  active?.abort()
  window.removeEventListener('hashchange', load)
})
</script>
<template>
  <div class="page-title">
    <p class="kicker">物业服务 / 我的报修</p>
    <h1>我的报修</h1>
    <p>查询本人提交的工单，跟进维修进度。</p>
  </div>
  <section class="panel records">
    <form class="filters" @submit.prevent="search()">
      <label>
        工单状态
        <select v-model="filters.status">
          <option value="">全部状态</option>
          <option v-for="(label, key) in statuses" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label>
        教室编号
        <input
          v-model="filters.roomId"
          placeholder="全部教室"
          pattern="[0-9]{3}"
          title="请输入三位教室编号"
        />
      </label>
      <label>
        起始日期
        <input type="date" v-model="filters.dateFrom" :max="filters.dateTo || undefined" />
      </label>
      <label>
        结束日期
        <input type="date" v-model="filters.dateTo" :min="filters.dateFrom || undefined" />
      </label>
      <div class="buttons">
        <button class="primary">查询</button>
        <button type="button" class="text-btn" @click="reset">重置</button>
      </div>
    </form>
    <p v-if="busy" role="status" class="state">正在查询工单…</p>
    <p v-else-if="error" role="alert" class="error">
      {{ error }}
      <button class="text-btn" @click="load">重新查询</button>
    </p>
    <p v-else-if="!orders.length" class="state">没有符合条件的报修记录。</p>
    <ul v-else class="order-list">
      <li v-for="order in orders" :key="order.workOrderId">
        <a :href="detailHref(order.workOrderId)">
          <div>
            <small>{{ order.roomId }} 教室 · {{ categories[order.category] }}</small>
            <strong>{{ order.title }}</strong>
            <time>{{ formatTime(order.createdAt) }}</time>
          </div>
          <span class="tag">{{ statuses[order.status] }}</span>
        </a>
      </li>
    </ul>
    <div v-if="!busy && !error && (more || page > 1)" class="pager">
      <button :disabled="page <= 1" @click="turnPage(page - 1)">上一页</button>
      <span>第 {{ page }} 页</span>
      <button :disabled="!more" @click="turnPage(page + 1)">下一页</button>
    </div>
  </section>
</template>
