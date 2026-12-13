import assert from 'node:assert/strict'
import test from 'node:test'
import { call, filters, isoWindow, readWithServerTime } from '../src/m2/api.ts'
import { bookingDates, durationMinutes, finalConfirmationDeadline, validateBookingWindow, validateParticipantCount } from '../src/m2/booking.ts'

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

test('校园日期跨年和午夜时只允许未来第 3 至第 7 天', () => {
  assert.deepEqual(bookingDates(Date.parse('2026-12-28T16:00:00Z')), [
    '2027-01-01', '2027-01-02', '2027-01-03', '2027-01-04', '2027-01-05',
  ])
  assert.equal(bookingDates(Date.parse('2026-12-28T15:59:59Z'))[0], '2026-12-31')
  assert.equal(finalConfirmationDeadline('2027-01-01'), '2026-12-31 22:00')
})

test('申请必须位于同一开放区间，停用教室和未知容量不允许提交', () => {
  const dates = ['2026-12-16']
  const room = {
    roomId: '101', name: '演示教室', building: '演示楼', effectiveCapacity: 25,
    openingWindows: [{ start: '08:00', end: '12:00' }, { start: '13:00', end: '18:00' }],
    disabled: false, archived: false,
  }
  assert.equal(validateBookingWindow(room, dates[0], '09:30', '11:00', dates), '')
  assert.equal(durationMinutes('09:30', '11:00'), 90)
  assert.match(validateBookingWindow(room, dates[0], '11:30', '13:30', dates), /连续开放/)
  assert.match(validateBookingWindow(room, dates[0], '09:15', '11:00', dates), /整点或半点/)
  assert.match(validateBookingWindow(room, '2026-12-15', '09:00', '11:00', dates), /第 3 至第 7 天/)
  assert.match(validateBookingWindow({ ...room, disabled: true }, dates[0], '09:00', '11:00', dates), /不能申请/)
  assert.equal(validateParticipantCount(room, 25), '')
  assert.match(validateParticipantCount(room, 26), /1 至 25/)
  assert.match(validateParticipantCount(room, 1.5), /整数/)
  assert.match(validateParticipantCount(undefined, 1), /无法确认/)
})

test('日期选项可使用 M2 HTTP 响应的服务端时间', async (t) => {
  t.mock.method(globalThis, 'fetch', async () =>
    new Response(JSON.stringify({ items: [] }), { headers: { Date: 'Mon, 28 Dec 2026 16:00:00 GMT' } }))
  const result = await readWithServerTime('/api/v1/m2/rooms', 'synthetic')
  assert.equal(bookingDates(result.serverTime)[0], '2027-01-01')
})
