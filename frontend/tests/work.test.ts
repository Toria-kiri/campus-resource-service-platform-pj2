import assert from 'node:assert/strict'
import test from 'node:test'
import { repairCommand } from '../src/m3/work.ts'
import type { Order } from '../src/m3/api.ts'

const assigned: Order = {
  workOrderId: 'order-1',
  roomId: '101',
  category: 'LIGHTING',
  title: '后排灯闪烁',
  status: 'ASSIGNED',
  phase: 'AWAITING_START',
  urgency: 'NORMAL',
  version: 3,
  workerId: 'worker',
  round: 1,
  createdAt: '2026-12-01T09:00:00+08:00',
  deadlineAt: null,
  impact: 'NOTICE_ONLY',
  resourceSync: [],
}
const working: Order = { ...assigned, status: 'IN_PROGRESS', phase: 'REPAIR', version: 4 }

test('开工只携带最新版本，改派和阶段变化后阻止旧操作', () => {
  assert.deepEqual(repairCommand('start', assigned, 'worker'), { expectedVersion: 3 })
  assert.throws(() => repairCommand('start', assigned, 'another'), /未分配/)
  assert.throws(() => repairCommand('start', working, 'worker'), /阶段/)
  assert.throws(() => repairCommand('finish', assigned, 'worker', '修复故障并测试'), /阶段/)
})
test('追加进度按 Unicode 字符数验证并保留对应工单版本', () => {
  const content = '🔧'.repeat(1000)
  assert.deepEqual(repairCommand('progress', working, 'worker', ' ' + content + ' '), {
    expectedVersion: 4,
    content,
  })
  assert.throws(() => repairCommand('progress', working, 'worker', '  '), /维修进度/)
  assert.throws(() => repairCommand('progress', working, 'worker', content + '修'), /维修进度/)
})
test('完工校验处理结果上下界，生成 M312 请求', () => {
  assert.throws(() => repairCommand('finish', working, 'worker', ' 电话已通 '), /处理结果/)
  assert.deepEqual(repairCommand('finish', working, 'worker', ' 已更换镇流器 '), {
    expectedVersion: 4,
    result: '已更换镇流器',
  })
  assert.throws(() => repairCommand('finish', working, 'worker', '测'.repeat(1001)), /处理结果/)
  assert.throws(
    () => repairCommand('progress', { ...working, status: 'PENDING_ACCEPTANCE' }, 'worker', '补录'),
    /阶段/,
  )
})
