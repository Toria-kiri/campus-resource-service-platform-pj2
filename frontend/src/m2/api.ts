import { checkRejectedLogin, refreshAccess } from '../session.ts'
export class RequestError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(
  path: string,
  token = '',
  method = 'GET',
  body?: object,
  key?: string,
): Promise<{ data: T; serverTime: number }> {
  const headers = new Headers()
  if (token) headers.set('Authorization', 'Bearer ' + token)
  if (key) headers.set('Idempotency-Key', key)
  if (body) headers.set('Content-Type', 'application/json')
  const response = await fetch(path, {
    method, headers, body: body ? JSON.stringify(body) : undefined,
    redirect:'error', credentials: 'omit', cache: 'no-store',
  })
  if (response.status === 401 && token) {
    await checkRejectedLogin(token)
    throw new RequestError('登录已失效，请重新登录。', 401)
  }
  if (response.status === 403) await refreshAccess(token)
  if (response.status === 403) throw new RequestError('没有访问权限',403)
  const data = await response.json().catch(() => undefined)
  if (!response.ok || !data) {
    throw new RequestError(data?.message || '服务暂不可用，请稍后重试', response.status)
  }
  return { data: data as T, serverTime: Date.parse(response.headers.get('Date') ?? '') }
}

export async function call<T>(
  path: string, token = '', method = 'GET', body?: object, key?: string,
): Promise<T> {
  return (await request<T>(path, token, method, body, key)).data
}

export function readWithServerTime<T>(path: string, token: string) {
  return request<T>(path, token)
}

export function isoWindow(day: string, start: string, end: string) {
  return { startAt: day + 'T' + start + ':00+08:00', endAt: day + 'T' + end + ':00+08:00' }
}

export function filters(values: Record<string, string | number>) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value !== '') query.set(key, String(value))
  return '?' + query
}
