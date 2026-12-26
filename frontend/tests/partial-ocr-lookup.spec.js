import {test,expect} from '@playwright/test'

const course='11111111-1111-4111-8111-111111111111',thread='22222222-2222-4222-8222-222222222222',otherThread='33333333-3333-4333-8333-333333333333'
const doc='44444444-4444-4444-8444-444444444444',ready='55555555-5555-4555-8555-555555555555',legacy='66666666-6666-4666-8666-666666666666',other='77777777-7777-4777-8777-777777777777',processing='88888888-8888-4888-8888-888888888888'
const owner='d1111111-1111-4111-8111-111111111111',secondOwner='d2222222-2222-4222-8222-222222222222'
const receipt='a'.repeat(64),nextReceipt='b'.repeat(64),hash='c'.repeat(64),coverage={page_count:3,missing_pages:[2]}
const question='What is the course objective?',quote='Course objective: Learn to make maps of 😀 estuaries.'
// Actual #144 Python selector with a preceding `😀\n` yields 2..54,
// whereas UTF-16 would use 3..56. The client must relay proof unchanged.
const proof={chunk_index:0,locator:'page:1,row:1',page:1,quote_start:2,quote_end:54,quote,quote_sha256:hash}
const secondQuote='A literal <script> line, not markup.'
const secondProof={chunk_index:1,locator:'page:3',page:3,quote_start:0,quote_end:[...secondQuote].length,quote:secondQuote,quote_sha256:'d'.repeat(64)}
const routePath='/app/courses/'+course+'/chats/'+thread
const searchPath=(id=doc)=>'/api/v2/courses/'+course+'/documents/'+id+'/partial-search'
const citationPath=(id=doc)=>'/api/v2/courses/'+course+'/documents/'+id+'/partial-citation'
const uuid=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i
const partialRow=(id=doc,r=receipt,title='Partial.pdf')=>({id,title,status:'failed',version:1,is_syllabus:true,partial_ocr:{...coverage,...(r===undefined?{}:{receipt:r})}})
const readyRow={id:ready,title:'Ready sibling.pdf',status:'ready',version:1,is_syllabus:true}
const hold=()=>{let release;const promise=new Promise(resolve=>{release=resolve});return {promise,release}}
const replyMeta=(id,r,locale,status='partial_excerpt')=>({id,receipt:r,...coverage,locale,status,mode:'local_only',source_kind:'partial_pdf_ocr',complete:false,saved:false})
function lookup(page){return page.locator('.sc-partial-lookup')}
function row(page,title='Partial.pdf'){return page.locator('#documents > .sc-work-list > li').filter({has:page.getByText(title,{exact:true})})}
const launchNames={en:'Search recovered PDF pages',ru:'Поиск по восстановленным страницам PDF',kk:'Қалпына келтірілген PDF беттерінен іздеу'}
const searchNames={en:'Find local excerpts',ru:'Найти локальные фрагменты',kk:'Жергілікті үзінділерді табу'}
const titleNames={en:'Recovered PDF pages · local lookup',ru:'Восстановленные страницы PDF · локальный поиск',kk:'Қалпына келтірілген PDF беттері · жергілікті іздеу'}
const inputs=page=>lookup(page).locator('textarea')
const shots=process.env.SMARTCAMPUS_PARTIAL_CAPTURE_DIR
async function capture(page,name){if(shots)await page.screenshot({path:shots+'/'+name+'.png'})}
async function openMaterials(page,locale='en'){
 const pane=page.locator('#work-documents')
 if(!await pane.isVisible()){
   const button=page.getByRole('button',{name:{en:'Materials',ru:'Материалы',kk:'Материалдар'}[locale],exact:true})
   await expect(button).toBeVisible();await button.click()
 }
 await expect(pane).toBeVisible()
}
async function openLookup(page,{locale='en',title='Partial.pdf'}={}){
 await openMaterials(page,locale)
 const launch=row(page,title).getByRole('button',{name:launchNames[locale],exact:true})
 await expect(launch).toBeVisible();await launch.click()
 await expect(lookup(page)).toBeVisible()
 await expect(lookup(page).getByRole('heading',{name:titleNames[locale],exact:true})).toBeFocused()
}
async function submit(page,text=question,locale='en'){
 await inputs(page).fill(text)
 await lookup(page).getByRole('button',{name:searchNames[locale],exact:true}).click()
}
async function selectLocale(page,locale){await page.locator('header select').selectOption(locale)}
async function nav(page,url){await page.evaluate(url=>{history.pushState({},'',url);window.dispatchEvent(new PopStateEvent('popstate'))},url)}
async function fixture(page,{locale='en',documents=[partialRow(),readyRow],searchResponse,citationResponse,searchHold,citeHold,ownerId=owner}={}){
 let docs=documents,searchFn=searchResponse,citeFn=citationResponse,searchWait=searchHold,citeWait=citeHold,denied=false
 const calls=[],unexpected=[]
 await page.addInitScript(({locale,ownerId})=>{
   localStorage.setItem('sc-v2-locale',locale)
   localStorage.setItem('sb-127-auth-token',JSON.stringify({access_token:'partial-fixture',refresh_token:'partial-refresh',token_type:'bearer',expires_at:Math.floor(Date.now()/1000)+3600,user:{id:ownerId}}))
 },{locale,ownerId})
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort('blockedbyclient'))
 await page.route('**/auth/v1/token?**',route=>route.fulfill({json:{access_token:'partial-second',refresh_token:'partial-second-refresh',token_type:'bearer',expires_at:Math.floor(Date.now()/1000)+3600,expires_in:3600,user:{id:secondOwner}}}))
 await page.route('**/auth/v1/logout**',route=>route.fulfill({status:204}))
 await page.route('**/api/v2/**',async route=>{
   const req=route.request(),url=new URL(req.url()),path=url.pathname,method=req.method(),get=method==='GET',key=req.headers()['idempotency-key']
   const body=get?undefined:req.postDataJSON();calls.push({path,method,body,key,query:url.search,bearer:req.headers().authorization})
   const reply=data=>route.fulfill({json:{request_id:'synthetic-partial',data}})
   const error=(status,code)=>route.fulfill({status,json:{request_id:'synthetic-partial',error:{code}}})
   if(path.endsWith('/session')) return denied?error(401,'signed_out'):reply({verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'base-v1',notice_version:'base-v1',consent_state:'accepted'})
   if(path==='/api/v2/courses/'+course)return reply({id:course,name:'Recovered pages synthetic course'})
   if(path.endsWith('/documents'))return reply({items:docs,next_cursor:null})
   if(path.endsWith('/threads')&&get)return reply({items:[{id:thread,course_id:course,title:'Local saved chat'},{id:otherThread,course_id:course,title:'Second saved chat'}],next_cursor:null})
   if(path.endsWith('/messages')&&get)return reply({items:[],next_cursor:null})
   if(path.endsWith('/turns')&&get)return reply({enabled:true,items:[]})
   if(path.endsWith('/assistant/status')&&get)return reply({available:true,notice_version:'assistant-v1',used:2,daily_limit:15,
     resets_at:'2026-12-26T00:00:00Z',server_time:'2026-12-25T19:00:00Z',consent:{accepted:true,notice_version:'assistant-v1'},
     recipients:[{provider:'cloudflare',operator:'Cloudflare',model:'@cf/zai-org/glm-4.7-flash',privacy_summary:'Synthetic read-only UI status.'}]})
   if(path.endsWith('/usage')&&get)return reply({used:2,daily_limit:15,server_time:'2026-12-25T19:00:00Z',resets_at:'2026-12-26T00:00:00Z'})
   if(path.endsWith('/candidates')&&get)return reply({items:[],next_cursor:null})
   if(path.endsWith('/partial-source')&&get){const id=path.split('/')[4];return reply({id,...coverage,items:[{locator:'page:1',excerpt:'Legacy recovered page, no search receipt.'}],next_offset:null})}
   const search=path.endsWith('/partial-search'),cite=path.endsWith('/partial-citation')
   if(search||cite){
     expect(method).toBe('POST');expect(url.search).toBe('');expect(key).toMatch(uuid)
     const id=path.split('/')[6]
     expect(Object.keys(body).sort()).toEqual((search?['locale','question','receipt']:['chunk_index','locale','question','quote_end','quote_sha256','quote_start','receipt']).sort())
     const waiting=search?searchWait:citeWait
     if(waiting){if(search)searchWait=null;else citeWait=null;await waiting.promise}
     const fn=search?searchFn:citeFn
     const base=replyMeta(id,body.receipt,body.locale)
     const result=fn?fn({id,body,base}):search?{data:{...base,citations:[proof,secondProof]}}:{data:{...base,citation:proof,excerpt:quote}}
     if(result.status===401||result.status===403)denied=true
     try{return result.status?await error(result.status,result.code):await reply(result.data)}catch(e){if(!waiting)throw e;return}
   }
   if(!get||path.endsWith('/source')){unexpected.push({path,method});return error(409,'unexpected_fixture_call')}
   return reply({items:[],next_cursor:null})
 })
 await page.goto(routePath)
 await expect(page.getByRole('heading',{name:'Recovered pages synthetic course'})).toBeVisible()
 await openMaterials(page,locale)
 await expect(row(page,documents[0].title)).toBeVisible()
 return {calls,unexpected,setDocs:value=>{docs=value},setSearch:fn=>{searchFn=fn},setCitation:fn=>{citeFn=fn},setSearchHold:value=>{searchWait=value},setCiteHold:value=>{citeWait=value},
   searches:()=>calls.filter(x=>x.path.endsWith('/partial-search')),citations:()=>calls.filter(x=>x.path.endsWith('/partial-citation'))}
}
function onlyLookupWrites(f){
 expect(f.unexpected).toEqual([])
 const writes=f.calls.filter(x=>x.method!=='GET')
 expect(writes.every(x=>x.path.endsWith('/partial-search')||x.path.endsWith('/partial-citation'))).toBe(true)
 expect(new Set(writes.map(x=>x.key)).size).toBe(writes.length)
 expect(writes.every(x=>x.key&&uuid.test(x.key)&&x.query==='')).toBe(true)
}

