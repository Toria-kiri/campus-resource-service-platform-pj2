export type Section = 'settings' | 'display' | 'map' | 'my' | 'violations' | 'report' | 'availability'
export interface Access {
  personal: boolean
  manage: boolean
  display: boolean
  report: boolean
  wholeRoom: boolean
}

export function seatRoute(route: string) {
  return route === '#/availability' || route === '#/seats' || route.startsWith('#/seats/')
}

export function navigation(access: Access) {
  const links: { mode: Section; href: string; title: string }[] = []
  if (access.personal) links.push({ mode: 'map', href: '#/seats/map', title: '找座位' })
  if (access.personal || access.wholeRoom)
    links.push({ mode: 'availability', href: '#/availability', title: '资源查询' })
  if (access.personal) links.push(
    { mode: 'my', href: '#/seats/my', title: '我的预约' },
    { mode: 'violations', href: '#/seats/violations', title: '违约与更正' },
  )
  if (access.report)
    links.push({ mode: 'report', href: '#/seats/admin', title: '教室预约管理' })
  if (access.manage)
    links.push({ mode: 'settings', href: '#/seats/settings', title: '教室配置' })
  if (access.display)
    links.push({ mode: 'display', href: '#/seats/display', title: '教室签到码' })
  return links
}

export function currentSection(route: string, access: Access) {
  const links = navigation(access)
  if (route === '#/seats')
    return links.find(link => link.mode === (access.personal ? 'map' : 'report')) ?? links[0]
  return links.find(link => link.href === route)
}

export class RequestError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export type Request = <T>(url: string, body?: object, key?: string, signal?: AbortSignal, method?: 'PUT') => Promise<T>

export function client(token: string, expired: (path: string) => void | Promise<void>, denied?:()=>Promise<void>): Request {
  return async <T>(url: string, body?: object, key?: string, signal?: AbortSignal, method?: 'PUT') => {
    if (!/^\/api\/v1\/(d|m1|m2)\//.test(url)) throw new Error('无效的服务地址。')
    const headers = new Headers()
    if (token) headers.set('Authorization', 'Bearer ' + token)
    if (key) headers.set('Idempotency-Key', key)
    if (body) headers.set('Content-Type', 'application/json')
    const response = await fetch(url, {
      headers, signal, cache: 'no-store', credentials: 'omit', redirect: 'error',
      method: method ?? (key ? 'POST' : 'GET'), body: body && JSON.stringify(body),
    })
    if (response.status === 401) {
      if (token) await expired(url)
      throw new RequestError(401, token ? '登录已失效，请重新登录。' : '账号或密码不正确，请重新输入。')
    }
    const data = await response.json().catch(() => null)
    if (response.status===403) await denied?.()
    if (!response.ok) {
      const message = response.status === 403 ? '没有访问权限'
        : response.status >= 500 ? '服务暂时不可用，请稍后重试。'
        : typeof data?.message === 'string' ? data.message : '请求未完成，请检查输入后重试。'
      throw new RequestError(response.status, message)
    }
    if (!data || typeof data !== 'object' || Array.isArray(data))
      throw new Error('服务返回的数据不完整，请重试。')
    return data as T
  }
}

export async function accessFor(request: Request, verified?: {userId:string;permissions:string[]}): Promise<Access> {
  const context = verified ?? await request<{ userId: string; permissions: string[] }>('/api/v1/d/context')
  if (!context.userId || !Array.isArray(context.permissions)) throw new Error('无法核实当前账号权限。')
  // D01 doesn't include the implicit student grant. A monthly ban must not hide history.
  let personal = false
  try {
    const result = await request<{ items: unknown[] }>('/api/v1/d/rooms?purpose=PERSONAL&size=1')
    if (!Array.isArray(result.items)) throw new Error('无法核实个人预约权限。')
    personal = true
  } catch (e) {
    if (!(e instanceof RequestError && e.status === 403)) throw e
  }
  return {
    manage: context.permissions.some(p=>['ROOM_MANAGE','ROOM_CONFIG_READ','ROOM_ENABLE','ROOM_DISABLE','ROOM_WINDOW_EDIT','ROOM_POLICY_EDIT','ROOM_STOP_READ'].includes(p)),
    display: context.permissions.includes('ROOM_CODE_DISPLAY'),
    personal, report: context.permissions.some(p=>['M1_REPORT_READ','M1_ROOM_REPORT','M1_SEAT_REPORT'].includes(p)),
    wholeRoom: context.permissions.some(p=>p==='M2_APPLY'||p==='M2_ROOM_READ'),
  }
}
