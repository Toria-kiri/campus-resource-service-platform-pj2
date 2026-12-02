import assert from 'node:assert/strict'
import test from 'node:test'
import { pendingWithdrawal, withdrawalRequest, withdrawalTarget } from '../src/m3/withdraw.ts'
import type { Order, Resource } from '../src/m3/api.ts'
const room: Resource = { resourceKey: 'room', restrictionId: 'd-room', status: 'ACTIVE' }
const seat: Resource = {
  resourceKey: 'seat/a',
  scope: 'SEAT',
  seatId: '10115',
  status: 'CREATE_PENDING',
}
const order: Order = {
  workOrderId: 'order-a',
  roomId: '101',
  category: 'ELECTRICAL',
  title: '电路检修',
  status: 'SUBMITTED',
  phase: 'AWAITING_ASSESSMENT',
  urgency: 'NORMAL',
  version: 4,
  round: 1,
  createdAt: '2026-12-01T09:00:00+08:00',
  deadlineAt: null,
  impact: 'PLANNED_STOP',
  resourceSync: [room, seat],
}
test('单来源撤回使用 D 限制编号；原创建在途时使用对应来源编号', () => {
  assert.deepEqual(withdrawalRequest(order, 'room', ' 范围调整 '), {
    path: '/api/v1/m3/work-orders/order-a/planned-restrictions/d-room/withdraw',
    body: { expectedVersion: 4, reason: '范围调整' },
  })
  assert.equal(
    withdrawalRequest(order, seat.resourceKey, '调整计划').path,
    '/api/v1/m3/work-orders/order-a/planned-restrictions/seat%2Fa/withdraw',
  )
  assert.throws(() => withdrawalRequest(order, 'other', '原因'), /来源/)
  assert.throws(() => withdrawalRequest(order, 'room', '  '), /原因/)
})
test('过滤不可操作来源和维修阶段，混合工单保留逐来源核实入口', () => {
  for (const status of ['RELEASED', 'NONE', 'CREATE_FAILED', 'RELEASE_PENDING', 'CREATE_REJECTED'])
    assert.equal(withdrawalTarget(order, { ...room, status }), undefined)
  assert.equal(withdrawalTarget({ ...order, status: 'IN_PROGRESS' }, room), undefined)
  assert.equal(
    withdrawalTarget({ ...order, impact: 'EMERGENCY_STOP', resourceSync: [room] }, room),
    undefined,
  )
  assert.equal(withdrawalTarget({ ...order, impact: 'EMERGENCY_STOP' }, room), 'd-room')
  assert.equal(withdrawalTarget(order, { ...room, restrictionId: undefined }), undefined)
})
test('页面重开后只跟踪对应来源尚在途的 M317 回执', () => {
  const op = { requestId: 'r1', status: 'RESULT_UNKNOWN', operationType: 'M317' }
  assert.deepEqual(pendingWithdrawal({ ...room, operation: op }), {
    requestId: 'r1',
    status: 'RESULT_UNKNOWN',
  })
  assert.equal(
    pendingWithdrawal({ ...room, operation: { ...op, operationType: 'M314' } }),
    undefined,
  )
  assert.equal(pendingWithdrawal({ ...room, operation: { ...op, status: 'SUCCEEDED' } }), undefined)
})
