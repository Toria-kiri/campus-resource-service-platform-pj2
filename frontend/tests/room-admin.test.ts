import test from 'node:test'
import assert from 'node:assert/strict'
import { accessFor, client, currentSection, RequestError } from '../src/m1/workspace.ts'
import { prepare, readSettings, saveChange, validDisplay } from '../src/m1/admin.ts'

const room = {roomId:'101',disabled:false,openingWindows:[{start:'07:00',end:'22:00'}],version:2}
const policy = {maxHours:4,version:1}
const api = client('test',assert.fail)
const signal = new AbortController().signal

test('教室管理和展示授权分开，学生不能通过地址访问',async t=>{
  let permissions:string[]=[]
  t.mock.method(globalThis,'fetch',async(url:string)=>url.endsWith('/context')
    ? Response.json({userId:'u',permissions}) : Response.json({items:[]}))
  for (permissions of [[],['ROOM_MANAGE'],['ROOM_CODE_DISPLAY']]) {
    const access=await accessFor(api)
    assert.equal(!!currentSection('#/seats/settings',access),permissions.includes('ROOM_MANAGE'))
    assert.equal(!!currentSection('#/seats/display',access),permissions.includes('ROOM_CODE_DISPLAY'))
  }
})

test('展示页读全分页及停用教室，不主动获取签到码和配置上限',async t=>{
  t.mock.method(globalThis,'fetch',async(url:string)=>{
    assert.match(url,/rooms\?size=20&page=[12]$/)
    return url.endsWith('1') ? Response.json({items:[room],hasMore:true})
      : Response.json({items:[{...room,roomId:'102',disabled:true}],hasMore:false})
  })
  const data=await readSettings(api,true,signal)
  assert.deepEqual(data.rooms.map(r=>r.disabled),[false,true])
  assert.equal(data.policy,undefined)
})

test('时间不跨日，时长为正整数，变更需要原因',()=>{
  for(const hours of [0,-1,2.5,NaN]) assert.throws(()=>prepare({kind:'hours',hours,policy},'test'))
  for(const end of ['08:00','07:00','25:00']) assert.throws(()=>prepare({kind:'opening',room,start:'08:00',end},'test'))
  assert.throws(()=>prepare({kind:'status',room},'  '))
  assert.deepEqual(prepare({kind:'hours',hours:3,policy},' change ').body,{maxHours:3,expectedVersion:1,reason:'change'})
})

test('停用响应丢失后原编号重试，保留提交时的处理中回执，错教室拒绝',async t=>{
  const change={...prepare({kind:'status',room},'test'),key:'same'}
  const result={room:{...room,disabled:true,version:3},coordinationId:'stop',coordinationStatus:'PROCESSING',
    effectiveAt:'2035-01-02T09:00:00+08:00'}
  let first=true
  const fetch=t.mock.method(globalThis,'fetch',async(url:string,init:RequestInit)=>{
    assert.equal(url,'/api/v1/d/rooms/101/status')
    assert.equal(init.method,'PUT')
    assert.equal(new Headers(init.headers).get('Idempotency-Key'),'same')
    assert.deepEqual(JSON.parse(String(init.body)),{disabled:true,reason:'test',expectedVersion:2})
    if(first){first=false;throw new TypeError('lost')}
    return Response.json(result)
  })
  await assert.rejects(saveChange(api,change,signal),/lost/)
  assert.deepEqual(await saveChange(api,change,signal),result)
  fetch.mock.mockImplementation(async()=>Response.json({...result,room:{...result.room,roomId:'102'}}))
  await assert.rejects(saveChange(api,change,signal),/回执/)
})

test('开放时间保留版本和单个时段，409 和 403 不显示成功',async t=>{
  const change={...prepare({kind:'opening',room,start:'08:00',end:'21:00'},'test'),key:'open'}
  let status=409
  t.mock.method(globalThis,'fetch',async(url:string,init:RequestInit)=>{
    assert.equal(url,'/api/v1/d/rooms/101/opening-windows')
    assert.deepEqual(JSON.parse(String(init.body)),{reason:'test',expectedVersion:2,openingWindows:[{start:'08:00',end:'21:00'}]})
    return Response.json({message:'冲突'},{status})
  })
  for(status of [409,403]) await assert.rejects(saveChange(api,change,signal),
    (e:unknown)=>e instanceof RequestError && e.status===status)
})

test('签到码保留首位零，错教室、格式错误、次日零点立即失效',()=>{
  const data={roomId:'101',code:'012345',validDate:'2035-01-02',expiresAt:'2035-01-03T00:00:00+08:00'}
  const end=Date.parse(data.expiresAt)
  assert.equal(validDisplay(data,'101',end-1),true)
  assert.equal(validDisplay(data,'101',end),false)
  assert.equal(validDisplay(data,'101',end-86400001),false)
  assert.equal(validDisplay(data,'102',end-1),false)
  assert.equal(validDisplay({...data,code:'12345'},'101',end-1),false)
})
