import assert from 'node:assert/strict'
import test, { type TestContext } from 'node:test'
import { allItems, base, clearSession, orderPath, request, resourceState, setSession, writeOrder } from '../src/m3/api.ts'

function sessionStorageForTest(t: TestContext) {
  const saved = new Map<string, string>()
  Object.defineProperty(globalThis, 'sessionStorage', {
    configurable: true,
    value: {
      getItem: (key: string) => saved.get(key),
      setItem: (key: string, v: string) => saved.set(key, v),
      removeItem: (key: string) => saved.delete(key),
    },
  })
  t.after(() => {
    clearSession()
    Reflect.deleteProperty(globalThis, 'sessionStorage')
  })
  return saved
}

test('超时重试保留键、载荷与Bearer 凭据，不在存储中保留故障描述', async (t) => {
  const saved = sessionStorageForTest(t)
  t.mock.method(globalThis, 'fetch', async () => {
    throw new Error('lost reply')
  })
  setSession('test-token', () => {}, 'test-user')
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
    assert.equal(init.credentials, 'omit')
    const headers = new Headers(init.headers)
    assert.equal(headers.get('Idempotency-Key'), firstKey)
    assert.equal(headers.get('Authorization'), 'Bearer test-token')
    assert.deepEqual(JSON.parse(init.body as string), payload)
    return Response.json({ workOrderId: 'wo-1' }, { status: 201 })
  })
  assert.equal((await writeOrder(path, payload)).workOrderId, 'wo-1')
  assert.equal(saved.size, 0)
})
test('缺少令牌时不发送写操作', async (t) => {
  const call = t.mock.method(globalThis, 'fetch')
  await assert.rejects(
    writeOrder(orderPath('one') + '/cancel', { expectedVersion: 1, reason: '已处理' }),
    /请先登录/,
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

test('切换账号时不以新凭据发送上一位用户正在准备的操作', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json({}))
  sessionStorageForTest(t)
  setSession('first-token', () => {}, 'first-user')
  const pending = writeOrder(orderPath('one') + '/cancel', { expectedVersion: 1, reason: '误报' })
  clearSession()
  setSession('second-token', () => {}, 'second-user')
  await assert.rejects(pending, /登录账号已变更/)
  assert.equal(fetch.mock.callCount(), 0)
})

test('同账号重新登录沿用原请求，其他账号的相同提交使用独立的键', async (t) => {
  const saved = sessionStorageForTest(t)
  const keys: string[] = []
  t.mock.method(globalThis, 'fetch', async (_url: string, init: RequestInit) => {
    keys.push(new Headers(init.headers).get('Idempotency-Key')!)
    if (keys.length === 1) throw new Error('lost reply')
    return Response.json({ workOrderId: 'one' })
  })
  const send = () => writeOrder(orderPath('one') + '/cancel', { expectedVersion: 1, reason: '误报' })
  setSession('old-token', () => {}, 'first-user')
  await assert.rejects(send(), /网络连接中断/)
  clearSession()
  setSession('other-token', () => {}, 'second-user')
  await send()
  assert.notEqual(keys[0], keys[1])
  assert.equal(saved.size, 1)
  assert.doesNotMatch(JSON.stringify([...saved]), /first-user|old-token|误报/)
  clearSession()
  setSession('refreshed-token', () => {}, 'first-user')
  await send()
  assert.equal(keys[0], keys[2])
  assert.equal(saved.size, 0)
})

test('旧会话的成功响应不清除待核实记录，也不返回给新账号', async (t) => {
  const saved = sessionStorageForTest(t)
  setSession('old-token', () => {}, 'first-user')
  t.mock.method(globalThis, 'fetch', async () => {
    clearSession()
    setSession('other-token', () => {}, 'second-user')
    return Response.json({ workOrderId: 'previous-order' })
  })
  await assert.rejects(
    writeOrder(orderPath('one') + '/cancel', { expectedVersion: 1, reason: '误报' }),
    /原账号核实/,
  )
  assert.equal(saved.size, 1)
})
