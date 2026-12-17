import { shallowRef } from 'vue'
import { syncDemoTime } from './businessTime'

type Booking = {account:string;room:string;seat:string;starts:string;ends:string;status:string;reason:string|null}
type Notice = {account:string;seat:string;starts:string;created:string;kind:string;state:string}
interface Snapshot {
  round:string;profile:string;canReset:boolean;resetting?:boolean
  mode:string;now:string;running:boolean;revision:number;stamp:string
  bookings?:Booking[];events?:Notice[]
}
export const clock = shallowRef<Snapshot>()
export async function readClock(key='', command?:object, revision=clock.value?.revision) {
  const response = await fetch('/api/v1/d/demo-clock', {
    cache:'no-store', signal:AbortSignal.timeout(command ? 20000 : 4000),
    headers:{...(key ? {'X-Demo-Key':key} : {}), ...(command ? {'Content-Type':'application/json'} : {})},
    method:command ? 'POST' : 'GET',
    body:command ? JSON.stringify({...command,revision,round:clock.value?.round}) : undefined,
  })
  if (response.status === 403) throw new Error('时间控制口令无效，请查看后端终端。')
  if (response.status === 409) throw new Error('其他窗口已调时，请核对最新时间。')
  if (response.status === 422) throw new Error('请指定有效的未来时间。')
  if (!response.ok) throw new Error()
  const next: Snapshot = await response.json()
  if (next.resetting) return true
  if (next.mode !== 'course-clock' || !Number.isFinite(Date.parse(next.now))) throw new Error()
  const old = clock.value
  if (old && old.round !== next.round) {
    location.reload()
    return
  }
  clock.value = next
  syncDemoTime(next.now, !!old && (!!command || next.revision !== old.revision ||
    next.stamp !== old.stamp || next.now.slice(0,10) !== old.now.slice(0,10)))
}
