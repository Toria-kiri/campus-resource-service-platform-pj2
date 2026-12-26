import { campusTimestamp } from './impact.ts'
import type { Order } from './api.ts'

export type RepairAction = 'start' | 'progress' | 'finish'
export type RepairCommand =
  | { expectedVersion: number }
  | { expectedVersion: number; content: string; estimatedCompletionAt?: string | null }
  | { expectedVersion: number; result: string }

export function repairCommand(
  action: RepairAction,
  order: Order,
  userId: string,
  text = '',
  estimate: string | null = '',
): RepairCommand {
  if (!userId || order.workerId !== userId) throw new Error('该任务未分配给当前维修人。')
  const expectedVersion = order.version
  if (action === 'start' && order.status === 'ASSIGNED') return { expectedVersion }
  if (action === 'start' || order.status !== 'IN_PROGRESS')
    throw new Error('工单阶段已变化，请刷新详情。')
  const value = text.trim()
  const length = Array.from(value).length
  if (action === 'progress') {
    if (length < 1 || length > 1000) throw new Error('维修进度需要填写 1～1000 个字符。')
    return {
      expectedVersion, content: value,
      ...(estimate === '' ? {} : { estimatedCompletionAt: estimate === null ? null : campusTimestamp(estimate) }),
    }
  }
  if (length < 5 || length > 1000) throw new Error('处理结果需要填写 5～1000 个字符。')
  return { expectedVersion, result: value }
}
