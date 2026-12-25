import {test,expect} from '@playwright/test'
import {readFileSync} from 'node:fs'
import path from 'node:path'
import {randomUUID} from 'node:crypto'
import {fileURLToPath} from 'node:url'
const course='11111111-1111-4111-8111-111111111111',thread='22222222-2222-4222-8222-222222222222',doc='33333333-3333-4333-8333-333333333333'
const user='d6666666-6666-4666-8666-666666666666'
const scope='sc-chat-local-mode-v1:'+JSON.stringify([user,course,thread])
const question='What is the grade breakdown?'
const proof='fixture.'+'x'.repeat(43)
const noticeText={
 en:'This is an exact synthetic versioned recipient disclosure. Only the reviewed public fixture is eligible; no live processing.',
 ru:'Точное синтетическое уведомление о получателе. Допустим только проверенный открытый пример; реальной обработки нет.',
 kk:'Алушы туралы дәл синтетикалық хабарлама. Тек тексерілген ашық мысалға рұқсат; нақты өңдеу жоқ.',
}
const root=fileURLToPath(new URL('..',import.meta.url)),transportPath=path.join(root,'src/features/auth/verifiedWorkspace.js')
const original=readFileSync(transportPath,'utf8'),hostCondition="body?.include_recent_context!==true &&\n        globalThis.location?.origin==='https://smartcampus.live'"
if(original.split(hostCondition).length!==2)throw Error('Fixture must replace exactly one canonical Gemini region fence')
const transport=original.replace(hostCondition,"body?.include_recent_context!==true &&\n        globalThis.location?.origin===location.origin")
  .replace(/from '([.][^']+)'/g,(_,relative)=>'from '+JSON.stringify('/'+path.relative(root,path.resolve(path.dirname(transportPath),relative))))
