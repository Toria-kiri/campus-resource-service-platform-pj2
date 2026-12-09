export class RequestError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

export async function call<T>(
  path: string,
  token = '',
  method = 'GET',
  body?: object,
  key?: string,
): Promise<T> {
  const headers = new Headers()
  if (token) headers.set('Authorization', 'Bearer ' + token)
  if (key) headers.set('Idempotency-Key', key)
  if (body) headers.set('Content-Type', 'application/json')
  const response = await fetch(path, {
    method, headers, body: body ? JSON.stringify(body) : undefined,
    credentials: 'omit', cache: 'no-store',
  })
  const data = await response.json().catch(() => undefined)
  if (!response.ok || !data) {
    throw new RequestError(data?.message || '服务暂不可用，请稍后重试', response.status)
  }
  return data as T
}

export function isoWindow(day: string, start: string, end: string) {
  return { startAt: day + 'T' + start + ':00+08:00', endAt: day + 'T' + end + ':00+08:00' }
}

export function filters(values: Record<string, string | number>) {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) if (value !== '') query.set(key, String(value))
  return '?' + query
}
