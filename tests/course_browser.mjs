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
  return (await rpc('Runtime.evaluate',{expression,returnByValue:true})).result.value
}
async function wait(s) {
  for(let i=0;i<220;i++) {
    if(await run(s)) return
    await pause(150)
  }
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
function set(selector,value) {
  return run(`(() => {
    const el = document.querySelector(${JSON.stringify(selector)})
    el.value = ${JSON.stringify(value)}
    for (const type of ['input','change']) el.dispatchEvent(new Event(type,{bubbles:true}))
  })()`)
}
function click(text) {
  return run(`Array.from(document.querySelectorAll('button,a'))
    .find(e=>e.innerText.trim()===${JSON.stringify(text)}).click()`)
}
async function login() {
  await set('input[autocomplete=username]','learner')
  await set('input[type=password]',process.env.DEMO_PASS)
  await click('登录')
}

await has('登录校园账号')
const day=process.env.DEMO_DAY
await width(1140)
await run("Date.now=()=>Date.parse('"+day+"T08:00:00+08:00')")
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
console.log('Edge M1 9 rooms, 50 blocked by approved M2, 20 socket seats, create, cancel OK')
await width(1140)
await click('整室申请')
await has('整间教室申请')
await login()
await has('我的申请')
await wait("!!document.querySelector('.m2-controls button:enabled')")
await click('我的申请')
await has('已批准')
await fit()
console.log('Edge M2 APPROVED OK')

await rpc('Browser.close',{})
ws.close()
