import {test,expect} from '@playwright/test'

const course='11111111-1111-4111-8111-111111111111'
const thread='22222222-2222-4222-8222-222222222222'
const doc='33333333-3333-4333-8333-333333333333'
const turn='44444444-4444-4444-8444-444444444444'
const user='55555555-5555-4555-8555-555555555555'
const assistant='66666666-6666-4666-8666-666666666666'
const chunk='77777777-7777-4777-8777-777777777777'
const question='What is the exam weight?'
const owner='d4444444-4444-4444-8444-444444444444',otherOwner='d5555555-5555-4555-8555-555555555555'
const path='/app/courses/'+course+'/chats/'+thread
const turnsPath='/api/v2/threads/'+thread+'/turns'
const citation={document_id:doc,chunk_id:chunk,page_or_section:'page:2',quote:'The exam counts for 40%.'}
const localReply={id:assistant,role:'assistant',text:'The exam counts for 40% [1].',citations:[citation],kind:'grounded',locale:'en'}
const fullUser='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
const fullAssistant='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb'
const fullReply={...localReply,id:fullAssistant,text:'Full syllabus AI fixture answer [1].',outcome:'partial',
  provider:'cloudflare',model:'@cf/zai-org/glm-4.7-flash'}
const canonical='Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.'
const canonicalRu='Кратко изложи силлабус: цель курса, распределение баллов, срок сдачи и итоговое задание.'
const canonicalKk='Осы силлабусты қысқаша сипатта: пәннің мақсаты, ұпайлардың бөлінуі, тапсыру мерзімі және қорытынды тапсырма.'
const groqQuestion='How do I withdraw Groq consent?'
const groqTemporary={status:'ordinary_groq_provisional_excerpt',locale:'en',saved:false,delivery_unconfirmed:true,
  text:'Temporary local excerpt. This is not a saved answer.',citations:[{document_id:doc,chunk_id:chunk,page_or_section:'paragraph:1',
    quote:'To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent.'}]}
const accepted={turn_id:turn,state:'generating',route:'external',error_code:null,next_action:'check_status',
  question,locale:'en',document_id:doc,user_message_id:null,assistant_message_id:null,budget:'unknown'}
const finished={...accepted,state:'completed',error_code:null,next_action:null,
  question:null,user_message_id:user,assistant_message_id:assistant}

