import assert from 'node:assert/strict'
import test from 'node:test'
import { call, filters, isoWindow } from '../src/m2/api.ts'

test('整室时段使用北京时间且筛选保留分页', () => {
  assert.deepEqual(isoWindow('2026-12-12', '09:00', '10:30'), {
    startAt: '2026-12-12T09:00:00+08:00',
    endAt: '2026-12-12T10:30:00+08:00',
  })
  assert.equal(filters({ dateFrom: '', page: 2 }), '?page=2')
})

test('提交使用显式用户凭据和原操作标识，202 保留查询信息', async (t) => {
  t.mock.method(globalThis, 'fetch', async (path, init) => {
    assert.equal(path, '/api/v1/m2/applications/app/decisions')
    assert.equal((init.headers as Headers).get('Authorization'), 'Bearer synthetic')
    assert.equal((init.headers as Headers).get('Idempotency-Key'), 'same-key')
    assert.equal(init.credentials, 'omit')
    return new Response(JSON.stringify({ requestId: 'pending', status: 'QUEUED' }), { status: 202 })
  })
  const result = await call<{ requestId: string; status: string }>(
    '/api/v1/m2/applications/app/decisions', 'synthetic', 'POST', { stage: 2 }, 'same-key',
  )
  assert.equal(result.requestId, 'pending')
  assert.equal(result.status, 'QUEUED')
})

test('明确保留服务器审批错误，依赖错误不当成成功', async (t) => {
  t.mock.method(globalThis, 'fetch', async () =>
    new Response(JSON.stringify({ message: '本级审批已经截止' }), { status: 409 }))
  await assert.rejects(call('/api/v1/m2/applications/app', 'synthetic'), /已经截止/)
})
