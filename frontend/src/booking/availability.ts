export type Mode = 'seat' | 'room'
export interface WindowQuery {
  mode: Mode
  roomId: string
  seatNumber: string
  date: string
  from: string
  to: string
}
export const kinds = {
  RESTRICTION: '维修停用',
  DISABLED: '长期禁用',
  WHOLE_ROOM: '整室预约',
  PERSONAL: '个人预约',
  NOTICE: '维修提示',
} as const
export interface PublicSegment {
  startAt: string
  endAt: string | null
  kind: keyof typeof kinds
  publicReason: string
  blocking: boolean
  scope?: 'ROOM' | 'SEAT'
  seatId?: string
}
export interface Availability {
  roomId: string
  seatId?: string
  startAt: string
  endAt: string
  available: boolean
  asOf: string
  segments: PublicSegment[]
}
export const campusDate = () =>
  new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date())
export function availabilityQuery(form: WindowQuery) {
  const roomId = form.roomId.trim()
  if (!/^[1-3]0[1-3]$/.test(roomId)) throw new Error('请输入有效教室编号，如 101。')
  const seat = form.seatNumber.trim()
  if (form.mode === 'seat' && !/^(0?[1-9]|[1-4][0-9]|50)$/.test(seat))
    throw new Error('座位号须为 1～50。')
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(form.date) ||
    ![form.from, form.to].every((t) => /^([01]\d|2[0-3]):[0-5]\d$/.test(t)) ||
    form.from >= form.to
  )
    throw new Error('请选择同一天内有效的起止时刻。')
  const params = new URLSearchParams({
    roomId,
    startAt: form.date + 'T' + form.from + ':00+08:00',
    endAt: form.date + 'T' + form.to + ':00+08:00',
  })
  if (form.mode === 'seat') params.set('seatId', roomId + seat.padStart(2, '0'))
  return {
    params,
    path: '/api/v1/' + (form.mode === 'seat' ? 'm1' : 'm2') + '/availability?' + params,
  }
}
function timestamp(value: unknown): value is string {
  return (
    typeof value === 'string' &&
    /(Z|[+-]\d{2}:\d{2})$/.test(value) &&
    Number.isFinite(Date.parse(value))
  )
}
function validSegment(s: PublicSegment) {
  return (
    s &&
    timestamp(s.startAt) &&
    (s.endAt === null || (timestamp(s.endAt) && Date.parse(s.endAt) > Date.parse(s.startAt))) &&
    Object.hasOwn(kinds, s.kind) &&
    typeof s.publicReason === 'string' &&
    typeof s.blocking === 'boolean' &&
    (s.scope === 'SEAT'
      ? typeof s.seatId === 'string' && /^[1-3]0[1-3](0[1-9]|[1-4][0-9]|50)$/.test(s.seatId)
      : (s.scope === undefined || s.scope === 'ROOM') && s.seatId === undefined)
  )
}
export async function readAvailability(
  form: WindowQuery,
  signal: AbortSignal,
): Promise<Availability> {
  const { path, params } = availabilityQuery(form)
  const response = await fetch(path, { signal, credentials: 'same-origin', cache: 'no-store' })
  if (!response.ok) {
    if (response.status === 401) throw new Error('登录已过期，请重新登录。')
    if (response.status === 403) throw new Error('当前账号没有该资源的查询权限。')
    throw new Error('资源查询失败，请稍后重试。')
  }
  const s = await response.json()
  if (
    !s ||
    s.roomId !== params.get('roomId') ||
    (s.seatId ?? null) !== params.get('seatId') ||
    !timestamp(s.startAt) ||
    !timestamp(s.endAt) ||
    Date.parse(s.startAt) !== Date.parse(params.get('startAt')!) ||
    Date.parse(s.endAt) !== Date.parse(params.get('endAt')!) ||
    typeof s.available !== 'boolean' ||
    !timestamp(s.asOf) ||
    !Array.isArray(s.segments) ||
    !s.segments.every(validSegment)
  )
    throw new Error('资源快照与查询不匹配或不完整，请重试。')
  return s
}

const priority = { RESTRICTION: 3, DISABLED: 3, WHOLE_ROOM: 2, PERSONAL: 1, NOTICE: 0 }
export function displayPeriods(snapshot: Availability) {
  const from = Date.parse(snapshot.startAt),
    to = Date.parse(snapshot.endAt)
  const visible = snapshot.segments
    .filter(
      (s) =>
        s.scope !== 'SEAT' ||
        (snapshot.seatId ? s.seatId === snapshot.seatId : s.seatId?.startsWith(snapshot.roomId)),
    )
    .map((s) => ({
      s,
      start: Math.max(from, Date.parse(s.startAt)),
      end: Math.min(to, s.endAt === null ? to : Date.parse(s.endAt)),
    }))
    .filter((r) => r.end > r.start)
  const cuts = [...new Set([from, to, ...visible.flatMap((r) => [r.start, r.end])])].sort(
    (a, b) => a - b,
  )
  return cuts.slice(1).map((end, i) => {
    const start = cuts[i]
    const reasons = visible.filter((r) => r.start <= start && start < r.end).map((r) => r.s)
    // A seat-only stop/disable is advisory for whole-room booking. Personal reservations can still conflict.
    const blocking = reasons.filter(
      (s) =>
        s.blocking &&
        s.kind !== 'NOTICE' &&
        !(!snapshot.seatId && s.scope === 'SEAT' && ['DISABLED', 'RESTRICTION'].includes(s.kind)),
    )
    const primary = blocking.reduce<PublicSegment | undefined>(
      (best, s) => (!best || priority[s.kind] > priority[best.kind] ? s : best),
      undefined,
    )
    return { start, end, reasons, primary: primary?.kind }
  })
}
