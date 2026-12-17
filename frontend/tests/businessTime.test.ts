import test from 'node:test'
import assert from 'node:assert/strict'
import { businessNow, localTime, milestones, syncDemoTime, usingDemoTime } from '../src/businessTime.ts'
import { campusDate } from '../src/booking/availability.ts'

test('未连接演示进程时使用系统时间，连接后跨年按北京时间显示', () => {
  assert.equal(usingDemoTime(), false)
  const start = Date.now()
  assert.ok(businessNow() >= start)
  syncDemoTime('2027-01-01T00:00:00+08:00', false)
  assert.equal(campusDate(), '2027-01-01')
  assert.equal(localTime(businessNow()-1000), '2026-12-31T23:59:59')
})

test('九个预约节点精确到秒，结束节点使用实际预约时长', () => {
  const steps = milestones('2026-12-17T09:00:00+08:00','2026-12-17T12:00:00+08:00')
  assert.deepEqual(steps.map(step=>localTime(step.at).slice(11)), [
    '08:44:59','08:45:00','09:00:00','09:10:00','09:14:59','09:15:00',
    '09:15:01','11:59:59','12:00:00',
  ])
})
