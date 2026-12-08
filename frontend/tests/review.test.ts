import assert from 'node:assert/strict'
import test from 'node:test'
import {
  acceptanceBody,
  evaluationBody,
  passed,
  releasePending,
  isMyOrder,
} from '../src/m3/review.ts'
import type { Order } from '../src/m3/api.ts'
const order: Order = {
  workOrderId: 'wanted',
  roomId: '101',
  category: 'LIGHTING',
  title: '检修',
  round: 2,
  version: 7,
  createdAt: '2026-12-01T09:00:00+08:00',
  deadlineAt: null,
  status: 'PENDING_ACCEPTANCE',
  phase: 'ACCEPTANCE',
  urgency: 'URGENT',
  impact: 'EMERGENCY_STOP',
  resourceSync: [],
}

test('验收绑定当前轮次与版本，仅通过停用工单时可附带安全确认', () => {
  assert.deepEqual(acceptanceBody(order, 'PASS', '', true), {
    expectedVersion: 7,
    round: 2,
    decision: 'PASS',
    confirmSafetyRecovery: true,
  })
  assert.deepEqual(acceptanceBody(order, 'RETURN', ' 设备仍有异响 ', true), {
    expectedVersion: 7,
    round: 2,
    decision: 'RETURN',
    reason: '设备仍有异响',
  })
  assert.ok(
    !(
      'confirmSafetyRecovery' in
      acceptanceBody({ ...order, impact: 'NOTICE_ONLY' }, 'PASS', '', true)
    ),
  )
  assert.throws(() => acceptanceBody(order, 'RETURN', ' 过短 ', false), /退回原因/)
  assert.throws(() => acceptanceBody(order, 'PASS', '测'.repeat(501), false), /最多/)
})
test('历史通过与当前通过区分，D 解除结果未知时继续等待', () => {
  const record = { round: 1, decision: 'PASS', decidedAt: order.createdAt }
  assert.equal(passed({ ...order, acceptances: [record] }), false)
  assert.equal(passed({ ...order, acceptances: [{ ...record, round: 2 }] }), true)
  const source = {
    resourceKey: 's',
    status: 'ACTIVE',
    operation: { status: 'RESULT_UNKNOWN', operationType: 'M315' },
  }
  assert.equal(releasePending({ ...order, resourceSync: [source] }), true)
  assert.equal(
    releasePending({
      ...order,
      resourceSync: [{ ...source, operation: { ...source.operation, status: 'FAILED' } }],
    }),
    false,
  )
})
test('评价只接受整数 1～5 分与最多 500 个字符，空白评价省略', () => {
  assert.deepEqual(evaluationBody(order, 1, ' '), { expectedVersion: 7, score: 1 })
  for (const score of [0, 1.5, 6]) assert.throws(() => evaluationBody(order, score, ''), /评分|分/)
  assert.equal(evaluationBody(order, 5, '🔧'.repeat(500)).comment, '🔧'.repeat(500))
  assert.throws(() => evaluationBody(order, 5, '🔧'.repeat(501)), /500/)
})
test('从本人记录跨页确认归属，并区分查询失败', async (t) => {
  let broken = false
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    const u = new URL(url, 'http://localhost')
    assert.equal(u.pathname, '/api/v1/m3/work-orders/my')
    const page = Number(u.searchParams.get('page'))
    if (broken && page === 2) return Response.json({ message: '读取失败' }, { status: 503 })
    return Response.json({
      page,
      hasMore: page === 1,
      items: [{ ...order, workOrderId: page === 1 ? 'another' : 'wanted' }],
    })
  })
  const signal = new AbortController().signal
  assert.equal(await isMyOrder(order, signal), true)
  assert.equal(await isMyOrder({ ...order, workOrderId: 'unrelated' }, signal), false)
  broken = true
  await assert.rejects(isMyOrder(order, signal), /读取失败/)
})
