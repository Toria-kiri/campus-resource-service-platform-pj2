import test from 'node:test'
import assert from 'node:assert/strict'
import { canCancel, checkResult, localStamp, submit, type Command } from '../src/m1/reservation.ts'
import { client } from '../src/m1/workspace.ts'
import type { RecordItem } from '../src/m1/history.ts'

const seat = {
  roomId:'101', seatId:'10115', startAt:'2035-01-02T09:00:00+08:00', endAt:'2035-01-02T10:00:00+08:00',
}
const row: RecordItem = {
  ...seat, reservationId:'rid', allowedActions:['VIEW','CANCEL'], status:'RESERVED', version:4,
}
const create: Command = {kind:'M104',seat,key:'original'}
const cancel: Command = {kind:'M107',seat:row,key:'cancel'}
const receipt = {module:'M1',requestId:'original',operationType:'M104',status:'RESULT_UNKNOWN'}
const api = client('student',assert.fail)

test('09:00 预约的取消截止不含 08:45，按钮还要服从后端权限和状态',()=>{
  const limit=Date.parse('2035-01-02T08:45:00+08:00')
  assert.equal(localStamp(limit),'2035-01-02 08:45')
  assert.equal(canCancel(row,limit-1),true)
  assert.equal(canCancel(row,limit),false)
  assert.equal(canCancel(row,limit+1),false)
  assert.equal(canCancel({...row,allowedActions:['VIEW']},limit-1),false)
  assert.equal(canCancel({...row,status:'CHECKED_IN'},limit-1),false)
  assert.equal(canCancel({...row,resourceOperation:{requestId:'old',operationType:'M107'}},limit-1),false)
})

test('创建响应丢失后查询原编号，处理中不能当作成功',async t=>{
  let writes=0, reads=0
  t.mock.method(globalThis,'fetch',async(url:string,init:RequestInit)=>{
    if(init.method==='POST'){
      writes++
      assert.equal(url,'/api/v1/m1/reservations')
      assert.deepEqual(JSON.parse(String(init.body)),seat)
      throw new TypeError('offline')
    }
    assert.equal(url,'/api/v1/m1/operations/original')
    return Response.json(++reads===1?receipt:{...receipt,status:'SUCCEEDED',resultId:'rid'})
  })
  await assert.rejects(submit(api,create),/offline/)
  assert.deepEqual(await checkResult(api,create),{state:'pending'})
  assert.deepEqual(await checkResult(api,create),{state:'success',id:'rid'})
  assert.equal(writes,1)
})

test('未查到原请求时只使用相同编号和相同内容重试',async t=>{
  const keys:string[]=[]
  t.mock.method(globalThis,'fetch',async(_:string,init:RequestInit)=>{
    if(init.method==='GET') return new Response(null,{status:404})
    keys.push(new Headers(init.headers).get('Idempotency-Key')!)
    assert.deepEqual(JSON.parse(String(init.body)),seat)
    return keys.length===1 ? new Response(null,{status:503}) : Response.json(row,{status:201})
  })
  await assert.rejects(submit(api,create))
  assert.equal((await checkResult(api,create)).state,'missing')
  assert.equal((await submit(api,create)).state,'success')
  assert.deepEqual(keys,['original','original'])
})

test('取消只提交本人预约版本，202 后按 M107 回执核实',async t=>{
  const op={...receipt,operationType:'M107',requestId:'cancel'}
  t.mock.method(globalThis,'fetch',async(url:string,init:RequestInit)=>{
    if(init.method==='GET') return Response.json({...op,status:'SUCCEEDED',resultId:'rid'})
    assert.equal(url,'/api/v1/m1/reservations/rid/cancel')
    assert.deepEqual(JSON.parse(String(init.body)),{expectedVersion:4})
    return Response.json(op,{status:202})
  })
  assert.equal((await submit(api,cancel)).state,'pending')
  assert.deepEqual(await checkResult(api,cancel),{state:'success',id:'rid'})
})

test('直接冲突和后台确认失败均提示失败，错座或错操作不显示成功',async t=>{
  const fetch=t.mock.method(globalThis,'fetch',async()=>Response.json({message:'时段冲突'},{status:409}))
  const failed={state:'failed',message:'时段冲突',conflict:true}
  assert.deepEqual(await submit(api,create),failed)
  fetch.mock.mockImplementation(async()=>Response.json({...receipt,status:'FAILED',error:{message:'时段冲突',code:'CONFLICT'}}))
  assert.deepEqual(await checkResult(api,create),failed)
  fetch.mock.mockImplementation(async()=>Response.json({...row,seatId:'10102'}))
  await assert.rejects(submit(api,create),/核实/)
  fetch.mock.mockImplementation(async()=>Response.json({...receipt,requestId:'other',status:'SUCCEEDED',resultId:'rid'}))
  await assert.rejects(checkResult(api,create),/来源/)
})
