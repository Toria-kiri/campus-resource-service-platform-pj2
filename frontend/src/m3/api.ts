import type { impactCommand } from './impact'
import type { RepairCommand } from './work'
export const categories = {
  LIGHTING: '照明',
  ELECTRICAL: '电气',
  FURNITURE: '家具',
  ENVIRONMENT: '环境',
  OTHER: '其他',
} as const
export const statuses = {
  SUBMITTED: '已提交',
  ASSIGNED: '已派单',
  IN_PROGRESS: '维修中',
  PENDING_ACCEPTANCE: '待验收',
  COMPLETED: '已完成',
  CANCELLED: '已取消',
  REJECTED: '已驳回',
} as const
export const phases = {
  AWAITING_ASSESSMENT: '待评估',
  AWAITING_ASSIGNMENT: '待派单',
  AWAITING_START: '待开工',
  REPAIR: '维修中',
  ACCEPTANCE: '待验收',
  TERMINAL: '已结束',
} as const

export interface Room {
  roomId: string
  name: string
  building: string
}
export interface Seat {
  seatId: string
  code: string
}
export interface Report {
  roomId: string
  seatId?: string
  category: keyof typeof categories
  title: string
  description: string
  suspectedSafetyIssue: boolean
}
export interface Resource {
  resourceKey: string
  restrictionId?: string
  plan?: { startAt: string; endAt: string; startedAt?: string }
  status: string
  scope?: string
  seatId?: string
  operation?: {
    requestId?: string
    status: string
    operationType: string
    error?: { code: string; message: string }
  }
}
export const correctionLabels = {
  REQUESTED: '等待独立核实',
  VERIFIED: '已核实，等待安全恢复',
  DECLINED: '更正未通过，保留停用',
  RELEASING: '正在解除本工单的限制',
  CLEARED: '本工单的停用已解除',
  SUPERSEDED: '资源影响已变化，请重新核实',
}
export interface Order {
  plannedWorkEnabled?: boolean
  stopCorrection?: {
    state: keyof typeof correctionLabels
    requestedAt: string
    reviewedAt?: string
    requestReason?: string
    reviewReason?: string
  }
  workOrderId: string
  roomId: string
  seatId?: string
  category: Report['category']
  title: string
  description?: string
  terminationReason?: string
  suspectedSafetyIssue?: boolean
  status: keyof typeof statuses
  phase: keyof typeof phases
  version: number
  urgency: 'NORMAL' | 'URGENT'
  workerId?: string
  round: number
  createdAt: string
  deadlineAt: string | null
  estimatedCompletionAt?: string
  impact: string
  resourceSync: Resource[]
  progress?: { occurredAt: string; round: number; content: string }[]
  acceptances?: { decidedAt: string; round: number; decision: string; reason?: string }[]
  evaluation?: { score: number; comment?: string }
}
export interface Page<T> {
  items: T[]
  page: number
  hasMore: boolean
}
export const base = '/api/v1/m3'
export const orderPath = (id: string) => base + '/work-orders/' + encodeURIComponent(id)
export const detailHref = (id: string) => '#/my/' + encodeURIComponent(id)
export const formatTime = (value: string) =>
  new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))

let session: { token: string; userId: string; expired: () => void | Promise<void>; denied?:()=>Promise<void> } | undefined

export function setSession(token: string, expired: () => void | Promise<void>, userId: string, denied?:()=>Promise<void>) {
  session = { token, expired, userId, denied }
}

export function clearSession() {
  session = undefined
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const current = session
  if (current && !path.startsWith('/api/v1/m3/') && !/^\/api\/v1\/d\/rooms\/[^/?]+\/seats(?:\?|$)/.test(path))
    throw new Error('\u65e0\u6548\u7684\u670d\u52a1\u5730\u5740\u3002')
  let res: Response
  try {
    const headers = new Headers(options.headers)
    if (current) headers.set('Authorization', 'Bearer ' + current.token)
    res = await fetch(path, { ...options, headers, credentials: 'omit', redirect: 'error', cache: 'no-store' })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('网络连接中断，请恢复连接后重试。')
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    if (res.status === 401) {
      if (current && current === session) await current.expired()
      throw new Error(data?.message || '登录已过期，请重新登录。')
    }
    if (res.status === 403 && current === session) await current?.denied?.()
    if (res.status === 403) throw new Error('没有访问权限')
    if (res.status === 409 && data?.code === 'VERSION_CONFLICT')
      throw new Error('工单已更新，请刷新详情后再操作。')
    throw new Error(data?.message || '服务暂不可用，请稍后重试。')
  }
  return res.json().catch(() => {
    throw new Error('服务响应不完整，请重试。')
  })
}

