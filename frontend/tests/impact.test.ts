import assert from 'node:assert/strict'
import test from 'node:test'
import { impactChoices, impactCommand, type ImpactForm } from '../src/m3/impact.ts'
import type { Order } from '../src/m3/api.ts'

const order: Order = {
  workOrderId: 'o1',
  roomId: '101',
  category: 'LIGHTING',
  title: '灯具检修',
  status: 'SUBMITTED',
  phase: 'AWAITING_ASSESSMENT',
  urgency: 'NORMAL',
  version: 3,
  round: 1,
  createdAt: '2026-12-01T09:00:00+08:00',
  deadlineAt: null,
  impact: 'UNASSESSED',
  resourceSync: [],
}
const form: ImpactForm = {
  impact: 'NOTICE_ONLY',
  scope: 'SEAT',
  seatId: '10115',
  start: '2027-01-01T09:00',
  end: '2027-01-01T11:00',
  discovered: '2026-12-01T07:45',
  publicReason: ' 灯具检修 ',
}
test('普通提示只发送公开原因与当前版本，忽略之前填写的停用字段', () => {
  assert.deepEqual(impactCommand(order, form), {
    expectedVersion: 3,
    impact: 'NOTICE_ONLY',
    scope: 'ROOM',
    publicReason: '灯具检修',
  })
  assert.throws(() => impactCommand(order, { ...form, publicReason: '  ' }), /公开原因/)
})
test('计划时段按校园时区编码，校验时段顺序及座位归属', () => {
  const plan = { ...form, impact: 'PLANNED_STOP' as const }
  assert.deepEqual(impactCommand(order, plan), {
    expectedVersion: 3,
    impact: 'PLANNED_STOP',
    scope: 'SEAT',
    seatId: '10115',
    publicReason: '灯具检修',
    plannedStartAt: '2027-01-01T09:00:00+08:00',
    plannedEndAt: '2027-01-01T11:00:00+08:00',
  })
  assert.throws(() => impactCommand(order, { ...plan, end: plan.start }), /结束/)
  assert.throws(() => impactCommand(order, { ...plan, seatId: '10215' }), /本教室/)
})
test('紧急停用仅携带可选发现时间，当前轮验收后仅允许新的紧急隐患', () => {
  assert.deepEqual(impactCommand(order, { ...form, impact: 'EMERGENCY_STOP', scope: 'ROOM' }), {
    impact: 'EMERGENCY_STOP',
    scope: 'ROOM',
    expectedVersion: 3,
    publicReason: '灯具检修',
    discoveredAt: '2026-12-01T07:45:00+08:00',
  })
  const approved = {
    ...order,
    acceptances: [{ round: 1, decision: 'PASS', decidedAt: order.createdAt }],
  }
  assert.deepEqual(impactChoices(approved), ['EMERGENCY_STOP'])
  assert.throws(() => impactCommand(approved, form), /当前阶段/)
  assert.deepEqual(impactChoices({ ...order, impact: 'PLANNED_STOP' }), [
    'PLANNED_STOP',
    'EMERGENCY_STOP',
  ])
  assert.deepEqual(impactChoices({ ...order, status: 'COMPLETED', phase: 'TERMINAL' }), [])
})
