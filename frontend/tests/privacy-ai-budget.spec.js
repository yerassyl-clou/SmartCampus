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

async function fixture(page,{locale='en',role='student',status=liveStatus(),allowLocal=false,expectWorkspace=true}={}) {
  let history=[],reads=0,override=status,hold=null
  const writes=[]
  await page.addInitScript(locale=>{
    localStorage.setItem('sb-127-auth-token',JSON.stringify({access_token:'budget-fixture',refresh_token:'budget-refresh',token_type:'bearer',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'d3333333-3333-4333-8333-333333333333'}}))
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
    if (path.endsWith('/usage')) return reply({used:status?.used??0,daily_limit:15,resets_at:status?.resets_at??liveStatus().resets_at,server_time:status?.server_time??liveStatus().server_time})
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Budget fixture'})
    return reply({items:[],next_cursor:null})
  })
  await page.goto(`/app/courses/${course}/chats/${thread}`)
  if(expectWorkspace) {
    await expect(page.getByRole('heading',{name:'Budget fixture'})).toBeVisible()
    await expect(page.getByRole('textbox')).toBeVisible()
    await expect.poll(()=>reads).toBeGreaterThan(0)
  }
  return {writes,get reads(){return reads},setStatus(next){override=next},holdStatus(){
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
