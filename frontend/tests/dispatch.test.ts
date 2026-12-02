import assert from 'node:assert/strict'
import test from 'node:test'
import { dispatchPage, availableActions, syncFailure } from '../src/m3/dispatch.ts'
import type { Order } from '../src/m3/api.ts'

const signal = new AbortController().signal
const order: Order = {
  workOrderId: 'o',
  roomId: '101',
  title: '教室照明故障',
  category: 'LIGHTING',
  phase: 'AWAITING_ASSESSMENT',
  status: 'SUBMITTED',
  version: 1,
  round: 1,
  createdAt: '2026-12-01T09:00:00+08:00',
  deadlineAt: null,
  urgency: 'NORMAL',
  impact: 'UNASSESSED',
  resourceSync: [],
}
test('超时查询固定为调度视图并传递筛选', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    const params = new URL(url, 'http://localhost').searchParams
    assert.deepEqual(Object.fromEntries(params), {
      view: 'DISPATCH',
      roomId: '101',
      impact: 'NOTICE_ONLY',
      suspectedSafetyIssue: 'false',
      overdue: 'true',
      size: '10',
      page: '2',
    })
    return Response.json({ items: [order], page: 2, hasMore: false })
  })
  const page = await dispatchPage(
    new URLSearchParams(
      'queue=overdue&view=WORK&roomId=101&impact=NOTICE_ONLY&suspectedSafetyIssue=false&page=2',
    ),
    signal,
  )
  assert.equal(page.items[0].workOrderId, 'o')
})
test('待派单匹配跨服务端分页，第二页也保留教室筛选', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    const query = new URL(url, 'http://localhost').searchParams
    assert.equal(query.get('status'), 'SUBMITTED')
    assert.equal(query.get('roomId'), '101')
    const page = Number(query.get('page'))
    const ready = { ...order, phase: 'AWAITING_ASSIGNMENT' }
    return Response.json({
      page,
      hasMore: page === 1,
      items: page === 1 ? [order, ...Array(10).fill(ready)] : [{ ...ready, workOrderId: 'last' }],
    })
  })
  const response = await dispatchPage(
    new URLSearchParams('queue=assignment&roomId=101&page=2'),
    signal,
  )
  assert.deepEqual(
    response.items.map((item) => item.workOrderId),
    ['last'],
  )
  assert.equal(response.hasMore, false)
})
test('同步失败按各来源筛选，第二页读取失败时报告错误', async (t) => {
  const failed = { resourceKey: 'f', status: 'CREATE_REJECTED' }
  const other = { resourceKey: 'a', status: 'ACTIVE' }
  const affected = { ...order, resourceSync: [other, failed] }
  let offline = false
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    const page = Number(new URL(url, 'http://localhost').searchParams.get('page'))
    if (page === 2 && offline) return Response.json({ message: '目录超时' }, { status: 503 })
    return Response.json({ page, hasMore: page === 1, items: page === 1 ? [affected] : [order] })
  })
  const q = new URLSearchParams('queue=failed')
  assert.deepEqual((await dispatchPage(q, signal)).items, [affected])
  offline = true
  await assert.rejects(dispatchPage(q, signal), /目录超时/)
  assert.equal(
    syncFailure({
      ...other,
      operation: {
        operationType: 'M315',
        status: 'FAILED',
        error: { code: 'DENIED', message: '解除被拒绝' },
      },
    }),
    '解除被拒绝',
  )
  assert.equal(
    syncFailure({ ...other, operation: { operationType: 'M315', status: 'RESULT_UNKNOWN' } }),
    '',
  )
})
test('按阶段开放首次派单与改派，终态无操作', () => {
  assert.deepEqual(availableActions(order), ['assessment', 'reject'])
  assert.ok(availableActions({ ...order, phase: 'AWAITING_ASSIGNMENT' }).includes('assignments'))
  assert.deepEqual(availableActions({ ...order, status: 'IN_PROGRESS', phase: 'REPAIR' }), [
    'assignments',
  ])
  assert.deepEqual(availableActions({ ...order, status: 'REJECTED', phase: 'TERMINAL' }), [])
})
