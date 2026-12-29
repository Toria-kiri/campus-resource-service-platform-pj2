import { clearSession, setSession } from './m3/api.ts'
import { shallowRef } from 'vue'
import { accessFor, client, RequestError, type Access, type Request } from './m1/workspace.ts'
import type { Context } from './m3/dispatch.ts'

type Identity = {account:string; token:string; userId:string}
export type Session = Identity & {context:Context & {identityAdmin?:boolean}; access:Access; request:Request}
export const session = shallowRef<Session>()
export const notice = shallowRef('')
const storageKey = 'campus.login'
let current: Identity | undefined
let generation = 0

function remember(value?:Identity) {
  current = value
  refreshError.value=''
  try {
    if (value) sessionStorage.setItem(storageKey,JSON.stringify(value))
    else sessionStorage.removeItem(storageKey)
  } catch { /* Restricted browser storage: keep this page's session in memory. */ }
}

export function expire(token:string) {
  if (!token || current?.token !== token) return
  remember()
  clearSession()
  session.value = undefined
  notice.value = '登录已失效，请重新登录。'
}

// A module rejection alone cannot invalidate the shared D login.
export async function checkRejectedLogin(token: string) {
  const identity = current
  if (!identity || identity.token !== token) return
  let response: Response
  try {
    response = await fetch('/api/v1/d/context', {
      headers: { Authorization: 'Bearer ' + token },
      cache: 'no-store', credentials: 'omit', redirect: 'error',
      signal: AbortSignal.timeout(5000),
    })
  } catch {
    throw new RequestError(503, '暂时无法核实登录状态，请稍后重试。')
  }
  if (current !== identity) return
  if (response.status === 401) {
    expire(token)
    return
  }
  if((response.ok || response.status===403) && !refreshing)await refreshAccess(token)
  if (response.ok || response.status === 403) throw new RequestError(403, '没有访问权限')
  throw new RequestError(503, '暂时无法核实登录状态，请稍后重试。')
}

export function canOpen(path:string, permissions:string[], identityAdmin=false) {
  if (path === '#/permissions') return identityAdmin === true
  if (path === '#/audit') return permissions.includes('D_AUDIT_READ')
  if (path === '#/room-approval')
    return ['M2_ROOM_READ','M2_OWN_READ','M2_SUBMIT','M2_WITHDRAW','M2_REVIEW_L1_READ','M2_REVIEW_L2_READ','M2_APPLY','M2_APPROVE_L1','M2_APPROVE_L2','M2_AUDIT_READ'].some(p=>permissions.includes(p))
  if (path === '#/report')
    return permissions.includes('M3_REPORT')
  return true
}

export const refreshError=shallowRef('')
let refreshing: {identity:Identity; pending:Promise<void>} | undefined
export async function refreshAccess(token=current?.token) {
  const identity=current
  if(!identity||identity.token!==token||!session.value)return
  if(refreshing?.identity===identity)return refreshing.pending
  const pending=verify(identity).catch(()=>{
    if(current===identity)refreshError.value='暂时无法刷新权限，请重试。'
  }).finally(()=>{if(refreshing?.identity===identity)refreshing=undefined})
  refreshing={identity,pending}
  return pending
}

async function verify(identity:Identity) {
  const {token} = identity
  const onExpired = (path:string) => path === '/api/v1/d/context' ? expire(token) : checkRejectedLogin(token)
  // The personal entitlement probe can legitimately return 403. Don't recurse.
  const probe = client(token,onExpired)
  const request = client(token,onExpired,()=>refreshAccess(token))
  const context = await probe<Context>('/api/v1/d/context')
  if (!context.userId || !Array.isArray(context.permissions) || !Array.isArray(context.roomScopes))
    throw new Error('无法核实账号权限，请重试。')
  if (context.userId !== identity.userId) {
    if (current === identity) expire(token)
    throw new Error('登录账号不一致，请重新登录。')
  }
  const access = await accessFor(probe,context)
  if (current !== identity) return
  refreshError.value=''
  const old=session.value
  if(old?.token===token && JSON.stringify(old.context)===JSON.stringify(context) &&
    JSON.stringify(old.access)===JSON.stringify(access)) return
  setSession(token, () => checkRejectedLogin(token), context.userId,()=>refreshAccess(token))
  session.value = {...identity,context,access,request}
  notice.value = ''
}

export async function restore() {
  if (!current) {
    try {
      const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null')
      if (typeof saved?.token === 'string' && saved.token && typeof saved.account === 'string' && typeof saved.userId === 'string')
        current = {account:saved.account,token:saved.token,userId:saved.userId}
    } catch { return }
  }
  if (current) await verify(current)
}

export async function login(account:string,password:string) {
  const attempt = ++generation
  const result = await client('',()=>{})<{accessToken:string;userId:string}>('/api/v1/d/sessions',
    {account,password},crypto.randomUUID())
  if (typeof result.userId !== 'string' || !result.userId.trim() || typeof result.accessToken !== 'string' || !result.accessToken.trim()) throw new Error('未收到登录凭据。')
  if (attempt !== generation) {
    await client(result.accessToken,()=>{})('/api/v1/d/sessions/logout',undefined,crypto.randomUUID()).catch(()=>{})
    return
  }
  const identity = {account, token:result.accessToken,userId:result.userId}
  remember(identity)
  await verify(identity)
}

export async function logout() {
  generation++
  const old = current
  remember()
  clearSession()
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
