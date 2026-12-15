import type { RecordItem, rebook } from './history'
import { RequestError, type Request } from './workspace.ts'

export type Booking = ReturnType<typeof rebook>
export type Intent = { kind: 'M104'; seat: Booking } | { kind: 'M107'; seat: RecordItem }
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

export async function submit(request: Request, command: Command): Promise<Outcome> {
  const root = '/api/v1/m1/reservations'
  const {seat,key} = command
  const cancel = command.kind === 'M107' ? command.seat : undefined
  const path = cancel ? root + '/' + encodeURIComponent(cancel.reservationId) + '/cancel' : root
  const body = cancel ? {expectedVersion:cancel.version} :
    {roomId:seat.roomId,seatId:seat.seatId,startAt:seat.startAt,endAt:seat.endAt}
  try {
    const data = await request<RecordItem | Receipt>(path,body,key)
    if ('requestId' in data) return receipt(command,data)
    if (!data.reservationId || data.roomId !== seat.roomId || data.seatId !== seat.seatId ||
        Date.parse(data.startAt) !== Date.parse(seat.startAt) || Date.parse(data.endAt) !== Date.parse(seat.endAt) ||
        (cancel ? data.status !== 'CANCELLED' || data.reservationId !== cancel.reservationId : data.status !== 'RESERVED'))
      throw new Error('预约结果尚未核实')
    return {state:'success',id:data.reservationId}
  } catch (e) {
    if (e instanceof RequestError && [400,403,404,409,422].includes(e.status))
      return {state:'failed',message:e.message,conflict:e.status===409}
    throw e
  }
}
