import { shallowRef } from 'vue'
import { accessFor, client, RequestError, type Access, type Request } from './m1/workspace.ts'
import type { Context } from './m3/dispatch.ts'

type Identity = {account:string; token:string}
export type Session = Identity & {context:Context; access:Access; request:Request}
export const session = shallowRef<Session>()
export const notice = shallowRef('')
const storageKey = 'campus.login'
let current: Identity | undefined
let generation = 0

function remember(value?:Identity) {
  current = value
  try {
    if (value) sessionStorage.setItem(storageKey,JSON.stringify(value))
    else sessionStorage.removeItem(storageKey)
  } catch { /* Restricted browser storage: keep this page's session in memory. */ }
}

export function expire(token:string) {
  if (!token || current?.token !== token) return
  remember()
  session.value = undefined
  notice.value = '登录已失效，请重新登录。'
}

export function canOpen(path:string, permissions:string[]) {
  if (path === '#/room-approval')
    return ['M2_APPLY','M2_APPROVE_L1','M2_APPROVE_L2','M2_AUDIT_READ'].some(p=>permissions.includes(p))
  if (path === '#/report' || path === '#/my' || path.startsWith('#/my/'))
    return permissions.includes('M3_REPORT')
  return true
}

async function verify(identity:Identity) {
  const {token} = identity
  const request = client(token, () => expire(token))
  const context = await request<Context>('/api/v1/d/context')
  if (!context.userId || !Array.isArray(context.permissions) || !Array.isArray(context.roomScopes))
    throw new Error('无法核实账号权限，请重试。')
  const access = await accessFor(request,context)
  if (current !== identity) return
  session.value = {...identity,context,access,request}
  notice.value = ''
}

export async function restore() {
  if (!current) {
    try {
      const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null')
      if (typeof saved?.token === 'string' && saved.token && typeof saved.account === 'string')
        current = {account:saved.account,token:saved.token}
    } catch { return }
  }
  if (current) await verify(current)
}

export async function login(account:string,password:string) {
  const attempt = ++generation
  const result = await client('',()=>{})<{accessToken:string}>('/api/v1/d/sessions',
    {account,password},crypto.randomUUID())
  if (!result.accessToken || typeof result.accessToken !== 'string') throw new Error('未收到登录凭据。')
  if (attempt !== generation) {
    await client(result.accessToken,()=>{})('/api/v1/d/sessions/logout',undefined,crypto.randomUUID()).catch(()=>{})
    return
  }
  const identity = {account, token:result.accessToken}
  remember(identity)
  await verify(identity)
}

export async function logout() {
  generation++
  const old = current
  remember()
  session.value = undefined
  notice.value = ''
  if (!old) return
  try {
    await client(old.token,()=>{})('/api/v1/d/sessions/logout',undefined,crypto.randomUUID(),AbortSignal.timeout(5000))
  } catch (e) {
    if (!current && !(e instanceof RequestError && e.status===401))
      notice.value = '已在本页退出，未能确认服务器退出。'
  }
}

export function pendingLogin() { return !!current && !session.value }
