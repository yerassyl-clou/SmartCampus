import {test,expect} from '@playwright/test'

const course='11111111-1111-4111-8111-111111111111'
const thread='22222222-2222-4222-8222-222222222222'
const doc='33333333-3333-4333-8333-333333333333'
const turn='44444444-4444-4444-8444-444444444444'
const user='55555555-5555-4555-8555-555555555555'
const assistant='66666666-6666-4666-8666-666666666666'
const chunk='77777777-7777-4777-8777-777777777777'
const source={document_id:doc,chunk_id:chunk,page_or_section:'page:2',quote:'The exam counts for 40%.'}
const question='What is the exam weight?'
const localReply={id:assistant,role:'assistant',text:'The exam counts for 40% [1].',citations:[source],kind:'grounded',locale:'en'}
const cfBudget=(overrides={})=>({version:1,provider:'cloudflare',resource:'neurons',state:'available',
  remaining_percent:73,entitlement_units:100,accounted_units:12,held_units:15,
  shared_burst_available:true,resets_at:'2026-12-23T00:00:00Z',...overrides})
const unavailable=()=>cfBudget({state:'unavailable',remaining_percent:null,entitlement_units:null,accounted_units:null,held_units:null,shared_burst_available:false})
const liveStatus=(overrides={})=>({available:true,notice_version:'assistant-v1',used:3,daily_limit:15,
  resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00',
  consent:{accepted:true,notice_version:'assistant-v1'},
  recipients:[{provider:'cloudflare',operator:'Cloudflare',model:'@cf/zai-org/glm-4.7-flash',privacy_summary:'Synthetic local budget fixture.'}],
  budget:cfBudget(),...overrides})
const providerName={en:'Cloudflare personal budget',ru:'Личный бюджет Cloudflare',kk:'Cloudflare жеке бюджеті'}
const requestName={en:'Personal request slots left',ru:'Остаток личных запросов',kk:'Қалған жеке сұраулар'}
const unknownName={en:'Balance not reported',ru:'Остаток недоступен',kk:'Қалдық көрсетілмеген'}
const detailsName={en:'Budget details',ru:'Подробнее о бюджете',kk:'Бюджет туралы толығырақ'}

