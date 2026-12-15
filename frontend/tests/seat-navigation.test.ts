import assert from 'node:assert/strict'
import test from 'node:test'
import { accessFor, client, currentSection, navigation, seatRoute, RequestError } from '../src/m1/workspace.ts'

test('学生入口按个人用途识别，不能靠地址进入管理页', async t => {
  t.mock.method(globalThis, 'fetch', async (url:string) => {
    if (url === '/api/v1/d/context') return Response.json({userId:'s',permissions:[]})
    assert.equal(url,'/api/v1/d/rooms?purpose=PERSONAL&size=1')
    return Response.json({items:[]})
  })
  const access = await accessFor(client('student', assert.fail))
  assert.equal(currentSection('#/seats', access)?.mode, 'map')
  assert.equal(currentSection('#/seats/admin', access), undefined)
  for (const link of navigation(access)) {
    assert.ok(seatRoute(link.href))
    assert.equal(currentSection(link.href,access)?.mode,link.mode)
  }
  assert.equal(seatRoute('#/seats-extra'),false)
  assert.equal(seatRoute('#/room-approval'),false)
})

test('只有教室查询授权的工作人员默认打开管理查询', async t => {
  t.mock.method(globalThis,'fetch',async (url:string) => url.endsWith('/context')
    ? Response.json({userId:'viewer',permissions:['M1_REPORT_READ']})
    : new Response(null,{status:403}))
  const access = await accessFor(client('staff', assert.fail))
  assert.equal(currentSection('#/seats',access)?.mode,'report')
  assert.equal(currentSection('#/seats/my',access),undefined)
  assert.equal(currentSection('#/seats/map',access),undefined)
  assert.equal(currentSection('#/availability',access),undefined)
  assert.equal(currentSection('#/seats/admin',{...access,report:false,wholeRoom:true}),undefined)
})

test('只给同源公开接口带用户凭据，重试保留请求编号', async t => {
  const fetch = t.mock.method(globalThis,'fetch', async (_:string,init:RequestInit) => {
    assert.equal(init.credentials,'omit')
    assert.equal(init.cache,'no-store')
    assert.equal(init.method,'POST')
    assert.equal(new Headers(init.headers).get('Authorization'),'Bearer student')
    assert.equal(new Headers(init.headers).get('Idempotency-Key'),'stable')
    return Response.json({status:'RESULT_UNKNOWN'},{status:202})
  })
  const request=client('student',assert.fail)
  for(let i=0;i<2;i++) assert.deepEqual(await request('/api/v1/m1/reservations',{},'stable'),{status:'RESULT_UNKNOWN'})
  await assert.rejects(request('https://example.test/api/v1/m1/rooms'), /无效/)
  assert.equal(fetch.mock.callCount(),2)
})

test('登录失败和已登录会话过期分开处理，非 JSON 的 401 也会清除身份',async t=>{
  t.mock.method(globalThis,'fetch',async()=>new Response('bad',{status:401}))
  let cleared=0
  const expire=()=>{cleared++}
  await assert.rejects(client('',expire)('/api/v1/d/sessions',{},'login'),/密码/)
  assert.equal(cleared,0)
  await assert.rejects(client('expired',expire)('/api/v1/d/context'),/重新登录/)
  assert.equal(cleared,1)
})

test('权限读取故障、服务错误和无效数据不当成空列表或授权成功',async t=>{
  const request=client('student',assert.fail)
  const fetch=t.mock.method(globalThis,'fetch',async (url:string)=>url.endsWith('/context')
    ? Response.json({userId:'s',permissions:['M1_REPORT_READ']})
    : Response.json({message:'internal error'},{status:503}))
  await assert.rejects(accessFor(request), (e:unknown)=> e instanceof RequestError && e.status===503 && !e.message.includes('internal'))
  fetch.mock.mockImplementation(async()=>new Response('<html>'))
  await assert.rejects(request('/api/v1/m1/reservations/my'),/不完整/)
  fetch.mock.mockImplementation(async()=>Response.json({permissions:'M1_REPORT_READ'}))
  await assert.rejects(accessFor(request),/核实/)
})
