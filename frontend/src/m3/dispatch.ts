import { allItems, base, request, type Order, type Page, type Resource } from './api.ts'
import { canRequestCorrection, correcting } from './review.ts'
export const impacts = {
  UNASSESSED: '待确认',
  NOTICE_ONLY: '普通维修提示',
  PLANNED_STOP: '计划停用',
  EMERGENCY_STOP: '紧急停用',
}
export const queues = {
  all: '全部工单',
  assessment: '待评估',
  assignment: '待派单',
  repair: '维修中',
  overdue: '已超时',
  failed: '同步失败',
} as const
export type Queue = keyof typeof queues
export interface Context {
  userId: string
  permissions: string[]
  roomScopes: string[]
}
export function syncFailure(source: Resource) {
  const op = source.operation
  if (op?.status === 'FAILED') {
    const error = op.error
    if (error?.message && error.code) return error.message + '（' + error.code + '）'
    return error?.message || error?.code || '资源操作失败，待核实'
  }
  if (source.status === 'CREATE_FAILED' || source.status === 'CREATE_REJECTED')
    return '资源建立失败，待核实'
  return ''
}
export function failureReviewHref(order: Order, source: Resource) {
  if (order.phase === 'TERMINAL' || !syncFailure(source)) return
  const id = encodeURIComponent(order.workOrderId)
  if (source.status === 'RELEASED') return
  const type = source.operation?.operationType
  if (type === 'M313' || type === 'M315') {
    if (order.status === 'PENDING_ACCEPTANCE' || correcting(order)) return '#/acceptance/' + id
  } else if (
    type === 'M314' ||
    type === 'M317' ||
    type === 'M321' ||
    type === 'M310' ||
    ['CREATE_FAILED', 'CREATE_REJECTED'].includes(source.status)
  ) {
    return '#/resource/' + id
  }
}
export function availableActions(order: Order) {
  const actions: ('assessment' | 'assignments' | 'reject' | 'stop-corrections')[] = []
  if (correcting(order)) return actions
  if (order.status === 'SUBMITTED') {
    actions.push('assessment')
    if (order.phase === 'AWAITING_ASSIGNMENT') actions.push('assignments')
    if (canRequestCorrection(order)) actions.push('stop-corrections')
    if (order.impact === 'UNASSESSED') actions.push('reject')
  } else if (order.status === 'ASSIGNED' || order.status === 'IN_PROGRESS')
    actions.push('assignments')
  return actions
}
export async function dispatchPage(
  params: URLSearchParams,
  signal: AbortSignal,
): Promise<Page<Order>> {
  const query = new URLSearchParams({ view: 'DISPATCH' })
  for (const field of ['roomId', 'status', 'impact', 'suspectedSafetyIssue', 'urgency']) {
    const value = params.get(field)
    if (value) query.set(field, value)
  }
  const queue = params.get('queue') || 'all'
  const page = Number(params.get('page') || '1')
  if (!Number.isSafeInteger(page) || page < 1) throw new Error('页码无效，请重置筛选。')
  const size = 10
  if (queue === 'repair') {
    if (query.has('status') && query.get('status') !== 'IN_PROGRESS')
      return { items: [], page, hasMore: false }
    query.set('status', 'IN_PROGRESS')
  }
  if (queue === 'overdue') query.set('overdue', 'true')
  if (queue === 'assignment' || queue === 'assessment' || queue === 'failed') {
    if (queue !== 'failed') {
      if (query.has('status') && query.get('status') !== 'SUBMITTED')
        return { items: [], page, hasMore: false }
      query.set('status', 'SUBMITTED')
    }
    // M305 has no phase or failed-source filter. Match across its authorized pages before slicing.
    const matching = (await allItems<Order>(base + '/tasks', signal, query)).filter((order) =>
      queue === 'failed'
        ? order.resourceSync.some((source) => Boolean(syncFailure(source)))
        : order.phase === (queue === 'assessment' ? 'AWAITING_ASSESSMENT' : 'AWAITING_ASSIGNMENT'),
    )
    return {
      items: matching.slice((page - 1) * size, page * size),
      page,
      hasMore: matching.length > page * size,
    }
  }
  query.set('size', String(size))
  query.set('page', String(page))
  return request<Page<Order>>(base + '/tasks?' + query, { signal })
}