async function fixture(page,{locale='en',role='student',status=liveStatus(),allowLocal=false,expectWorkspace=true,clockTime='2026-12-22T14:00:00Z',usageStatus=status}={}) {
  let history=[],reads=0,override=status,hold=null,usageReads=0,usageOverride=usageStatus,usageHold=null
  const writes=[]
  await page.clock.install({time:new Date(clockTime)})
  await page.addInitScript(locale=>{
    localStorage.setItem('sb-127-auth-token',JSON.stringify({access_token:'budget-fixture',refresh_token:'budget-refresh',token_type:'bearer',expires_at:Math.floor(Date.now()/1000)+86400*3,user:{id:'d3333333-3333-4333-8333-333333333333'}}))
    localStorage.setItem('sc-v2-locale',locale)
  },locale)
  // These tests must never browse or invoke an external service, even if a
  // future worktree adds a network client; the only origins are loopback.
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1' ? route.continue() : route.abort('blockedbyclient'))
  await page.route('**/api/v2/**',async route=>{
    const req=route.request(), path=new URL(req.url()).pathname, get=req.method()==='GET'
    const reply=(data,code=200)=>route.fulfill({status:code,json:{request_id:'budget-fixture',data}})
    if (path.endsWith('/session')) return reply({verified:true,allowed_mode:'workspace',role,current_notice_version:'base-v1',notice_version:'base-v1',consent_state:'accepted'})
    if (path.endsWith('/assistant/status')) {
      reads++
      if (hold) await hold
      if (override===null) return reply(null,503)
      return reply(override)
    }
    if (!get) {
      writes.push({path,body:req.postDataJSON()})
      if (allowLocal && path===`/api/v2/threads/${thread}/turns`) {
        history=[{id:user,role:'user',text:req.postDataJSON().question},localReply]
        return reply({turn_id:turn,state:'completed',route:'local',error_code:null,next_action:null,question:null,locale:'en',document_id:doc,user_message_id:user,assistant_message_id:assistant,budget:'local_zero'})
      }
      return route.fulfill({status:503,json:{request_id:'budget-fixture',error:{code:'unexpected_external_write'}}})
    }
    if (path.endsWith('/threads')) return reply({items:[{id:thread,course_id:course}],next_cursor:null})
    if (path.endsWith('/turns')) return reply({enabled:true,items:[]})
    if (path.endsWith('/messages')) return reply({items:history,next_cursor:null})
    if (path.endsWith('/documents')) return reply({items:[{id:doc,title:'One syllabus',status:'ready',version:1,is_syllabus:true}],next_cursor:null})
    if (path.endsWith('/usage')) {
      usageReads++
      if(usageHold) await usageHold
      if(usageOverride===null) return reply(null,503)
      return reply({used:usageOverride?.used??0,daily_limit:usageOverride?.daily_limit??15,resets_at:usageOverride?.resets_at??liveStatus().resets_at,server_time:usageOverride?.server_time??liveStatus().server_time})
    }
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Budget fixture'})
    return reply({items:[],next_cursor:null})
  })
  await page.goto(`/app/courses/${course}/chats/${thread}`)
  if(expectWorkspace) {
    await expect(page.getByRole('heading',{name:'Budget fixture'})).toBeVisible()
    await expect(page.getByRole('textbox')).toBeVisible()
    await expect.poll(()=>reads).toBeGreaterThan(0)
  }
  return {writes,get reads(){return reads},get usageReads(){return usageReads},setStatus(next){override=next},setUsage(next){usageOverride=next},holdUsage(){
    let resume
    usageHold=new Promise(resolve=>{resume=resolve})
    return ()=>{usageHold=null;resume()}
  },holdStatus(){
    let resume
    hold=new Promise(resolve=>{resume=resolve})
    return ()=>{hold=null;resume()}
  }}
}
const strip = page=>page.locator('.sc-v3-quota-strip')
async function menu(page) {
  await page.locator('.sc-v3-status').click()
  const dialog=page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  const budget=dialog.locator('.sc-ai-budget-details')
  await expect(budget).toBeVisible()
  return budget
}
async function exactMeter(loc,name,value) {
  const meter=loc.getByRole('meter',{name,exact:true})
  await expect(meter).toHaveCount(1)
  await expect(meter).toHaveAttribute('min','0')
  await expect(meter).toHaveAttribute('max','100')
  await expect(meter).toHaveAttribute('value',String(value))
  await expect(meter).toHaveAttribute('aria-valuetext',new RegExp(`${value}%`))
  return meter
}

for (const [locale,width] of [['en',1440],['ru',375],['kk',320]]) {
  test(`own Cloudflare balance primary, local labels and responsive semantics ${locale}/${width}`,async({page},testInfo)=>{
    await page.setViewportSize({width,height:width===1440?900:844})
    const calls=await fixture(page,{locale})
    await exactMeter(strip(page),providerName[locale],73)
    await expect(strip(page)).toContainText('73%')
    await expect(strip(page).getByRole('meter',{name:requestName[locale],exact:true})).toHaveCount(0)
    await expect(page.locator('.sc-v3-status')).not.toContainText(/\d+\/15/)
    const box=await strip(page).boundingBox()
    expect(box.x).toBeGreaterThanOrEqual(-1)
    expect(box.x+box.width).toBeLessThanOrEqual(width+1)
    expect(await page.locator('body').evaluate(el=>el.scrollWidth)).toBeLessThanOrEqual(width+1)
    await page.screenshot({path:testInfo.outputPath(`primary-${locale}-${width}.png`)})
    const budget=await menu(page)
    await exactMeter(budget,providerName[locale],73)
    const details=budget.locator('details')
    const count=details.getByText('3/15',{exact:false})
    await expect(details.locator('summary')).toHaveText(detailsName[locale])
    await expect(details).not.toHaveAttribute('open','')
    await expect(count).toBeHidden()
    await details.locator('summary').focus()
    await page.keyboard.press('Enter')
    await expect(details).toHaveAttribute('open','')
    await expect(count).toBeVisible()
    await count.scrollIntoViewIfNeeded()
    await expect(count).toBeInViewport({ratio:.5})
    expect(await page.locator('body').evaluate(el=>el.scrollWidth)).toBeLessThanOrEqual(width+1)
    await page.screenshot({path:testInfo.outputPath(`details-${locale}-${width}.png`),animations:'disabled'})
    expect(calls.writes).toHaveLength(0)
  })
}

