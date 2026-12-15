import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync } from 'node:fs'
import { allPages, at, hours, loadDay, status, timeHint, validateSeats, type Room, type Seat } from '../src/m1/finder.ts'
import type { Availability, PublicSegment } from '../src/booking/availability.ts'

const demo = JSON.parse(readFileSync(new URL('../../database/seeds/demo-resources.json',import.meta.url),'utf8'))
const room: Room = demo.rooms[0]
const seats: Seat[] = demo.seats.filter((s:Seat) => s.roomId === room.roomId)
const day = '2035-01-02'
const stamp = (time:string) => day + 'T' + time + ':00+08:00'
const snapshot: Availability = {
  roomId:'101', seatId:'10101', startAt:stamp('07:00'), endAt:stamp('22:00'),
  segments:[], available:true, asOf:stamp('08:00'),
}

test('演示资料的九室、450 个唯一座位和 180 个插座按归属读取', () => {
  const ids = new Set<string>()
  let sockets = 0
  assert.equal(demo.rooms.length,9)
  for (const r of demo.rooms) {
    const list = validateSeats(r,demo.seats.filter((s:Seat)=>s.roomId===r.roomId))
    assert.equal(list.length,50)
    for (const seat of list) {
      ids.add(seat.seatId)
      if (seat.hasSocket) sockets++
    }
  }
  assert.equal(ids.size,450)
  assert.equal(sockets,180)
  assert.throws(()=>validateSeats(room,seats.slice(1)),/不一致/)
  assert.throws(()=>validateSeats(room,[...seats.slice(1),{...seats[0],roomId:'102'}]),/不一致/)
})

test('教室分页到最后一页，重复或空的中间页不能伪造成功',async()=>{
  const signal = new AbortController().signal
  const list=await allPages<Room>(async <T>(url:string)=>{
    const page = Number(new URL(url,'http://localhost').searchParams.get('page'))
    return {page,items:demo.rooms.slice((page-1)*3,page*3),hasMore:page<3} as T
  },'/rooms',signal)
  assert.deepEqual(list,demo.rooms)
  for(const items of [[],[room,room]]) {
    await assert.rejects(allPages(async <T>()=>({page:1,items,hasMore:true}) as T,'/rooms',signal))
  }
})

test('时间轴区分普通维修、个人、整室和重叠停用，11:10 不取整',()=>{
  const segment=(kind:PublicSegment['kind'],start:string,end:string|null):PublicSegment=>({
    kind,startAt:stamp(start),endAt:end && stamp(end),blocking:kind!=='NOTICE',publicReason:'公开说明',
  })
  const value={...snapshot,available:false,segments:[
    segment('NOTICE','07:00',null),segment('PERSONAL','09:00','11:10'),
    segment('WHOLE_ROOM','09:30','10:00'),segment('RESTRICTION','09:45','10:00'),
    segment('DISABLED','20:00',null),
  ]}
  const check=(a:string,b:string)=>status(value,at(day,a),at(day,b))
  assert.equal(check('08:00','09:00'),'FREE')
  assert.equal(check('09:00','09:30'),'PERSONAL')
  assert.equal(check('09:10','09:45'),'WHOLE_ROOM')
  assert.equal(check('09:00','10:00'),'RESTRICTION')
  assert.equal(check('11:00','12:00'),'PERSONAL')
  assert.equal(check('11:10','12:00'),'FREE')
  assert.equal(check('20:00','21:00'),'DISABLED')
  assert.equal(check('06:00','07:00'),'UNKNOWN')
  assert.equal(status({...value,available:true},at(day,'11:10'),at(day,'12:00')),'UNKNOWN')
})

test('按配置选完整整点，前晚 22 点和时长上限分别提示',()=>{
  assert.deepEqual(hours({...room,openingWindows:[{start:'09:30',end:'12:15'}]}),['10:00','11:00','12:00'])
  const open=at('2035-01-01','22:00')
  assert.match(timeHint(day,'09:00','11:00',2,open-1),/22:00/)
  assert.equal(timeHint(day,'09:00','11:00',2,open),'')
  assert.match(timeHint(day,'09:00','12:00',2,open),/最多 2/)
  assert.match(timeHint(day,'09:00','11:00',2,at(day,'09:00')),/已开始/)
})

test('按座位限制同时请求数，网络错误和错座响应均保留未知状态',async()=>{
  const results = new Map<string,Availability|null>()
  let active=0, peak=0
  await loadDay(room,seats,day,async <T>(path:string)=>{
    const id=new URL(path,'http://localhost').searchParams.get('seatId')
    peak=Math.max(++active,peak)
    await new Promise(resolve=>setTimeout(resolve,1))
    active--
    if(id==='10102') throw new TypeError('offline')
    return {...snapshot,seatId:id==='10103'?'10104':id} as T
  },new AbortController().signal,(s,value)=>results.set(s.seatId,value))
  assert.ok(peak<=4)
  assert.equal(results.size,50)
  assert.equal(results.get('10102'),null)
  assert.equal(results.get('10103'),null)
  assert.equal(results.get('10150')?.seatId,'10150')
})

test('切换教室后旧请求即使返回也不会覆盖当前座位',async()=>{
  const controller=new AbortController()
  let calls=0
  await loadDay(room,seats,day,async <T>()=>{
    calls++
    controller.abort()
    return snapshot as T
  },controller.signal,()=>assert.fail('旧结果不应发布'))
  assert.equal(calls,1)
})
