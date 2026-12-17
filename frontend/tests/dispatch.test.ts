import assert from 'node:assert/strict'
import test from 'node:test'
import { dispatchPage, availableActions, failureReviewHref, syncFailure } from '../src/m3/dispatch.ts'
import { resourceState, type Order } from '../src/m3/api.ts'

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
    '解除被拒绝（DENIED）',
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

test('拒绝回执独立于来源事实，调度可核实尚待处置的工单', () => {
  const reviewing: Order = {
    ...order,
    workOrderId: 'w/1',
    status: 'PENDING_ACCEPTANCE',
    phase: 'ACCEPTANCE',
  }
  const failed = {
    resourceKey: 'one',
    status: 'ACTIVE',
    operation: {
      operationType: 'M315',
      status: 'FAILED',
      error: { code: 'VERSION_CONFLICT', message: '版本冲突' },
    },
  }
  assert.equal(resourceState(failed, 'EMERGENCY_STOP'), '本来源停用限制仍保留')
  assert.equal(syncFailure(failed), '版本冲突（VERSION_CONFLICT）')
  assert.equal(failureReviewHref(reviewing, failed), '#/acceptance/w%2F1')
  const released = { ...failed, status: 'RELEASED' }
  assert.equal(resourceState(released, 'EMERGENCY_STOP'), '本来源限制已解除')
  assert.equal(failureReviewHref(reviewing, released), undefined)
  const create = {
    ...failed,
    status: 'CREATE_FAILED',
    operation: { operationType: 'M314', status: 'FAILED' },
  }
  assert.equal(resourceState(create, 'EMERGENCY_STOP'), '本次资源建立失败')
  assert.equal(failureReviewHref(reviewing, create), '#/resource/w%2F1')
  assert.equal(failureReviewHref({ ...reviewing, phase: 'TERMINAL' }, create), undefined)
  assert.equal(failureReviewHref(reviewing, { ...failed, operation: undefined }), undefined)
})
test('派单前停用可申请更正，核实和解除期间暂停调度', () => {
  const stopped: Order = {
    ...order,
    impact: 'EMERGENCY_STOP',
    resourceSync: [{ resourceKey: 'seat', status: 'ACTIVE' }],
  }
  assert.deepEqual(availableActions(stopped), ['assessment', 'stop-corrections'])
  for (const state of ['REQUESTED', 'VERIFIED', 'RELEASING'] as const) {
    const pending = { ...stopped, stopCorrection: { state, requestedAt: order.createdAt } }
    assert.deepEqual(availableActions(pending), [])
  }
  assert.deepEqual(availableActions({ ...stopped, status: 'ASSIGNED' }), ['assignments'])
  const unknown = { resourceKey: 'other', status: 'CREATE_PENDING' }
  assert.deepEqual(availableActions({ ...stopped, resourceSync: [...stopped.resourceSync, unknown] }), ['assessment'])
})
