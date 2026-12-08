import assert from 'node:assert/strict'
import test from 'node:test'
import { allItems, base, orderPath, request, resourceState, writeOrder } from '../src/m3/api.ts'

test('超时重试保留键、载荷与会话 CSRF，不在存储中保留故障描述', async (t) => {
  const saved = new Map<string, string>()
  t.mock.method(globalThis, 'fetch', async () => {
    throw new Error('lost reply')
  })
  Object.defineProperty(globalThis, 'document', {
    configurable: true,
    value: { querySelector: () => ({ content: 'test-grant' }) },
  })
  Object.defineProperty(globalThis, 'sessionStorage', {
    configurable: true,
    value: {
      getItem: (key: string) => saved.get(key),
      setItem: (key: string, v: string) => saved.set(key, v),
      removeItem: (key: string) => saved.delete(key),
    },
  })
  t.after(() => {
    Reflect.deleteProperty(globalThis, 'document')
    Reflect.deleteProperty(globalThis, 'sessionStorage')
  })
  const payload = {
    roomId: '101',
    category: 'LIGHTING' as const,
    title: '灯具反复闪烁',
    description: '后排灯具使用时持续闪烁。',
    suspectedSafetyIssue: false,
  }
  const path = base + '/work-orders'
  await assert.rejects(writeOrder(path, payload), /网络连接中断/)
  const firstKey = [...saved.values()][0]
  assert.ok(firstKey)
  assert.ok(![...saved].flat().join('').includes(payload.title))
  t.mock.method(globalThis, 'fetch', async (url: string, init: RequestInit) => {
    assert.equal(url, path)
    assert.equal(init.credentials, 'same-origin')
    const headers = new Headers(init.headers)
    assert.equal(headers.get('Idempotency-Key'), firstKey)
    assert.equal(headers.get('X-CSRF-Token'), 'test-grant')
    assert.deepEqual(JSON.parse(init.body as string), payload)
    return Response.json({ workOrderId: 'wo-1' }, { status: 201 })
  })
  assert.equal((await writeOrder(path, payload)).workOrderId, 'wo-1')
  assert.equal(saved.size, 0)
})
test('缺少令牌时不发送写操作', async (t) => {
  Object.defineProperty(globalThis, 'document', {
    configurable: true,
    value: { querySelector: () => null },
  })
  t.after(() => Reflect.deleteProperty(globalThis, 'document'))
  const call = t.mock.method(globalThis, 'fetch')
  await assert.rejects(
    writeOrder(orderPath('one') + '/cancel', { expectedVersion: 1, reason: '已处理' }),
    /会话令牌/,
  )
  assert.equal(call.mock.callCount(), 0)
})
test('读接口收集全部教室，查询失败与空列表可区分', async (t) => {
  const mock = t.mock.method(globalThis, 'fetch', async (url: string) => {
    const page = Number(new URL(url, 'http://localhost').searchParams.get('page'))
    return Response.json({ items: [page], page, hasMore: page === 1 })
  })
  assert.deepEqual(await allItems('/rooms', new AbortController().signal), [1, 2])
  mock.mock.mockImplementation(async () => Response.json({}, { status: 401 }))
  await assert.rejects(request('/rooms'), /登录已过期/)
  mock.mock.mockImplementation(async () =>
    Response.json({ code: 'VERSION_CONFLICT' }, { status: 409 }),
  )
  await assert.rejects(request('/orders'), /刷新详情/)
})
test('在途资源操作和确认撤除有不同提示', () => {
  const source = { resourceKey: 'r', status: 'NONE' }
  assert.equal(
    resourceState(
      { ...source, operation: { status: 'RESULT_UNKNOWN', operationType: 'M314' } },
      'NOTICE_ONLY',
    ),
    '维修提示结果待核实',
  )
  assert.equal(
    resourceState(
      { ...source, operation: { status: 'RESULT_UNKNOWN', operationType: 'M315' } },
      'EMERGENCY_STOP',
    ),
    '资源恢复结果待核实',
  )
  assert.equal(
    resourceState(
      { ...source, operation: { status: 'SUCCEEDED', operationType: 'M313' } },
      'NOTICE_ONLY',
    ),
    '维修提示已撤除',
  )
})

test('工单详情按来源区分待发送、调用中和结果待核实', () => {
  for (const [operationType, status, label] of [
    ['M314', 'CREATE_PENDING', '停用请求'],
    ['M314', 'NONE', '维修提示'],
    ['M313', 'RELEASE_PENDING', '资源恢复'],
    ['M315', 'ACTIVE', '资源恢复'],
    ['M317', 'CREATE_PENDING', '计划撤回'],
  ]) {
    for (const [state, stage] of [
      ['QUEUED', '待发送'],
      ['IN_FLIGHT', '调用中'],
      ['RESULT_UNKNOWN', '结果待核实'],
    ]) {
      const source = { resourceKey: 'r', status, operation: { operationType, status: state } }
      assert.equal(resourceState(source, 'EMERGENCY_STOP'), label + stage)
    }
  }
  assert.equal(resourceState({ resourceKey: 'r', status: 'CREATE_PENDING' }, 'EMERGENCY_STOP'), '停用同步中')
})
