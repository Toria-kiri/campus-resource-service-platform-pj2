import type { Request } from './workspace.ts'

export interface Room {
  roomId: string
  disabled: boolean
  version: number
  openingWindows: { start: string; end: string }[]
}
export interface Policy { maxHours: number; version: number }
export interface DisplayCode { roomId: string; code: string; validDate: string; expiresAt: string }
export interface Receipt {
  room: Room
  effectiveAt: string
  coordinationId: string | null
  coordinationStatus: 'PROCESSING' | 'COMPLETED' | 'NOT_NEEDED'
}
export const root = '/api/v1/d'
const time = /^([01]\d|2[0-3]):[0-5]\d$/
const positive = (n:number) => Number.isSafeInteger(n) && n > 0

function checkRoom(room:Room) {
  const window = room.openingWindows?.[0]
  if (!room.roomId || !positive(room.version) || typeof room.disabled !== 'boolean' ||
      !window || room.openingWindows.length !== 1 || !time.test(window.start) ||
      !time.test(window.end) || window.start >= window.end)
    throw new Error('教室资料不完整，请刷新。')
}

export async function readSettings(request:Request, display:boolean, signal:AbortSignal) {
  const rooms:Room[] = []
  let page = 1
  while (true) {
    const data = await request<{items:Room[];hasMore:boolean}>(root+'/rooms?size=20&page='+page++,undefined,undefined,signal)
    for (const room of data.items) {
      checkRoom(room)
      if (rooms.some(item => item.roomId === room.roomId)) throw new Error('教室资料重复，请刷新。')
      rooms.push(room)
    }
    if (!data.hasMore) break
    if (!data.items.length) throw new Error('教室列表不完整。')
  }
  if (!rooms.length) throw new Error('暂无可查看的教室。')
  const policy = display ? undefined : await request<Policy>(root+'/reservation-policy',undefined,undefined,signal)
  if (policy && (!positive(policy.maxHours) || !positive(policy.version))) throw new Error('无法核实预约上限。')
  return {rooms,policy}
}

export type Edit = { kind:'status'; room:Room } | { kind:'hours'; policy:Policy; hours:number }
  | { kind:'opening'; room:Room; start:string; end:string }

export function prepare(edit:Edit, input:string) {
  const reason = input.trim()
  if (!reason) throw new Error('请填写变更原因。')
  if (edit.kind === 'hours') {
    if (!positive(edit.hours)) throw new Error('请输入正整数小时。')
    return {path:root+'/reservation-policy',body:{reason,expectedVersion:edit.policy.version,maxHours:edit.hours}}
  }
  const base = root+'/rooms/'+encodeURIComponent(edit.room.roomId)
  const expectedVersion = edit.room.version
  if (edit.kind === 'status')
    return {path:base+'/status',body:{reason,expectedVersion,disabled:!edit.room.disabled}}
  const {start,end} = edit
  if (!time.test(start) || !time.test(end) || start >= end) throw new Error('结束时间必须晚于开始时间，不能跨天。')
  return {path:base+'/opening-windows',body:{reason,expectedVersion,openingWindows:[{start,end}]}}
}

export type Change = ReturnType<typeof prepare> & { key:string }
export async function saveChange(request:Request, change:Change, signal:AbortSignal) {
  const {path,body,key} = change
  const result = await request<Policy | Room | Receipt>(path,body,key,signal,'PUT')
  const version = body.expectedVersion + 1
  if (body.maxHours !== undefined) {
    if ('maxHours' in result && result.maxHours === body.maxHours && result.version === version) return
  } else {
    const room = 'room' in result ? result.room : 'roomId' in result ? result : undefined
    if (room && room.version === version && path.startsWith(root+'/rooms/'+encodeURIComponent(room.roomId)+'/')) {
      checkRoom(room)
      const window = body.openingWindows?.[0]
      if (window && room.openingWindows[0].start === window.start && room.openingWindows[0].end === window.end) return
      if ('room' in result && room.disabled === body.disabled && Number.isFinite(Date.parse(result.effectiveAt)) &&
          (room.disabled ? result.coordinationId && ['PROCESSING','COMPLETED'].includes(result.coordinationStatus)
            : result.coordinationStatus === 'NOT_NEEDED')) return result
    }
  }
  throw new Error('配置回执与本次操作不一致。')
}

export function validDisplay(data:DisplayCode, roomId:string, now:number) {
  const end = Date.parse(data.expiresAt)
  return data.roomId === roomId && typeof data.code === 'string' && /^\d{6}$/.test(data.code)
    && Date.parse(data.validDate+'T00:00:00+08:00') === end-86400000 && now >= end-86400000 && now < end
}
