import assert from 'node:assert/strict'
import test from 'node:test'
import { orderHref, repairWorkspace } from '../src/m3/workspace.ts'

function profile(...permissions: string[]) {
  return repairWorkspace({ permissions, roomScopes: ['101'], userId: 'staff' })
}

test('未登录时不展示账号功能，有报修权限时优先显示报修入口', () => {
  assert.deepEqual(repairWorkspace().links, [])
  const student = profile('M3_REPORT')
  assert.equal(student.entry, 'report')
  assert.deepEqual(student.links.map((item) => item.key), ['report', 'my'])
  assert.equal(profile('M3_REPORT', 'M3_WORK').entry, 'report')
  assert.equal(profile('M1_REPORT_READ').entry, 'my')
})

test('工作人员只显示授权入口，安全恢复与独立验收分开', () => {
  for (const [permission, entry] of [
    ['M3_DISPATCH', 'dispatch'],
    ['M3_WORK', 'work'],
    ['M3_ACCEPT', 'acceptance'],
  ]) {
    const view = profile(permission)
    assert.equal(view.entry, entry)
    assert.deepEqual(view.links.map((link) => link.key), ['my', entry])
    assert.equal(view.report, false)
  }
  const safety = profile('M3_RESOURCE_CONTROL')
  assert.equal(safety.accept, false)
  assert.equal(safety.desks.acceptance, true)
  assert.equal(safety.links.find((link) => link.key === 'acceptance')?.title, '安全恢复')
  assert.deepEqual(safety.links.map((link) => link.key), ['my', 'acceptance', 'resource'])
  assert.equal(profile('M3_ACCEPT').desks.resource, false)
})

test('本人记录和工作台往返详情时保留筛选和分页，工单编号独立编码', () => {
  const query = 'roomId=101&status=SUBMITTED&page=2'
  for (const route of ['#/my', '#/work', '#/acceptance', '#/dispatch']) {
    assert.equal(orderHref(route, query, 'a/b?c'), route + '/a%2Fb%3Fc?' + query)
    assert.equal(orderHref(route, query), route + '?' + query)
    assert.equal(orderHref(route, ''), route)
  }
})