async function fixture(page,{outcome='success',off=false,unsupported=false,first=false,consent=true,gate,
  allowFull=false,probeFailure=false,statusGate,fullOutcome,budgetFixture,documentTitle='One syllabus',multipleReady=false,documents=null,groq=false,overviewDraft=null,optIn=true,ownerId=owner}={}) {
  let created=!first, receipt, rows=[], currentConsent=consent, probeFailed=probeFailure, fullKey
  let declared=outcome!=='undeclared'
  const calls={auto:[],local:[],get:[],threads:[],external:[],consent:[],source:0,groq:[],groqReads:[],declarations:[]}
  let inventory=documents
  calls.inventoryReads=0
  calls.writes=[]
  calls.setDocuments=next=>{inventory=next}
  calls.allowProbe=()=>{probeFailed=false}
  calls.settle=(route='external')=>{
    receipt={...finished,route,budget:route==='local'?'local_zero':'external_metered'}
    rows=[...rows.filter(row=>row.id!==user && row.id!==assistant),
      {id:user,role:'user',text:calls.auto[0]?.body.question??question},localReply]
  }
  calls.removePair=()=>{
    receipt={...finished,state:'rejected',route:'none',error_code:'resource_missing',next_action:'new_question',
      document_id:null,user_message_id:null,assistant_message_id:null,budget:'external_metered'}
    rows=[]
  }
  const assistantStatus=()=>({
    ...(budgetFixture?{budget:budgetFixture()}:{}),
    available:true,notice_version:'assistant-v1',used:0,daily_limit:15,
    resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00',
    consent:{accepted:currentConsent,notice_version:currentConsent?'assistant-v1':null},
    recipients:[{provider:'cloudflare',operator:'Cloudflare',model:'@cf/zai-org/glm-4.7-flash',privacy_summary:'Synthetic fixture.'}],
  })
  await page.addInitScript(ownerId=>localStorage.setItem('sb-127-auth-token',JSON.stringify({
    access_token:'auto-test',refresh_token:'auto-refresh',token_type:'bearer',
    expires_at:Math.floor(Date.now()/1000)+3600,user:{id:ownerId},
  })),ownerId)
  if (overviewDraft) await page.addInitScript(locale=>{
    localStorage.setItem('sc-v2-locale',locale)
    Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.fixtureClipboard=text}},configurable:true})
  },overviewDraft.locale)
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort('blockedbyclient'))
  await page.route('**/api/v2/**',async route=>{
    const req=route.request()
    const url=new URL(req.url())
    const key=req.headers()['idempotency-key']
    const get=req.method()==='GET'
    if(!get)calls.writes.push({path:url.pathname,method:req.method(),key})
    const reply=(data,status=200)=>route.fulfill({status,json:{request_id:'local-fixture',data}})
    const error=(status,code)=>route.fulfill({status,json:{request_id:'local-fixture',error:{code}}})
    if (url.pathname.endsWith('/session')) return reply({verified:true,allowed_mode:'workspace',role:'student',
      current_notice_version:'base-v1',notice_version:'base-v1',consent_state:'accepted'})
    if (groq && url.pathname.endsWith('/chat/privacy/groq')) {
      return reply({configured:true,available:true,accepted:true,withdrawable:true,consent_revision:2,
        notice_version:'ordinary-groq-professional-public-help-v2',notice_sha256:'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301',
        recipient:'groq-professional-inference-public-help-v2',disclosure:{en:'Reviewed public help only.',ru:'Только открытая справка.',kk:'Тек ашық анықтама.'}})
    }
    if (groq && url.pathname.endsWith('/chat/groq-questions')) {
      expect(get).toBe(true)
      return reply({locale:'en',questions:[{id:'withdraw-groq-consent',question:groqQuestion}]})
    }
    if (groq && url.pathname.endsWith('/chat/groq-local-excerpt')) {
      expect(get).toBe(true)
      calls.groqReads.push(key)
      return reply(groqTemporary)
    }
    if (url.pathname.endsWith('/assistant/status')) {
      if (statusGate) await statusGate
      return reply(assistantStatus())
    }
    if (url.pathname.endsWith('/assistant/consent')) {
      calls.consent.push(req.postDataJSON())
      currentConsent=req.postDataJSON().accepted
      return reply(assistantStatus())
    }
    if (url.pathname.endsWith('/assistant/messages')) {
      calls.external.push([req.postDataJSON(),key])
      if (!allowFull) return error(503,'unexpected_legacy_external')
      expect(currentConsent).toBe(true)
      expect(req.postDataJSON().document_id).toBe(doc)
      expect(calls.external).toHaveLength(1)
      fullKey=key
      if (fullOutcome==='invalid') return error(503,'assistant_invalid_output')
      rows=[...rows,{id:fullUser,role:'user',text:req.postDataJSON().question},fullReply]
      return reply(fullReply)
    }
    if (url.pathname.endsWith('/assistant/local-answer') && fullOutcome==='invalid') {
      expect(get).toBe(true)
      expect(key).toBe(fullKey)
      return reply({state:'no_evidence'})
    }
    if (url.pathname.endsWith('/threads')) {
      if (get) return reply({items:created?[{id:thread,course_id:course}]:[],next_cursor:null})
      calls.threads.push(key)
      if (gate) await gate
      created=true
      return reply({id:thread,course_id:course},201)
    }
    if (url.pathname===turnsPath || url.pathname===turnsPath+'/'+turn) {
      if (get) {
        calls.get.push({path:url.pathname,key})
        if (probeFailed) return error(503,'assistant_unavailable')
        if (unsupported) return error(404,'resource_missing')
        if (url.pathname.endsWith('/'+turn) || key) {
          if (!receipt || key && key!==calls.auto[0]?.key) return error(404,'resource_missing')
          return reply(receipt,receipt.state==='generating'?202:200)
        }
        return reply({enabled:!off,items:receipt && receipt.state!=='completed'?[receipt]:[]})
      }
      calls.auto.push({body:req.postDataJSON(),key})
      expect(url.pathname).toBe(turnsPath)
      expect(off||unsupported).toBe(false)
      if (outcome==='disabled-after-probe') return error(404,'auto_turns_disabled')
      if (overviewDraft) {
        calls.settle('external')
        receipt={...receipt,locale:overviewDraft.locale}
        rows[1]=overviewDraft
        return reply(receipt)
      }
      if (outcome==='success') {calls.settle('local'); return reply(receipt)}
      if (outcome==='local-header') {
        calls.settle('local')
        rows[1]={...localReply,text:'From the course materials (local search, no external AI).\n'+localReply.text}
        return reply(receipt)
      }
      if (outcome==='partial-local') {
        calls.settle('local')
        rows[1]={...localReply,text:'Partial local answer. The remaining parts could not be verified.\n'+localReply.text}
        return reply(receipt)
      }
      if (outcome==='unseen-pair') {
        calls.settle()
        rows=[]
        return reply(receipt)
      }
      if (outcome==='legacy-source-local') {
        calls.settle('local')
        receipt={...receipt,error_code:'text_incomplete',next_action:'upload_original'}
        rows[1]={...localReply,text:localReply.text+'\n\nUpload the original again for AI answers.'}
        return reply(receipt)
      }
      if (outcome==='chat_rate_limit') return error(429,outcome)
      if (outcome.startsWith('assistant_')) {
        receipt={...accepted,question:req.postDataJSON().question,state:'needs_input',route:'none',
          error_code:outcome,next_action:'local_only',budget:'none'}
        return reply(receipt)
      }
      if (outcome==='invalid-output') {
        receipt={...accepted,question:req.postDataJSON().question,state:'rejected',
          error_code:'assistant_invalid_output',next_action:'local_only',budget:'external_metered'}
        return reply(receipt)
      }
      if (outcome==='conflicting-source') {
        receipt={...accepted,question:req.postDataJSON().question,state:'needs_input',route:'none',
          error_code:'auto_source_conflict',next_action:'choose_source',budget:'none'}
        return reply(receipt)
      }
      if (outcome==='no-evidence') {
        receipt={...accepted,question:req.postDataJSON().question,state:'needs_input',route:'none',
          error_code:'auto_no_evidence',next_action:'new_question',budget:'none'}
        return reply(receipt)
      }
      if (outcome==='choose-source' || outcome==='undeclared') {
        receipt={...accepted,question:req.postDataJSON().question,state:'needs_input',route:'none',document_id:outcome==='undeclared'?doc:null,
          error_code:outcome==='undeclared'?'text_incomplete':'auto_source_ambiguous',next_action:'choose_source',budget:'none'}
        return reply(receipt)
      }
      if (outcome==='needs-consent') {
        receipt={...accepted,state:'needs_input',route:'none',error_code:'assistant_consent_required',
          next_action:'grant_consent',budget:'none'}
        return reply(receipt)
      }
      receipt={...accepted,question:req.postDataJSON().question}
      if (outcome==='lost') return route.abort('failed')
      return reply(receipt,202)
    }
    if (url.pathname.endsWith('/messages')) {
      if (get) {
        if (key && key===calls.auto[0]?.key) throw new Error('Auto parent key used in legacy namespace')
        return reply({items:rows,next_cursor:null,...(key && key===fullKey?{acknowledged_id:fullAssistant}:{})})
      }
      if (groq && req.postDataJSON().question===groqQuestion && req.postDataJSON().local_only!==true) {
        calls.groq.push({body:req.postDataJSON(),key})
        return reply(groqTemporary)
      }
      calls.local.push({body:req.postDataJSON(),key})
      expect(req.postDataJSON().local_only).toBe(true)
      rows=[{id:user,role:'user',text:req.postDataJSON().question},localReply]
      return reply(localReply)
    }
    if (url.pathname.endsWith('/documents/'+doc+'/syllabus')) {
      expect(req.method()).toBe('PATCH')
      expect(key).toBeTruthy()
      expect(req.postDataJSON()).toEqual({syllabus:true})
      calls.declarations.push(key)
      declared=true
      return reply({id:doc,version:1,status:'ready',is_syllabus:true})
    }
    if (url.pathname.endsWith('/documents')) {
      calls.inventoryReads++
      if (inventory) return reply({items:inventory,next_cursor:null})
    }
    if (url.pathname.endsWith('/documents')) return reply({items:[{id:doc,title:documentTitle,
      status:'ready',version:1,is_syllabus:declared},...(multipleReady?[{id:'99999999-9999-4999-8999-999999999999',title:'Another syllabus',
        status:'ready',version:1,is_syllabus:true}]:[])],next_cursor:null})
    if (url.pathname.endsWith('/source')) { calls.source++; return reply(citation) }
    if (url.pathname.endsWith('/usage')) return reply({used:0,daily_limit:15,
      resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00'})
    if (url.pathname.endsWith('/courses/'+course)) return reply({id:course,name:'Auto chat fixture'})
    return reply({items:[],next_cursor:null})
  })
  await page.goto(first?'/app/courses/'+course:path)
  await expect(page.getByRole('heading',{name:'Auto chat fixture'})).toBeVisible()
  await expect(page.getByRole('textbox')).toBeVisible()
  if(optIn&&!first&&!statusGate){
    await page.locator('.sc-v3-status').click()
    const external=page.locator('.sc-ai-mode-choice input[type=radio]').nth(1)
    await expect(external).toBeEnabled()
    await external.check()
    await expect(external).toBeChecked()
    await page.keyboard.press('Escape')
  }
  return calls
}

const bubble=page=>page.locator('.sc-chat-transcript > li[data-turn-state]')
const editor=page=>page.getByRole('textbox',{name:'Question'})
const answerMode=page=>page.getByRole('combobox',{name:'Answer mode'})
async function openSyllabus(page) {
  const panel=page.locator('.sc-ai-menu-providers > details.sc-ai-menu-provider').first()
  if(!await panel.evaluate(el=>el.open)) await panel.locator(':scope > summary').click()
}
async function ask(page,text=question) {
  await editor(page).fill(text)
  await page.getByRole('button',{name:'Send',exact:true}).click()
}

for (const fixtureCase of [
  {locale:'en', width:1440, send:'Send', copy:'Copy answer', question:'What is this course about?',
    label:'AI overview · citations not verified',
    warning:'Unverified AI overview. SmartCampus could not match the citations to this syllabus. Check the original before relying on this summary.',
    topic:'Terms the AI matched to the text (not confirmed as course content): prototyping.'},
  {locale:'ru', width:375, send:'Отправить', copy:'Скопировать ответ', question:'О чём этот курс?',
    label:'Обзор ИИ · цитаты не подтверждены',
    warning:'Непроверенный обзор ИИ. SmartCampus не смог сопоставить цитаты с этим силлабусом. Сверьте обзор с оригиналом.',
    topic:'Термины, которые ИИ сопоставил с текстом (не подтверждены как содержание курса): прототипирование.'},
  {locale:'kk', width:375, send:'Жіберу', copy:'Жауапты көшіру', question:'Бұл курс не туралы?',
    label:'ЖИ шолуы · дәйексөздер расталмаған',
    warning:'Тексерілмеген ЖИ шолуы. SmartCampus дәйексөздерді осы силлабустан растай алмады. Шолуды түпнұсқамен салыстырыңыз.',
    topic:'ЖИ мәтінмен сәйкестендірген терминдер (пән мазмұны ретінде расталмаған): прототиптеу.'},
]) {
  test('Cloudflare overview warning survives receipt, reload and exact copy · '+fixtureCase.locale,async({page})=>{
    const {locale,width,send,copy,question,label,warning,topic}=fixtureCase
    const text=warning+'\n'+topic
    await page.setViewportSize({width,height:812})
    const calls=await fixture(page,{overviewDraft:{id:assistant,role:'assistant',text,locale,kind:'insufficient',
      citations:[],outcome:'missing',provider:'cloudflare',model:'@cf/zai-org/glm-4.7-flash'}})
    await page.getByRole('textbox').fill(question)
    await page.getByRole('button',{name:send,exact:true}).click()
    const answer=page.locator('.sc-chat-transcript li[data-role=assistant]')
    const checkAnswer=async()=>{
      await expect(answer).toHaveCount(1)
      await expect(answer.locator('.sc-v3-answer')).toHaveAttribute('lang',locale)
      await expect(answer.locator('.sc-v3-answer > p').first().locator('strong')).toHaveText(warning)
      await expect(answer.getByText(topic,{exact:true})).toBeVisible()
      await expect(answer.getByText(label,{exact:true})).toBeVisible()
      await expect(answer.locator('.sc-chat-sources')).toHaveCount(0)
      await answer.getByRole('button',{name:copy,exact:true}).click()
      await expect.poll(()=>page.evaluate(()=>window.fixtureClipboard)).toBe(text)
    }
    await checkAnswer()
    await page.reload()
    await checkAnswer()
    expect(calls.auto).toHaveLength(1)
    expect(calls.auto[0].body).toMatchObject({locale,question})
    expect(calls.local).toHaveLength(0)
    expect(calls.external).toHaveLength(0)
    expect(calls.source).toBe(0)
  })
}

test('known invalid Auto answer has an accurate terminal notice without a replacement request',async({page})=>{
  const calls=await fixture(page,{outcome:'invalid-output'})
  await ask(page)
  const notice='The AI answer could not be verified against the syllabus, and no local answer is available. This question was not resent.'
  const rejected=bubble(page)
  await expect(rejected).toHaveAttribute('data-turn-state','rejected')
  await expect(rejected.getByRole('alert')).toHaveText(notice)
  await expect(rejected.getByRole('button',{name:/retry|resend|check status/i})).toHaveCount(0)
  await page.reload()
  await expect(rejected.getByRole('alert')).toHaveText(notice)
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

for(const width of [375,1440]) {
  test('one Auto submission yields a canonical local pair and opens its source · '+width,async({page})=>{
    await page.setViewportSize({width,height:width===375?812:900})
    const calls=await fixture(page)
    await ask(page)
    const transcript=page.locator('.sc-chat-transcript')
    await expect(transcript.getByText(question,{exact:true})).toHaveCount(1)
    await expect(transcript.getByText(localReply.text,{exact:true})).toBeVisible()
    await expect(bubble(page)).toHaveCount(0)
    expect(calls.auto).toHaveLength(1)
    expect(calls.auto[0].body).toMatchObject({question,locale:'en',local_only:false,include_recent_context:false})
    expect(calls.local).toHaveLength(0)
    expect(calls.external).toHaveLength(0)
    await page.getByRole('button',{name:'Open source'}).click()
    await expect(page.getByRole('dialog')).toContainText(citation.quote)
    expect(calls.source).toBe(1)
    await page.reload()
    await expect(transcript.getByText(question,{exact:true})).toHaveCount(1)
    await expect(transcript.getByText(localReply.text,{exact:true})).toBeVisible()
    expect(calls.auto).toHaveLength(1)
  })
}

test('lost Auto response uses exact-key GET and restores the durable turn on hard reload',async({page})=>{
  const calls=await fixture(page,{outcome:'lost'})
  await ask(page)
  await expect(bubble(page).getByRole('alert')).toContainText('may still be processing')
  await expect(answerMode(page)).toBeDisabled()
  await expect(editor(page)).toHaveValue('')
  await editor(page).fill('A separate draft')
  const check=bubble(page).getByRole('button',{name:'Check status'})
  await check.click()
  await expect(bubble(page).getByRole('status')).toContainText('Preparing an AI answer')
  await expect(editor(page)).toHaveValue('A separate draft')
  expect(calls.get.filter(row=>row.key).map(row=>row.key)).toEqual([calls.auto[0].key])
  await page.reload()
  await expect(bubble(page)).toContainText(question)
  await expect(bubble(page)).toContainText('Preparing an AI answer')
  await expect(answerMode(page)).toBeDisabled()
  await expect(editor(page)).toHaveValue('')
  const storage=await page.evaluate(()=>JSON.stringify({...localStorage,...sessionStorage}))
  expect(storage).not.toContain(question)
  expect(page.url()).not.toContain(encodeURIComponent(question))
  calls.settle()
  await bubble(page).getByRole('button',{name:'Check status'}).click()
  await expect(bubble(page)).toHaveCount(0)
  await expect(page.locator('.sc-chat-transcript').getByText(question,{exact:true})).toHaveCount(1)
  expect(calls.get.some(row=>row.path===turnsPath+'/'+turn && !row.key)).toBe(true)
  expect(calls.auto).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('same-key first thread creation retains pending bubble and drafts; Auto dispatch occurs only after capability',async({page})=>{
  let release
  const gate=new Promise(resolve=>{release=resolve})
  const calls=await fixture(page,{first:true,gate})
  try {
    await ask(page)
    await expect(bubble(page)).toContainText(question)
    await expect(editor(page)).toHaveValue('')
    await editor(page).fill('Next draft on the first thread')
    await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
    expect(calls.auto).toHaveLength(0)
    expect(calls.threads).toHaveLength(1)
  } finally {release()}
  await expect(page).toHaveURL(path)
  await expect(bubble(page)).toHaveCount(0)
  await expect(editor(page)).toHaveValue('Next draft on the first thread')
  expect(calls.auto).toHaveLength(1)
  expect(calls.threads[0]).not.toBe(calls.auto[0].key)
  expect(calls.local).toHaveLength(0)
})

for (const options of [{off:true},{unsupported:true}]) {
  test('mixed versions verified before dispatch only use local-only legacy path '+JSON.stringify(options),async({page})=>{
    const calls=await fixture(page,options)
    await ask(page)
    await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
    expect(calls.auto).toHaveLength(0)
    expect(calls.local).toHaveLength(1)
    expect(calls.local[0].body).toMatchObject({question,local_only:true})
    expect(calls.external).toHaveLength(0)
  })
}

test('disabling Auto after capability never triggers a legacy or repeated question POST',async({page})=>{
  const calls=await fixture(page,{outcome:'disabled-after-probe'})
  await ask(page)
  await expect(bubble(page).getByRole('alert')).toContainText('was not resent')
  expect(calls.auto).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('consent absent permits server local evaluation and renders durable typed error without a resend',async({page})=>{
  const calls=await fixture(page,{outcome:'needs-consent',consent:false})
  await ask(page)
  await expect(bubble(page).getByRole('alert')).toContainText('Separate consent')
  expect(calls.auto).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
  await page.reload()
  await expect(bubble(page).getByRole('alert')).toContainText('Separate consent')
  await expect(editor(page)).toBeEditable()
  expect(calls.auto).toHaveLength(1)
})

test('explicit local-only preference is frozen in one Auto submission even when Cloudflare is available',async({page})=>{
  const calls=await fixture(page)
  await expect(page.locator('.sc-v3-status')).toContainText('AI if needed')
  await page.locator('.sc-v3-status').click()
  await page.getByRole('radio',{name:'Local search only'}).check()
  await page.keyboard.press('Escape')
  await expect(page.locator('.sc-v3-status')).toContainText('Local search')
  await ask(page)
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  expect(calls.auto).toHaveLength(1)
  expect(calls.auto[0].body).toMatchObject({question,local_only:true,include_recent_context:false})
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('withdrawal while the first thread is being created blocks the frozen Auto dispatch',async({page})=>{
  let release
  const gate=new Promise(resolve=>{release=resolve})
  const calls=await fixture(page,{first:true,gate})
  try {
    await ask(page)
    await expect(bubble(page)).toContainText(question)
    await page.locator('.sc-v3-status').click()
    await openSyllabus(page)
    await page.getByRole('button',{name:'Revoke AI consent'}).click()
    await expect.poll(()=>calls.consent.length).toBe(1)
    await page.keyboard.press('Escape')
  } finally {release()}
  await expect(bubble(page).getByRole('alert')).toContainText('Separate consent')
  expect(calls.threads).toHaveLength(1)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('completed local legacy-source answer keeps its actionable advice in canonical history after reload',async({page})=>{
  const calls=await fixture(page,{outcome:'legacy-source-local'})
  await ask(page)
  const transcript=page.locator('.sc-chat-transcript')
  await expect(transcript.getByText(localReply.text,{exact:true})).toBeVisible()
  await expect(transcript.getByText('Upload the original again for AI answers.',{exact:true})).toBeVisible()
  await expect(bubble(page)).toHaveCount(0)
  await page.reload()
  await expect(transcript.getByText('Upload the original again for AI answers.',{exact:true})).toBeVisible()
  await expect(transcript.getByText(question,{exact:true})).toHaveCount(1)
  expect(calls.auto).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('a removed canonical pair redacts the pending question and rechecks exact status without a second send',async({page})=>{
  const calls=await fixture(page,{outcome:'unseen-pair'})
  await ask(page)
  await expect(bubble(page).getByRole('button',{name:'Check status'})).toBeEnabled()
  await expect(bubble(page)).toContainText(question)
  await editor(page).fill('The next draft remains separate')
  calls.removePair()
  await bubble(page).getByRole('button',{name:'Check status'}).click()
  await expect(bubble(page).getByRole('alert')).toContainText('The saved result is no longer available.')
  await expect(bubble(page)).not.toContainText(question)
  await expect(editor(page)).toHaveValue('The next draft remains separate')
  expect(calls.get.some(req=>req.path===turnsPath+'/'+turn && !req.key)).toBe(true)
  expect(calls.auto).toHaveLength(1)
  expect(calls.legacy).toBeUndefined()
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})


for (const q of [canonical,canonicalRu,canonicalKk]) {
  test('Auto selection sends the original closed intent to authoritative Auto only: '+q,async({page})=>{
    const calls=await fixture(page,{allowFull:true})
    await expect(answerMode(page)).toHaveValue('auto')
    await ask(page,q)
    await expect(page.locator('.sc-chat-transcript').getByText(q,{exact:true})).toHaveCount(1)
    await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
    await expect(bubble(page)).toHaveCount(0)
    expect(calls.auto).toHaveLength(1)
    expect(calls.auto[0].body.question).toBe(q)
    expect(calls.external).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
  })
}

for (const q of ['Explain population density in plain language.','Please translate the project deadline into Russian.',canonical]) {
  test('Explicit full syllabus mode sends original broad question once, not Auto: '+q,async({page})=>{
    const calls=await fixture(page,{allowFull:true})
    await expect(answerMode(page)).toHaveValue('auto')
    await answerMode(page).selectOption('full')
    await expect(answerMode(page)).toHaveValue('full')
    await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
    expect(calls.external).toHaveLength(0)
    await ask(page,q)
    await expect(page.locator('.sc-chat-transcript').getByText(q,{exact:true})).toHaveCount(1)
    await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
    await expect(bubble(page)).toHaveCount(0)
    expect(calls.external).toHaveLength(1)
    expect(calls.external[0][0]).toMatchObject({question:q,document_id:doc,locale:'en',include_recent_context:false})
    expect(calls.auto).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
    await page.reload()
    await expect(page.locator('.sc-chat-transcript').getByText(q,{exact:true})).toHaveCount(1)
    await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
    expect(calls.external).toHaveLength(1)
  })
}

test('Verified Auto capability off does not block a deliberate new full-syllabus question',async({page})=>{
  const calls=await fixture(page,{off:true,allowFull:true})
  await expect(answerMode(page)).toHaveValue('auto')
  await expect(answerMode(page)).toHaveAccessibleDescription(/Auto is unavailable; this choice uses local search only/);
  await answerMode(page).selectOption('full')
  await ask(page,'Explain the grading policy in plain language.')
  await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
  expect(calls.external).toHaveLength(1)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

test('Explicit mode switch affects only a new draft after canonical Auto history',async({page})=>{
  const calls=await fixture(page,{allowFull:true})
  await ask(page,canonical)
  await expect(bubble(page)).toHaveCount(0)
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  const broad='Explain the grading policy in plain language.'
  await editor(page).fill(broad)
  await answerMode(page).selectOption('full')
  await expect(editor(page)).toHaveValue(broad)
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(0)
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
  const transcript=page.locator('.sc-chat-transcript')
  await expect(transcript.getByText(canonical,{exact:true})).toHaveCount(1)
  await expect(transcript.getByText(broad,{exact:true})).toHaveCount(1)
  await expect(transcript.getByText(localReply.text,{exact:true})).toHaveCount(1)
  await expect(transcript.getByText(fullReply.text,{exact:true})).toHaveCount(1)
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(1)
  expect(calls.external[0][1]).not.toBe(calls.auto[0].key)
  expect(calls.local).toHaveLength(0)
})

test('Server Auto no evidence never tries full AI until a separate explicit new question',async({page})=>{
  const calls=await fixture(page,{outcome:'no-evidence',allowFull:true})
  const broad='Explain something in plain language.'
  await ask(page,broad)
  await expect(bubble(page).getByRole('alert')).toContainText('not enough evidence')
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
  await answerMode(page).selectOption('full')
  expect(calls.external).toHaveLength(0)
  await expect(editor(page)).toHaveValue('')
  await editor(page).fill('Explain population density in plain language.')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
  expect(calls.external).toHaveLength(1)
  expect(calls.external[0][1]).not.toBe(calls.auto[0].key)
  expect(calls.external[0][0].question).toBe('Explain population density in plain language.')
  expect(calls.auto).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
})

test('Explicit full syllabus mode cannot send without current consent and never downgrades',async({page})=>{
  const calls=await fixture(page,{consent:false,allowFull:true})
  await expect(answerMode(page)).toHaveValue('auto')
  await answerMode(page).selectOption('full')
  await editor(page).fill('Explain population density.')
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
  await editor(page).evaluate(el=>el.form.requestSubmit())
  expect(calls.external).toHaveLength(0)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
  await page.locator('.sc-v3-status').click()
  await openSyllabus(page)
  await page.getByRole('button',{name:'Agree to external processing'}).click()
  await expect.poll(()=>calls.consent.length).toBe(1)
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeEnabled()
  await expect(answerMode(page)).toHaveValue('full')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
  expect(calls.external).toHaveLength(1)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

test('Explicit full mode does not bypass failed earlier Auto receipt readback',async({page})=>{
  const calls=await fixture(page,{probeFailure:true,allowFull:true})
  await expect(page.getByText('Could not check earlier Auto requests.',{exact:false})).toBeVisible()
  await answerMode(page).selectOption('full')
  await editor(page).fill('Please translate the project deadline into Russian.')
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
  await editor(page).evaluate(el=>el.form.requestSubmit())
  expect(calls.auto).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
  calls.allowProbe()
  await page.getByRole('button',{name:'Check status'}).click()
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeEnabled()
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText(fullReply.text,{exact:true})).toBeVisible()
  expect(calls.external).toHaveLength(1)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

test('Explicit full mode still respects withdrawal while creating a new thread',async({page})=>{
  let release
  const gate=new Promise(resolve=>{release=resolve})
  const calls=await fixture(page,{first:true,gate,allowFull:true})
  try {
    await answerMode(page).selectOption('full')
    await ask(page,'Explain population density.')
    await expect(bubble(page)).toContainText('Explain population density.')
    await expect(answerMode(page)).toBeDisabled()
    await page.locator('.sc-v3-status').click()
    await openSyllabus(page)
    await page.getByRole('button',{name:'Revoke AI consent'}).click()
    await expect.poll(()=>calls.consent.length).toBe(1)
    await page.keyboard.press('Escape')
  } finally {release()}
  await expect(bubble(page).getByRole('alert')).toContainText('Separate consent')
  expect(calls.threads).toHaveLength(1)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('checked chat explains a temporarily disabled send without losing or sending the draft',async({page})=>{
  let release
  const statusGate=new Promise(resolve=>{release=resolve})
  const calls=await fixture(page,{statusGate})
  const send=page.getByRole('button',{name:'Send',exact:true})
  try {
    await editor(page).fill(question)
    await expect(send).toBeDisabled()
    await expect(send).toHaveAccessibleDescription(/Checking the chat/)
    await editor(page).evaluate(el=>el.form.requestSubmit())
    expect(calls.auto).toHaveLength(0)
    expect(calls.external).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
  } finally {release()}
  await expect(send).toBeEnabled()
  await expect(editor(page)).toHaveValue(question)
  await expect(page.locator('#sc-v3-composer-note')).toHaveCount(0)
  await send.click()
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  expect(calls.auto).toHaveLength(1)
})

for (const width of [320,375,768,1440]) {
  test('compact keyboard- and touch-size mode stays in the source toolbar · '+width,async({page})=>{
    await page.setViewportSize({width,height:width===320?560:812})
    const title='Syllabus UI UX 26 DOCX — long readable source name.docx'
    const calls=await fixture(page,{documentTitle:title})
    const mode=answerMode(page)
    await expect(mode).toBeEnabled()
    await expect(mode).toHaveValue('auto')
    await expect(mode).toHaveAccessibleDescription(/Answers from course materials first; AI when needed/)
    const selector=await mode.boundingBox()
    const toolbar=await page.locator('.sc-v3-context').boundingBox()
    const settings=page.locator('.sc-v3-status')
    const source=page.getByRole('button',{name:title})
    const sourceBox=await source.boundingBox()
    expect(selector.width).toBeGreaterThanOrEqual(44)
    expect(selector.width).toBeLessThan(105)
    expect(selector.height).toBeGreaterThanOrEqual(44)
    expect(toolbar.height).toBeLessThanOrEqual(50)
    expect(selector.x+selector.width).toBeLessThanOrEqual(sourceBox.x)
    expect(sourceBox.x+sourceBox.width).toBeLessThanOrEqual(width)
    expect((await editor(page).boundingBox()).width).toBeGreaterThanOrEqual(155)
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    await settings.focus()
    await page.keyboard.press('Tab')
    await expect(mode).toBeFocused()
    expect(await page.locator('.sc-v3-mode-face').evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('solid')
    await mode.selectOption('full')
    await expect(mode).toHaveAccessibleDescription(/recognized syllabus.*current consent/)
    await settings.click()
    const dialog=page.getByRole('dialog')
    await dialog.getByText('How answer modes work',{exact:true}).click()
    await expect(dialog.getByText(/Sends your question and the selected recognized syllabus/)).toBeVisible()
    expect(calls.auto).toHaveLength(0)
    expect(calls.external).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
  })
}

for (const [locale,label] of [['ru','Режим ответа'],['kk','Жауап режимі']]) {
  test('320px localized mode and source controls remain unclipped · '+locale,async({page})=>{
    await page.setViewportSize({width:320,height:560})
    await page.addInitScript(lang=>localStorage.setItem('sc-v2-locale',lang),locale)
    const calls=await fixture(page,{documentTitle:'Long course material syllabus document for browser fixture.docx'})
    const mode=page.getByRole('combobox',{name:label})
    await expect(mode).toBeEnabled()
    for (const value of ['auto','full']) {
      await mode.selectOption(value)
      await expect(mode).toHaveValue(value)
      const toolbar=page.locator('.sc-v3-context')
      const controls=await toolbar.evaluate(el=>{
        const box=e=>{const r=e.getBoundingClientRect();return {x:r.x,right:r.right,width:r.width,height:r.height,scroll:e.scrollWidth,client:e.clientWidth}}
        return {viewport:window.innerWidth,page:document.documentElement.scrollWidth,toolbar:box(el),
          status:box(el.querySelector('.sc-v3-status')),mode:box(el.querySelector('.sc-v3-mode select')),
          face:box(el.querySelector('.sc-v3-mode-face')),source:box(el.querySelector('.sc-v3-document'))}
      })
      console.log('localized geometry',locale,value,JSON.stringify(controls))
      expect(controls.page).toBeLessThanOrEqual(320)
      expect(controls.toolbar.height).toBeLessThanOrEqual(50)
      for (const x of [controls.status,controls.mode,controls.source]) {
        expect(x.width).toBeGreaterThanOrEqual(44);expect(x.height).toBeGreaterThanOrEqual(44)
        expect(x.x).toBeGreaterThanOrEqual(0);expect(x.right).toBeLessThanOrEqual(320)
      }
      expect(controls.status.right).toBeLessThanOrEqual(controls.mode.x)
      expect(controls.mode.right).toBeLessThanOrEqual(controls.source.x)
      expect(controls.face.scroll).toBeLessThanOrEqual(controls.face.client)
      expect((await page.getByRole('textbox').boundingBox()).width).toBeGreaterThanOrEqual(155)
    }
    expect(calls.auto).toHaveLength(0);expect(calls.external).toHaveLength(0);expect(calls.local).toHaveLength(0)
  })
}


test('a known unverified Full AI answer and missing local fallback show one truthful notice, never resend',async({page})=>{
  const calls=await fixture(page,{allowFull:true,fullOutcome:'invalid'})
  await answerMode(page).selectOption('full')
  await ask(page)
  const terminal=bubble(page)
  await expect(terminal.getByRole('alert')).toContainText('verify the AI answer')
  await expect(terminal.getByRole('alert')).toContainText('The question was not resent.')
  await expect(terminal.getByText('No new AI request was sent.',{exact:false})).toHaveCount(0)
  await expect(terminal.getByText('so it was not published.',{exact:false})).toHaveCount(0)
  await expect(editor(page)).toBeEditable()
  expect(calls.external).toHaveLength(1)
  expect(calls.auto).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

for (const outcome of ['choose-source','no-evidence']) {
  test(`one ready source · ${outcome} is truthful and never retries after reload`,async({page})=>{
    const calls=await fixture(page,{outcome,consent:false,allowFull:true})
    await ask(page)
    const alert=bubble(page).getByRole('alert')
    await expect(alert).toContainText(outcome==='choose-source'?'The material could not be matched':'selected material')
    await expect(alert).toContainText('The question was not resent.')
    await expect(alert).not.toContainText('Choose the exact syllabus')
    await expect(alert).not.toContainText('choosing a course material')
    expect(calls.auto).toHaveLength(1)
    expect(calls.auto[0].body.document_id).toBe(doc)
    expect(calls.external).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
    await page.reload()
    await expect(alert).toContainText(outcome==='choose-source'?'The material could not be matched':'selected material')
    expect(calls.auto).toHaveLength(1)
    expect(calls.external).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
  })
}

const cfBudget=(overrides={})=>({version:1,provider:'cloudflare',resource:'neurons',state:'available',
  remaining_percent:73,entitlement_units:100,accounted_units:12,held_units:15,
  shared_burst_available:true,resets_at:'2026-12-23T00:00:00Z',...overrides})

for(const width of [375,1440]){
  test('Cloudflare personal meter in Auto and Full does not debit local questions · '+width,async({page})=>{
    await page.clock.install({time:new Date('2026-12-22T14:00:00Z')})
    await page.setViewportSize({width,height:width===375?812:900})
    const calls=await fixture(page,{budgetFixture:cfBudget})
    const strip=page.locator('.sc-v3-quota-strip')
    const meter=strip.getByRole('meter',{name:'Cloudflare personal budget'})
    await expect(strip).toContainText('73%')
    await expect(meter).toHaveAttribute('value','73')
    const box=await strip.boundingBox()
    expect(box).not.toBeNull()
    expect(box.x+box.width).toBeLessThanOrEqual(width+1)
    await ask(page)
    await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
    await expect(meter).toHaveAttribute('value','73')
    await answerMode(page).selectOption('full')
    await expect(meter).toHaveAttribute('value','73')
    expect(calls.external).toHaveLength(0)
  })
}

for(const reason of ['dormant','malformed','no-consent','limited']){
  test('Cloudflare personal meter handles '+reason+' without fake global capacity',async({page})=>{
    await page.clock.install({time:new Date('2026-12-22T14:00:00Z')})
    await fixture(page,{consent:reason!=='no-consent',budgetFixture:reason==='dormant'?undefined:
      ()=>cfBudget(reason==='malformed'?{remaining_percent:-1}:reason==='limited'?{state:'limited',shared_burst_available:false}:{})})
    const strip=page.locator('.sc-v3-quota-strip')
    if(reason==='no-consent'){await expect(strip).toHaveCount(0);return}
    if(reason==='limited'){
      await expect(strip.getByRole('meter')).toHaveAttribute('value','73')
      await expect(strip).toHaveAttribute('data-state','limited')
      await expect(strip.locator('small')).toBeVisible()
      return
    }
    await expect(strip).toHaveCount(0)
    await page.locator('.sc-v3-status').click()
    const details=page.locator('.sc-ai-budget-details')
    await expect(details).toContainText('Balance not reported')
    await expect(details.getByRole('meter',{name:'Cloudflare personal budget'})).toHaveCount(0)
    await expect(details.getByRole('meter',{name:'Personal request slots left'})).toHaveAttribute('value','100')
  })
}

test('Auto status never presents external request count as local/Auto balance',async({page})=>{
  await page.clock.install({time:new Date('2026-12-22T14:00:00Z')})
  const calls=await fixture(page)
  const status=page.locator('.sc-v3-status')
  await expect(status).toContainText('AI if needed')
  await expect(status.locator('small')).toHaveCount(0)
  await status.click()
  const budget=page.locator('.sc-ai-budget-details')
  await expect(budget.getByText('Personal requests used today: 0/15',{exact:true})).toBeHidden()
  await budget.getByText('Budget details',{exact:true}).click()
  await expect(budget.getByText('Personal requests used today: 0/15',{exact:true})).toBeVisible()
  await page.getByRole('dialog').getByRole('button',{name:'Close'}).click()
  await answerMode(page).selectOption('full')
  await expect(status.locator('small')).toHaveCount(0)
  await answerMode(page).selectOption('auto')
  await expect(status.locator('small')).toHaveCount(0)
  expect(calls.auto).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})


test('two ready sources with no binding still request an actual source selection',async({page})=>{
  const calls=await fixture(page,{outcome:'choose-source',multipleReady:true})
  await ask(page)
  await expect(bubble(page).getByRole('alert')).toContainText('Choose the exact syllabus')
  expect(calls.auto).toHaveLength(1)
  expect(calls.auto[0].body.document_id).toBeUndefined()
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

test('a completed partial local answer is rendered as the canonical pair rather than a terminal alert',async({page})=>{
  const calls=await fixture(page,{outcome:'partial-local',consent:false})
  await ask(page)
  await expect(page.locator('.sc-chat-transcript > li[data-role=assistant]')).toContainText('Partial local answer.')
  await expect(page.locator('.sc-chat-transcript > li[data-role=assistant]')).toContainText(localReply.text)
  await expect(page.locator('.sc-chat-sources button')).toHaveCount(1)
  await expect(bubble(page)).toHaveCount(0)
  await page.reload()
  await expect(page.locator('.sc-chat-transcript > li')).toHaveCount(2)
  await expect(page.locator('.sc-chat-transcript > li[data-role=assistant]')).toContainText(localReply.text)
  await expect(bubble(page)).toHaveCount(0)
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
})

test('explicit Groq FAQ chip uses one ordinary key; uncertain excerpt is read-only despite Auto on',async({page})=>{
  const calls=await fixture(page,{groq:true})
  await expect(answerMode(page)).toHaveValue('auto')
  await page.locator('.sc-v3-status').click()
  await page.getByText('Groq privacy',{exact:true}).click()
  const chip=page.getByRole('button',{name:groqQuestion,exact:true})
  await expect(chip).toBeEnabled()
  await chip.click()
  await expect(editor(page)).toHaveValue(groqQuestion)
  await expect(page.getByText('Optional Groq public help · only this reviewed English question.')).toBeVisible()
  expect(calls.groq).toHaveLength(0)
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText('External answer or usage is not confirmed. No new AI request was sent.')).toBeVisible()
  await expect(page.getByText('This is not a saved answer.',{exact:true})).toBeVisible()
  expect(calls.groq).toHaveLength(1)
  expect(calls.groq[0].body).toEqual({question:groqQuestion,locale:'en'})
  expect(calls.auto).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
  await page.getByRole('button',{name:'Check status'}).click()
  await expect.poll(()=>calls.groqReads.length).toBe(1)
  expect(calls.groqReads[0]).toBe(calls.groq[0].key)
  expect(calls.groq).toHaveLength(1)
})
test('manually typed identical FAQ remains Auto; no implicit provider switch',async({page})=>{
  const calls=await fixture(page,{groq:true})
  await ask(page,groqQuestion)
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  expect(calls.auto).toHaveLength(1)
  expect(calls.groq).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})


test('unmarked Ready material has explicit owner declaration and never retries old question',async({page})=>{
  const calls=await fixture(page,{outcome:'undeclared',consent:false,documentTitle:'Syllabus Academic Reading.docx'})
  await ask(page)
  const terminal=bubble(page)
  await expect(page.locator('.sc-v3-document .sc-v3-doc-kind')).toHaveText('Material')
  await expect(terminal.getByRole('alert')).toContainText('not marked as a syllabus')
  await terminal.getByRole('button',{name:'Course materials'}).click()
  await expect(page.getByText('Material (not marked as syllabus)')).toBeVisible()
  await page.getByRole('button',{name:'Mark as syllabus'}).click()
  await expect(page.getByRole('dialog')).toContainText('AI consent is separate')
  await page.getByRole('dialog').getByRole('button',{name:'Mark as syllabus'}).click()
  await expect(page.locator('#documents').getByText('Syllabus',{exact:true})).toBeVisible()
  expect(calls.declarations).toHaveLength(1)
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
  expect(calls.consent).toHaveLength(0)
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  await expect(terminal.getByRole('alert')).toContainText('The question was not resent.')
  await expect(page.locator('.sc-v3-document .sc-v3-doc-kind')).toHaveText('Syllabus')
  await expect(page.locator('.sc-v3-status')).not.toContainText('Mark file as syllabus')
  expect(calls.auto).toHaveLength(1)
})

test('clear filename suggests visible editable declaration, ordinary files stay unchecked',async({page})=>{
  const calls=await fixture(page)
  await page.getByRole('button',{name:'Add a file to this course'}).click()
  await page.getByRole('button',{name:'Upload material'}).click()
  const input=page.locator('input[type=file]')
  const checkbox=page.getByRole('checkbox',{name:'This is a syllabus'})
  const mimeType='application/vnd.openxmlformats-officedocument.wordprocessingml.document'
  await input.setInputFiles({name:'Syllabus Academic Reading.docx',mimeType,buffer:Buffer.from('fictional')})
  await expect(checkbox).toBeChecked()
  await checkbox.uncheck()
  await expect(checkbox).not.toBeChecked()
  await input.setInputFiles({name:'Lecture Notes.docx',mimeType,buffer:Buffer.from('fictional')})
  await expect(checkbox).not.toBeChecked()
  expect(calls.declarations).toHaveLength(0)
  expect(calls.auto).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})


for (const width of [375,1440]) {
  test('explicitly enabled Auto explains local-first and needs no further mode change · '+width,async({page})=>{
    await page.setViewportSize({width,height:width===375?812:900})
    const calls=await fixture(page)
    const mode=answerMode(page)
    await expect(mode).toHaveValue('auto')
    await expect(mode).toHaveAccessibleDescription(/Answers from course materials first; AI when needed/)
    await expect(page.locator('.sc-v3-document .sc-v3-doc-kind')).toHaveText('Syllabus')
    await ask(page)
    await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
    expect(calls.auto).toHaveLength(1)
    expect(calls.local).toHaveLength(0)
    expect(calls.external).toHaveLength(0)
  })
}

async function expectPrivacyShortcut(page,name,width) {
  const toolbar=page.locator('.sc-v3-context')
  const open=toolbar.getByRole('button',{name,exact:true})
  await expect(open).toBeVisible()
  await expect(open).toHaveAttribute('title',name)
  await expect(open).toHaveAttribute('aria-haspopup','dialog')
  await expect(open).toHaveText('')
  const [toolbarBox,buttonBox,iconBox]=await Promise.all([
    toolbar.boundingBox(),open.boundingBox(),open.locator('svg').boundingBox(),
  ])
  expect(toolbarBox.height).toBeLessThanOrEqual(50)
  expect(buttonBox.width).toBe(44)
  expect(buttonBox.height).toBeGreaterThanOrEqual(44)
  expect(iconBox.width).toBe(16)
  expect(buttonBox.x).toBeGreaterThanOrEqual(toolbarBox.x)
  expect(buttonBox.x+buttonBox.width).toBeLessThanOrEqual(toolbarBox.x+toolbarBox.width)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  return open
}

test('missing external consent opens the compact privacy shortcut by keyboard without sending or changing the draft',async({page})=>{
  await page.setViewportSize({width:1440,height:900})
  const calls=await fixture(page,{consent:false})
  const open=await expectPrivacyShortcut(page,'AI and privacy',1440)
  await page.locator('#sc-chat-question').fill('A private unsent question')
  await answerMode(page).focus()
  await page.keyboard.press('Tab')
  await expect(open).toBeFocused()
  expect(await open.evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('solid')
  await page.keyboard.press('Enter')
  await expect(page.locator('dialog.sc-v3-sheet')).toBeVisible()
  await expect(page.getByRole('link',{name:'All AI and privacy settings'})).toHaveAttribute('href','/app/settings#ai-privacy')
  await page.keyboard.press('Escape')
  await expect(open).toBeFocused()
  await expect(page.locator('#sc-chat-question')).toHaveValue('A private unsent question')
  expect(calls.auto).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
  expect(calls.consent).toHaveLength(0)
})

test.describe('touch privacy shortcut',()=>{
  test.use({hasTouch:true,viewport:{width:320,height:560}})
  for (const [locale,name,title] of [['ru','ИИ и конфиденциальность','Конфиденциальность и ИИ'],['kk','ЖИ және құпиялылық','Құпиялылық және ЖИ']]) {
    test('localized affordance stays in the existing toolbar · '+locale,async({page})=>{
      await page.addInitScript(lang=>localStorage.setItem('sc-v2-locale',lang),locale)
      const calls=await fixture(page,{consent:false,documentTitle:'Long course material syllabus document for browser fixture.docx'})
      // Exercise wider platform fonts even when the host default is narrow.
      await page.addStyleTag({content:'.sc-v3-context {letter-spacing: .5px}'})
      const open=await expectPrivacyShortcut(page,name,320)
      const source=page.locator('.sc-v3-document')
      const mode=page.locator('.sc-v3-mode select')
      const [modeBox,privacyBox,sourceBox]=await Promise.all([mode.boundingBox(),open.boundingBox(),source.boundingBox()])
      expect(modeBox.x+modeBox.width).toBeLessThanOrEqual(privacyBox.x)
      expect(privacyBox.x+privacyBox.width).toBeLessThanOrEqual(sourceBox.x)
      expect(sourceBox.x+sourceBox.width).toBeLessThanOrEqual(320)
      expect(await open.evaluate(el=>{
        const rect=el.getBoundingClientRect()
        return el.contains(document.elementFromPoint(rect.right-3,rect.top+rect.height/2))
      })).toBe(true)
      await open.tap()
      await expect(page.getByRole('dialog').getByRole('heading',{name:title,exact:true})).toBeVisible()
      expect(calls.auto).toHaveLength(0)
      expect(calls.external).toHaveLength(0)
      expect(calls.consent).toHaveLength(0)
    })
  }
})


async function pickLocalMode(page) {
  await page.locator('.sc-v3-status').click()
  await page.getByRole('radio',{name:'Local search only',exact:true}).check()
  await page.keyboard.press('Escape')
  await expect(page.locator('.sc-v3-status')).toContainText('Local search')
}

async function explicitlyEnableAuto(page) {
  await page.locator('.sc-v3-status').click()
  const toggle=page.getByRole('radio',{name:'External AI when permitted',exact:true})
  await expect(toggle).toBeEnabled()
  await toggle.check()
  await page.keyboard.press('Escape')
  await expect(page.locator('.sc-v3-status')).toContainText('AI if needed')
}

test('local-only survives hard reload, new-chat Back, and a fresh explicit Auto choice without consent writes',async({page})=>{
  const calls=await fixture(page)
  await expect(page.locator('.sc-v3-status')).toContainText('AI if needed')
  await pickLocalMode(page)
  const askAt=async(index,expected)=>{
    await ask(page,'Mode persistence question '+index)
    await expect.poll(()=>calls.auto.length).toBe(index)
    expect(calls.auto.at(-1).body.local_only).toBe(expected)
    if (expected) expect(calls.auto.at(-1).body.include_recent_context).toBe(false)
    await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  }
  await askAt(1,true)
  await page.reload()
  await expect(page.locator('.sc-v3-status')).toContainText('Local search')
  await askAt(2,true)
  await page.getByRole('button',{name:'New conversation',exact:true}).click()
  await expect(page).toHaveURL('/app/courses/'+course)
  await page.goBack()
  await expect(page).toHaveURL(path)
  await expect(page.locator('.sc-v3-status')).toContainText('Local search')
  await askAt(3,true)
  await explicitlyEnableAuto(page)
  await askAt(4,false)
  await page.reload()
  // Account-wide consent and an external click in an old page are not a
  // durable scope grant. No positive browser-storage record can resurrect it.
  await expect(page.locator('.sc-v3-status')).toContainText('Local search')
  await askAt(5,true)
  expect(new Set(calls.auto.map(row=>row.key)).size).toBe(5)
  expect(calls.external).toHaveLength(0)
  expect(calls.local).toHaveLength(0)
  expect(calls.consent).toHaveLength(0)
})

test('a local preference write failure cannot restore an earlier external grant after reload',async({page})=>{
  const calls=await fixture(page)
  await expect(page.locator('.sc-v3-status')).toContainText('AI if needed')
  await page.evaluate(()=>{
    const set=Storage.prototype.setItem
    Storage.prototype.setItem=function(key,value){
      if (key.startsWith('sc-chat-local-mode-v1:')) throw new DOMException('Test write failed','QuotaExceededError')
      return set.call(this,key,value)
    }
  })
  await pickLocalMode(page)
  await ask(page)
  await expect.poll(()=>calls.auto.length).toBe(1)
  expect(calls.auto[0].body.local_only).toBe(true)
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  await page.reload() // storage is writable again, but no durable allow can survive
  await expect(page.locator('.sc-v3-status')).toContainText('Local search')
  await ask(page,'After transient storage failure')
  await expect.poll(()=>calls.auto.length).toBe(2)
  expect(calls.auto[1].body.local_only).toBe(true)
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  expect(calls.external).toHaveLength(0)
  expect(calls.consent).toHaveLength(0)
})

test('local-only preference and live grant never cross verified users even for the same fixture thread',async({page})=>{
  const calls=await fixture(page)
  await pickLocalMode(page)
  const modeKey=userId=>'sc-chat-local-mode-v1:'+JSON.stringify([userId,course,thread])
  const firstKey=modeKey(owner),secondKey=modeKey(otherOwner)
  expect(await page.evaluate(key=>localStorage.getItem(key),firstKey)).toBe('local')
  async function switchTo(userId) {
    await page.route('**/auth/v1/token?**',route=>route.fulfill({json:{
      access_token:'fixture-'+userId,refresh_token:'refresh-'+userId,token_type:'bearer',
      expires_at:Math.floor(Date.now()/1000)+3600,expires_in:3600,user:{id:userId},
    }}))
    const checked=page.waitForRequest(req=>new URL(req.url()).pathname==='/api/v2/session' &&
      req.headers().authorization==='Bearer fixture-'+userId)
    await page.evaluate(async()=>{
      const {authClient}=await import('/src/features/auth/client.js')
      const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx')
      const {error}=await authClient(authConfig).auth.signInWithIdToken({provider:'google',token:'synthetic'})
      if(error) throw Error('Fixture login failed')
    })
    await checked
    await expect(page.locator('.sc-v3-status')).toContainText('Local search')
  }
  await switchTo(otherOwner)
  expect(await page.evaluate(key=>localStorage.getItem(key),secondKey)).toBeNull()
  await explicitlyEnableAuto(page)
  await ask(page,'Second user explicit external choice')
  await expect.poll(()=>calls.auto.length).toBe(1)
  expect(calls.auto[0].body.local_only).toBe(false)
  await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
  expect(await page.evaluate(key=>localStorage.getItem(key),firstKey)).toBe('local')
  expect(await page.evaluate(key=>localStorage.getItem(key),secondKey)).toBeNull()
  await switchTo(owner)
  await ask(page,'First user remains private')
  await expect.poll(()=>calls.auto.length).toBe(2)
  expect(calls.auto[1].body.local_only).toBe(true)
  expect(calls.consent).toHaveLength(0)
  expect(calls.external).toHaveLength(0)
})

test('local-only pending receipt is read back after reload, never upgraded or dispatched again',async({page})=>{
  const calls=await fixture(page,{outcome:'lost'})
  await pickLocalMode(page)
  await ask(page)
  await expect.poll(()=>calls.auto.length).toBe(1)
  expect(calls.auto[0].body.local_only).toBe(true)
  await expect(bubble(page)).toContainText(question)
  await page.reload()
  await expect(bubble(page)).toContainText(question)
  expect(calls.auto).toHaveLength(1)
  expect(calls.external).toHaveLength(0)
  expect(calls.consent).toHaveLength(0)
})


const modeKey=(who=owner,id=thread)=>'sc-chat-local-mode-v1:'+JSON.stringify([who,course,id])
async function peerOnOrigin(page){
  const peer=await page.context().newPage()
  await peer.route('**/*',route=>{const u=new URL(route.request().url());return u.hostname!=='127.0.0.1'?route.abort():u.pathname==='/tests/safe-mode-peer.html'?route.fulfill({status:200,contentType:'text/html',body:'<!doctype html><title>Synthetic local peer</title>'}):route.continue()})
  await peer.goto(new URL('/tests/safe-mode-peer.html',page.url()).href)
  return peer
}

test('D4-SAFE fresh explicit New conversation after reload is eligible Auto; restored thread never inherits allow',async({page})=>{
 const calls=await fixture(page,{optIn:false})
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 await page.reload()
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 await page.getByRole('button',{name:'New conversation',exact:true}).click()
 await expect(page).toHaveURL('/app/courses/'+course)
 await page.locator('.sc-v3-status').click()
 await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).toBeChecked()
 await page.keyboard.press('Escape')
 await page.goBack()
 await expect(page).toHaveURL(path)
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 await page.goForward()
 await expect(page).toHaveURL('/app/courses/'+course)
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 expect(calls.auto).toHaveLength(0);expect(calls.consent).toHaveLength(0)
})

for(const [name,opts,storage] of [
 ['invalid verified identity',{ownerId:'malformed-id'},false],
 ['unreadable local hint storage',{},true],
]) test('D4-SAFE fails closed on '+name,async({page})=>{
 if(storage) await page.addInitScript(()=>{
   const get=Storage.prototype.getItem
   Storage.prototype.getItem=function(key){if(key.startsWith('sc-chat-local-mode-v1:'))throw new DOMException('Synthetic denied','SecurityError');return get.call(this,key)}
 })
 const calls=await fixture(page,{...opts,optIn:false})
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 await page.locator('.sc-v3-status').click()
 const external=page.getByRole('radio',{name:'External AI when permitted',exact:true})
 await external.click()
 await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
 await expect(page.getByText('Chat privacy preference could not be verified or saved. Local search remains active.',{exact:true})).toBeVisible()
 await page.keyboard.press('Escape')
 await ask(page)
 await expect.poll(()=>calls.auto.length).toBe(1)
 expect(calls.auto[0].body.local_only).toBe(true)
 expect(calls.external).toHaveLength(0);expect(calls.consent).toHaveLength(0)
})

test('D4-SAFE real same-origin peer restrictive event followed by removal never restores stale grant',async({page})=>{
 const calls=await fixture(page)
 const peer=await peerOnOrigin(page)
 try{
   await peer.evaluate(key=>{localStorage.setItem(key,'local');localStorage.removeItem(key)},modeKey())
   await expect(page.locator('.sc-v3-status')).toContainText('Local search')
   await ask(page,'Peer veto stays local')
   await expect.poll(()=>calls.auto.length).toBe(1)
   expect(calls.auto[0].body.local_only).toBe(true)
   await expect(page.getByText(localReply.text,{exact:true})).toBeVisible()
   await explicitlyEnableAuto(page)
   // A real peer uses the scoped helper: local then regrant removes only the
   // hint, but must invalidate the first tab even if both events are queued.
   await peer.evaluate(async({owner,course,thread})=>{const {openChatMode,setChatMode}=await import('/src/features/chat/chatModePreference.js');const e={};openChatMode(e,owner,course,thread);setChatMode(e,true,owner,course,thread);setChatMode(e,false,owner,course,thread);setChatMode(e,true,owner,course,thread)},{owner,course,thread})
   await expect(page.locator('.sc-v3-status')).toContainText('Local search')
   expect(await peer.evaluate(k=>localStorage.getItem(k),modeKey())).toBeNull()
   expect(await peer.evaluate(k=>localStorage.getItem(k+':veto'),modeKey())).toMatch(/^local:[0-9a-f-]{36}$/)
   await explicitlyEnableAuto(page)
   await ask(page,'Only a new explicit grant may use Auto')
   await expect.poll(()=>calls.auto.length).toBe(2)
   expect(calls.auto[1].body.local_only).toBe(false)
   expect(calls.auto[1].key).not.toBe(calls.auto[0].key)
   expect(calls.external).toHaveLength(0);expect(calls.consent).toHaveLength(0)
 }finally{await peer.close()}
})

test('D4-SAFE veto during first-thread creation holds the frozen external intent without any question POST',async({page})=>{
 let release
 const gate=new Promise(resolve=>{release=resolve})
 const calls=await fixture(page,{first:true,gate})
 const peer=await peerOnOrigin(page)
 try{
   await ask(page,'Must not leave the browser preference boundary')
   await expect.poll(()=>calls.threads.length).toBe(1)
   await peer.evaluate(key=>{localStorage.setItem(key,'local');localStorage.removeItem(key)},modeKey(owner,null))
   // The real StorageEvent is observed before thread creation is released.
   await page.locator('.sc-v3-status').click()
   await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
   await page.keyboard.press('Escape')
 }finally{release();await peer.close()}
 await expect(bubble(page).getByRole('alert')).toContainText('No external request was sent')
 expect(calls.auto).toHaveLength(0);expect(calls.external).toHaveLength(0);expect(calls.local).toHaveLength(0)
 await ask(page,'New deliberate local question')
 await expect.poll(()=>calls.auto.length).toBe(1)
 expect(calls.auto[0].body.local_only).toBe(true)
 expect(calls.consent).toHaveLength(0)
})


test('D4-SAFE failed unsaved local write never resurrects on Back/Forward after storage recovers',async({page})=>{
 const calls=await fixture(page,{optIn:false})
 await page.getByRole('button',{name:'New conversation',exact:true}).click()
 await expect(page).toHaveURL('/app/courses/'+course)
 await page.locator('.sc-v3-status').click()
 await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).toBeChecked()
 await page.evaluate(()=>{const set=Storage.prototype.setItem;window.safeOriginalSet=set;Storage.prototype.setItem=function(k,v){if(k.startsWith('sc-chat-local-mode-v1:'))throw new DOMException('Synthetic quota failure','QuotaExceededError');return set.call(this,k,v)}})
 await page.getByRole('radio',{name:'Local search only',exact:true}).check()
 await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
 await page.keyboard.press('Escape')
 await page.evaluate(()=>Storage.prototype.setItem=window.safeOriginalSet)
 await page.goBack();await expect(page).toHaveURL(path)
 await page.goForward();await expect(page).toHaveURL('/app/courses/'+course)
 await expect(page.locator('.sc-v3-status')).toContainText('Local search')
 expect(calls.auto).toHaveLength(0);expect(calls.consent).toHaveLength(0)
})


test('D4-SAFE external unknown ACK stays exact-key readback after peer local veto and reload',async({page})=>{
 const calls=await fixture(page,{outcome:'lost'})
 await ask(page)
 await expect.poll(()=>calls.auto.length).toBe(1)
 expect(calls.auto[0].body.local_only).toBe(false)
 const key=calls.auto[0].key
 const peer=await peerOnOrigin(page)
 try{await peer.evaluate(k=>localStorage.setItem(k,'local'),modeKey())}finally{await peer.close()}
 await page.locator('.sc-v3-status').click()
 await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
 await page.keyboard.press('Escape')
 await page.reload()
 await expect(bubble(page)).toContainText(question)
 expect(calls.auto).toHaveLength(1);expect(calls.auto[0].key).toBe(key)
 calls.settle()
 await bubble(page).getByRole('button',{name:'Check status'}).click()
 await expect(bubble(page)).toHaveCount(0)
 expect(calls.auto).toHaveLength(1);expect(calls.external).toHaveLength(0);expect(calls.consent).toHaveLength(0)
})

test('Auto inline syllabus choice binds a new question without consent writes',async({page})=>{
  const calls=await fixture(page,{multipleReady:true,consent:false})
  const select=page.locator('.sc-v3-auto-picker select')
  await expect(select).toHaveValue('')
  await select.selectOption(doc)
  await expect(page.locator('.sc-v3-auto-picker bdi')).toHaveText('One syllabus')
  await ask(page)
  await expect.poll(()=>calls.auto.length).toBe(1)
  expect(calls.auto[0].body.document_id).toBe(doc)
  expect(calls.consent).toHaveLength(0)
})
test('Auto setup exposes consent directly and preserves draft until explicitly accepted',async({page})=>{
  const calls=await fixture(page,{consent:false,optIn:false})
  await editor(page).fill('Do not submit')
  await page.getByRole('button',{name:'Set up AI',exact:true}).click()
  await page.locator('.sc-ai-mode-choice input').nth(1).check()
  const accept=page.getByRole('button',{name:'Agree to external processing'})
  await expect(accept).toBeEnabled()
  expect(calls.consent).toHaveLength(0)
  await accept.click()
  await expect.poll(()=>calls.consent.length).toBe(1)
  await page.keyboard.press('Escape')
  await expect(editor(page)).toHaveValue('Do not submit')
  expect(calls.auto).toHaveLength(0)
})

test.describe('Auto source continuity',()=>{
  const source=(id,title)=>({id,title,status:'ready',is_syllabus:true,version:1})
  const a=source('89999999-9999-4999-8999-999999999991','A.pdf')
  const other='89999999-9999-4999-8999-999999999992'
  const poll={...a,id:'89999999-9999-4999-8999-999999999993',status:'processing',title:'Loading.pdf'}
  const picker=page=>page.locator('.sc-v3-auto-picker select:visible,.sc-v3-source-choice select:visible').first()
  const send=page=>page.locator('.sc-chat-composer button[type=submit]')
  async function start(page,b,options={}) {
    const calls=await fixture(page,{documents:[a,b,poll],...options})
    await picker(page).selectOption(b.id)
    await editor(page).fill(question)
    await expect(send(page)).toBeEnabled()
    return calls
  }
  async function submitTwice(page,calls,localOnly) {
    await send(page).evaluate(button=>{button.click();button.click()})
    await expect.poll(()=>calls.auto.length).toBe(1)
    expect(calls.auto[0].body).toMatchObject({document_id:doc,question,local_only:localOnly})
    expect(calls.local).toEqual([])
    expect(calls.external).toEqual([])
  }
  for(const consent of [true,false]) test('keeps explicit B while C arrives and assistant inventory is pending, consent '+consent,async({page})=>{
    const b=source(doc,'B.docx')
    const calls=await start(page,b,{consent})
    let release,reads=0
    const held=new Promise(resolve=>{release=resolve})
    await page.route('**/courses/*/documents*',async route=>{
      if (++reads>1) await held
      await route.fallback()
    })
    try {
      calls.setDocuments([a,b,source(other,'C.pdf')])
      await expect.poll(()=>reads,{timeout:10000}).toBeGreaterThan(1)
      await expect(page.locator('.sc-v3-document:visible')).toContainText(b.title)
      await submitTwice(page,calls,!consent)
    } finally { release() }
    await expect(page.locator('.sc-chat-transcript')).toContainText(localReply.text)
    expect(calls.auto).toHaveLength(1)
  })

  for(const status of ['disabled','outage']) test('requires C after losing B and status '+status+', restores exact answer once',async({page})=>{
    await page.setViewportSize({width:375,height:812})
    const b=source(other,'B.pdf'),c=source(doc,'C.docx')
    const calls=await start(page,b,{outcome:'lost'})
    await page.route('**/assistant/status',route=>status==='outage'
      ?route.fulfill({status:503,json:{request_id:'test',error:{code:'assistant_unavailable'}}})
      :route.fulfill({json:{request_id:'test',data:{available:false,notice_version:null,used:null,daily_limit:15,
        resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00',recipients:[]}}}))
    await page.locator('.sc-v3-status').click()
    await page.getByRole('button',{name:'Check availability',exact:true}).click()
    await page.keyboard.press('Escape')
    await expect(page.locator('.sc-v3-source-choice select:visible')).toHaveValue(b.id)
    calls.setDocuments([c])
    await expect(picker(page).locator('option[value="'+c.id+'"]')).toHaveCount(1,{timeout:10000})
    await expect(send(page)).toBeDisabled()
    await expect(editor(page)).toHaveValue(question)
    await expect(picker(page)).toHaveValue('')
    await editor(page).press('Enter')
    expect(calls.auto).toHaveLength(0)
    await picker(page).selectOption(c.id)
    await expect(send(page)).toBeEnabled()
    expect(calls.auto).toHaveLength(0)
    await submitTwice(page,calls,true)
    await expect(bubble(page).getByRole('alert')).toBeVisible()
    calls.settle('local')
    await bubble(page).getByRole('button',{name:'Check status'}).click()
    const transcript=page.locator('.sc-chat-transcript')
    await expect(transcript.getByText(localReply.text,{exact:true})).toHaveCount(1)
    expect(calls.get.filter(r=>r.key).map(r=>r.key)).toEqual([calls.auto[0].key])
    const opened=page.waitForRequest(r=>new URL(r.url()).pathname.endsWith('/documents/'+doc+'/source'))
    await page.getByRole('button',{name:'Open source'}).click()
    expect(new URL((await opened).url()).searchParams.get('chunk_id')).toBe(chunk)
    await expect(page.getByRole('dialog')).toContainText(citation.quote)
    await page.reload()
    await expect(transcript.getByText(question,{exact:true})).toHaveCount(1)
    await expect(transcript.getByText(localReply.text,{exact:true})).toHaveCount(1)
    expect(calls.auto).toHaveLength(1)
    expect(calls.writes.filter(w=>w.path===turnsPath)).toHaveLength(1)
  })

  for (const change of ['title','role','version']) test('reconfirm a visible change to the same ID: '+change,async({page})=>{
    const b=source(doc,'B.pdf')
    const calls=await start(page,b,{consent:false})
    const changed={title:{title:'Revised B.pdf'},role:{is_syllabus:false},version:{version:2}}[change]
    calls.setDocuments([{...b,...changed}])
    await expect(send(page)).toBeDisabled({timeout:10000})
    await expect(picker(page)).toHaveValue('')
    await expect(editor(page)).toHaveValue(question)
    expect(calls.auto).toEqual([])
    await picker(page).selectOption(b.id)
    await expect(send(page)).toBeEnabled()
    await submitTwice(page,calls,true)
    await expect(page.locator('.sc-chat-transcript')).toContainText(localReply.text)
    expect(calls.auto).toHaveLength(1)
  })

  test('a changed revision needs selection even if the original subsequently returns',async({page})=>{
    const b=source(doc,'B.pdf')
    const calls=await start(page,b)
    calls.setDocuments([{...b,version:2},poll])
    await expect(send(page)).toBeDisabled({timeout:10000})
    await expect(picker(page)).toHaveValue('')
    const reads=calls.inventoryReads
    calls.setDocuments([a,b])
    await expect.poll(()=>calls.inventoryReads,{timeout:10000}).toBeGreaterThan(reads)
    await expect(picker(page).locator('option[value="'+a.id+'"]')).toHaveCount(1)
    await expect(send(page)).toBeDisabled()
    await expect(editor(page)).toHaveValue(question)
    expect(calls.auto).toHaveLength(0)
    await picker(page).selectOption(b.id)
    await submitTwice(page,calls,false)
  })

  for (const change of ['addition','revision']) test('rechecks pinned B before first POST after '+change,async({page})=>{
    let release
    const gate=new Promise(resolve=>{release=resolve})
    const b=source(doc,'B.pdf')
    const calls=await start(page,b,{first:true,gate})
    try {
      await send(page).click()
      await expect.poll(()=>calls.threads.length).toBe(1)
      const reads=calls.inventoryReads
      calls.setDocuments(change==='revision'?[{...b,version:2}]:[a,b,source(other,'C.pdf')])
      await expect.poll(()=>calls.inventoryReads,{timeout:10000}).toBeGreaterThan(reads)
      if (change==='revision') await expect(picker(page)).toHaveValue('')
      else await expect(page.locator('.sc-v3-document bdi')).toHaveText(b.title)
      expect(calls.auto).toHaveLength(0)
    } finally { release() }
    if (change==='revision') {
      await expect(bubble(page).getByRole('alert')).toContainText('The selected material changed.')
      await expect(editor(page)).toHaveValue(question)
      await expect(send(page)).toBeDisabled()
      expect(calls.auto).toHaveLength(0)
      await picker(page).selectOption(b.id)
      await send(page).click()
    }
    await expect(page.locator('.sc-chat-transcript')).toContainText(localReply.text)
    expect(calls.auto).toHaveLength(1)
    expect(calls.auto[0].body.document_id).toBe(b.id)
  })
})

test('restored chat requires visible explicit opt-in and preserves provenance without the RC2 preamble',async({page})=>{
  const calls=await fixture(page,{optIn:false,outcome:'local-header'})
  const mode=answerMode(page)
  await expect(mode).toHaveValue('local')
  await expect(mode.locator('option[value=auto]')).toContainText('allow external AI')
  await mode.selectOption('auto')
  await expect(page.locator('.sc-v3-status')).toContainText('AI if needed')
  expect(calls.auto).toHaveLength(0)
  await ask(page)
  const answer=page.locator('.sc-chat-transcript > li[data-role=assistant]')
  await expect(answer).toContainText(localReply.text)
  await expect(answer).not.toContainText('From the course materials')
  await expect(answer.locator('.sc-v3-meta')).toContainText('Local search')
  await expect(answer.locator('.sc-chat-sources button')).toHaveCount(1)
  expect(calls.auto[0].body.local_only).toBe(false)
  expect(calls.consent).toHaveLength(0)
  await page.reload()
  await expect(mode).toHaveValue('local')
  await expect(answer).not.toContainText('From the course materials')
})

test('temporary lack of consent leaves an explicit local veto selectable',async({page})=>{
  const calls=await fixture(page,{consent:false})
  await expect(page.locator('.sc-v3-mode-face')).toHaveText('Local now')
  await answerMode(page).selectOption('local')
  await expect(answerMode(page)).toHaveValue('local')
  await ask(page)
  await expect.poll(()=>calls.auto.length).toBe(1)
  expect(calls.auto[0].body.local_only).toBe(true)
  expect(calls.consent).toHaveLength(0)
})

for(const [outcome,notice] of [
  ['conflicting-source','The source contains conflicting information'],
  ['assistant_daily_limit','You have reached your AI limit for today.'],
  ['assistant_provider_daily_limit','The AI service reached its daily limit.'],
  ['assistant_personal_budget_limit','Your daily AI budget is used up.'],
  ['assistant_disabled','AI mode is temporarily unavailable.'],
]) {
  test('Auto preserves the pre-dispatch denial through reload · '+outcome,async({page})=>{
    const calls=await fixture(page,{outcome})
    await ask(page)
    await expect(bubble(page).getByRole('alert')).toContainText(notice)
    await page.reload()
    await expect(bubble(page).getByRole('alert')).toContainText(notice)
    expect(calls.auto).toHaveLength(1)
    expect(calls.external).toHaveLength(0)
    expect(calls.local).toHaveLength(0)
  })
}

test('local chat throttle is terminal, distinct from uncertain delivery and AI budget',async({page})=>{
  const calls=await fixture(page,{outcome:'chat_rate_limit',optIn:false})
  await ask(page)
  await expect(bubble(page).getByRole('alert')).toContainText('Too many questions.')
  await expect(page.getByRole('button',{name:'Check status'})).toHaveCount(0)
  expect(calls.auto).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
})