for (const [name,status,expectedCount,role] of [
  ['eligible student absent report',liveStatus({budget:undefined,used:6}),60,'student'],
  ['admin no share reported',liveStatus({budget:undefined,used:9}),40,'admin'],
  ['provider unavailable exact count',liveStatus({budget:unavailable(),used:1}),93,'student'],
  ['personal request fence exhausted, provider unknown',liveStatus({budget:unavailable(),used:15}),0,'student'],
  ['provider malformed negative',liveStatus({budget:cfBudget({remaining_percent:-1}),used:7}),53,'student'],
  ['provider malformed above range',liveStatus({budget:cfBudget({entitlement_units:7001}),used:3}),80,'student'],
  ['provider internally inconsistent',liveStatus({budget:cfBudget({remaining_percent:99}),used:0}),100,'student'],
  ['limited cannot have shared burst',liveStatus({budget:cfBudget({state:'limited',shared_burst_available:true}),used:3}),80,'student'],
  ['mixed providers not verified own CF share',liveStatus({recipients:[{provider:'gemini',operator:'Google',model:'gemini-3.1-flash-lite',privacy_summary:'Local fixture.'},...liveStatus().recipients],used:3}),80,'student'],
]) {
  test(`unknown fair share is never called provider percent: ${name}`,async({page},testInfo)=>{
    await page.setViewportSize({width:375,height:844})
    const calls=await fixture(page,{status,role})
    await expect(strip(page)).toContainText('Balance not reported')
    await expect(strip(page).getByRole('meter',{name:providerName.en,exact:true})).toHaveCount(0)
    await exactMeter(strip(page),requestName.en,expectedCount)
    await expect(strip(page).locator('[data-balance="provider"]')).not.toContainText('%')
    await expect(strip(page).locator('[data-balance="requests"]')).toContainText(`${expectedCount}%`)
    await expect(page.locator('.sc-v3-status')).not.toContainText(/\d+\/15/)
    if(name==='provider unavailable exact count') await page.screenshot({path:testInfo.outputPath('unknown-fallback-mobile.png')})
    const budget=await menu(page)
    await expect(budget.locator('[data-balance="provider"]')).not.toContainText('%')
    await exactMeter(budget,requestName.en,expectedCount)
    const count=budget.locator('details').getByText(`${status.used}/15`,{exact:false})
    await expect(count).toBeHidden()
    await budget.locator('summary').click()
    await expect(count).toBeVisible()
    await count.scrollIntoViewIfNeeded()
    await expect(count).toBeInViewport({ratio:.5})
    expect(calls.writes).toHaveLength(0)
  })
}

for (const [name,status] of [
  ['count out of bounds',liveStatus({budget:unavailable(),used:16})],
  ['synthetic QA rehearsal, not a student count',liveStatus({budget:undefined,used:0,qa_no_transport:true})],
  ['QA cannot show a fabricated positive fair share',liveStatus({budget:cfBudget({remaining_percent:100,entitlement_units:100,accounted_units:0,held_units:0}),used:0,qa_no_transport:true})],
]) {
  test(`no false percentage for ${name}`,async({page})=>{
    const calls=await fixture(page,{status})
    await expect(strip(page)).toContainText('Balance not reported')
    await expect(strip(page).getByRole('meter')).toHaveCount(0)
    const budget=await menu(page)
    await expect(budget).toContainText('Personal request count unavailable')
    await expect(budget.getByRole('meter')).toHaveCount(0)
    await expect(budget).not.toContainText(/\d+%|\d+\/15/)
    expect(calls.writes).toHaveLength(0)
  })
}

for (const [name,status] of [
  ['invalid negative usage',liveStatus({budget:undefined,used:-1})],
  ['invalid limit',liveStatus({budget:undefined,daily_limit:14})],
  ['malformed usage string',liveStatus({budget:undefined,used:'0'})],
  ['unavailable status read',null],
  ['disabled AI',liveStatus({available:false,notice_version:null,used:null,recipients:[],consent:{accepted:false},budget:undefined})],
  ['no consent',liveStatus({consent:{accepted:false,notice_version:null}})],
]) {
  test(`no eligible balance shown before confirmed status: ${name}`,async({page})=>{
    const calls=await fixture(page,{status})
    await expect(strip(page)).toHaveCount(0)
    const budget=await menu(page)
    await expect(budget).toContainText('Balance not reported')
    await expect(budget.getByRole('meter')).toHaveCount(0)
    await expect(budget).not.toContainText(/\d+%|\d+\/15/)
    expect(calls.writes).toHaveLength(0)
  })
}