test('explicit failed PDF local lookup, emoji proof frozen across UI-language and composer changes, escaped text',async({page})=>{
 await page.setViewportSize({width:1440,height:920})
 const f=await fixture(page,{locale:'ru'})
 await expect(row(page).getByText('Распознано частично',{exact:true})).toBeVisible()
 await expect.poll(()=>f.calls.filter(x=>x.path.endsWith('/messages')).length).toBeGreaterThan(0)
 const ordinaryReads=()=>f.calls.filter(x=>x.method==='GET'&&(x.path.endsWith('/messages')||x.path.endsWith('/source')||x.path.endsWith('/usage')))
 const beforeReads=ordinaryReads().length
 expect(f.searches()).toHaveLength(0)
 await openLookup(page,{locale:'ru'})
 await expect(lookup(page)).toContainText('Отсутствуют: 2')
 await submit(page,question,'ru')
 await expect(lookup(page).locator('blockquote').first()).toHaveText(quote)
 await expect(lookup(page).getByText(secondQuote,{exact:true})).toBeVisible()
 await expect(lookup(page).locator('script,img,iframe')).toHaveCount(0)
 expect(f.searches()[0].body).toEqual({receipt,question,locale:'ru'})
 expect(f.calls.filter(x=>x.path.endsWith('/partial-source'))).toHaveLength(0)
 await page.locator('.sc-partial-turn').first().scrollIntoViewIfNeeded()
 await capture(page,'partial-ru-desktop')
 await selectLocale(page,'kk')
 await inputs(page).fill('A different unsent composer value')
 await lookup(page).getByRole('button',{name:'Үзіндіні қайта тексеру · page:1,row:1',exact:true}).click()
 await expect(lookup(page).locator('.sc-partial-evidence blockquote')).toHaveText(quote)
 await expect(lookup(page).locator('.sc-partial-evidence')).toContainText(question)
 expect(f.citations()[0].body).toEqual({receipt,question,locale:'ru',chunk_index:0,quote_start:2,quote_end:54,quote_sha256:hash})
 await expect(inputs(page)).toHaveValue('A different unsent composer value')
 await expect(lookup(page).locator('.sc-partial-evidence')).toContainText('Жетіспейтін беттер: 2')
 await capture(page,'partial-citation-kk-desktop')
 await page.setViewportSize({width:320,height:740})
 await lookup(page).locator('.sc-partial-evidence').scrollIntoViewIfNeeded()
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
 await capture(page,'partial-citation-kk-mobile')
 await page.setViewportSize({width:1440,height:920})
 const stored=await page.evaluate(()=>JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)]))
 for(const secret of [question,quote,receipt,hash,'A different unsent composer value'])expect(stored).not.toContain(secret)
 onlyLookupWrites(f)
 await inputs(page).focus();await page.keyboard.press('Escape')
 await expect(lookup(page)).toHaveCount(0)
 await expect(row(page).getByRole('button',{name:launchNames.kk,exact:true})).toBeFocused()
 await openLookup(page,{locale:'kk'});await expect(inputs(page)).toHaveValue('');await expect(lookup(page).getByText(quote,{exact:true})).toHaveCount(0)
 expect(f.searches()).toHaveLength(1);expect(f.citations()).toHaveLength(1)
 expect(ordinaryReads()).toHaveLength(beforeReads)
})

