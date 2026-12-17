import { base, request, type Order, type Page } from './api.ts'

export function hasStop(order: Order) {
  return order.impact === 'PLANNED_STOP' || order.impact === 'EMERGENCY_STOP'
}
export function correcting(order: Order) {
  return order.status === 'SUBMITTED' &&
    ['REQUESTED', 'VERIFIED', 'RELEASING'].includes(order.stopCorrection?.state ?? '')
}
export function canRequestCorrection(order: Order) {
  return order.status === 'SUBMITTED' && !order.workerId && hasStop(order) &&
    !correcting(order) && order.resourceSync.some((r) => r.status === 'ACTIVE') &&
    order.resourceSync.every((r) =>
      ['ACTIVE', 'NONE', 'RELEASED', 'CREATE_REJECTED'].includes(r.status) &&
      !['QUEUED', 'IN_FLIGHT', 'RESULT_UNKNOWN'].includes(r.operation?.status ?? ''),
    )
}
export function passed(order: Order) {
  return Boolean(order.acceptances?.some((a) => a.round === order.round && a.decision === 'PASS'))
}
export function releasePending(order: Order) {
  return order.resourceSync.some(
    (r) =>
      r.status === 'RELEASE_PENDING' ||
      (r.operation &&
        ['M313', 'M315'].includes(r.operation.operationType) &&
        ['QUEUED', 'IN_FLIGHT', 'RESULT_UNKNOWN'].includes(r.operation.status)),
  )
}
export function acceptanceBody(
  order: Order,
  decision: 'PASS' | 'RETURN',
  reason: string,
  confirmSafety: boolean,
) {
  const text = reason.trim(),
    length = Array.from(text).length
  if (length > 500 || (decision === 'RETURN' && length < 5))
    throw new Error('退回原因需要 5～500 个字符，验收说明最多 500 个字符。')
  return {
    expectedVersion: order.version,
    round: order.round,
    decision,
    ...(text ? { reason: text } : {}),
    ...(confirmSafety && decision === 'PASS' && hasStop(order)
      ? { confirmSafetyRecovery: true }
      : {}),
  }
}
export function evaluationBody(order: Order, score: number, comment: string) {
  if (!Number.isInteger(score) || score < 1 || score > 5) throw new Error('请选择 1～5 分。')
  const text = comment.trim()
  if (Array.from(text).length > 500) throw new Error('评价最多 500 个字符。')
  return { expectedVersion: order.version, score, ...(text ? { comment: text } : {}) }
}
// M304 also serves management roles. M303 identifies the signed-in reporter's own records.
export async function isMyOrder(order: Order, signal: AbortSignal) {
  const query = new URLSearchParams({ roomId: order.roomId, size: '100' })
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const result = await request<Page<Order>>(base + '/work-orders/my?' + query, { signal })
    if (result.items.some((item) => item.workOrderId === order.workOrderId)) return true
    if (!result.hasMore) return false
    if (result.page !== page || !result.items.length)
      throw new Error('本人记录分页异常，请刷新重试。')
  }
}
