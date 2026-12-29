import { RequestError, type Request } from '../m1/workspace.ts'
export type Role = {
  roleId: string
  name: string
  description: string
  enabled: boolean
  protected: boolean
  permissions: string[]
  memberCount: number
  version: number
}
export type Permission = {
  permission: string
  description: string
  scopeType: keyof typeof scopes
  requires: string[]
  assignable: boolean
  roleIds: string[]
}
export type Room = { roomId: string; name: string; disabled: boolean; purposes: string[] }
export type Account = {
  userId: string
  account: string
  displayName: string
  accountType: 'STUDENT' | 'STAFF' | 'IDENTITY_ADMIN'
}
export type Scope = { roleId: string; scope: 'ALL' | 'SELECTED'; roomIds: string[] }
export type Assignment = { version: number; roleScopes: Scope[] }
export type Grant = {
  grantId: string
  subjectId: string
  permissions: string[]
  roomIds: string[]
  version: number
}
export type Source = {
  permission: string
  sourceType: 'GRANT' | 'ROLE' | 'SYSTEM' | 'STUDENT'
  sourceId: string
  roomIds: string[]
}
export type Effective = { sources: Source[]; grants: Grant[] }
export type Page<T> = { items: T[]; page: number; hasMore: boolean }
export const scopes = { ROOM: '按教室', SELF: '仅本人', GLOBAL: '全校', SYSTEM: '系统保护' }
export const groups = ['座位预约', '教室配置', '整室审批', '维修管理', '公共管理']
export function group(code: string) {
  return (
    ({ M1: groups[0], ROOM: groups[1], M2: groups[2], M3: groups[3] } as Record<string, string>)[
      code.split('_')[0]
    ] ?? groups[4]
  )
}
export function missing(actions: Permission[], selected: string[]) {
  return [
    ...new Set(
      actions
        .filter((a) => selected.includes(a.permission))
        .flatMap((a) => a.requires)
        .filter((p) => !selected.includes(p)),
    ),
  ]
}
export function assignmentBody(subjectId: string, draft: Assignment, reason: string) {
  if (draft.roleScopes.some((s) => s.scope === 'SELECTED' && !s.roomIds.length))
    throw Error('请为每个指定范围的角色选择教室。')
  return {
    subjectId,
    roleIds: draft.roleScopes.map((s) => s.roleId),
    roleScopes: draft.roleScopes.map((s) => ({ ...s, roomIds: s.scope === 'ALL' ? [] : s.roomIds })),
    expectedVersion: draft.version,
    reason: reason.trim(),
  }
}
export function reduction(grant: Grant, permissions: string[], rooms: string[], reason: string) {
  const revoke = !permissions.length || !rooms.length
  return {
    subjectId: grant.subjectId,
    expectedVersion: grant.version,
    reason: reason.trim(),
    permissions: revoke ? [] : grant.permissions.filter((p) => permissions.includes(p)),
    roomIds: revoke ? [] : grant.roomIds.filter((r) => rooms.includes(r)),
  }
}
export function range(scope: Scope) {
  return scope.scope === 'ALL' ? '全部适用教室' : scope.roomIds.join('、')
}
export function groupSources(sources: Source[]) {
  const result = new Map<string, Source[]>()
  for (const s of sources) result.set(s.permission, [...(result.get(s.permission) ?? []), s])
  return result
}
export const root = '/api/v1/d/'
export const id = encodeURIComponent
export async function all<T>(request: Request, path: string) {
  const rows: T[] = []
  for (let page = 1; ; page++) {
    const data = await request<Page<T>>(
      root + path + (path.includes('?') ? '&' : '?') + 'size=100&page=' + page,
    )
    if (data.page !== page || !Array.isArray(data.items) || typeof data.hasMore !== 'boolean')
      throw Error('分页结果不完整，请刷新。')
    rows.push(...data.items)
    if (!data.hasMore) return rows
  }
}
export async function assignment(request: Request, uid: string) {
  try {
    return await request<Assignment>(root + 'users/' + id(uid) + '/roles')
  } catch (e) {
    if (e instanceof RequestError && e.status === 404) return { version: 0, roleScopes: [] }
    throw e
  }
}
export function writer(request: Request) {
  let last = '',
    key = '',
    busy = false
  return async (path: string, body: object) => {
    if (busy) throw Error('正在保存')
    const signature = JSON.stringify([path, body])
    if (last !== signature) {
      key = crypto.randomUUID()
      last = signature
    }
    busy = true
    try {
      await request(root + path, body, key, undefined, 'PUT')
      last = ''
    } finally {
      busy = false
    }
  }
}
export function message(e: unknown) {
  if (e instanceof RequestError && e.status === 409)
    return '数据已变化，请刷新核对后再保存。草稿尚未提交。'
  return e instanceof TypeError
    ? '无法连接服务，请重试。'
    : e instanceof Error
      ? e.message
      : '请求失败，请稍后重试。'
}
