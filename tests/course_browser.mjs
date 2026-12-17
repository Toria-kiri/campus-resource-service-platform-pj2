// Drive a fresh local Edge profile through its loopback debugging connection.
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
const endpoint = 'http://127.0.0.1:' + process.env.DEMO_PORT + '/json'
let page
for (let i=0; i<100 && !page; i++) {
  const pages = await fetch(endpoint).then(r=>r.json()).catch(()=>[])
  page = pages.find(p=>p.type==='page' && p.url.startsWith('http://127.0.0.1:18367/'))
  if (!page) await pause(100)
}
if (!page) throw new Error('找不到演示页')
const ws=new WebSocket(page.webSocketDebuggerUrl)
await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject})
let n=0
// Commands are sequential. Ignore unrelated page events.
function rpc(method,params) {
  return new Promise((resolve,reject)=>{
    ws.onmessage=e=>{
      const p=JSON.parse(e.data)
      if(p.id!==n) return
      if(p.error || p.result.exceptionDetails) reject(new Error(method+' failed'))
      else resolve(p.result)
    }
    ws.send(JSON.stringify({id:++n,method,params}))
  })
}
async function run(expression) {
  try {return (await rpc('Runtime.evaluate',{expression,returnByValue:true})).result.value}
  catch (e) { throw new Error('浏览器操作失败', {cause:e}) }
}
async function wait(s) {
  for(let i=0;i<220;i++) {
    // A full reload between demo rounds replaces the page's execution context.
    if(await run(s).catch(()=>false)) return
    await pause(150)
  }
  console.error(await run("JSON.stringify({path:location.hash,errors:[...document.querySelectorAll('main [role=alert]')].map(el=>el.textContent),seats:document.querySelectorAll('.seat.FREE').length,hours:[...document.querySelectorAll('.toolbar select')].map(el=>el.value)})"))
  throw new Error('页面检查超时 '+s)
}
const has = text => wait('document.body.innerText.includes(' + JSON.stringify(text) + ')')
async function width(w) {
  await rpc('Emulation.setDeviceMetricsOverride', {
    width:w, height:900, deviceScaleFactor:1, mobile:w<600,
  })
  await pause(180)
}
async function fit() {
  if (!await run('document.documentElement.scrollWidth<=innerWidth'))
    throw new Error('页面宽度溢出 '+await run('innerWidth'))
}
async function set(selector,value) {
  await wait('!!document.querySelector('+JSON.stringify(selector)+')')
  return run(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)})
    el.value = ${JSON.stringify(value)}
    for (const type of ['input','change']) el.dispatchEvent(new Event(type,{bubbles:true}))
  })()`)
}
async function click(text) {
  await wait(`Array.from(document.querySelectorAll('button:enabled,a')).some(e=>e.innerText.trim()===${JSON.stringify(text)})`)
  return run(`Array.from(document.querySelectorAll('button,a'))
    .find(e=>e.innerText.trim()===${JSON.stringify(text)}).click()`)
}
async function login() {
  await set('input[autocomplete=username]','learner')
  await set('input[type=password]',process.env.DEMO_PASS)
  await click('登录')
}

await has('登录校园账号')
for (const label of ['整室申请','故障报修','我的报修','预约资源','座位预约']) {
  await click(label)
  await wait("document.querySelectorAll('.credentials').length===1 && !document.querySelector('.account')")
}
const day=process.env.DEMO_DAY
await width(1140)
await click('时间控制')
await set('.demo input[type=password]',process.env.DEMO_KEY)
await click('解锁面板')
await run(`(() => {
  const other=document.createElement('iframe')
  other.id='observer'
  other.hidden=true
  other.src='/#/seats'
  document.body.append(other)
})()`)
await wait("document.querySelector('#observer').contentDocument.querySelector('.demo time')!==null")
await has('跳到指定时间')
await set('.demo input[type=datetime-local]',day+'T08:00:00')
await click('跳到指定时间')
await has(day+' 08:00:00')
await wait("document.querySelector('#observer').contentDocument.querySelector('.demo time').textContent==='"+day+" 08:00:00'")
await run("document.querySelector('#observer').remove()")
console.log('Second browser context followed clock OK')
await click('收起面板')
await login()
await wait("document.querySelectorAll('.room').length===9")
await set('.toolbar input',day)
await set('.toolbar select','09:00')
await set('.toolbar label:nth-child(3) select','10:00')
await run("Array.from(document.querySelectorAll('.room')).find(e=>e.innerText.includes('202')).click()")
await wait("document.querySelectorAll('.seat.WHOLE_ROOM').length===50")
await fit()
await set('.toolbar select','11:00')
await set('.toolbar label:nth-child(3) select','12:00')
await wait("document.querySelectorAll('.seat.FREE').length===50")
await set('.socket','true')
await wait("document.querySelectorAll('.seat.FREE').length===20")
await run("document.querySelectorAll('.seat')[14].click()")
await click('预约此座位')
await has('确认座位预约')
await click('确认提交')
await has('预约成功')
await click('我的预约')
await has('预约详情')
await width(390)
await fit()
await wait("!document.querySelector('fieldset').disabled")
await click('预约详情')
await has('取消预约')
await click('取消预约')
await click('确认取消')
await has('本人取消')
await click('时间控制')
await has('截止前 1 秒')
await fit()
await click('收起面板')
await width(1140)
await click('整室申请')
await has('整间教室申请')
await has('我的申请')
await wait("!!document.querySelector('.m2-controls button:enabled')")
await click('我的申请')
await has('已批准')
await fit()
await click('时间控制')
await run("Array.from(document.querySelectorAll('.demo button')).find(b=>b.innerText.includes('截止前 1 秒')).click()")
await has(day+' 11:14:59')
await click('+1 秒')
await has(day+' 11:15:00')
await click('收起面板')
await has('202 教室 · 已完成')
console.log('Edge M2 approved to completed, clock jump and mobile layout OK')

await click('预约资源')
await has('查询范围')
await click('故障报修')
await has('教室故障报修')
await click('我的报修')
await has('没有符合条件的报修记录')
await click('时间控制')
await click('切换场景')
await wait("document.querySelectorAll('.room').length===9")
await run("location.hash='#/seats/display'")
await has('没有访问权限')
await click('座位预约')
await wait("document.querySelectorAll('.room').length===9")
await wait("document.querySelector('.account strong')?.textContent==='learner'")
console.log('Shared session across all five sections and denied seat page OK')
for (const hour of [12,13,14,15]) {
  await wait("document.querySelectorAll('.room').length===9")
  await set('.toolbar select',hour+':00')
  await set('.toolbar label:nth-child(3) select',(hour+1)+':00')
  await wait("document.querySelectorAll('.seat.FREE').length===50")
  await run("document.querySelectorAll('.seat')[14].click()")
  await click('预约此座位')
  await has('确认座位预约')
  await click('确认提交')
  await has('预约成功')
  await click('我的预约')
  await wait("document.querySelectorAll('.results article').length>="+(hour-10))
  if(hour<15) await click('找座位')
}
await click('时间控制')
for (const hour of [12,13,14]) {
  await set('.demo input[type=datetime-local]',day+'T'+hour+':15:00')
  await click('跳到指定时间')
  await has('已确认违约 '+(hour-11)+' 次')
}
await has('暂不可新约')
await has('第三次违约清理')
await click('下月 1 日零点')
await has('已确认违约 0 次')
await has('可提交预约')
console.log('Edge M1 third no-show, cleanup and next-month eligibility OK')
await click('重置为多账号场景')
await click('保留本轮')
await has('已确认违约 0 次')
await click('重置为多账号场景')
await click('确认重置')
await has('正在重新准备')
await has('10:05:00')
await has('登录校园账号')
await click('时间控制')
await set('.demo input[type=password]',process.env.DEMO_KEY)
await click('解锁面板')
await has('多账号场景')
await width(390)
await fit()
async function scene(name) {
  const selector='.demo select[aria-label=演示场景]'
  const value=await run(`Array.from(document.querySelector('${selector}').options).find(o=>o.textContent.startsWith('${name} ')).value`)
  await set(selector,value)
  await click('切换场景')
  await wait("document.querySelector('input[autocomplete=username]')?.value==='"+name+"'")
  await set('input[autocomplete=current-password]',process.env.DEMO_PASS)
  await click('登录')
}
await scene('manager')
await has('101 教室 · 当日签到码')
await click('显示当日签到码')
await wait("document.querySelector('.screen output')?.textContent.length===6")
const dailyCode=await run("document.querySelector('.screen output').textContent")
await click('时间控制')
await scene('waiting')
await click('签到')
await has('本教室今日六位签到码')
await set('dialog input[inputmode=numeric]',dailyCode)
await click('确认签到')
await has('签到成功')
await click('时间控制')
await scene('studying')
await click('提前结束')
await click('确认提前结束')
await has('已提前结束')
console.log('Edge manager code, waiting check-in and studying early finish OK')
await click('时间控制')
await scene('blocked')
await has('暂不可新约')
await has('已确认违约 3 次')
await click('时间控制')
await scene('warning')
await has('已确认违约 2 次')
await click('时间控制')
await click('+10 分')
await has('已确认违约 3 次')
await has('第三次违约清理')
await click('重置为自由演示')
await click('确认重置')
await has('正在重新准备')
await has('08:00:00')
await has('登录校园账号')
await login()
await click('我的预约')
await has('没有符合条件的记录')
console.log('Edge scene login, third no-show, cancelled reset and both fresh rounds OK')
await run("location.reload()")
await pause(850)
await has('没有符合条件的记录')
await wait("document.querySelector('.account strong')?.textContent==='learner'")
await click('切换账号')
await has('登录校园账号')
await set('input[autocomplete=username]','manager')
await set('input[autocomplete=current-password]',process.env.DEMO_PASS)
await click('登录')
await has('没有访问权限')
for (const label of ['整室申请','预约资源','故障报修']) {
  await click(label)
  await has('没有访问权限')
  await wait("document.querySelector('.account strong')?.textContent==='manager'")
}
await click('我的报修')
await has('没有符合条件的报修记录')
await click('座位预约')
await has('教室预约与资源状态')
await click('退出登录')
await has('登录校园账号')
await click('我的报修')
await has('登录校园账号')
await wait("!sessionStorage.getItem('campus.login')")
console.log('Shared login, refresh, switch, access denial, return and logout OK')
await rpc('Browser.close',{})
ws.close()