export async function allItems<T>(
  path: string,
  signal: AbortSignal,
  filters?: URLSearchParams,
): Promise<T[]> {
  const items: T[] = []
  for (let page = 1; ; page++) {
    const query = new URLSearchParams(filters)
    query.set('size', '100')
    query.set('page', String(page))
    const data = await request<Page<T>>(path + '?' + query, { signal })
    items.push(...data.items)
    if (!data.hasMore) return items
    if (data.page !== page || !data.items.length) throw new Error('分页结果异常，请重试。')
  }
}

// Keep only the request fingerprint and key across reloads. Never store form text or credentials.
export async function writeOrder<T = Order>(
  path: string,
  payload:
    | Report
    | ReturnType<typeof impactCommand>
    | {
        expectedVersion: number
        round: number
        decision: 'PASS' | 'RETURN'
        reason?: string
        confirmSafetyRecovery?: boolean
      }
    | { expectedVersion: number; score: number; comment?: string }
    | RepairCommand
    | { expectedVersion: number; plannedStartAt: string; plannedEndAt: string; reason: string }
    | { expectedVersion: number; reason: string; approved?: boolean }
    | { expectedVersion: number; reason: string; urgency: Order['urgency']; valid: boolean }
    | { expectedVersion: number; reason: string; workerId: string; handoverNote?: string; estimatedCompletionAt?: string },
) {
  const current = session
  if (!current?.userId) throw new Error('请先登录后再提交。')
  const body = JSON.stringify(payload)
  const input = JSON.stringify([current.userId, path, body])
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(input))
  if (session !== current) throw new Error('登录账号已变更，未提交本次操作。')
  const fingerprint =
    'campus.m3.' +
    Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
  const key = sessionStorage.getItem(fingerprint) || crypto.randomUUID()
  sessionStorage.setItem(fingerprint, key)
  const result = await request<T>(path, {
    method: 'POST',
    body,
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': key },
  })
  if (session !== current) throw new Error('登录账号已变更，请使用原账号核实操作结果。')
  if (sessionStorage.getItem(fingerprint) === key) sessionStorage.removeItem(fingerprint)
  return result
}

export function pendingStage(status: string) {
  switch (status) {
    case 'QUEUED': return '待发送'
    case 'IN_FLIGHT': return '调用中'
    case 'RESULT_UNKNOWN': return '结果待核实'
  }
}

export function resourceState(resource: Resource, impact: string) {
  const op = resource.operation
  const stage = op && pendingStage(op.status)
  if (op && stage) {
    if (op.operationType === 'M317') return '计划撤回' + stage
    if (op.operationType === 'M321') return '计划改期' + stage
    if (op.operationType === 'M310') return '计划开工' + stage
    if (['M313', 'M315'].includes(op.operationType)) return '资源恢复' + stage
    return (resource.status === 'NONE' ? '维修提示' : '停用请求') + stage
  }
  if (resource.status === 'CREATE_REJECTED') return '本次计划停用未建立'
  if (resource.status === 'CREATE_FAILED') return '本次资源建立失败'
  if (resource.status === 'ACTIVE' && resource.plan?.startedAt)
    return '已开工，安全恢复前持续停用'
  if (op?.status === 'FAILED') {
    if (resource.status === 'ACTIVE') return '本来源停用限制仍保留'
    if (resource.status === 'NONE') return '本来源没有停用限制'
    if (resource.status === 'CREATE_PENDING') return '本来源停用建立结果待核实'
    if (resource.status === 'RELEASE_PENDING') return '本来源解除尚未确认'
  }
  if (resource.status === 'ACTIVE')
    return impact === 'PLANNED_STOP' ? '计划限制已建立' : '停用限制已建立'
  if (resource.status === 'RELEASED') return '本来源限制已解除'
  if (resource.status === 'RELEASE_PENDING') return '恢复同步中'
  if (resource.status === 'CREATE_PENDING') return '停用同步中'
  if (
    resource.status === 'NONE' &&
    op?.status === 'SUCCEEDED' &&
    ['M313', 'M315'].includes(op.operationType)
  )
    return '维修提示已撤除'
  if (resource.status === 'NONE') return '普通维修提示'
  return '资源状态待核实'
}