for(const [locale,width] of [['en',390],['kk',320]])test('mobile '+locale+' missing-page disclosure, no-match/limited and Unicode bounds',async({page})=>{
 await page.setViewportSize({width,height:844})
 const f=await fixture(page,{locale,searchResponse:({base})=>({data:{...base,status:'no_matching_excerpt',citations:[]}})})
 await openLookup(page,{locale})
 await capture(page,'partial-entry-'+locale+'-'+width)
 await inputs(page).fill('😀'.repeat(181));await expect(lookup(page).getByRole('button',{name:searchNames[locale],exact:true})).toBeDisabled()
 await submit(page,'😀'.repeat(180),locale)
 await expect(lookup(page).locator('.sc-partial-turn').last().getByRole('status')).toContainText(locale==='en'?'Missing pages were not searched':'Жетіспейтін беттер ізделмеді')
 expect([...f.searches()[0].body.question]).toHaveLength(180)
 f.setSearch(({base})=>({data:{...base,status:'search_limited',citations:[]}}))
 await submit(page,question,locale)
 await expect(lookup(page).locator('.sc-partial-turn').last().getByRole('status')).toContainText(locale==='en'?'could not complete safely':'қауіпсіз аяқтау мүмкін болмады')
 await expect(lookup(page).locator('blockquote')).toHaveCount(0)
 expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
 await lookup(page).locator('.sc-partial-turn').last().scrollIntoViewIfNeeded()
 await capture(page,'partial-'+locale+'-'+width)
 onlyLookupWrites(f)
})

