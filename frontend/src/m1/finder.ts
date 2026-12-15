import { displayPeriods, readAvailability, type Availability } from '../booking/availability.ts'
import type { Request } from './workspace'

interface Resource {
  roomId: string
  disabled: boolean
  archived: boolean
}
export interface Room extends Resource {
  name: string
  building: string
  capacity: number
  openingWindows: { start: string; end: string }[]
}
export interface Seat extends Resource {
  seatId: string
  code: string
  hasSocket: boolean
}

interface Page<T> { items: T[]; page: number; hasMore: boolean }

export async function allPages<T extends Resource>(request: Request, path: string, signal: AbortSignal) {
  const result: T[] = []
  const ids = new Set<string>()
  for (let page = 1; ; page++) {
    const data = await request<Page<T>>(path + '?size=50&page=' + page, undefined, undefined, signal)
    if (data.page !== page || !Array.isArray(data.items) || typeof data.hasMore !== 'boolean' ||
        (data.hasMore && !data.items.length)) throw new Error('分页数据异常，请刷新。')
    for (const item of data.items) {
      const id = 'seatId' in item ? item.seatId : item.roomId
      if (typeof id !== 'string' || !id || ids.has(id) || typeof item.disabled !== 'boolean' ||
          typeof item.archived !== 'boolean') throw new Error('资料重复或不完整，请刷新。')
      ids.add(id)
      if (!item.archived) result.push(item)
    }
    if (!data.hasMore) return result
  }
}

export function validateSeats(room: Room, seats: Seat[]) {
  if (seats.length !== room.capacity || seats.some(s => s.roomId !== room.roomId ||
      s.seatId !== room.roomId + s.code || !/^(0[1-9]|[1-4]\d|50)$/.test(s.code) ||
      typeof s.hasSocket !== 'boolean')) throw new Error('座位与教室资料不一致，请刷新。')
  return seats
}

export function hours(room: Room) {
  const { start, end } = room.openingWindows[0]
  return Array.from({length:24}, (_, i) => String(i).padStart(2,'0') + ':00')
    .filter(value => value >= start && value <= end)
}

export function campusTime(ms: number) {
  return new Date(ms + 8 * 3600000).toISOString().slice(11,19)
}

export function at(day: string, time: string) {
  return Date.parse(day + 'T' + time + ':00+08:00')
}

export function timeHint(day: string, from: string, to: string, limit: number, now: number) {
  const start = at(day, from), end = at(day, to)
  if (!(start < end)) return '请选择有效的日期和整点时段。'
  if ((end - start) / 3600000 > limit) return '单次预约最多 ' + limit + ' 小时，请缩短时段。'
  if (start <= now) return '该时段已开始，仅供查询。'
  if (now < at(day, '00:00') - 7200000) return '使用日前一晚 22:00 开放预约，目前仅供查询。'
  return ''
}

export const states = {
  FREE: '空闲', PERSONAL: '已约', WHOLE_ROOM: '整室', RESTRICTION: '维修',
  DISABLED: '停用', UNKNOWN: '未知', LOADING: '查询中',
}
export type State = keyof typeof states
export function status(snapshot: Availability, from: number, to: number): State {
  if (!(from < to) || from < Date.parse(snapshot.startAt) || to > Date.parse(snapshot.endAt)) return 'UNKNOWN'
  const periods = displayPeriods(snapshot)
  const active = periods.filter(p => p.start < to && p.end > from)
  if (!active.length || snapshot.available === periods.some(p => p.primary)) return 'UNKNOWN'
  for (const kind of ['DISABLED','RESTRICTION','WHOLE_ROOM','PERSONAL'] as const)
    if (active.some(p => p.primary === kind)) return kind
  return 'FREE'
}

export async function loadDay(room: Room, seats: Seat[], date: string, request: Request,
  signal: AbortSignal, publish: (seat: Seat, value: Availability | null) => void) {
  const { start, end } = room.openingWindows[0]
  const queue = seats.values()
  async function worker() {
    for (const seat of queue) {
      if (signal.aborted) return
      let value: Availability | null
      try {
        value = await readAvailability({
          roomId: room.roomId, seatNumber: seat.code, mode: 'seat', date, from: start, to: end,
        }, signal, request)
        if (status(value, at(date,start), at(date,end)) === 'UNKNOWN') value = null
      } catch {
        value = null
      }
      if (!signal.aborted) publish(seat,value)
    }
  }
  await Promise.all(Array.from({length:4},worker))
}