test('nonstudent and nonadmin workspace session cannot read or show a budget',async({page})=>{
  const calls=await fixture(page,{role:'faculty',expectWorkspace:false})
  await expect(page.getByRole('status').filter({hasText:'Access denied'})).toBeVisible()
  await expect(strip(page)).toHaveCount(0)
  await expect(page.getByRole('meter')).toHaveCount(0)
  expect(calls.reads).toBe(0)
  expect(calls.writes).toHaveLength(0)
})

test('a non-Cloudflare recipient never gets a mislabeled Cloudflare balance',async({page})=>{
  const calls=await fixture(page,{status:liveStatus({recipients:[{provider:'gemini',operator:'Google',model:'gemini-3.1-flash-lite',privacy_summary:'Synthetic fixture.'}]})})
  await expect(strip(page)).toContainText('Provider AI budget')
  await expect(strip(page)).toContainText('Balance not reported')
  await expect(strip(page)).not.toContainText('Cloudflare')
  await exactMeter(strip(page),requestName.en,80)
  const budget=await menu(page)
  await expect(budget).not.toContainText('Cloudflare')
  expect(calls.writes).toHaveLength(0)
})

for (const [name,budget,percent] of [
  ['limited while units remain',cfBudget({state:'limited',shared_burst_available:false}),73],
  ['exhausted verified',cfBudget({state:'limited',remaining_percent:0,accounted_units:100,held_units:0,shared_burst_available:false}),0],
  ['zero entitlement but separate shared burst',cfBudget({state:'available',remaining_percent:0,entitlement_units:0,accounted_units:0,held_units:0,shared_burst_available:true}),0],
]) {
  test(`remaining resource and state stay distinct: ${name}`,async({page})=>{
    const calls=await fixture(page,{status:liveStatus({budget,used:budget.state==='limited'?15:3})})
    await exactMeter(strip(page),providerName.en,percent)
    await expect(strip(page)).toHaveAttribute('data-state',budget.state)
    if(budget.state==='limited') await expect(strip(page)).toContainText('Available AI capacity is limited')
    await expect(strip(page).getByRole('meter',{name:requestName.en,exact:true})).toHaveCount(0)
    const menuBudget=await menu(page)
    await exactMeter(menuBudget,providerName.en,percent)
    if(budget.state==='limited') await expect(menuBudget).toContainText('Available AI capacity is limited')
    expect(calls.writes).toHaveLength(0)
  })
}

test('native meter refreshes, local completion does not decrement face value, no external POST',async({page})=>{
  const calls=await fixture(page,{allowLocal:true})
  await exactMeter(strip(page),providerName.en,73)
  await page.getByRole('textbox',{name:'Question'}).fill(question)
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  await exactMeter(strip(page),providerName.en,73)
  expect(calls.writes).toHaveLength(1)
  expect(calls.writes[0].path).toBe(`/api/v2/threads/${thread}/turns`)
  const before=calls.reads
  calls.setStatus(liveStatus({used:4,budget:cfBudget({remaining_percent:52,accounted_units:33,held_units:15})}))
  await page.reload()
  await expect.poll(()=>calls.reads).toBeGreaterThan(before)
  await exactMeter(strip(page),providerName.en,52)
  expect(calls.writes).toHaveLength(1)
})

test('pending refresh and failed refresh never leave a stale numeric balance visible',async({page})=>{
  const calls=await fixture(page)
  await exactMeter(strip(page),providerName.en,73)
  const budget=await menu(page)
  const before=calls.reads
  const release=calls.holdStatus()
  try {
    await page.getByRole('dialog').getByRole('button',{name:'Check availability',exact:true}).click()
    await expect.poll(()=>calls.reads).toBeGreaterThan(before)
    await expect(budget).toContainText('Checking balance…')
    await expect(budget.getByRole('meter')).toHaveCount(0)
    calls.setStatus(null)
  } finally {release()}
  await expect(budget).toContainText('Balance not reported')
  await expect(budget.getByRole('meter')).toHaveCount(0)
  await expect(strip(page)).toHaveCount(0)
  expect(calls.writes).toHaveLength(0)
})