for(const [locale,width,count,missing,caption,help,action,mark,tip] of [
  ['en',1440,'Pages with recovered text: 2/3','Unreadable PDF pages: 2','search them locally','Need information from a missing page?','Add missing pages as material','This is a syllabus','For a file part'],
  ['ru',375,'Страниц с распознанным текстом: 2/3','Нераспознанные страницы PDF: 2','локальным поиском','Нужна информация с нераспознанной страницы?','Добавить недостающие страницы как материал','Это силлабус','Для части файла'],
  ['kk',320,'Мәтіні танылған беттер: 2/3','Танылмаған PDF беттері: 2','жергілікті іздеумен','Танылмаған беттен ақпарат қажет пе?','Жетіспейтін беттерді материал ретінде қосу','Бұл силлабус','Файлдың бөлігі үшін'],
])test('partial recovery guidance '+locale+' keeps source and adds optional material without a write',async({page})=>{
  await page.setViewportSize({width,height:900})
  const old={...partialRow(legacy,undefined,'Legacy.pdf'),partial_ocr:coverage}
  const f=await fixture(page,{locale,documents:[partialRow(),old]})
  await expect(row(page).getByText(count,{exact:true})).toBeVisible()
  await expect(row(page).getByText(missing,{exact:true})).toBeVisible()
  await expect(row(page)).toContainText(caption)
  await expect(row(page).getByRole('button',{name:launchNames[locale]})).toBeVisible()
  await expect(row(page,'Legacy.pdf').getByText(count,{exact:true})).toBeVisible()
  await expect(row(page,'Legacy.pdf').getByRole('button',{name:launchNames[locale]})).toHaveCount(0)
  await expect(row(page,'Legacy.pdf')).not.toContainText(caption)
  const details=row(page).locator('.sc-partial-recovery')
  await expect(details.locator('summary')).toHaveText(help)
  await details.locator('summary').focus()
  await page.keyboard.press('Enter')
  await expect(details).toHaveAttribute('open','')
  const add=details.getByRole('button',{name:action,exact:true})
  await expect(add).toBeVisible()
  await capture(page,'recovery-partial-'+locale+'-'+width)
  // Opening optional help or the material picker must not cause a lookup,
  // ordinary answer, file reservation, declaration, or other mutation.
  expect(f.calls.filter(c=>c.path.endsWith('/partial-source'))).toHaveLength(0)
  const before=f.calls.filter(c=>c.method!=='GET').length
  await add.focus();await page.keyboard.press('Enter')
  const picker=page.locator('#documents [data-document-picker]')
  await expect(picker).toBeFocused()
  const [chooser]=await Promise.all([page.waitForEvent('filechooser'),picker.press('Enter')])
  await chooser.setFiles({name:'Recovered-syllabus.pdf',mimeType:'application/pdf',buffer:Buffer.from('%PDF-1.7 synthetic')})
  await expect(page.getByRole('checkbox',{name:mark,exact:true})).not.toBeChecked()
  await expect(page.locator('#documents .sc-upload')).toContainText(tip)
  await expect(row(page)).toContainText(count)
  expect(f.calls.filter(c=>c.method!=='GET')).toHaveLength(before)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  await capture(page,'recovery-partial-material-'+locale+'-'+width)
  onlyLookupWrites(f)
})
test('legacy, malformed and ready receipt cannot launch; old read-only viewer remains available',async({page})=>{
 const f=await fixture(page,{documents:[partialRow(),partialRow(legacy,undefined,'Legacy.pdf'),partialRow(other,'A'.repeat(64),'Malformed.pdf'),{...readyRow,partial_ocr:{...coverage,receipt}}].map(x=>x.id===legacy?{...x,partial_ocr:coverage}:x)})
 for(const title of ['Legacy.pdf','Malformed.pdf','Ready sibling.pdf'])await expect(row(page,title).getByRole('button',{name:launchNames.en,exact:true})).toHaveCount(0)
 await row(page,'Legacy.pdf').getByText('View recovered excerpts',{exact:true}).click()
 await expect(row(page,'Legacy.pdf').getByText('Legacy recovered page, no search receipt.',{exact:true})).toBeVisible()
 expect(f.calls.filter(x=>x.path.endsWith('/partial-source'))).toHaveLength(1)
 expect(f.searches()).toHaveLength(0);onlyLookupWrites(f)
})

