import type { RecordItem, rebook } from './history'
import { RequestError, type Request } from './workspace.ts'

export type Booking = ReturnType<typeof rebook>
export type Intent = { kind: 'M104'; seat: Booking } | { kind: 'M107' | 'M108' | 'M109'; seat: RecordItem }
export type Command = Intent & { key: string }
type Receipt = {
  requestId: string
  module: string
  operationType: string
  status: string
  resultId?: string
  error?: { message: string; code: string }
}
type Outcome = { state: 'pending' | 'missing' } | { state: 'success'; id: string }
  | { state: 'failed'; message: string; conflict: boolean }

export function canCancel(row: RecordItem, now: number) {
  return row.status === 'RESERVED' && !row.resourceOperation && row.allowedActions?.includes('CANCEL')
    && Number.isInteger(row.version) && row.version > 0 && now < Date.parse(row.startAt) - 900000
}

export function canAttend(row: RecordItem, now: number) {
  if (row.resourceOperation || !Number.isInteger(row.version) || row.version < 1) return false
  const start = Date.parse(row.startAt)
  if (row.status === 'RESERVED')
    return row.allowedActions?.includes('CHECK_IN') && now >= start - 900000 && now < start + 900000
  return row.status === 'CHECKED_IN' && row.allowedActions?.includes('FINISH')
    && now >= start && now < Date.parse(row.endAt)
}

export function attendanceHint(row: RecordItem, now: number) {
  const start = Date.parse(row.startAt)
  if (row.status === 'CHECKED_IN') {
    if (now < start) return '已签到，预约开始后可提前结束。'
    return now < Date.parse(row.endAt) ? '离开时可提前结束，释放剩余时段。' : '预约时段已结束。'
  }
  if (row.status !== 'RESERVED') return ''
  if (now >= start + 900000) return '签到已截止，请刷新查看处理结果。'
  const open = localStamp(start - 900000)
  const close = localStamp(start + 900000).slice(-5)
  return open + ' 起可签到，请在 ' + close + ' 前完成（北京时间）。'
}

export function validCode(value: string) {
  return /^[0-9]{6}$/.test(value)
}

export function localStamp(ms: number) {
  return new Date(ms + 8 * 3600000).toISOString().slice(0,16).replace('T',' ')
}

function receipt(command: Command, data: Receipt): Outcome {
  if (data.module !== 'M1' || data.operationType !== command.kind || data.requestId !== command.key)
    throw new Error('无法核实操作来源')
  if (data.status === 'FAILED' && data.error?.message)
    return {state:'failed', message:data.error.message, conflict:data.error.code === 'CONFLICT'}
  if (data.status === 'SUCCEEDED' && data.resultId &&
      (command.kind === 'M104' || command.seat.reservationId === data.resultId))
    return {state:'success', id:data.resultId}
  return {state:'pending'}
}

export async function checkResult(request: Request, command: Command): Promise<Outcome> {
  try {
    const data = await request<Receipt>('/api/v1/m1/operations/' + encodeURIComponent(command.key))
    return receipt(command, data)
  } catch (e) {
    if (e instanceof RequestError && e.status === 404) return {state:'missing'}
    throw e
  }
}

export async function submit(request: Request, command: Command, code = ''): Promise<Outcome> {
  const root = '/api/v1/m1/reservations'
  const {seat,key} = command
  if (command.kind === 'M108' && !validCode(code))
    return {state:'failed',message:'请输入六位数字签到码。',conflict:false}
  const suffix = {M107:'cancel',M108:'check-in',M109:'finish'}
  const expected = {M104:'RESERVED',M107:'CANCELLED',M108:'CHECKED_IN',M109:'EARLY_FINISHED'}
  const path = command.kind === 'M104' ? root :
    root + '/' + encodeURIComponent(command.seat.reservationId) + '/' + suffix[command.kind]
  const body = command.kind === 'M104'
    ? {roomId:seat.roomId,seatId:seat.seatId,startAt:seat.startAt,endAt:seat.endAt}
    : {expectedVersion:command.seat.version, ...(command.kind === 'M108' ? {code} : {})}
  try {
    const data = await request<RecordItem | Receipt>(path,body,key)
    if ('requestId' in data) return receipt(command,data)
    if (!data.reservationId || data.roomId !== seat.roomId || data.seatId !== seat.seatId ||
        Date.parse(data.startAt) !== Date.parse(seat.startAt) || Date.parse(data.endAt) !== Date.parse(seat.endAt) ||
        data.status !== expected[command.kind] ||
        (command.kind !== 'M104' && data.reservationId !== command.seat.reservationId))
      throw new Error('预约结果尚未核实')
    return {state:'success',id:data.reservationId}
  } catch (e) {
    if (e instanceof RequestError && [400,403,404,409,422].includes(e.status))
      return {state:'failed',message:e.message,conflict:e.status===409}
    throw e
  }
}
