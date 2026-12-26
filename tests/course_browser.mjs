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
async function login(account = 'learner') {
  await set('input[autocomplete=username]',account)
  await set('input[type=password]',process.env.DEMO_PASS)
  await click('登录')
}

const day = process.env.DEMO_DAY

async function button(text) {
  const match = `[...document.querySelectorAll('button:enabled')].find(el=>el.innerText.trim()===${JSON.stringify(text)})`
  await wait(`Boolean(${match})`)
  await run(`${match}.click()`)
}
async function orderStatus(status) {
  await wait(`document.querySelector('.layout article .tag')?.textContent.trim()===${JSON.stringify(status)}`)
}
async function courseDemo() {
  await has('登录校园账号')
  await run("window.firstLoginForm=document.querySelector('.credentials')")
  for (const label of ['整室申请','故障报修','我的报修','预约资源','座位预约']) {
    await click(label)
    await wait("location.hash===Array.from(document.querySelectorAll('header nav a')).find(a=>a.innerText.trim()==="+JSON.stringify(label)+").hash")
    await wait("document.querySelectorAll('.credentials').length===1 && document.querySelector('.credentials')===window.firstLoginForm && !document.querySelector('.account')")
  }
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
  await run("window.initialLogin=sessionStorage.getItem('campus.login')")
  await click('整室申请')
  await has('整间教室申请')
  await click('座位预约')
  await wait("!!document.querySelector('nav[aria-label=座位预约功能]')")
  await click('整室申请')
  await has('整间教室申请')
  await wait("window.initialLogin && sessionStorage.getItem('campus.login')===window.initialLogin && !document.querySelector('.credentials')")
  await run("location.reload()")
  await wait("document.readyState==='complete' && !window.initialLogin && !!document.querySelector('#m2-title')")
  await wait("document.querySelector('.account strong')?.textContent==='learner' && !document.querySelector('.credentials')")
  console.log('Seat to room, immediate return and room reload kept learner login')

  await has('我的申请')
  await wait("!!document.querySelector('.m2-controls button:enabled')")
  await click('我的申请')
  await has('已批准')
  await fit()
  await click('时间控制')
  await set('.demo input[type=password]',process.env.DEMO_KEY)
  await click('解锁面板')
  await has('截止前 1 秒')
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
  await click('座位预约')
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
  await click('收起面板')
  await click('切换账号')
  await has('登录校园账号')
  await set('input[autocomplete=username]','manager')
  await set('input[autocomplete=current-password]',process.env.DEMO_PASS)
  await click('登录')
  await has('没有访问权限')
  for (const label of ['整室申请','预约资源','故障报修']) {
    await click(label)
    await wait("location.hash===Array.from(document.querySelectorAll('header nav a')).find(a=>a.innerText.trim()==="+JSON.stringify(label)+").hash")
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

  await singleSeatRepair()
}

async function singleSeatRepair() {
  await has('登录校园账号')
  await repairRound({
    room: '101',
    seat: '10115',
    reportTitle: '座位插座面板松动',
    description: '靠窗座位的插座面板明显松动，需要检修。',
    reason: '座位插座检修',
  })
  console.log('M3 shared login, report, dispatch, repair, independent review, recovery and evaluation OK')
  await click('故障报修')
  await login()
  await has('教室故障报修')
  await wait(`!!document.querySelector('main form select option[value="101"]')`)
  await set('main form select','101')
  await run("document.querySelector('input[name=category][value=ELECTRICAL]').click()")
  await set('main form input[placeholder^="例如：教室"]','取消报修详情复验')
  await set('main form textarea','现场复核发现设备已修好，需要取消本次报修。')
  await button('提交报修')
  await button('取消报修')
  await set('main form textarea','设备已恢复，无需重复维修')
  await button('确认取消')
  await has('已取消')
  await has('设备已恢复，无需重复维修')
  await run('location.reload()')
  await has('设备已恢复，无需重复维修')
  await run("location.hash='#/audit'")
  await has('没有访问权限')
  await wait(`!document.querySelector('a[href="#/audit"]')`)
  await button('切换账号')
  await login('auditor')
  await click('公共审计')
  await has('公共审计记录')
  await button('下一页')
  await has('第 2 页')
  await set('.audit-log select','202')
  await has('整室申请已批准')
  await set('.audit-log select','101')
  await has('提交报修')
  await fit()
  await set('.audit-log select','303')
  await has('当前范围暂无审计记录')
  await button('退出登录')
  await has('登录校园账号')
  console.log('M3 cancellation reason, audit access, paging, room selection and mobile layout OK')
}

async function repairRound({room, seat, reportTitle, description, reason, afterStop, afterRecovery}) {
  await width(390)
  await click('故障报修')
  if (await run("!!document.querySelector('.credentials')")) await login()
  await has('教室故障报修')
  const roomOption = `select option[value="${room}"]`
  await wait(`!!document.querySelector(${JSON.stringify(roomOption)})`)
  await set('main form select',room)
  if (seat) {
    const seatOption = `option[value="${seat}"]`
    await wait(`!!document.querySelector(${JSON.stringify('select '+seatOption)})`)
    await set(`main form select:has(${seatOption})`,seat)
  }
  await run("document.querySelector('input[name=category][value=ELECTRICAL]').click()")
  await set('main form input[placeholder^="例如：教室"]',reportTitle)
  await set('main form textarea', description)
  await fit()
  await button('提交报修')
  await has('报修已提交。')
  await has(reportTitle)
  const orderId = await run("location.hash.split('/').pop()")
  if (!orderId || orderId === 'my') throw new Error('报修未生成工单')
  await run('location.reload()')
  await orderStatus('已提交')
  await wait("document.querySelector('.account strong')?.textContent==='learner'")
  const detailRoute = section => '#/' + section + '/' + orderId
  await run(`location.hash=${JSON.stringify(detailRoute('dispatch'))}`)
  await has('没有访问权限')

  async function openAs(account, section) {
    await button('切换账号')
    await has('登录校园账号')
    await run(`location.hash=${JSON.stringify(detailRoute(section))}`)
    await login(account)
    await wait(`document.querySelector('.account strong')?.textContent===${JSON.stringify(account)}`)
    await wait(`document.querySelector('.subject')?.textContent===${JSON.stringify(reportTitle)}`)
  }

  await width(1140)
  await openAs('dispatcher','dispatch')
  await set('aside select:has(option[value="URGENT"])','URGENT')
  await set('aside textarea','现场核实，需要尽快检修')
  await button('确认评估')
  await has('已评估。')

  await openAs('repair','resource')
  await set('aside select:has(option[value="EMERGENCY_STOP"])','EMERGENCY_STOP')
  if (seat) {
    await set('aside select:has(option[value="SEAT"])','SEAT')
    await set('aside input[inputmode=numeric]',seat)
  }
  await set('aside textarea',reason)
  await button('确认紧急停用')
  await has('停用限制已建立')
  // The demo clock is paused. Safety recovery must occur after the stop began.
  await button('时间控制')
  await set('.demo input[type=password]',process.env.DEMO_KEY)
  await button('解锁面板')
  const stopTime = await run("document.querySelector('.demo time')?.textContent")
  await button('+1 秒')
  await wait(`document.querySelector('.demo time')?.textContent!==${JSON.stringify(stopTime)}`)
  await button('收起面板')
  if (afterStop) {
    await openAs('learner','my')
    await afterStop()
  }

  await openAs('dispatcher','dispatch')
  await set('aside select:has(option[value="assignments"])','assignments')
  await set('aside input[placeholder="输入目标维修人编号"]',process.env.DEMO_REPAIR_WORKER)
  // The demo clock may have jumped to another month. Use its local calendar.
  const localEstimate = hours => new Date(Date.parse(stopTime.replace(' ', 'T') + 'Z')
    + hours * 3600000).toISOString().slice(0, 16)
  const checkEstimate = hours => wait(`document.querySelector('.estimate time')?.dateTime===${JSON.stringify(localEstimate(hours)+':00+08:00')}`)
  await set('aside input[name=estimate]',localEstimate(1))
  await set('aside textarea','安排维修人员现场检修')
  await button('确认派单')
  await orderStatus('已派单')
  await checkEstimate(1)

  await openAs('technician','work')
  await button('开始维修')
  await orderStatus('维修中')
  await checkEstimate(1)
  await set('aside input[name=estimate]',localEstimate(2))
  await set('aside form:first-of-type textarea','已断电拆除原面板')
  await button('追加进度')
  await has('已断电拆除原面板')
  await checkEstimate(2)
  await openAs('learner','my')
  await width(390)
  await checkEstimate(2)
  await has('恢复开放须另行确认安全')
  await fit()
  await width(1140)
  if (seat) {
    await button('时间控制')
    await set('.demo input[type=datetime-local]',localEstimate(2)+':01')
    await button('跳到指定时间')
    await has('已过预估时间，等待更新')
    await button('收起面板')
    await button('刷新详情')
    await orderStatus('维修中')
    await has('停用限制已建立')
  }
  await openAs('technician','work')
  await set('aside form:nth-of-type(2) textarea','已更换面板并检查绝缘')
  await button('提交完工')
  await orderStatus('待验收')
  await wait("!document.querySelector('.estimate')")
  console.log('M3 dispatch and updated estimates, mobile reporter view and finish OK')

  await openAs('reviewer','acceptance')
  await button('提交验收通过')
  await has('技术验收已通过')
  await orderStatus('待验收')
  await has('停用限制已建立')

  await openAs('repair','acceptance')
  await set('aside textarea','现场复核，具备安全供电条件')
  await button('确认安全恢复')
  await orderStatus('已完成')
  await has('本来源限制已解除')

  await openAs('learner','my')
  if (afterRecovery) {
    await afterRecovery()
    await run(`location.hash=${JSON.stringify(detailRoute('my'))}`)
    await orderStatus('已完成')
  }
  await width(390)
  await set('aside select:has(option[value="5"])','5')
  await set('aside textarea','问题已解决')
  await button('提交评价')
  await has('5 分 问题已解决')
  await fit()
  await button('退出登录')
  await has('登录校园账号')
  await run('location.reload()')
  await has('登录校园账号')
  await wait("!sessionStorage.getItem('campus.login')")
}

async function openSeatSlot() {
  await click('座位预约')
  await wait("!![...document.querySelectorAll('.room')].find(el=>el.innerText.includes('202'))")
  await set('.toolbar input',day)
  await set('.toolbar select','11:00')
  await set('.toolbar label:nth-child(3) select','12:00')
  await run("[...document.querySelectorAll('.room')].find(el=>el.innerText.includes('202')).click()")
}

async function refreshUntil(predicate, refresh) {
  for (let attempt=0; attempt<12; attempt++) {
    if (await run(predicate)) return
    await button(refresh)
    await pause(500)
  }
  await wait(predicate)
}

async function crossRepair() {
  await width(1140)
  await has('登录校园账号')
  await button('时间控制')
  await set('.demo input[type=password]',process.env.DEMO_KEY)
  await button('解锁面板')
  await set('.demo input[type=datetime-local]',day+'T08:00:00')
  await button('跳到指定时间')
  await has(day+' 08:00:00')
  await button('收起面板')
  await login()

  // The course fixture already approved 202 from 09:00 to 10:30.
  await openSeatSlot()
  await wait("document.querySelectorAll('.seat.FREE').length===50")
  await run("document.querySelectorAll('.seat')[14].click()")
  await button('预约此座位')
  await has('确认座位预约')
  await button('确认提交')
  await has('预约成功')
  await click('整室申请')
  await button('我的申请')
  await has('202 教室 · 已批准')

  async function checkCancelled(blocked) {
    await run("location.hash='#/seats/my'")
    await has('我的预约与历史')
    const booking = "[...document.querySelectorAll('.results article')].find(row=>row.innerText.includes('202 教室 · 15 号') && row.innerText.includes('11:00'))"
    await refreshUntil(`${booking}?.innerText.includes('系统取消')`, '刷新记录与资格')
    await has('已确认违约 0 次')
    await click('整室申请')
    await has('整间教室申请')
    await refreshUntil("[...document.querySelectorAll('.m2-items button')].some(el=>el.innerText.trim()==='202 教室 · 因停用取消')", '我的申请')
    await button('202 教室 · 因停用取消')
    await has('教室电源检修')
    await openSeatSlot()
    await wait(`document.querySelectorAll('.seat.${blocked ? 'RESTRICTION' : 'FREE'}').length===50`)
    await fit()
  }

  await repairRound({
    room: '202',
    reportTitle: '教室电源异常',
    description: '教室电源设备过热，需要停用整间教室检修。',
    reason: '教室电源检修',
    afterStop: () => checkCancelled(true),
    afterRecovery: () => checkCancelled(false),
  })
  console.log('M3 room stop, M1 and M2 browser cancellations, and safety recovery OK')
}

if (process.env.DEMO_CROSS_REPAIR === '1') await crossRepair()
else if (process.env.DEMO_M3_ONLY === '1') await singleSeatRepair()
else await courseDemo()
await rpc('Browser.close',{})
ws.close()
