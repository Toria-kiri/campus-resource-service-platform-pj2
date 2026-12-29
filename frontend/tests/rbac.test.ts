import { allowedIn } from '../src/permissions.ts'
import assert from 'node:assert/strict'
import test from 'node:test'
import { canOpen } from '../src/session.ts'
import { RequestError, type Request } from '../src/m1/workspace.ts'
import {
  all,
  assignment,
  assignmentBody,
  groupSources,
  missing,
  writer,
  reduction,
  message,
  type Permission,
} from '../src/rbac/access.ts'

test('权限管理只认 D 确认的最高管理员身份', () => {
  assert.equal(canOpen('#/permissions', ['D_AUDIT_READ', 'D_ROLE_EDIT']), false)
  assert.equal(canOpen('#/permissions', [], true), true)
})
test('两个操作共用前提时只提示一次，不静默授予', () => {
  const actions = ['通过', '驳回'].map(
    (permission) => ({ permission, requires: ['待办'] }) as Permission,
  )
  const selected = ['通过', '驳回']
  assert.deepEqual(missing(actions, selected), ['待办'])
  assert.deepEqual(selected, ['通过', '驳回'])
  assert.deepEqual(missing(actions, [...selected, '待办']), [])
})
test('按角色保持范围和版本，全部范围不携带旧选择，空指定范围被拒绝', () => {
  const draft = {
    version: 7,
    roleScopes: [
      { roleId: 'review', scope: 'SELECTED' as const, roomIds: ['202'] },
      { roleId: 'rooms', scope: 'ALL' as const, roomIds: ['203'] },
    ],
  }
  const body = assignmentBody('zhang', draft, ' 交接 ')
  assert.deepEqual(body.roleIds, ['review', 'rooms'])
  assert.deepEqual(
    body.roleScopes.map((s) => s.roomIds),
    [['202'], []],
  )
  assert.equal(body.expectedVersion, 7)
  draft.roleScopes[0].roomIds = []
  assert.throws(() => assignmentBody('zhang', draft, '交接'), /选择教室/)
  assert.deepEqual(assignmentBody('zhang', { version: 8, roleScopes: [] }, '撤销').roleIds, [])
})
test('相同权限保留多个来源，旧授权只能缩减或撤销', () => {
  const grant = {
    subjectId: 'a',
    grantId: 'old',
    version: 3,
    permissions: ['P', 'Q'],
    roomIds: ['202', '203'],
  }
  const sources = groupSources([
    { permission: 'P', sourceId: 'role', sourceType: 'ROLE', roomIds: ['202'] },
    { permission: 'P', sourceId: 'old', sourceType: 'GRANT', roomIds: grant.roomIds },
  ])
  assert.deepEqual(
    sources.get('P')?.map((s) => s.roomIds),
    [['202'], ['202', '203']],
  )
  assert.deepEqual(reduction(grant, ['P', 'R'], ['203', '301'], '交接'), {
    subjectId: 'a',
    permissions: ['P'],
    roomIds: ['203'],
    reason: '交接',
    expectedVersion: 3,
  })
  assert.deepEqual(reduction(grant, [], ['202'], '撤销').roomIds, [])
})
test('读取所有页，首次未分配用版本零，拒绝访问不伪装成空分配', async () => {
  const read: Request = async <T>(url: string) => {
    const page = Number(new URL(url, 'http://localhost').searchParams.get('page'))
    return { items: [page], page, hasMore: page < 3 } as T
  }
  assert.deepEqual(await all(read, 'roles'), [1, 2, 3])
  const failed = (status: number) => async () => {
    throw new RequestError(status, '拒绝')
  }
  assert.equal((await assignment(failed(404), 'a')).version, 0)
  await assert.rejects(assignment(failed(403), 'a'), /拒绝/)
})
test('重复点击不重复写入，失败重试复用请求号，修改草稿后换号', async () => {
  const keys: string[] = []
  const write = writer(async (_url, _body, key) => {
    keys.push(key!)
    throw new RequestError(409, '冲突')
  })
  const first = write('roles/abc', { name: 'A' })
  await assert.rejects(write('roles/abc', { name: 'A' }), /正在保存/)
  await assert.rejects(first, (e) => message(e).includes('刷新核对'))
  await assert.rejects(write('roles/abc', { name: 'A' }))
  await assert.rejects(write('roles/abc', { name: 'B' }))
  assert.equal(keys.length, 3)
  assert.equal(keys[0], keys[1])
  assert.notEqual(keys[1], keys[2])
})

test('同一账号的不同操作不能共享教室范围', () => {
  const context = {
    permissions: ['M2_REVIEW_L1_APPROVE', 'ROOM_DISABLE'],
    roomScopes: ['202', '203'],
    permissionRooms: { M2_REVIEW_L1_APPROVE: ['202'], ROOM_DISABLE: ['203'] },
  }
  assert.ok(allowedIn(context, '202', 'M2_REVIEW_L1_APPROVE'))
  assert.ok(!allowedIn(context, '203', 'M2_REVIEW_L1_APPROVE'))
  assert.ok(allowedIn(context, '203', 'ROOM_DISABLE'))
  assert.ok(!allowedIn(context, '202', 'ROOM_DISABLE'))
})
