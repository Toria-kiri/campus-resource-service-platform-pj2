import assert from 'node:assert/strict'
import test from 'node:test'
import { loadReport, reportQuery, shiftDay } from '../src/m1/report.ts'
import { client, RequestError } from '../src/m1/workspace.ts'
import { displayPeriods } from '../src/booking/availability.ts'

const day='2035-01-02'
const filters={room:'202',seat:'5',from:day,to:'2035-01-03',status:'RESERVED'}
const api=client('viewer',assert.fail)
const signal=new AbortController().signal
const row={roomId:'202',seatId:'20205',startAt:day+'T09:00:00+08:00',endAt:day+'T10:00:00+08:00',status:'RESERVED'}
const page={items:[row],page:2,size:10,hasMore:false}
const snapshot={roomId:'202',seatId:'20205',startAt:day+'T00:00:00+08:00',
  endAt:'2035-01-03T00:00:00+08:00',available:false,asOf:row.startAt,segments:[]}

test('翻页保留座位、日期和状态，按日时间轴不跟着状态过滤',()=>{
  const {query,range}=reportQuery(filters,2,filters.to)
  assert.deepEqual(Object.fromEntries(query),{roomId:'202',seatId:'20205',dateFrom:day,
    dateTo:filters.to,status:'RESERVED',page:'2',size:'10'})
  assert.deepEqual(Object.fromEntries(range),{roomId:'202',seatId:'20205',
    startAt:'2035-01-03T00:00:00+08:00',endAt:'2035-01-04T00:00:00+08:00'})
  assert.equal(shiftDay('2036-03-01',-1),'2036-02-29')
  assert.equal(shiftDay('2035-12-31',1),'2036-01-01')
  const all=reportQuery({...filters,seat:'',status:''},1,day)
  assert.ok(!all.query.has('seatId') && !all.query.has('status') && !all.range.has('seatId'))
})

test('非法日期、范围、状态、座位或教室不发查询',()=>{
  for (const input of [{from:'2035-02-29'},{to:'2035-01-01'},{status:'X'},{room:'404'},{seat:'51'}])
    assert.throws(()=>reportQuery({...filters,...input},1,day))
  assert.throws(()=>reportQuery(filters,1,'2035-01-04'))
})

test('管理权限被拒时不能回退到普通资源查询，D 拒绝授权也不显示旧记录',async t=>{
  let calls=0
  const fetch=t.mock.method(globalThis,'fetch',async()=>{
    calls++
    return new Response(null,{status:403})
  })
  await assert.rejects(loadReport(api,filters,2,day,signal),RequestError)
  assert.equal(calls,1)
  fetch.mock.mockImplementation(async(url:string)=>url.includes('/m1/')?Response.json(page):new Response(null,{status:403}))
  await assert.rejects(loadReport(api,filters,2,day,signal),RequestError)
})

test('拒绝混入其他教室、座位、状态或页码的记录',async t=>{
  let result=page
  t.mock.method(globalThis,'fetch',async()=>Response.json(result))
  for(const wrong of [{roomId:'101'},{seatId:'20206'},{status:'CANCELLED'}]){
    result={...page,items:[{...row,...wrong}]}
    await assert.rejects(loadReport(api,filters,2,day,signal),/不符/)
  }
  result={...page,page:1}
  await assert.rejects(loadReport(api,filters,2,day,signal),/不符/)
})

test('D 故障或资源范围错误时保留已授权列表，不显示空闲',async t=>{
  let response=()=>new Response(null,{status:503})
  t.mock.method(globalThis,'fetch',async(url:string)=>url.includes('/m1/')?Response.json(page):response())
  for(const data of [null,{...snapshot,seatId:'20206'},{...snapshot,segments:[
    {...row,kind:'NOTICE',publicReason:'其他座位',scope:'SEAT',seatId:'20206',blocking:false}]}]){
    if(data) response=()=>Response.json(data)
    const result=await loadReport(api,filters,2,day,signal)
    assert.deepEqual(result.records,page)
    assert.equal(result.snapshot,undefined)
    assert.match(result.warning,/无法核实/)
  }
})

test('没有个人记录时仍显示整室占用、单座停用和不阻断的维修提示',async t=>{
  const period={startAt:row.startAt,endAt:row.endAt,blocking:true}
  t.mock.method(globalThis,'fetch',async(url:string)=>{
    if(url.startsWith('/api/v1/m1/reports/reservations?')) return Response.json({...page,page:1,items:[]})
    assert.ok(url.startsWith('/api/v1/d/availability?'))
    return Response.json({...snapshot,segments:[
      {...period,kind:'WHOLE_ROOM',publicReason:'活动'},
      {...period,kind:'RESTRICTION',scope:'SEAT',seatId:'20205',publicReason:'维修',endAt:null},
      {...period,kind:'NOTICE',publicReason:'提示',blocking:false,startAt:snapshot.startAt},
    ]})
  })
  const result=await loadReport(api,filters,1,day,signal)
  assert.equal(result.records.items.length,0)
  const periods=displayPeriods(result.snapshot!)
  assert.equal(periods[0].primary,undefined)
  assert.equal(periods[1].primary,'RESTRICTION')
  assert.deepEqual(periods[1].reasons.map(r=>r.publicReason),['活动','维修','提示'])
})