test('same-header changed receipt invalidates held search, reupload does not select ready sibling or old receipt',async({page})=>{
 const delayed=hold(),f=await fixture(page,{documents:[partialRow(),readyRow,{id:processing,title:'Pending.pdf',status:'processing',version:1}],searchHold:delayed})
 await openLookup(page);await submit(page)
 await expect.poll(()=>f.searches().length).toBe(1)
 f.setDocs([partialRow(doc,nextReceipt),readyRow,partialRow(other,'e'.repeat(64),'Reuploaded.pdf')])
 try{await expect(lookup(page)).toHaveCount(0,{timeout:10000})}finally{delayed.release()}
 await expect(row(page,'Reuploaded.pdf').getByRole('button',{name:launchNames.en})).toBeVisible()
 await expect(lookup(page)).toHaveCount(0)
 await openLookup(page);await expect(inputs(page)).toHaveValue('');await submit(page,question)
 await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 expect(f.searches().map(x=>x.body.receipt)).toEqual([receipt,nextReceipt])
 await openLookup(page,{title:'Reuploaded.pdf'});await expect(inputs(page)).toHaveValue('')
 await expect(lookup(page).getByText(quote,{exact:true})).toHaveCount(0);await submit(page,question)
 await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 expect(f.searches().map(x=>x.path)).toEqual([searchPath(),searchPath(),searchPath(other)])
 expect(f.searches()[2].body.receipt).toBe('e'.repeat(64));onlyLookupWrites(f)
})