for(const [name,status] of [['provider',liveStatus()],['personal',liveStatus({budget:undefined})]]) {
  test(`stale past receipt ${name} is unknown, not an old percentage`,async({page})=>{
    const calls=await fixture(page,{status,clockTime:'2026-12-25T20:00:00Z'})
    await expect(strip(page)).toContainText('Balance not reported')
    await expect(strip(page).getByRole('meter')).toHaveCount(0)
    const budget=await menu(page)
    await expect(budget).not.toContainText(/\d+%|\d+\/15/)
    expect(calls.writes).toHaveLength(0)
  })
}

for (const [name,status,clockTime] of [
  ['old receipt even with future resets',liveStatus(), '2026-12-22T14:02:00Z'],
  ['future server timestamp',liveStatus({server_time:'2026-12-22T14:05:00Z'}), '2026-12-22T14:00:00Z'],
  ['server timestamp missing timezone',liveStatus({server_time:'2026-12-22T14:00:00'}), '2026-12-22T14:00:00Z'],
  ['normalized malformed calendar timestamp',liveStatus({server_time:'2026-11-31T14:00:00Z',resets_at:'2026-12-02T00:00:00+05:00',budget:cfBudget({resets_at:'2026-12-02T00:00:00Z'})}), '2026-12-01T14:00:00Z'],
]) {
  test(`untrusted clock receipt: ${name}`,async({page})=>{
    const calls=await fixture(page,{status,clockTime})
    await expect(strip(page)).toContainText('Balance not reported')
    await expect(strip(page).getByRole('meter')).toHaveCount(0)
    const budget=await menu(page)
    await expect(budget).not.toContainText(/\d+%|\d+\/15/)
    await page.clock.runFor(2000)
    expect(calls.reads).toBe(1)
    expect(calls.writes).toHaveLength(0)
  })
}

test('personal midnight in Almaty expires only its request count while CF share remains known',async({page})=>{
  const calls=await fixture(page,{clockTime:'2026-12-22T19:00:00Z',status:liveStatus({server_time:'2026-12-22T18:59:55Z'})})
  await exactMeter(strip(page),providerName.en,73)
  const budget=await menu(page)
  await expect(budget).not.toContainText('3/15')
  await expect(budget.locator('details')).toContainText('Personal request count unavailable')
  expect(calls.writes).toHaveLength(0)
})

test('UTC CF midnight expires provider reading while exact personal fence is still valid',async({page})=>{
  const calls=await fixture(page,{clockTime:'2026-12-23T00:00:00Z',status:liveStatus({server_time:'2026-12-22T23:59:55Z',resets_at:'2026-12-24T00:00:00+05:00'})})
  await expect(strip(page)).toContainText('Balance not reported')
  await expect(strip(page).getByRole('meter',{name:providerName.en})).toHaveCount(0)
  await exactMeter(strip(page),requestName.en,80)
  expect(calls.writes).toHaveLength(0)
})

const personalMidnight='2026-12-22T19:00:00Z'
const cfMidnight='2026-12-23T00:00:00Z'
const advanceTo=async(page,time,fast=false)=>{
  const delta=Date.parse(time)-await page.evaluate(()=>Date.now())
  expect(delta).toBeGreaterThanOrEqual(0)
  await (fast?page.clock.fastForward(delta):page.clock.runFor(delta))
}
const afterPersonal=()=>liveStatus({server_time:personalMidnight,resets_at:'2026-12-24T00:00:00+05:00',used:1})
const afterCf=()=>liveStatus({server_time:cfMidnight,resets_at:'2026-12-24T00:00:00+05:00',used:1,budget:cfBudget({resets_at:'2026-12-24T00:00:00Z',remaining_percent:52,accounted_units:33,held_units:15})})

