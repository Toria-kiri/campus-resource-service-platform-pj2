import type { Order } from './api'
import { passed } from './review.ts'

export const impactLabels = {
  NOTICE_ONLY: '普通维修提示',
  PLANNED_STOP: '计划停用',
  EMERGENCY_STOP: '紧急停用',
} as const
type Impact = keyof typeof impactLabels
export interface ImpactForm {
  impact: Impact | ''
  scope: 'ROOM' | 'SEAT'
  seatId: string
  publicReason: string
  start: string
  end: string
  discovered: string
}
export function impactChoices(order: Order) {
  if (order.phase === 'TERMINAL') return []
  const kinds = Object.keys(impactLabels) as Impact[]
  if (passed(order)) return ['EMERGENCY_STOP'] as Impact[]
  return kinds.slice(Math.max(0, kinds.indexOf(order.impact as Impact)))
}
export function campusTimestamp(value: string) {
  if (!/^\d{4}-\d\d-\d\dT\d\d:\d\d(:\d\d)?$/.test(value))
    throw new Error('请填写完整的校园日期和时间。')
  return value + (value.length === 16 ? ':00' : '') + '+08:00'
}
export function impactCommand(order: Order, form: ImpactForm) {
  const impact = form.impact
  if (!impact || !impactChoices(order).includes(impact))
    throw new Error('请选择当前阶段允许的资源影响。')
  const publicReason = form.publicReason.trim()
  if (!publicReason) throw new Error('请填写面向预约用户的公开原因。')
  const scope = impact === 'NOTICE_ONLY' ? 'ROOM' : form.scope
  const seatId = form.seatId.trim()
  if (
    scope === 'SEAT' &&
    (!seatId.startsWith(order.roomId) || !/^[1-3]0[1-3](0[1-9]|[1-4][0-9]|50)$/.test(seatId))
  )
    throw new Error('请填写属于本教室的五位座位编号。')
  const body = {
    expectedVersion: order.version,
    impact,
    publicReason,
    scope,
    ...(scope === 'SEAT' ? { seatId } : {}),
  }
  if (impact === 'PLANNED_STOP') {
    const plannedStartAt = campusTimestamp(form.start),
      plannedEndAt = campusTimestamp(form.end)
    if (Date.parse(plannedStartAt) >= Date.parse(plannedEndAt))
      throw new Error('计划结束须晚于开始时间。')
    return { ...body, plannedStartAt, plannedEndAt }
  }
  if (impact === 'EMERGENCY_STOP' && form.discovered)
    return { ...body, discoveredAt: campusTimestamp(form.discovered) }
  return body
}