test('same-course thread, Back/Forward, pane change and persisted restore clear temporary material; held citation ignored',async({page})=>{
 const delayed=hold(),f=await fixture(page,{citeHold:delayed})
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 await lookup(page).getByRole('button',{name:'Verify excerpt again · page:1,row:1'}).click()
 await expect.poll(()=>f.citations().length).toBe(1)
 try{await nav(page,'/app/courses/'+course+'/chats/'+otherThread);await expect(lookup(page)).toHaveCount(0)}finally{delayed.release()}
 await openLookup(page);await expect(inputs(page)).toHaveValue('');await expect(lookup(page).getByText(quote,{exact:true})).toHaveCount(0)
 await inputs(page).fill('Private synthetic unsent draft')
 await page.goBack();await expect(lookup(page)).toHaveCount(0)
 await openLookup(page);await expect(inputs(page)).toHaveValue('')
 await page.goForward();await expect(lookup(page)).toHaveCount(0)
 await openLookup(page);await inputs(page).fill('Unsent before pane')
 await page.getByRole('button',{name:'Chat',exact:true}).click();await expect(lookup(page)).toHaveCount(0)
 await openMaterials(page);await openLookup(page);await expect(inputs(page)).toHaveValue('')
 await inputs(page).fill('BFCache temporary draft')
 await page.evaluate(()=>window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true})))
 await expect(lookup(page)).toHaveCount(0);await openLookup(page);await expect(inputs(page)).toHaveValue('')
 await page.reload();await expect(lookup(page)).toHaveCount(0)
 expect(f.searches()).toHaveLength(1);expect(f.citations()).toHaveLength(1);onlyLookupWrites(f)
})

for(const [status,code,fragment,blocked] of [
 [404,'resource_missing','source is no longer available',true],
 [409,'partial_source_changed','version changed',true],
 [409,'text_incomplete','content could not be verified',true],
 [429,'chat_rate_limit','not an AI quota',false],
 [503,'storage_unavailable','could not be verified now',false],
 [422,'invalid_request','lookup request is invalid',false],
])test('error '+status+' '+code+' stays local and does not replay/fallback',async({page})=>{
 const f=await fixture(page,{searchResponse:()=>({status,code})})
 await openLookup(page);await submit(page)
 await expect(lookup(page).getByRole('alert')).toContainText(fragment)
 await expect(lookup(page)).toContainText('Missing page(s): 2')
 await expect(lookup(page).locator('blockquote')).toHaveCount(0)
 if(blocked){await expect(inputs(page)).toHaveCount(0);await expect(lookup(page).getByRole('button',{name:'Refresh Course materials'})).toBeVisible()
   if(status===404){f.setDocs([readyRow]);await lookup(page).getByRole('button',{name:'Refresh Course materials'}).click();await expect(lookup(page)).toHaveCount(0);await expect(row(page)).toHaveCount(0);await expect(row(page,'Ready sibling.pdf')).toBeVisible()}}
 else await expect(inputs(page)).toBeEditable()
 expect(f.searches()).toHaveLength(1);expect(f.citations()).toHaveLength(0);onlyLookupWrites(f)
})

test('malformed response and forged citation invalidate transcript; exact stale list stays blocked',async({page})=>{
 const f=await fixture(page)
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 f.setCitation(({base})=>({data:{...base,citation:{...proof,quote_end:proof.quote_end+1},excerpt:quote}}))
 await lookup(page).getByRole('button',{name:'Verify excerpt again · page:1,row:1'}).click()
 await expect(lookup(page).getByRole('alert')).toContainText('proof did not match')
 await expect(lookup(page).locator('blockquote')).toHaveCount(0)
 await lookup(page).getByRole('button',{name:'Refresh Course materials'}).click();await expect(lookup(page)).toHaveCount(0)
 await expect(row(page).getByRole('button',{name:launchNames.en,exact:true})).toHaveCount(0)
 await expect(row(page).getByRole('button',{name:'Refresh Course materials'})).toBeVisible()
 expect(f.searches()).toHaveLength(1);expect(f.citations()).toHaveLength(1);onlyLookupWrites(f)
})