test('independent Almaty and Cloudflare reset timers hide expired windows and fetch only fresh status',async({page})=>{
  const calls=await fixture(page,{clockTime:'2026-12-22T18:59:45Z',status:liveStatus({server_time:'2026-12-22T18:59:45Z'})})
  await exactMeter(strip(page),providerName.en,73)
  await page.clock.pauseAt(new Date('2026-12-22T18:59:55Z'))
  const budget=await menu(page)
  await expect(budget.locator('details')).toContainText('3/15')
  calls.setStatus(afterPersonal())
  await advanceTo(page,personalMidnight)
  await exactMeter(strip(page),providerName.en,73)
  await expect(budget).not.toContainText('3/15')
  await page.clock.runFor(4000)
  await expect.poll(()=>calls.reads).toBe(2)
  await expect(budget.locator('details')).toContainText('1/15')
  await exactMeter(strip(page),providerName.en,73)
  await advanceTo(page,'2026-12-22T23:59:58Z',true)
  await exactMeter(strip(page),providerName.en,73)
  calls.setStatus(afterCf())
  const release=calls.holdStatus()
  try {
    await advanceTo(page,cfMidnight)
    await expect(strip(page)).toContainText('Balance not reported')
    await expect(strip(page).getByRole('meter',{name:providerName.en})).toHaveCount(0)
    await exactMeter(strip(page),requestName.en,93)
    await page.clock.runFor(15000)
    await expect.poll(()=>calls.reads).toBe(3)
    await expect(budget).toContainText('Checking balance…')
    await expect(budget.getByRole('meter')).toHaveCount(0)
  } finally {release()}
  await exactMeter(strip(page),providerName.en,52)
  expect(calls.writes).toHaveLength(0)
})

test('failed first reset refresh does not discard the independently known second reset',async({page})=>{
  const calls=await fixture(page,{clockTime:'2026-12-22T18:59:45Z',status:liveStatus({server_time:'2026-12-22T18:59:45Z'})})
  await exactMeter(strip(page),providerName.en,73)
  await page.clock.pauseAt(new Date('2026-12-22T18:59:55Z'))
  const budget=await menu(page)
  calls.setStatus(null)
  await advanceTo(page,personalMidnight)
  await page.clock.runFor(4000)
  await expect.poll(()=>calls.reads).toBe(2)
  await expect(budget).toContainText('Balance not reported')
  await expect(budget.getByRole('meter')).toHaveCount(0)
  calls.setStatus(afterCf())
  await advanceTo(page,'2026-12-22T23:59:58Z',true)
  await advanceTo(page,cfMidnight)
  await page.clock.runFor(15000)
  await expect.poll(()=>calls.reads).toBe(3)
  await exactMeter(strip(page),providerName.en,52)
  expect(calls.writes).toHaveLength(0)
})

test('same pre-reset response cannot start a status GET loop, later CF boundary still refreshes',async({page})=>{
  const calls=await fixture(page,{clockTime:'2026-12-22T18:59:45Z',status:liveStatus({server_time:'2026-12-22T18:59:45Z'})})
  await exactMeter(strip(page),providerName.en,73)
  await page.clock.pauseAt(new Date('2026-12-22T18:59:55Z'))
  const budget=await menu(page)
  calls.setStatus(liveStatus({server_time:'2026-12-22T18:59:59.500Z'}))
  await advanceTo(page,personalMidnight)
  await page.clock.runFor(4000)
  await expect.poll(()=>calls.reads).toBe(2)
  await exactMeter(strip(page),providerName.en,73)
  await expect(budget).not.toContainText('3/15')
  for(let i=0;i<4;i++) {
    await page.clock.runFor(3000)
    await exactMeter(strip(page),providerName.en,73)
    expect(calls.reads).toBe(2)
  }
  calls.setStatus(afterCf())
  await advanceTo(page,'2026-12-22T23:59:58Z',true)
  await advanceTo(page,cfMidnight)
  await page.clock.runFor(15000)
  await expect.poll(()=>calls.reads).toBe(3)
  await exactMeter(strip(page),providerName.en,52)
  expect(calls.writes).toHaveLength(0)
})

for(const [name,changed] of [['forward','2026-12-25T20:00:00Z'],['backward','2026-12-22T13:55:00Z']]) {
  test(`clock ${name} jump invalidates a previously valid receipt, no stale fallback or retry loop`,async({page})=>{
    const calls=await fixture(page)
    await exactMeter(strip(page),providerName.en,73)
    const budget=await menu(page)
    const release=calls.holdStatus()
    try {
      await page.clock.setSystemTime(new Date(changed))
      await page.evaluate(()=>window.dispatchEvent(new Event('focus')))
      await expect.poll(()=>calls.reads).toBe(2)
      await expect(budget).toContainText('Checking balance…')
      await expect(budget.getByRole('meter')).toHaveCount(0)
      await expect(budget).not.toContainText(/\d+%|\d+\/15/)
    } finally {release()}
    await expect(budget).toContainText('Balance not reported')
    await expect(budget.getByRole('meter')).toHaveCount(0)
    await page.clock.runFor(3000)
    expect(calls.reads).toBe(2)
    expect(calls.writes).toHaveLength(0)
  })
}