const sheet=page=>page.locator('dialog.sc-v3-sheet')
const localRadio=page=>sheet(page).getByRole('radio',{name:'Local search only'})
const externalRadio=page=>sheet(page).getByRole('radio',{name:'External AI when permitted'})
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
async function fixture(page,{cf=false,ready=true,accepted=true}={}){
 page.on('pageerror',err=>console.log('BROWSER ERROR',err.message));page.on('console',m=>{if(m.type()==='error')console.log('BROWSER CONSOLE',m.text())})
 const calls=[],history=[],receipts=new Map(),state={cf,ready,accepted,revision:3,read:null,region:null}
 const notice=()=>({notice:'workspace-gemini-free-v1',ready:state.ready,accepted:state.accepted,revision:state.revision,text:noticeText})
 const cfState=()=>({available:state.cf,notice_version:'assistant-v1',used:state.cf?0:null,daily_limit:15,follow_up_references:state.cf,
    server_time:new Date().toISOString(),resets_at:new Date(Date.now()+3600000).toISOString(),
    consent:{accepted:state.cf,has_unrevoked:state.cf,notice_version:state.cf?'assistant-v1':null,include_recent_context:false,include_tasks:false},
    recipients:state.cf?[{provider:'cloudflare',operator:'Cloudflare',model:'@cf/zai-org/glm-4.7-flash',privacy_summary:'Exact Cloudflare fixture disclosure.'}]:[]})
 const rows=items=>({items,next_cursor:null})
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort())
 await page.route('**/tests/gemini-readiness-transport.js*',route=>route.fulfill({contentType:'text/javascript',body:transport}))
 await page.route('**/api/gemini-region',async route=>{
   const req=route.request()
   calls.push({path:'/region',method:req.method(),body:req.postDataJSON()})
   if(state.region)await state.region.promise
   await route.fulfill({json:{proof}})
 })
 await page.route('**/api/v2/**',async route=>{
   const req=route.request(),endpoint=new URL(req.url()).pathname.slice(7),method=req.method(),get=method==='GET'
   const body=req.postData()?req.postDataJSON():undefined,key=req.headers()['idempotency-key'],region=req.headers()['x-smartcampus-gemini-region']
   calls.push({path:endpoint,method,body,key,region})
   const reply=(data,status=200)=>route.fulfill({status,json:{request_id:'synthetic-local',data}})
   const error=()=>route.fulfill({status:503,json:{request_id:'synthetic-local',error:{code:'unavailable'}}})
   if(endpoint==='/session')return reply({verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',current_notice_version:'base-v1',notice_version:'base-v1'})
   if(endpoint==='/courses/'+course)return reply({id:course,name:'Gemini independent readiness QA'})
   if(endpoint.endsWith('/documents'))return reply(rows([{id:doc,title:'Reviewed public syllabus',status:'ready',version:1,is_syllabus:true}]))
   if(endpoint.endsWith('/threads'))return reply(rows([{id:thread,course_id:course,title:'Restored local chat'}]))
   if(endpoint==='/assistant/status')return reply(cfState())
   if(endpoint==='/assistant/gemini-consent'){
     if(get){
       const snapshot=notice(),mode=state.read
       if(mode?.hold)await mode.hold.promise
       if(mode?.fail)return error()
       if(mode?.denied)return route.fulfill({status:mode.denied,json:{request_id:'synthetic-local',error:{code:'denied'}}})
       return reply(mode?.malformed?{...snapshot,revision:-1,text:{}}:snapshot)
     }
     expect(body).toEqual({notice:'workspace-gemini-free-v1',accepted:body.accepted,expected_revision:state.revision})
     state.accepted=body.accepted;state.revision++
     return reply(notice())
   }
   if(endpoint==='/threads/'+thread+'/messages'&&get)return reply(rows(history))
   if(endpoint==='/threads/'+thread+'/turns'){
     if(get)return reply(key?receipts.get(key):{enabled:true,items:[]})
     const local=body.local_only===true
     expect(local||state.cf||region===proof).toBe(true)
     const userId=randomUUID(),assistantId=randomUUID()
     const result={id:assistantId,role:'assistant',locale:body.locale,kind:'grounded',
       text:(local?'Synthetic local result':'Synthetic independently eligible Auto result')+' [1]',
       citations:[{document_id:doc,chunk_id:'77777777-7777-4777-8777-777777777777',page_or_section:'page:1',quote:'Synthetic reviewed grade breakdown.'}],
       ...(!local?{provider:region?'gemini':'cloudflare',model:region?'gemini-3.1-flash-lite':'@cf/zai-org/glm-4.7-flash',outcome:'grounded'}:{})}
     history.push({id:userId,role:'user',text:body.question},result)
     const receipt={turn_id:randomUUID(),state:'completed',route:local?'local':'external',error_code:null,next_action:null,question:null,locale:body.locale,
        document_id:doc,user_message_id:userId,assistant_message_id:assistantId,budget:local?'local_zero':'external_metered'}
     receipts.set(key,receipt)
     return reply(receipt)
   }
   if(get&&endpoint==='/chat/privacy/groq')return reply({configured:false,available:false,accepted:false,withdrawable:false,consent_revision:0,
      notice_version:'ordinary-groq-professional-public-help-v2',notice_sha256:'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301',recipient:'groq-professional-inference-public-help-v2',disclosure:noticeText})
   if(get&&endpoint.endsWith('/usage'))return reply({used:0,daily_limit:15,server_time:new Date().toISOString(),resets_at:new Date(Date.now()+3600000).toISOString()})
   if(get)return reply(rows([]))
   throw Error('Unexpected synthetic write '+endpoint)
 })
 const open=async()=>{await page.goto('/tests/gemini-readiness-entry.html');await expect(page.locator('#sc-chat-question')).toBeVisible().catch(err=>{console.log('fixture calls',JSON.stringify(calls));throw err})}
 await open()
 return {calls,state,open,reads:()=>calls.filter(x=>x.path==='/assistant/gemini-consent'&&x.method==='GET'),
  writes:()=>calls.filter(x=>x.path==='/assistant/gemini-consent'&&x.method==='POST'),
  proofs:()=>calls.filter(x=>x.path==='/region'),posts:()=>calls.filter(x=>x.path==='/threads/'+thread+'/turns'&&x.method==='POST')}
}
async function openMenu(page){await page.locator('.sc-v3-status').click();await expect(sheet(page)).toBeVisible()}
async function closeMenu(page){await page.keyboard.press('Escape');await expect(sheet(page)).toBeHidden();await expect(page.locator('.sc-v3-status')).toBeFocused()}
async function chooseExternal(page){await openMenu(page);await expect(externalRadio(page)).toBeEnabled();await externalRadio(page).check();await expect(externalRadio(page)).toBeChecked();await closeMenu(page)}
async function ask(page,text=question){await page.locator('#sc-chat-question').fill(text);await page.getByRole('button',{name:'Send',exact:true}).click()}
const holdText='Current Gemini eligibility could not be verified before sending.'
const localVeto=page=>page.evaluate(key=>localStorage.setItem(key,'local'),scope)
function exact(f,n=1){
 expect(f.proofs()).toHaveLength(n);expect(f.posts()).toHaveLength(n)
 const wire=f.posts().at(-1),region=f.proofs().at(-1)
 expect(wire.body).toMatchObject({question,locale:'en',local_only:false,include_recent_context:false})
 expect(wire.key).toMatch(/^[a-f0-9-]{36}$/);expect(region.body).toEqual({thread,parent:wire.key})
 expect(wire.region).toBe(proof);expect(f.calls.indexOf(region)).toBeLessThan(f.calls.indexOf(wire))
}
test('restored Gemini only: explicit Auto + typed, no provider card, fresh proof per operation and reload local',async({page})=>{
 const f=await fixture(page)
 expect(f.reads()).toEqual([])
 await openMenu(page);await expect(localRadio(page)).toBeChecked();await expect(externalRadio(page)).toBeEnabled()
 await expect(page.getByText(/Independently consented Gemini is available/)).toBeVisible()
 await expect(page.getByRole('combobox',{name:'Answer mode'}).locator('option[value="full"]')).toBeDisabled()
 await expect(sheet(page).getByText('Google Gemini Free privacy',{exact:true}).locator('..')).not.toHaveAttribute('open','')
 if(process.env.GEMINI_SCREEN_DIR)await page.screenshot({path:process.env.GEMINI_SCREEN_DIR+'/gemini-independent-ready.png'})
 await externalRadio(page).check();await closeMenu(page)
 await ask(page);await expect(page.getByText(/Synthetic independently eligible Auto result/)).toBeVisible()
 exact(f);expect(f.reads()).toHaveLength(2);expect(f.writes()).toEqual([])
 await page.reload();await expect(page.locator('#sc-chat-question')).toBeVisible()
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 expect(f.reads()).toHaveLength(2)
 expect(f.proofs()).toHaveLength(1);expect(f.posts()).toHaveLength(1)
 await openMenu(page);await expect(localRadio(page)).toBeChecked();await expect(externalRadio(page)).toBeEnabled()
 await externalRadio(page).check();await closeMenu(page)
 await ask(page);await expect.poll(()=>f.posts().length).toBe(2);exact(f,2)
 expect(f.posts()[0].key).not.toBe(f.posts()[1].key)
 expect(f.writes()).toEqual([])
})
test('all unavailable, paused accepted still independently withdrawable; ordinary local no proof',async({page})=>{
 const f=await fixture(page,{ready:false})
 await openMenu(page);await expect(page.getByText('No independent Auto recipient was verified. Local search remains available.',{exact:true})).toBeVisible()
 await expect(externalRadio(page)).toBeDisabled();await expect(localRadio(page)).toBeChecked()
 await sheet(page).getByText('Google Gemini Free privacy',{exact:true}).click()
 await expect(sheet(page).getByRole('button',{name:'Withdraw Gemini consent'})).toBeEnabled()
 await closeMenu(page);await ask(page);await expect(page.getByText(/Synthetic local result/)).toBeVisible()
 expect(f.posts()[0].body.local_only).toBe(true);expect(f.proofs()).toEqual([]);expect(f.writes()).toEqual([])
})
test('ready but unaccepted: mode choice not consent, typed stays local until separate explicit recipient consent',async({page})=>{
 const f=await fixture(page,{accepted:false})
 await openMenu(page);await expect(externalRadio(page)).toBeEnabled()
 await expect(page.getByText(/its separate consent is required/)).toBeVisible()
 await externalRadio(page).check();await closeMenu(page);await ask(page)
 await expect(page.getByText(/Synthetic local result/)).toBeVisible()
 expect(f.posts()[0].body.local_only).toBe(true);expect(f.writes()).toEqual([]);expect(f.proofs()).toEqual([])
 await openMenu(page);await sheet(page).getByText('Google Gemini Free privacy',{exact:true}).click()
 await sheet(page).getByRole('button',{name:'Allow eligible Gemini questions'}).click()
 await expect(sheet(page).getByText('Accepted',{exact:true})).toBeVisible()
 await closeMenu(page);await ask(page);await expect(page.getByText(/Synthetic independently eligible Auto result/)).toBeVisible()
 expect(f.proofs()).toHaveLength(1);expect(f.posts()).toHaveLength(2);expect(f.posts()[1].region).toBe(proof);expect(f.writes()).toHaveLength(1)
})
for(const mode of ['fail','malformed'])test('Gemini-only freshness '+mode+' is definitely unsent, no fallback/send',async({page})=>{
 const f=await fixture(page);await chooseExternal(page)
 f.state.read={[mode]:true};await ask(page)
 await expect(page.getByText(holdText,{exact:false})).toBeVisible()
 expect(f.proofs()).toEqual([]);expect(f.posts()).toEqual([]);expect(f.writes()).toEqual([])
})
test('independently CF available may continue without stale Gemini proof',async({page})=>{
 const f=await fixture(page,{cf:true});await chooseExternal(page)
 f.state.read={fail:true};await ask(page);await expect(page.getByText(/Synthetic independently eligible Auto result/)).toBeVisible()
 expect(f.posts()).toHaveLength(1);expect(f.posts()[0].body.local_only).toBe(false);expect(f.posts()[0].region).toBeUndefined();expect(f.proofs()).toEqual([])
})
for(const phase of ['read','region'])test('same-task local veto during '+phase+' cancels exact Auto before wire',async({page})=>{
 const f=await fixture(page);await chooseExternal(page)
 const hold=deferred();if(phase==='read')f.state.read={hold};else f.state.region=hold
 await ask(page)
 await expect.poll(()=>phase==='read'?f.reads().length:f.proofs().length).toBe(phase==='read'?2:1)
 await localVeto(page);hold.resolve()
 await expect(page.getByText(/No external request was sent/)).toBeVisible()
 expect(f.posts()).toEqual([]);expect(f.proofs()).toHaveLength(phase==='read'?0:1)
})
test('verified consent read authorization denial cannot initiate a CF-permitted Auto POST',async({page})=>{
 const f=await fixture(page,{cf:true});await chooseExternal(page)
 f.state.read={denied:403};await ask(page)
 await expect.poll(()=>f.reads().length).toBe(2)
 await expect(page.locator('#sc-chat-question')).toBeHidden()
 expect(f.proofs()).toEqual([]);expect(f.posts()).toEqual([])
})
test('Full retained but safely disabled when CF is lost; only explicit Auto may use independent Gemini',async({page})=>{
 await page.clock.install()
 const f=await fixture(page,{cf:true});await chooseExternal(page)
 const mode=page.getByRole('combobox',{name:'Answer mode'})
 await mode.selectOption('full');await expect(mode).toHaveValue('full')
 // Trigger only an authoritative assistant status refresh through the
 // existing #149 clock invalidation path, not a persisted-page restore.
 f.state.cf=false
 await page.clock.setSystemTime(new Date(Date.now()+600000))
 await page.evaluate(()=>window.dispatchEvent(new Event('focus')))
 await expect(mode.locator('option[value="full"]')).toBeDisabled()
 await expect(mode).toHaveValue('full')
 await page.locator('#sc-chat-question').fill(question)
 await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
 expect(f.posts()).toEqual([]);expect(f.proofs()).toEqual([])
 await mode.selectOption('auto');await expect(mode).toHaveValue('auto')
 // Explicit Auto selection alone does not consent; the separately accepted
 // Gemini status is refreshed through settings before sending this draft.
 await openMenu(page);await expect(page.getByText(/Independently consented Gemini is available/)).toBeVisible()
 await closeMenu(page);await page.getByRole('button',{name:'Send',exact:true}).click()
 await expect(page.getByText(/Synthetic independently eligible Auto result/)).toBeVisible()
 exact(f);expect(f.writes()).toEqual([])
})
for(const [locale,width,copy] of [
 ['ru',390,'Полный режим ИИ по силлабусу недоступен. Gemini с отдельным согласием'],
 ['kk',320,'Силлабусқа арналған толық ЖИ қолжетімсіз. Бөлек келісімі бар Gemini'],
])test('independent Auto readiness localized compact mobile '+locale,async({page})=>{
 await page.setViewportSize({width,height:844})
 const f=await fixture(page)
 await page.getByRole('combobox',{name:'Locale'}).selectOption(locale)
 await openMenu(page);await expect(page.getByText(copy,{exact:false})).toBeVisible()
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
 if(process.env.GEMINI_SCREEN_DIR)await page.screenshot({path:process.env.GEMINI_SCREEN_DIR+'/gemini-independent-ready-'+locale+'.png'})
 expect(f.writes()).toEqual([]);expect(f.proofs()).toEqual([]);expect(f.posts()).toEqual([])
})
