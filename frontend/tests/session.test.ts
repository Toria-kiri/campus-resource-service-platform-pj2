import assert from 'node:assert/strict'
import test from 'node:test'
import { canOpen, expire, login, logout, restore, session } from '../src/session.ts'
import { request, writeOrder } from '../src/m3/api.ts'
import { call } from '../src/m2/api.ts'

test('账号权限决定入口，学生、审批员和教室管理员互不代替', () => {
  assert.equal(canOpen('#/audit',['D_AUDIT_READ']),true)
  assert.equal(canOpen('#/audit',['M2_AUDIT_READ','M3_DISPATCH']),false)
  for (const role of ['M2_APPLY','M2_APPROVE_L1','M2_APPROVE_L2'])
    assert.equal(canOpen('#/room-approval',[role]),true)
  for (const route of ['#/report','#/room-approval'])
    assert.equal(canOpen(route,['ROOM_MANAGE']),false)
  for (const route of ['#/my','#/my/1']) assert.equal(canOpen(route,['ROOM_MANAGE']),true)
})

test('同一登录跨模块复用，403 和故障保留身份，401 只清除对应账号', async t => {
  const data = new Map<string,string>()
  Object.defineProperty(globalThis,'sessionStorage',{configurable:true,value:{
    getItem:(k:string)=>data.get(k), setItem:(k:string,v:string)=>data.set(k,v), removeItem:(k:string)=>data.delete(k),
  }})
  t.after(()=>Reflect.deleteProperty(globalThis,'sessionStorage'))
  let status = 200, contextStatus = 200
  const fetcher = t.mock.method(globalThis,'fetch',async (url:string, options:RequestInit)=>{
    if (url.endsWith('/sessions')) return Response.json({accessToken:'valid',userId:'id'})
    assert.equal(new Headers(options.headers).get('Authorization'),'Bearer valid')
    if (url.endsWith('/context')) return Response.json({userId:'id',permissions:['M3_REPORT'],roomScopes:['101']},{status:contextStatus})
    if (url.includes('PERSONAL')) return Response.json({items:[]})
    return Response.json({items:[]},{status})
  })
  await login('student','never-save')
  assert.ok(!JSON.stringify([...data]).includes('never-save'))
  await restore()
  assert.equal(fetcher.mock.calls.filter(c=>c.arguments[0].endsWith('/sessions')).length,1)
  await request('/api/v1/d/rooms/101/seats?page=1')
  await assert.rejects(request('https://invalid.example/'),/无效/)
  await writeOrder('/api/v1/m3/work-orders',{expectedVersion:1,reason:'test'})
  status=403
  await assert.rejects(call('/api/v1/m2/rooms','valid'),/没有访问权限/)
  await assert.rejects(request('/api/v1/m3/rooms'),/没有访问权限/)
  await assert.rejects(session.value!.request('/api/v1/m1/rooms'),/没有访问权限/)
  status=503
  await assert.rejects(request('/api/v1/m3/rooms'),/不可用/)
  expire('previous')
  assert.equal(session.value?.account,'student')
  status=401
  await assert.rejects(call('/api/v1/m2/rooms','valid'),/没有访问权限/)
  await assert.rejects(request('/api/v1/m3/rooms'),/没有访问权限/)
  await assert.rejects(session.value!.request('/api/v1/m1/rooms'),/没有访问权限/)
  contextStatus=503
  await assert.rejects(call('/api/v1/m2/rooms','valid'),/暂时无法核实/)
  assert.equal(session.value?.account,'student')
  assert.ok(data.has('campus.login'))
  status=200
  await session.value!.request('/api/v1/m1/rooms')
  status=contextStatus=401
  await assert.rejects(request('/api/v1/m3/rooms'),/登录已过期/)
  assert.equal(session.value,undefined)
  assert.equal(data.size,0)
  await logout()
})