for(const [name,clockTime,fresh] of [['fresh exhausted','2026-12-22T14:00:00Z',true],['expired exhausted','2026-12-25T20:00:00Z',false]]) {
  test(`daily limit warning represents only a ${name} receipt`,async({page})=>{
    const calls=await fixture(page,{clockTime,status:liveStatus({used:15,budget:undefined})})
    const budget=await menu(page)
    await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
    const warning=page.getByText('You have reached your AI limit for today.',{exact:true})
    if(fresh) {
      await expect(warning).toBeVisible()
      await exactMeter(budget,requestName.en,0)
    } else {
      await expect(warning).toHaveCount(0)
      await expect(budget).toContainText('Balance not reported')
      await expect(budget.getByRole('meter')).toHaveCount(0)
    }
    expect(calls.writes).toHaveLength(0)
  })
}

async function legacyUsage(page) {
  await menu(page)
  const usage=page.locator('.sc-usage')
  const group=page.locator('.sc-ai-menu-providers > details').filter({has:usage})
  if (!await group.evaluate(el=>el.open)) await group.locator(':scope > summary').click()
  await expect(usage).toBeVisible()
  return usage
}

test('stale legacy request count is explicitly unavailable, not old 15/15 or exhaustion',async({page})=>{
  const calls=await fixture(page,{clockTime:'2026-12-25T20:00:00Z',status:liveStatus({used:15,budget:undefined})})
  const usage=await legacyUsage(page)
  await expect(usage).toContainText('AI usage unavailable')
  await expect(usage).not.toContainText(/\d+\/15|AI limit reached/)
  await page.clock.runFor(2000)
  expect(calls.usageReads).toBe(1)
  expect(calls.writes).toHaveLength(0)
})

test('fresh legacy count becomes unknown on clock jump without stale exhaustion',async({page})=>{
  const calls=await fixture(page,{status:liveStatus({used:15,budget:undefined})})
  const usage=await legacyUsage(page)
  await expect(usage).toContainText('15/15')
  await expect(usage).toContainText('AI limit reached until midnight in Almaty.')
  await page.clock.setSystemTime(new Date('2026-12-25T20:00:00Z'))
  await page.clock.runFor(1100)
  await expect(usage).toContainText('AI usage unavailable')
  await expect(usage).not.toContainText(/\d+\/15|AI limit reached/)
  expect(calls.writes).toHaveLength(0)
})

test('pending and failed legacy usage refresh do not display old exact count',async({page})=>{
  const calls=await fixture(page)
  const usage=await legacyUsage(page)
  await expect(usage).toContainText('3/15')
  const before=calls.usageReads,release=calls.holdUsage()
  try {
    await page.evaluate(()=>window.dispatchEvent(new Event('focus')))
    await expect.poll(()=>calls.usageReads).toBeGreaterThan(before)
    await expect(usage).toContainText('Checking AI usage…')
    await expect(usage).not.toContainText('3/15')
    calls.setUsage(null)
  } finally {release()}
  await expect(usage).toContainText('AI usage unavailable')
  await expect(usage).not.toContainText('3/15')
  expect(calls.writes).toHaveLength(0)
})

test('legacy usage expires at personal reset and refreshes without repeating an old window',async({page})=>{
  const old=liveStatus({server_time:'2026-12-22T18:59:45Z',used:15,budget:undefined})
  const calls=await fixture(page,{clockTime:'2026-12-22T18:59:45Z',status:old})
  const usage=await legacyUsage(page)
  await expect(usage).toContainText('15/15')
  await page.clock.pauseAt(new Date('2026-12-22T18:59:55Z'))
  calls.setUsage(liveStatus({server_time:'2026-12-22T18:59:59.500Z',used:15,budget:undefined}))
  await advanceTo(page,personalMidnight)
  await expect(usage).toContainText('AI usage unavailable')
  await expect(usage).not.toContainText('15/15')
  await page.clock.runFor(4000)
  await expect.poll(()=>calls.usageReads).toBe(2)
  await expect(usage).toContainText('AI usage unavailable')
  await page.clock.runFor(8000)
  expect(calls.usageReads).toBe(2)
  expect(calls.writes).toHaveLength(0)
})
