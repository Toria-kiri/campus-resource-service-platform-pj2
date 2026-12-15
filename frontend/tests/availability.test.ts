import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { client } from '../src/m1/workspace.ts'
const api = client('fixture', () => {})
import {
  availabilityQuery,
  displayPeriods,
  readAvailability,
  type Availability,
  type PublicSegment,
  type WindowQuery,
} from '../src/booking/availability.ts'

const form: WindowQuery = {
  mode: 'room',
  roomId: '101',
  seatNumber: '7',
  date: '2026-11-30',
  from: '12:00',
  to: '13:00',
}
const fixture = JSON.parse(
  readFileSync(
    new URL('../../contracts/examples/08-multiple-sources.json', import.meta.url),
    'utf8',
  ),
)
const example = fixture.steps.find(
  (exchange: { operationId: string }) => exchange.operationId === 'D06',
)
const base: Availability = example.response.body
const segment = (
  kind: PublicSegment['kind'],
  reason: string,
  overrides: Partial<PublicSegment> = {},
): PublicSegment => ({
  startAt: base.startAt,
  endAt: base.endAt,
  publicReason: reason,
  blocking: kind !== 'NOTICE',
  kind,
  ...overrides,
})
test('契约样例中解除一个来源后，剩余来源继续停用至未知结束', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url: string, init: RequestInit) => {
    assert.equal(url, example.request.path.replace('/d/', '/m2/'))
    assert.equal(init.credentials, 'omit')
    assert.equal(new Headers(init.headers).get('Authorization'), 'Bearer fixture')
    return Response.json(base)
  })
  const snapshot = await readAvailability(form, new AbortController().signal, api)
  const [period] = displayPeriods(snapshot)
  assert.equal(snapshot.available, false)
  assert.equal(period.primary, 'RESTRICTION')
  assert.equal(period.reasons[0].endAt, null)
  assert.equal(period.reasons[0].publicReason, '另一项安全维修仍未完成')
})
test('重叠来源逐段保留原因，按实际边界切换主色', () => {
  const cut = '2026-11-30T12:10:13.250+08:00',
    later = '2026-11-30T12:35:00+08:00'
  const periods = displayPeriods({
    ...base,
    seatId: '10107',
    segments: [
      segment('PERSONAL', '个人预约'),
      segment('NOTICE', '灯具检修'),
      segment('WHOLE_ROOM', '整室活动', { startAt: cut }),
      segment('RESTRICTION', '检查供电', { startAt: cut, endAt: later }),
      segment('DISABLED', '结束恰在查询开始', {
        startAt: '2026-11-30T10:00:00+08:00',
        endAt: base.startAt,
      }),
    ],
  })
  assert.deepEqual(
    periods.map((p) => p.primary),
    ['PERSONAL', 'RESTRICTION', 'WHOLE_ROOM'],
  )
  assert.deepEqual(
    periods.map((p) => p.reasons.length),
    [2, 4, 3],
  )
  assert.equal(periods[0].end, Date.parse(cut))
  assert.equal(periods[1].end, periods[2].start)
  assert.equal(periods[2].reasons[1].publicReason, '灯具检修')
})
test('单席停用只影响对应座位，整室仍保留局部原因，普通提示独立显示', () => {
  const scoped = segment('RESTRICTION', '座位检修', { scope: 'SEAT', seatId: '10107' })
  const snapshot = { ...base, available: true, segments: [scoped, segment('NOTICE', '普通提示')] }
  const whole = displayPeriods(snapshot)[0]
  assert.equal(whole.primary, undefined)
  assert.equal(whole.reasons.length, 2)
  assert.equal(displayPeriods({ ...snapshot, seatId: '10107' })[0].primary, 'RESTRICTION')
  const other = displayPeriods({ ...snapshot, seatId: '10108' })[0]
  assert.equal(other.primary, undefined)
  assert.deepEqual(
    other.reasons.map((r) => r.kind),
    ['NOTICE'],
  )
})
test('拒绝错座位、错时段、不完整响应和无权查询，不显示空闲', async (t) => {
  const { path } = availabilityQuery({ ...form, mode: 'seat' })
  assert.match(path, /^\/api\/v1\/m1\/availability\?/)
  assert.equal(new URL(path, 'http://localhost').searchParams.get('seatId'), '10107')
  assert.throws(() => availabilityQuery({ ...form, from: '13:00' }), /起止/)
  const signal = new AbortController().signal
  const fetch = t.mock.method(globalThis, 'fetch', async () => Response.json(base))
  await assert.rejects(readAvailability({ ...form, mode: 'seat' }, signal, api), /不匹配/)
  fetch.mock.mockImplementation(async () => Response.json({ ...base, endAt: base.startAt }))
  await assert.rejects(readAvailability(form, signal, api), /不匹配/)
  fetch.mock.mockImplementation(async () =>
    Response.json({ ...base, segments: [{ kind: 'NOTICE' }] }),
  )
  await assert.rejects(readAvailability(form, signal, api), /不完整/)
  fetch.mock.mockImplementation(async () => new Response(null, { status: 403 }))
  await assert.rejects(readAvailability(form, signal, api), /权限/)
})
