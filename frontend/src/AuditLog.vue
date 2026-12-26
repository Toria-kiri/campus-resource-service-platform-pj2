<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import type { Request } from './m1/workspace'
import { formatTime } from './m3/api'

type Change = { field: string; before: unknown; after: unknown }
type AuditEvent = {
  auditId: string
  businessModule: string
  businessId: string
  action: string
  occurredAt: string
  recordedAt: string
  reason?: string
  changes?: Change[]
}
type Page = { items: AuditEvent[]; page: number; hasMore: boolean }
const props = defineProps<{ request: Request; rooms: string[] }>()
const actions: Record<string, string> = {
  M302: '提交报修', M306: '评估故障', M307: '驳回报修', M308: '取消报修',
  M309: '派单或改派', M310: '申请开工', M311: '更新维修进度', M312: '提交完工',
  M313: '提交验收意见', M314: '提交资源影响', M315: '申请安全恢复', M316: '提交评价',
  M317: '申请撤回计划', M319: '申请更正停用', M320: '核实停用更正', M321: '申请改期',
  CREATE: '提交整室申请', FIRST_REVIEW: '一级审批通过', FINAL_REVIEW: '二级审批通过',
  REJECT_L1: '一级审批驳回', REJECT_L2: '二级审批驳回', APPROVED: '整室申请已批准',
  WITHDRAW: '撤销整室申请', role: '修改角色', grant: '调整权限', assignment: '分配角色',
  email: '修改邮箱', 'room-status': '变更教室状态', 'opening-window': '调整开放时间',
  'reservation-policy': '调整预约规则',
}
const fields: Record<string, string> = {
  name: '名称', version: '版本', permissions: '权限', roomIds: '教室范围', roleIds: '角色',
  maxHours: '最大小时数', openingWindows: '开放时间', disabled: '已停用', status: '状态',
  phase: '阶段', round: '轮次', impact: '影响', urgency: '紧急程度',
}
function display(value: unknown) {
  if (typeof value === 'boolean') return value ? '是' : '否'
  return value ?? '无'
}
const room = ref('')
const result = ref<Page>()
const busy = ref(false)
const error = ref('')
let current: AbortController | undefined
async function load(page = 1) {
  current?.abort()
  const controller = new AbortController()
  current = controller
  busy.value = true
  result.value = undefined
  error.value = ''
  const params = new URLSearchParams({ page: String(page), size: '10' })
  if (room.value) params.set('roomId', room.value)
  try {
    const data = await props.request<Page>('/api/v1/d/audit-events?' + params,
      undefined, undefined, AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]))
    if (!Array.isArray(data.items) || data.page !== page || typeof data.hasMore !== 'boolean')
      throw new Error('审计数据不完整，请重试。')
    if (!controller.signal.aborted) result.value = data
  } catch (cause) {
    if (!controller.signal.aborted)
      error.value = cause instanceof TypeError || cause instanceof DOMException
        ? '查询失败，请检查网络后重试。' : (cause as Error).message
  } finally {
    if (!controller.signal.aborted) busy.value = false
  }
}
onMounted(() => load())
onUnmounted(() => current?.abort())
</script>

<template>
  <section class="panel records audit-log">
    <h1>公共审计记录</h1>
    <p>按登记时间从新到旧排列。仅显示授权范围内的记录，时间为北京时间。</p>
    <div class="audit-controls">
      <label>教室
        <select v-model="room" @change="load()">
          <option value="">全部授权范围</option>
          <option v-for="id in rooms" :key="id" :value="id">{{ id }} 教室</option>
        </select>
      </label>
      <button class="primary" :disabled="busy" @click="load()">刷新记录</button>
    </div>
    <p v-if="busy" role="status" class="state">正在查询审计记录…</p>
    <p v-else-if="error" role="alert" class="error">{{ error }}</p>
    <template v-else-if="result">
      <p v-if="!result.items.length" class="state" role="status">当前范围暂无审计记录。</p>
      <ol v-else>
        <li v-for="row in result.items" :key="row.auditId">
          <div class="audit-title">
            <strong>{{ actions[row.action] ?? row.action }}</strong>
            <span class="tag">{{ row.businessModule }} · {{ row.action }}</span>
          </div>
          <div>业务编号 {{ row.businessId }}</div>
          <small>发起于 {{ formatTime(row.occurredAt) }} · 登记于 {{ formatTime(row.recordedAt) }}</small>
          <p v-if="row.reason">原因 {{ row.reason }}</p>
          <div v-for="change in row.changes" :key="change.field">
            {{ fields[change.field] ?? change.field }}　{{ display(change.before) }} → {{ display(change.after) }}
          </div>
          <small>审计编号 {{ row.auditId }}</small>
        </li>
      </ol>
      <div class="pager" v-if="result.page > 1 || result.hasMore">
        <button :disabled="result.page === 1" @click="load(result.page - 1)">上一页</button>
        <span>第 {{ result.page }} 页</span>
        <button :disabled="!result.hasMore" @click="load(result.page + 1)">下一页</button>
      </div>
    </template>
  </section>
</template>

<style scoped>
.audit-controls, .audit-title { display: flex; flex-wrap: wrap; gap: 12px; align-items: end; }
.audit-controls label { min-width: 11rem; }
.audit-title { align-items: center; justify-content: space-between; }
ol { list-style: none; padding: 0; }
li { padding: 16px 0; border-top: 1px solid #dde5e8; overflow-wrap: anywhere; line-height: 1.8; }
small { display: block; color: #506470; }
</style>
