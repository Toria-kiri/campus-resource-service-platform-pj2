<script setup lang="ts">
import { businessNow } from '../businessTime'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { categories, formatTime, phases, statuses, type Order, type Page } from './api'
import { dispatchPage, impacts, queues, syncFailure, type Queue } from './dispatch'
const props = defineProps<{ query: string; rooms: string[] }>()
const params = computed(() => new URLSearchParams(props.query))
const queue = computed(() => params.value.get('queue') || 'all')
const result = ref<Page<Order>>(),
  busy = ref(true),
  error = ref(''),
  now = ref(businessNow())
let active: AbortController | undefined
let clock: ReturnType<typeof setInterval>
function filter(field: string, value: string) {
  const next = new URLSearchParams(params.value)
  if (value) next.set(field, value)
  else next.delete(field)
  if (field !== 'page') next.delete('page')
  location.hash = '#/dispatch' + (next.size ? '?' + next : '')
}
function select(field: string, e: Event) {
  filter(field, (e.target as HTMLSelectElement).value)
}
function open(id: string) {
  return '#/dispatch/' + encodeURIComponent(id) + (props.query ? '?' + props.query : '')
}
async function load() {
  active?.abort()
  const ctl = new AbortController()
  active = ctl
  busy.value = true
  error.value = ''
  try {
    const page = await dispatchPage(params.value, ctl.signal)
    if (!ctl.signal.aborted) result.value = page
  } catch (e) {
    if (!ctl.signal.aborted) error.value = (e as Error).message
  } finally {
    if (!ctl.signal.aborted) busy.value = false
  }
}
watch(() => props.query, load, { immediate: true })
function syncDemo() {
  now.value = businessNow()
  if (!busy.value) void load()
}
onMounted(() => {
  window.addEventListener('demo-change', syncDemo)
  clock = setInterval(() => {
    now.value = businessNow()
    if (queue.value === 'overdue' && !busy.value) load()
  }, 60000)
})
onUnmounted(() => {
  window.removeEventListener('demo-change', syncDemo)
  clearInterval(clock)
  active?.abort()
})
</script>
<template>
  <div class="page-title"><h1>调度工作台</h1></div>
  <section class="panel records">
    <div class="queue-tabs" aria-label="工单队列">
      <button
        v-for="(name, key) in queues"
        :key="key"
        :aria-pressed="queue === key"
        @click="filter('queue', key === 'all' ? '' : key)"
      >
        {{ name }}
      </button>
    </div>
    <div class="filters">
      <label>
        管理教室
        <select :value="params.get('roomId') || ''" @change="select('roomId', $event)">
          <option value="">全部授权教室</option>
          <option v-for="r in rooms" :key="r" :value="r">{{ r }} 教室</option>
        </select>
      </label>
      <label>
        工单状态
        <select :value="params.get('status') || ''" @change="select('status', $event)">
          <option value="">全部状态</option>
          <option v-for="(name, key) in statuses" :key="key" :value="key">{{ name }}</option>
        </select>
      </label>
      <label>
        资源影响
        <select :value="params.get('impact') || ''" @change="select('impact', $event)">
          <option value="">全部影响</option>
          <option v-for="(name, key) in impacts" :key="key" :value="key">{{ name }}</option>
        </select>
      </label>
      <label>
        安全标记
        <select
          :value="params.get('suspectedSafetyIssue') || ''"
          @change="select('suspectedSafetyIssue', $event)"
        >
          <option value="">全部</option>
          <option value="true">疑似影响安全</option>
          <option value="false">未标记</option>
        </select>
      </label>
    </div>
    <div class="row queue-heading">
      <h2>{{ queues[queue as Queue] || '全部工单' }}</h2>
      <div class="buttons">
        <a v-if="query" href="#/dispatch">重置筛选</a>
        <button class="text-btn" @click="load">刷新列表</button>
      </div>
    </div>
    <p v-if="busy" role="status">正在查询调度工单…</p>
    <p v-else-if="error" class="error" role="alert">
      {{ error }}
      <button class="text-btn" @click="load">重试查询</button>
    </p>
    <template v-else-if="result">
      <p v-if="!result.items.length" class="state">当前队列没有符合条件的工单。</p>
      <ul v-else class="order-list">
        <li v-for="o in result.items" :key="o.workOrderId">
          <a :href="open(o.workOrderId)">
            <div>
              <small>
                {{ o.roomId }} 教室 · {{ categories[o.category] }} ·
                {{ o.urgency === 'URGENT' ? '紧急' : '普通' }}
              </small>
              <strong>{{ o.title }}</strong>
              <span v-if="o.suspectedSafetyIssue" class="flag">疑似影响安全</span>
              <span v-if="o.deadlineAt && Date.parse(o.deadlineAt) <= now" class="flag">
                阶段已超时
              </span>
              <span
                v-for="r in o.resourceSync.filter((r) => syncFailure(r))"
                :key="r.resourceKey"
                class="flag"
              >
                同步失败 · {{ syncFailure(r) }}
              </span>
              <time v-if="o.deadlineAt">阶段截止 {{ formatTime(o.deadlineAt) }}</time>
            </div>
            <span class="tag">
              {{ o.phase === 'TERMINAL' ? statuses[o.status] : phases[o.phase] }}
            </span>
          </a>
        </li>
      </ul>
      <div v-if="result.hasMore || result.page > 1" class="pager">
        <button :disabled="result.page <= 1" @click="filter('page', String(result.page - 1))">
          上一页
        </button>
        <span>第 {{ result.page }} 页</span>
        <button :disabled="!result.hasMore" @click="filter('page', String(result.page + 1))">
          下一页
        </button>
      </div>
    </template>
  </section>
</template>
