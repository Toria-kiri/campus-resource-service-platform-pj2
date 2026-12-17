import { orderPath, type Order, type Resource } from './api.ts'

import { correcting } from './review.ts'

export function withdrawalTarget(order: Order, source: Resource) {
  if (correcting(order)) return undefined
  if (order.status !== 'SUBMITTED' && order.status !== 'ASSIGNED') return undefined
  // An emergency may have been added after a plan. M317 checks the selected source's original intent.
  const mayIncludePlan =
    order.impact === 'PLANNED_STOP' ||
    (order.impact === 'EMERGENCY_STOP' && order.resourceSync.length > 1)
  if (!mayIncludePlan) return undefined
  if (source.status === 'ACTIVE') return source.restrictionId
  if (source.status === 'CREATE_PENDING') return source.restrictionId || source.resourceKey
}
export function pendingWithdrawal(source: Resource) {
  const op = source.operation
  if (
    op?.operationType === 'M317' &&
    op.requestId &&
    ['QUEUED', 'IN_FLIGHT', 'RESULT_UNKNOWN'].includes(op.status)
  )
    return { requestId: op.requestId, status: op.status }
}
export function withdrawalRequest(order: Order, sourceKey: string, reason: string) {
  const source = order.resourceSync.find((r) => r.resourceKey === sourceKey)
  const target = source && withdrawalTarget(order, source)
  if (!target) throw new Error('来源状态已变化，请刷新工单后核对。')
  const explanation = reason.trim()
  if (!explanation) throw new Error('请填写撤回原因。')
  return {
    path:
      orderPath(order.workOrderId) +
      '/planned-restrictions/' +
      encodeURIComponent(target) +
      '/withdraw',
    body: { expectedVersion: order.version, reason: explanation },
  }
}
