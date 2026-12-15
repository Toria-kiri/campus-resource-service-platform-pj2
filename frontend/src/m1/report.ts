import { verifySnapshot, type Availability } from '../booking/availability.ts'
import { labels, reportSeat, type RecordItem } from './history.ts'
import { RequestError, type Request } from './workspace.ts'

export interface Filters {
  room: string
  seat: string
  from: string
  to: string
  status: string
}
interface Page { items: RecordItem[]; page: number; size: number; hasMore: boolean }
const size = 10
const date = (value:string) => {
  const ms = Date.parse(value+'T00:00:00Z')
  return /^[0-9]{4}-\d{2}-\d{2}$/.test(value) && !value.startsWith('0000') &&
    Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10) === value
}

export function shiftDay(day:string, offset:number) {
  return new Date(Date.parse(day+'T00:00:00Z') + offset*86400000).toISOString().slice(0,10)
}

export function reportQuery(filters:Filters, page:number, day:string) {
  const {room,seat,from,to,status} = filters
  if (!/^[123]0[123]$/.test(room)) throw new Error('请输入正确的教室编号，例如 101。')
  if (!date(from) || !date(to) || from > to) throw new Error('请选择有效日期，结束日期不能早于开始日期。')
  if (!date(day) || day < from || day > to) throw new Error('时间轴日期须在查询范围内。')
  if (status && !Object.hasOwn(labels,status)) throw new Error('请选择有效的预约状态。')
  const query = new URLSearchParams({roomId:room,dateFrom:from,dateTo:to,page:String(page),size:String(size)})
  const range = new URLSearchParams({roomId:room,startAt:day+'T00:00:00+08:00',
    endAt:shiftDay(day,1)+'T00:00:00+08:00'})
  if (seat.trim()) {
    const seatId = reportSeat(room,seat.trim())
    query.set('seatId',seatId)
    range.set('seatId',seatId)
  }
  if (status) query.set('status',status)
  return {query,range}
}

export async function loadReport(request:Request, filters:Filters, page:number, day:string, signal:AbortSignal) {
  const {query,range} = reportQuery(filters,page,day)
  const timeout = () => AbortSignal.any([signal,AbortSignal.timeout(15000)])
  // 先由 M113 核实教室查询权限。其他角色也可能具备 D06 读取权。
  const records = await request<Page>('/api/v1/m1/reports/reservations?'+query,undefined,undefined,timeout())
  const seat = query.get('seatId')
  if (records.page !== page || records.size !== size || typeof records.hasMore !== 'boolean' ||
      !Array.isArray(records.items) || records.items.length > size ||
      !records.items.every(row => row.roomId === filters.room && row.seatId.startsWith(row.roomId) &&
        (!seat || row.seatId === seat) && Object.hasOwn(labels,row.status) &&
        (!filters.status || row.status === filters.status) &&
        row.startAt.slice(0,10) >= filters.from && row.startAt.slice(0,10) <= filters.to &&
        Date.parse(row.startAt) < Date.parse(row.endAt)))
    throw new Error('预约记录与查询条件不符，请重新查询。')
  try {
    const data = await request<Availability>('/api/v1/d/availability?'+range,undefined,undefined,timeout())
    const snapshot = verifySnapshot(data,range)
    if (snapshot.segments.some(s => s.scope==='SEAT' && s.seatId!==seat))
      throw new Error('资源范围不匹配')
    return {records,snapshot,warning:''}
  } catch (e) {
    if (signal.aborted || (e instanceof RequestError && [401,403].includes(e.status))) throw e
    return {records,snapshot:undefined,warning:'暂时无法核实资源状态。预约列表已读取，请勿据此判断空闲。'}
  }
}