test('forged/unavailable citation 409 clears all prior temporary lines; no ordinary source',async({page})=>{
 const f=await fixture(page,{citationResponse:()=>({status:409,code:'partial_citation_unavailable'})})
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 await lookup(page).getByRole('button',{name:'Verify excerpt again · page:1,row:1'}).click()
 await expect(lookup(page).getByRole('alert')).toContainText('exact excerpt proof is no longer available')
 await expect(lookup(page).locator('blockquote')).toHaveCount(0);onlyLookupWrites(f)
 // #145 selector can change its result for the same current receipt; a
 // fresh authoritative inventory then permits a *new explicit* lookup.
 await lookup(page).getByRole('button',{name:'Refresh Course materials'}).click()
 await expect(lookup(page)).toHaveCount(0)
 await expect(row(page).getByRole('button',{name:launchNames.en,exact:true})).toBeVisible()
 expect(f.searches()).toHaveLength(1);expect(f.citations()).toHaveLength(1)
 await openLookup(page);await expect(inputs(page)).toHaveValue('')
 await expect(lookup(page).getByText(quote,{exact:true})).toHaveCount(0)
 await submit(page,'Fresh explicit question after version revalidation')
 await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 expect(f.searches()).toHaveLength(2);expect(f.citations()).toHaveLength(1)
 expect(f.searches().map(x=>x.body.receipt)).toEqual([receipt,receipt]);onlyLookupWrites(f)
})

for(const status of [401,403])test('access '+status+' clears prior content and all partial actions',async({page})=>{
 const f=await fixture(page)
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 f.setSearch(()=>({status,code:status===401?'signed_out':'consent_required'}))
 await submit(page,'Another synthetic question')
 await expect(lookup(page)).toHaveCount(0)
 await expect(page.getByText(quote,{exact:true})).toHaveCount(0)
 expect(f.searches()).toHaveLength(2);onlyLookupWrites(f)
})

test('verified identity replacement and logout clear temporary transcript and do not replay a lookup',async({page})=>{
 const f=await fixture(page)
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 await inputs(page).fill('old account draft');await page.evaluate(async()=>{
   const {authClient}=await import('/src/features/auth/client.js');const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx');
   const {error}=await authClient(authConfig).auth.signInWithIdToken({provider:'google',token:'synthetic-not-real'});if(error)throw error
 })
 await expect(lookup(page)).toHaveCount(0)
 await expect.poll(()=>f.calls.some(x=>x.path.endsWith('/session')&&x.bearer==='Bearer partial-second')).toBe(true)
 await openMaterials(page);await openLookup(page);await expect(inputs(page)).toHaveValue('');await expect(page.getByText(quote,{exact:true})).toHaveCount(0)
 await page.evaluate(async()=>{const {authClient}=await import('/src/features/auth/client.js');const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx');await authClient(authConfig).auth.signOut({scope:'local'})})
 await expect(lookup(page)).toHaveCount(0);await expect(page.getByText(quote,{exact:true})).toHaveCount(0)
 expect(f.searches()).toHaveLength(1);onlyLookupWrites(f)
})


test('foreign or malformed search success clears previous transcript without displaying fake evidence',async({page})=>{
 const f=await fixture(page)
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 f.setSearch(({base})=>({data:{...base,id:ready,complete:true,saved:true,citations:[proof]}}))
 await submit(page,'Another synthetic question')
 await expect(lookup(page).getByRole('alert')).toContainText('proof did not match')
 await expect(lookup(page).locator('blockquote')).toHaveCount(0);await expect(inputs(page)).toHaveCount(0)
 expect(f.searches()).toHaveLength(2);expect(f.citations()).toHaveLength(0);onlyLookupWrites(f)
})

test('new same-name document in inventory clears old selection without changing its valid receipt',async({page})=>{
 const f=await fixture(page,{documents:[partialRow(),readyRow,{id:processing,title:'Pending.pdf',status:'processing',version:1}]})
 await openLookup(page);await submit(page);await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 f.setDocs([partialRow(),partialRow(other,nextReceipt,'Partial.pdf'),readyRow])
 await expect(lookup(page)).toHaveCount(0,{timeout:10000})
 const sameName=row(page,'Partial.pdf');await expect(sameName).toHaveCount(2)
 await sameName.nth(1).getByRole('button',{name:launchNames.en,exact:true}).click()
 await expect(lookup(page)).toHaveCount(1);await expect(inputs(page)).toHaveValue('');await submit(page,question)
 await expect(lookup(page).getByText(quote,{exact:true})).toBeVisible()
 expect(f.searches().map(x=>x.path)).toEqual([searchPath(),searchPath(other)])
 expect(f.searches().map(x=>x.body.receipt)).toEqual([receipt,nextReceipt]);onlyLookupWrites(f)
})
