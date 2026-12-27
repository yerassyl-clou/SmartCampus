import {test,expect} from '@playwright/test'

async function settings(page, open=true) {
  const sheet=page.locator('dialog.sc-v3-sheet')
  if(open && !await sheet.isVisible()) await page.locator('.sc-v3-status').click()
  if(!open && await sheet.isVisible()) await page.keyboard.press('Escape')
  if(open) {
    await expect(sheet).toBeVisible()
    const panel=sheet.locator('.sc-ai-menu-providers > details.sc-ai-menu-provider').first()
    if(await panel.count()&&!await panel.evaluate(el=>el.open)) await panel.locator(':scope > summary').click()
  } else await expect(sheet).toBeHidden()
}

async function singleSyllabus(page) {
  await expect(page.locator('.sc-v3-selected-document')).toContainText('Syllabus for one course')
  await expect(page.getByRole('combobox',{name:'Syllabus',exact:true})).toHaveCount(0)
  await expect(page.locator('.sc-v3-selected-document')).not.toContainText('Ordinary lecture')
}
async function chooseOrdinary(page) {
  await settings(page)
  await page.getByRole('radio',{name:'Local search only',exact:true}).click()
  await settings(page,false)
}

const course='11111111-1111-4111-8111-111111111111'
const thread='22222222-2222-4222-8222-222222222222'
const document='33333333-3333-4333-8333-333333333333'
const otherDoc='44444444-4444-4444-8444-444444444444'
const chunk='55555555-5555-4555-8555-555555555555'
const message='66666666-6666-4666-8666-666666666666'
const path='/app/courses/'+course+'/chats/'+thread
const citation={document_id:document,chunk_id:chunk,page_or_section:'page:2',quote:'Exam is worth 40%.',}
const result={id:message,role:'assistant',text:'The final exam is worth 40%.',locale:'en',kind:'grounded',citations:[citation],
  outcome:'grounded',provider:'openrouter',model:'z-ai/glm-5.3:free'}
const operatingFixture={provider:'openrouter',model:'z-ai/glm-5.3:free',operator:'Approved operator',privacy_summary:'Fixture data policy.'}

async function setup(page,{multiple=false,staleInventory=false,off=false,legacy=false,accepted=false,stale=false,hiddenSource=false,followUp=true,first=false,gate,malformed=false,technical=false,terminal=null,opaqueFailure=null,qaProbe=null,loseLocal=false,localClosed=false,readyLocal=true,autoComplete=false,provisional=null,statusGate,statusFailsOnRefresh=false,pausedRevocation=false,budgetFixture,optIn=true}={}) {
  await page.addInitScript(()=>localStorage.setItem('sb-127-auth-token',JSON.stringify({
    access_token:'test-access',refresh_token:'test-refresh',token_type:'bearer',
    expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'d1111111-1111-4111-8111-111111111111'},
  })))
  const calls={assistant:[],auto:[],legacy:[],local:[],excerpts:[],consent:[],reads:0,source:0,threads:[],checks:[]}
  let current=accepted, rows=[], recentPermission=false, acknowledged=false
  calls.complete=()=>{
    acknowledged=true
    rows=[hiddenSource ? {id:message,role:'assistant',text:'[Source removed]',locale:'en',
      kind:'insufficient',citations:[]} : result]
  }
  const statusPayload=()=>({available:!off,follow_up_references:!off&&followUp,
    notice_version:off&&!pausedRevocation?null:'assistant-v1',used:off&&!pausedRevocation?null:rows.length,
    daily_limit:15,resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00',
    consent:{accepted:current&&!stale,has_unrevoked:current,
      notice_version:current?(stale?'assistant-old':'assistant-v1'):null,
      include_recent_context:recentPermission,include_tasks:false},
    recipients:off?[]:[operatingFixture],
    ...(qaProbe?{qa_no_transport:true,qa_recovery:current?qaProbe:null}:{}),
    ...(budgetFixture?budgetFixture():{}),
  })
  await page.route('**/api/v2/**',async route=>{
    const req=route.request()
    const url=new URL(req.url())
    const reply=data=>route.fulfill({json:{request_id:'mock',data}})
    const error=(status,code)=>route.fulfill({status,json:{request_id:'mock',error:{code}}})
    if (url.pathname.endsWith('/session')) return reply({
      verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'base-v1',
      notice_version:'base-v1',consent_state:'accepted',
    })
    if (url.pathname.endsWith('/assistant/status')) {
      calls.reads++
      if (statusGate) await statusGate
      if (statusFailsOnRefresh && calls.reads>1) return error(503,'assistant_unavailable')
      if (legacy) return error(404,'not_found')
      return reply(statusPayload())
    }
    if (url.pathname.endsWith('/assistant/consent')) {
      calls.consent.push([req.postDataJSON(),req.headers()['idempotency-key']])
      current=req.postDataJSON().accepted
      recentPermission=current && req.postDataJSON().include_recent_context === true
      return reply(statusPayload())
    }
    if (/\/threads\/[^/]+\/turns(?:\/|$)/.test(url.pathname)) {
      calls.auto.push([req.method(),url.pathname])
      return error(404,'auto_turns_disabled')
    }
    if (url.pathname.endsWith('/assistant/messages')) {
      calls.assistant.push([req.postDataJSON(),req.headers()['idempotency-key']])
      if (opaqueFailure==='network') return route.abort('timedout')
      if (opaqueFailure==='http') return route.fulfill({status:503,json:{detail:'protected Preview fault simulation'}})
      if (technical) return error(503,'assistant_unavailable')
      if (terminal) return error(({text_incomplete:409,assistant_invalid_output:503,assistant_unavailable:503,
        assistant_provider_limit:429,assistant_personal_budget_limit:429,assistant_provider_minute_limit:429,assistant_timeout:504})[terminal]??409,terminal)
      if (malformed) {
        rows=[{...result,outcome:'partial',provider:'cloudflare',model:'@cf/zai-org/glm-4.7-flash'}]
        return reply({role:'assistant'})
      }
      if (calls.assistant.length===1) return error(409,'send_pending')
      calls.complete()
      return reply(result)
    }
    if (url.pathname.endsWith('/assistant/local-excerpt')) {
      calls.excerpts.push([req.postDataJSON(),req.headers()['idempotency-key']])
      if (provisional==='shown') return reply({status:'provisional_excerpt',citations:[citation]})
      if (provisional==='empty') return reply({status:'no_matching_excerpt',citations:[]})
      return error(409,'assistant_consent_required')
    }
    if (url.pathname.endsWith('/assistant/local-answer')) {
      if (req.method()==='GET') {
        if (calls.local.length && !localClosed) return reply({state:'saved',id:message})
        return reply({state:terminal && readyLocal ? 'ready' : 'waiting'})
      }
      calls.local.push([req.postDataJSON(),req.headers()['idempotency-key']])
      if (localClosed) return error(409,'assistant_operation_closed')
      const local={id:message,role:'assistant',locale:'en',kind:'grounded',citations:[citation],
        text:'From the selected syllabus (local search, no new AI request). The final exam is worth 40%.'}
      rows=[{id:'88888888-8888-4888-8888-888888888888',role:'user',text:req.postDataJSON().question},local]
      if (loseLocal && calls.local.length===1) return route.abort()
      return reply(local)
    }
    if (url.pathname.endsWith('/messages')) {
      if (req.method()==='POST') {
        calls.legacy.push(req.postDataJSON())
        const ordinary={id:'77777777-7777-4777-8777-777777777777',role:'assistant',locale:'en',
          text:'Ordinary response',citations:[],kind:'insufficient'}
        rows=[...rows,ordinary]
        return reply(ordinary)
      }
      const key=req.headers()['idempotency-key']
      if (key) calls.checks.push(key)
      // Deterministically settle the simulated provider on its first
      // same-key history read. The browser should not need a Retry click.
      if (autoComplete && !acknowledged && key && key===calls.assistant[0]?.[1]) calls.complete()
      const acknowledged_id=(malformed || acknowledged) && key && calls.assistant.some(([,id])=>key===id)?message:undefined
      return reply({items:rows,next_cursor:null,acknowledged_id})
    }
    if (url.pathname.endsWith('/threads')) {
      const row={id:thread,course_id:course}
      if (req.method()==='POST') {
        calls.threads.push(req.headers()['idempotency-key'])
        if (gate) await gate
        return reply(row)
      }
      return reply({items:first&&!calls.threads.length?[]:[row],next_cursor:null})
    }
    if (url.pathname.endsWith('/documents')) return reply({items:[
      {id:document,title:'Syllabus for one course '+ 'long-name '.repeat(20),
        version:staleInventory && !url.searchParams.has('limit') ? 2 : 1,status:'ready'},
      ...(multiple?[{id:'cccccccc-cccc-4ccc-8ccc-cccccccccccc',title:'Another ready syllabus',version:1,status:'ready'}]:[]),
      {id:otherDoc,title:'Second syllabus',version:1,status:'processing'},
      {id:chunk,title:'Ordinary lecture',version:1,status:'ready',is_syllabus:false},
    ],next_cursor:null})
    if (url.pathname.endsWith('/source')) {
      calls.source++
      expect(url.searchParams.get('chunk_id')).toBe(chunk)
      return reply(citation)
    }
    if (url.pathname.endsWith('/usage')) return reply({used:0,daily_limit:6,server_time:'2026-12-22T19:00:00+05:00',resets_at:'2026-12-23T00:00:00+05:00'})
    if (url.pathname.endsWith('/courses/'+course)) return reply({id:course,name:'Fixture Classroom'})
    return reply({items:[],next_cursor:null})
  })
  await page.goto(first ? '/app/courses/'+course : path)
  await expect(page.getByRole('heading',{name:'Fixture Classroom'})).toBeVisible()
  await expect(page.getByRole('textbox')).toBeVisible()
  if (optIn && !first && !off && !legacy && !statusGate) {
    await settings(page)
    const external=page.locator('.sc-ai-mode-choice input[type=radio]').nth(1)
    await expect(external).toBeEnabled()
    await external.check()
    await expect(external).toBeChecked()
    await settings(page,false)
  }
  return calls
}

test('first course chat waits for mode and requires explicit consent before either send',async({page})=>{
  let resolveStatus
  const statusGate=new Promise(resolve=>{resolveStatus=resolve})
  const calls=await setup(page,{first:true,statusGate})
  await settings(page)
  await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeVisible()
  await settings(page,false)
  const field=page.getByRole('textbox')
  const send=page.getByRole('button',{name:'Send',exact:true})
  await field.fill('Summarize the syllabus')
  await expect(send).toBeDisabled()
  await field.evaluate(el=>el.form.requestSubmit())
  resolveStatus()
  await settings(page)
  await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).toBeChecked()
  await singleSyllabus(page)
  await settings(page,false)
  await expect(send).toBeDisabled()
  await field.evaluate(el=>el.form.requestSubmit())
  expect(calls.threads).toHaveLength(0)
  expect(calls.assistant).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
  expect(calls.consent).toHaveLength(0)
  await chooseOrdinary(page)
  await expect(field).toHaveValue('Summarize the syllabus')
  await expect(send).toBeEnabled()
})

for (const question of [
  'Please summarize the syllabus: course objective, grading breakdown, submission cutoff, and closing deliverable.',
  'Explain population density in plain language.',
  'Please translate the project deadline into Russian.',
]) {
  test('Auto held preserves the explicit full-syllabus route: '+question,async({page})=>{
    const calls=await setup(page,{accepted:true,autoComplete:true})
    await settings(page)
    await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).toBeChecked()
    await singleSyllabus(page)
    await settings(page,false)
    const field=page.getByRole('textbox')
    await field.fill(question)
    await page.getByRole('button',{name:'Send',exact:true}).click()
    await expect.poll(()=>calls.assistant.length).toBe(1)
    expect(calls.assistant[0][0]).toMatchObject({question,locale:'en',document_id:document})
    expect(calls.auto).toHaveLength(0)
    expect(calls.legacy).toHaveLength(0)
    await expect(page.getByText(result.text,{exact:true})).toBeVisible()
  })
}

test('status outage after selection never sends a draft through the ordinary route',async({page})=>{
  await page.clock.install({time:new Date('2026-12-22T18:59:55Z')})
  const calls=await setup(page,{accepted:true,statusFailsOnRefresh:true,budgetFixture:()=>({server_time:'2026-12-22T18:59:55Z'})})
  const field=page.getByRole('textbox')
  const send=page.getByRole('button',{name:'Send',exact:true})
  await field.fill('Check the draft during a status outage')
  await expect(send).toBeEnabled()
  await page.clock.fastForward(8000)
  await settings(page)
  await expect(page.getByText('AI mode is temporarily unavailable. Ordinary chat is still available.',{exact:true})).toBeVisible()
  await settings(page,false)
  await expect(send).toBeDisabled()
  await field.evaluate(el=>el.form.requestSubmit())
  await expect(field).toHaveValue('Check the draft during a status outage')
  expect(calls.assistant).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
  await chooseOrdinary(page)
  await send.click()
  await expect.poll(()=>calls.legacy.length).toBe(1)
  expect(calls.assistant).toHaveLength(0)
})

test('explicit consent, specific document, exact request retry and canonical source history',async({page})=>{
  await page.clock.install({time:new Date('2026-12-22T14:00:00Z')})
  const calls=await setup(page,{autoComplete:true,multiple:true})
  await settings(page)
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await expect(page.getByText('Approved operator',{exact:true})).toBeVisible()
  await expect(page.getByText('Fixture data policy.')).toBeVisible()
  await settings(page,false)
  await page.getByRole('textbox').fill('What is the final grade weight?')
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
  await settings(page)
  const choice=page.getByRole('combobox',{name:'Syllabus',exact:true})
  await expect(choice).toBeEnabled()
  await expect(choice).toHaveValue('')
  await expect(page.getByRole('button',{name:'Agree to external processing'})).toBeDisabled()
  await choice.selectOption(document)
  await expect(choice).toHaveValue(document)
  await choice.selectOption(otherDoc)
  await expect(page.getByRole('button',{name:'Agree to external processing'})).toBeDisabled()
  await choice.selectOption(document)
  await expect(page.getByRole('checkbox',{name:/Allow numbered references/})).not.toBeChecked()
  await expect(page.getByRole('checkbox',{name:/Allow sending titles/})).toHaveCount(0)
  expect(calls.assistant).toHaveLength(0)
  await page.getByRole('button',{name:'Agree to external processing'}).click()
  await settings(page,false)
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeEnabled()
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:true,include_recent_context:false,include_tasks:false})
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText(result.text)).toBeVisible()
  await expect(page.locator('.sc-v3-status').locator('small')).toHaveCount(0)
  await expect(page.locator('.sc-v3-quota-strip')).toHaveCount(0)
  await expect(page.locator('.sc-ai-budget-details meter')).toHaveAttribute('value','93')
  await settings(page)
  const budget=page.locator('.sc-ai-budget-details')
  await budget.getByText('Budget details',{exact:true}).click()
  await expect(budget.getByText('Personal requests used today: 1/15',{exact:true})).toBeVisible()
  await settings(page,false)
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.checks).toContain(calls.assistant[0][1])
  expect(calls.assistant[0][0]).toEqual({question:'What is the final grade weight?',locale:'en',document_id:document,include_recent_context:false})
  expect(calls.legacy).toHaveLength(0)
  await page.getByRole('button',{name:'Open source'}).click()
  await expect(page.getByRole('dialog')).toContainText(citation.quote)
  await page.keyboard.press('Escape')
  await page.reload()
  await expect(page.getByText(result.text)).toBeVisible()
  await settings(page)
  await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
  await settings(page,false)
  const details=page.getByText('AI service and model',{exact:true})
  await details.click()
  await expect(page.locator('.sc-assistant-receipt')).toContainText(result.model)
  await expect(page.getByText('Supported by the syllabus',{exact:true})).toBeVisible()
  await chooseOrdinary(page)
  await settings(page)
  await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).not.toBeChecked()
  await settings(page,false)
  await page.getByRole('textbox').fill('Use the ordinary chat again')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText('Ordinary response')).toBeVisible()
  await expect(details).toHaveCount(1)
  await expect(page.locator('.sc-assistant-receipt')).toContainText(result.model)
  expect(calls.assistant).toHaveLength(1)
})

test('canonical source removal is not overridden by metadata in POST',async({page})=>{
  const calls=await setup(page,{accepted:true,hiddenSource:true,autoComplete:true})
  await settings(page)
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await singleSyllabus(page)
  await settings(page,false)
  await page.getByRole('textbox').fill('What is the final grade weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText('[Source removed]',{exact:true})).toBeVisible()
  await expect(page.getByText('AI service and model',{exact:true})).toHaveCount(0)
  await expect(page.getByRole('button',{name:'Open source'})).toHaveCount(0)
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.checks).toContain(calls.assistant[0][1])
})

test('old 404 backend remains explicitly local-only, with no assistant writes',async({page})=>{
  const calls=await setup(page,{legacy:true})
  await expect.poll(()=>calls.reads).toBeGreaterThan(0)
  await settings(page)
  await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).toBeDisabled()
  await settings(page,false)
  await page.getByRole('textbox').fill('Use the old chat')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText('Ordinary response')).toBeVisible()
  expect(calls.legacy).toEqual([{question:'Use the old chat',locale:'en',local_only:true}])
  expect(calls.assistant).toHaveLength(0)
})

test('paused assistant can explicitly confirm sharing is off without asking or consenting',async({page})=>{
  const calls=await setup(page,{off:true,pausedRevocation:true})
  await settings(page)
  const privacy=page.getByText('Syllabus AI privacy',{exact:true})
  await expect(privacy).toBeVisible()
  expect(calls.consent).toHaveLength(0)
  await privacy.click()
  await page.getByRole('button',{name:'Keep external AI processing off',exact:true}).click()
  await expect(page.getByText('No permission to share your full syllabus is active.',{exact:true})).toBeVisible()
  await expect(page.getByRole('button',{name:'Keep external AI processing off',exact:true})).toBeDisabled()
  expect(calls.consent).toHaveLength(1)
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:false})
  expect(calls.assistant).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('existing consent can be revoked with feature off',async({page})=>{
  const calls=await setup(page,{off:true,accepted:true})
  await settings(page)
  const revoke=page.getByRole('button',{name:'Revoke AI consent'})
  await expect(revoke).toBeVisible()
  await revoke.click()
  await expect(revoke).toHaveCount(0)
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:false})
  expect(calls.assistant).toHaveLength(0)
})

test('stale separate consent stays revocable even when the feature is off',async({page})=>{
  const calls=await setup(page,{off:true,accepted:true,stale:true})
  await settings(page)
  const revoke=page.getByRole('button',{name:'Revoke AI consent'})
  await expect(revoke).toBeVisible()
  await revoke.click()
  await expect(revoke).toHaveCount(0)
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-old',accepted:false})
  expect(calls.assistant).toHaveLength(0)
})

test('long syllabus names and localized assistant fit supported viewport widths',async({page})=>{
  await setup(page)
  const names={en:'External AI when permitted',ru:'Внешний ИИ при допуске',kk:'Рұқсат етілген сыртқы ЖИ'}
  for (const [locale,name] of Object.entries(names)) {
    await page.locator('header select').selectOption(locale)
    await settings(page)
    const toggle=page.getByRole('radio',{name,exact:true})
    if (!await toggle.isChecked()) await toggle.check()
  await settings(page,false)
    if (locale==='kk') await page.getByRole('button',{name:'Тақырып · Жарық'}).click()
    await settings(page)
    for (const [width,height] of [[320,640],[360,740],[390,844],[768,740],[1440,900]]) {
      await page.setViewportSize({width,height})
      await expect(toggle).toBeVisible()
      expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    }
    await settings(page,false)
  }
})


test('follow-ups add just one opt-in flag and accurately disclose source lines',async({page})=>{
  const calls=await setup(page,{autoComplete:true})
  await settings(page)
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await singleSyllabus(page)
  await expect(page.getByText(/Previous questions, answers and tasks are never sent/)).toBeVisible()
  await page.getByRole('checkbox',{name:/Allow numbered references/}).check()
  await page.getByRole('button',{name:'Agree to external processing'}).click()
  const thisQuestion=page.getByRole('checkbox',{name:/Use previously cited syllabus lines/})
  await expect(thisQuestion).not.toBeChecked()
  await thisQuestion.check()
  await settings(page,false)
  await page.getByRole('textbox').fill('And how long does it last?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect.poll(()=>calls.assistant.length).toBe(1)
  expect(calls.assistant[0][0]).toEqual({question:'And how long does it last?',locale:'en',
    document_id:document,include_recent_context:true})
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:true,
    include_recent_context:true,include_tasks:false})
  await expect(page.getByText(result.text)).toBeVisible()
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.checks).toContain(calls.assistant[0][1])
  await settings(page)
  await expect(thisQuestion).not.toBeChecked()
  await settings(page,false)
  await page.getByRole('textbox').fill('What about attendance?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect.poll(()=>calls.assistant.length).toBe(2)
  expect(calls.assistant[1][0].include_recent_context).toBe(false)
})

test('mixed-version backend does not promise or offer continuity',async({page})=>{
  await setup(page,{followUp:false})
  await settings(page)
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await expect(page.getByText(/This mode does not send earlier chat messages/)).toBeVisible()
  await expect(page.getByRole('checkbox',{name:/Allow numbered references/})).toHaveCount(0)
})

async function firstQuestion(page,options) {
  const calls=await setup(page,{first:true,accepted:true,...options})
  await settings(page)
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await singleSyllabus(page)
  await settings(page,false)
  const field=page.getByRole('textbox')
  await field.fill('How much is the final exam worth?')
  expect(calls.threads).toHaveLength(0)
  expect(calls.assistant).toHaveLength(0)
  await field.evaluate(el=>{el.form.requestSubmit(); el.form.requestSubmit()})
  await expect.poll(()=>calls.threads.length).toBe(1)
  return calls
}

test('first AI question with a damaged response recovers by keyed history only',async({page})=>{
  const calls=await firstQuestion(page,{malformed:true})
  await expect(page).toHaveURL(path)
  await expect(page.getByText(result.text)).toBeVisible()
  await expect(page.getByText('Partially supported by the syllabus')).toBeVisible()
  await expect(page.getByText('AI explanation',{exact:true})).toBeVisible()
  await expect(page.getByRole('textbox')).toHaveValue('')
  await page.getByRole('button',{name:'Open source'}).click()
  await expect(page.getByRole('dialog')).toContainText(citation.quote)
  await page.reload()
  await expect(page.getByText(result.text)).toBeVisible()
  await page.getByText('AI service and model',{exact:true}).click()
  await expect(page.locator('.sc-assistant-receipt')).toContainText('Cloudflare Workers AI')
  expect(calls.threads).toHaveLength(1)
  expect(calls.assistant).toHaveLength(1)
  expect(calls.assistant[0][1]).not.toBe(calls.threads[0])
  expect(calls.checks).toEqual([calls.assistant[0][1]])
  expect(calls.legacy).toHaveLength(0)
})

test('pending first AI question survives Back without automatic resubmission',async({page})=>{
  const calls=await firstQuestion(page)
  await expect(page.getByRole('button',{name:'Check status',exact:true})).toBeEnabled()
  await page.getByRole('button',{name:'New conversation'}).click()
  await expect(page.getByRole('textbox')).toHaveValue('')
  await settings(page)
  await expect(page.getByRole('radio',{name:'External AI when permitted',exact:true})).toBeChecked()
  await settings(page,false)
  await page.goBack()
  await expect(page.getByRole('textbox')).toHaveValue('')
  await expect(page.locator('.sc-chat-transcript > li[data-turn-state]')).toContainText('How much is the final exam worth?')
  await settings(page)
  await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
  await settings(page,false)
  expect(calls.assistant).toHaveLength(1)
  calls.complete()
  await page.getByRole('button',{name:'Check status',exact:true}).click()
  await expect(page.getByText(result.text)).toBeVisible()
  expect(calls.assistant).toHaveLength(1)
  expect(calls.threads).toHaveLength(1)
  expect(calls.legacy).toHaveLength(0)
})

test('optimistic question appears before thread receipt; next draft survives canonical acknowledgement',async({page})=>{
  let release
  const gate=new Promise(resolve=>{release=resolve})
  const calls=await firstQuestion(page,{gate,autoComplete:true})
  const question='How much is the final exam worth?'
  const field=page.getByRole('textbox'), send=page.getByRole('button',{name:'Send',exact:true})
  try {
    await expect(page.locator('.sc-chat-transcript > li[data-turn-state="sending"]')).toContainText(question)
    await expect(field).toHaveValue('')
    await expect(field).toBeEditable()
    await expect(send).toBeDisabled()
    expect(calls.assistant).toHaveLength(0)
    await field.fill('Next draft typed while the first question is sending')
    await field.evaluate(el=>el.form.requestSubmit())
    expect(calls.threads).toHaveLength(1)
    expect(calls.assistant).toHaveLength(0)
  } finally { release() }
  await expect(page).toHaveURL(path)
  await expect(page.getByText(result.text,{exact:true})).toBeVisible()
  await expect(page.locator('.sc-chat-transcript > li[data-turn-state]')).toHaveCount(0)
  await expect(field).toHaveValue('Next draft typed while the first question is sending')
  await expect(send).toBeEnabled()
  expect(calls.assistant).toHaveLength(1)
  expect(calls.assistant[0][0].question).toBe(question)
  expect(calls.checks).toContain(calls.assistant[0][1])
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('unverified full source is a terminal error on the frozen question; next draft stays editable',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'text_incomplete'})
  const field=page.getByRole('textbox')
  await field.fill('Summarize the old syllabus')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  const bubble=page.locator('.sc-chat-transcript > li[data-turn-state="rejected"]')
  await expect(bubble).toContainText('Summarize the old syllabus')
  await expect(bubble.getByRole('alert')).toContainText('Open Course materials to see whether any extracted text is available.')
  await expect(field).toHaveValue('')
  await field.fill('Next question remains a draft')
  await bubble.getByRole('button',{name:'Start a different question'}).click()
  await expect(field).toHaveValue('Next question remains a draft')
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('revoking consent while creating the first thread prevents AI dispatch',async({page})=>{
  let release
  const gate=new Promise(resolve=>{release=resolve})
  const calls=await firstQuestion(page,{gate})
  await settings(page)
  await page.getByRole('button',{name:'Revoke AI consent'}).click()
  await expect.poll(()=>calls.consent.length).toBe(1)
  release()
  await settings(page,false)
  await expect(page).toHaveURL(path)
  await settings(page)
  await expect(page.getByText('Separate consent is required for this AI mode.')).toBeVisible()
  await settings(page,false)
  await expect(page.getByRole('textbox')).toHaveValue('')
  await expect(page.locator('.sc-chat-transcript > li[data-turn-state]')).toContainText('How much is the final exam worth?')
  expect(calls.assistant).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('unproven technical failure checks only the stable key and does not resend',async({page})=>{
  const calls=await firstQuestion(page,{technical:true})
  await expect(page.getByRole('alert')).toContainText('may still be processing')
  await expect(page.getByRole('textbox')).toHaveValue('')
  await expect(page.locator('.sc-chat-transcript > li[data-turn-state]')).toContainText('How much is the final exam worth?')
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('a new verified account and logout cannot recover the previous AI draft',async({page})=>{
  const calls=await firstQuestion(page)
  await expect(page.getByRole('button',{name:'Check status',exact:true})).toBeEnabled()
  await page.route('**/auth/v1/token?**',route=>route.fulfill({json:{
    access_token:'second-fixture', refresh_token:'second-refresh', token_type:'bearer',
    expires_at:Math.floor(Date.now()/1000)+3600, expires_in:3600, user:{id:otherDoc},
  }}))
  await page.route('**/auth/v1/logout**',route=>route.fulfill({status:204}))
  const checked=page.waitForRequest(req=>new URL(req.url()).pathname==='/api/v2/session' &&
    req.headers().authorization==='Bearer second-fixture')
  await page.evaluate(async()=>{
    const {authClient}=await import('/src/features/auth/client.js')
    const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx')
    const {error}=await authClient(authConfig).auth.signInWithIdToken({provider:'google',token:'local-synthetic-id'})
    if(error) throw Error('Fixture login failed')
  })
  await checked
  await expect(page.getByRole('textbox')).toHaveValue('')
  await expect(page.locator('.sc-chat-transcript > li[data-turn-state]')).toHaveCount(0)
  await settings(page)
  await expect(page.getByRole('radio',{name:'Local search only',exact:true})).toBeChecked()
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await settings(page,false)
  await page.getByRole('textbox').fill('Draft for the second login')
  await page.evaluate(async()=>{
    const {authClient}=await import('/src/features/auth/client.js')
    const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx')
    const {error}=await authClient(authConfig).auth.signOut({scope:'local'})
    if(error) throw Error('Fixture logout failed')
  })
  await expect(page.getByRole('link',{name:'Sign in',exact:true}).first()).toBeVisible()
  await expect(page.getByRole('textbox')).toHaveCount(0)
  expect(calls.assistant).toHaveLength(1)
  expect(calls.legacy).toHaveLength(0)
})


test('ordinary Groq requires its own disclosed opt-in and allows a separate withdrawal',async({page})=>{
  const calls=await setup(page,{accepted:true})
  let accepted=false
  const writes=[]
  const notice='ordinary-groq-professional-public-help-v2'
  const digest='3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301'
  await page.route('**/api/v2/chat/privacy/groq',async route=>{
    const request=route.request()
    if (request.method()==='POST') {
      const body=request.postDataJSON()
      writes.push({body,key:request.headers()['idempotency-key']})
      accepted=body.accepted
    }
    return route.fulfill({json:{request_id:'private-fixture',data:{configured:true,accepted,available:true,withdrawable:accepted,
      notice_version:notice,notice_sha256:digest,recipient:'groq-professional-inference-public-help-v2',
      disclosure:{en:'Only pre-reviewed nonpersonal input. Prefix cache expires after inactivity.',
        ru:'Только проверенные неперсональные данные.',kk:'Тек тексерілген дербес емес деректер.'}}}})
  })
  await chooseOrdinary(page)
  await settings(page)
  await page.getByText('Groq privacy',{exact:true}).click()
  await expect(page.getByText('Only pre-reviewed nonpersonal input. Prefix cache expires after inactivity.')).toBeVisible()
  expect(writes).toHaveLength(0)
  await page.getByRole('button',{name:'Allow optional Groq chat',exact:true}).click()
  await expect(page.getByText('Groq consent is active.',{exact:true})).toBeVisible()
  await page.getByRole('button',{name:'Withdraw Groq consent',exact:true}).click()
  await expect(page.getByRole('button',{name:'Allow optional Groq chat',exact:true})).toBeVisible()
  expect(writes.map(w=>w.body)).toEqual([{accepted:true,notice_version:notice,notice_sha256:digest},{accepted:false}])
  expect(writes[0].key).not.toBe(writes[1].key)
  expect(calls.consent).toHaveLength(0)   // no edits to the separate Assistant notice
  expect(calls.legacy).toHaveLength(0)
  expect(calls.assistant).toHaveLength(0)
})


test('paused Groq cannot advertise or accept while earlier consent stays revocable',async({page})=>{
  await setup(page,{accepted:true})
  const writes=[]
  let withdrawable=true
  await page.route('**/api/v2/chat/privacy/groq',async route=>{
    const request=route.request()
    if (request.method()==='POST') {
      writes.push(request.postDataJSON())
      withdrawable=false
    }
    return route.fulfill({json:{request_id:'paused-fixture',data:{configured:withdrawable,
      available:false,accepted:false,withdrawable,notice_version:'ordinary-groq-nonpersonal-v1',
      notice_sha256:'d'.repeat(64),recipient:'groq-personal-inference-short-v1',
      disclosure:{en:'Do not offer while paused.',ru:'Не предлагать.',kk:'Ұсынбау.'}}}})
  })
  await chooseOrdinary(page)
  await settings(page)
  await page.getByText('Groq privacy',{exact:true}).click()
  await expect(page.getByRole('button',{name:'Withdraw Groq consent',exact:true})).toBeVisible()
  await expect(page.getByRole('button',{name:'Allow optional Groq chat',exact:true})).toHaveCount(0)
  await expect(page.getByText('Do not offer while paused.',{exact:true})).toHaveCount(0)
  await page.getByRole('button',{name:'Withdraw Groq consent',exact:true}).click()
  await expect(page.getByText('Groq privacy',{exact:true})).toHaveCount(0)
  expect(writes).toEqual([{accepted:false}])
})

test('late Groq withdrawal keeps the workspace and shows a terminal question, with no automatic retry or history',async({page})=>{
  await setup(page,{accepted:true})
  let sends=0
  await page.route('**/api/v2/threads/'+thread+'/messages',async route=>{
    if (route.request().method()!=='POST') return route.fallback()
    sends++
    return route.fulfill({status:409,json:{request_id:'private-fixture',
      error:{code:'provider_privacy_revoked'}}})
  })
  await chooseOrdinary(page)
  const field=page.getByRole('textbox')
  await field.fill('What was covered?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByRole('alert')).toHaveText('Groq permission changed. This answer was not saved. Local chat is still available.')
  await expect(page.getByRole('heading',{name:'Fixture Classroom'})).toBeVisible()
  await expect(field).toHaveValue('')
  await expect(page.locator('.sc-chat-transcript > li[data-turn-state="rejected"]')).toContainText('What was covered?')
  expect(sends).toBe(1)
  await expect(page.getByText('Ordinary response')).toHaveCount(0)
})

test('approved public Groq questions are course scoped and only fill an empty ordinary draft',async({page})=>{
  const calls=await setup(page,{accepted:true})
  const requests=[]
  const question='How do I withdraw Groq consent?'
  await page.route('**/api/v2/chat/privacy/groq',async route=>{
    expect(route.request().method()).toBe('GET')
    return route.fulfill({json:{request_id:'public-hint-fixture',data:{configured:true,
      accepted:true,available:true,withdrawable:true,notice_version:'ordinary-groq-professional-public-help-v2',
      notice_sha256:'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301',recipient:'groq-professional-inference-public-help-v2',
      disclosure:{en:'Only approved public questions.',ru:'Только публичные вопросы.',kk:'Тек жария сұрақтар.'}}}})
  })
  await page.route('**/api/v2/courses/*/chat/groq-questions',async route=>{
    const {pathname,search}=new URL(route.request().url())
    expect(pathname).toBe('/api/v2/courses/'+course+'/chat/groq-questions')
    expect(search).toBe('')
    expect(route.request().method()).toBe('GET')
    requests.push(1)
    return route.fulfill({json:{request_id:'public-hint-fixture',data:{
      locale:'en',questions:[{id:'withdraw-groq-consent',question}]}}})
  })
  await chooseOrdinary(page)
  await settings(page)
  await page.getByText('Groq privacy',{exact:true}).click()
  const chip=page.getByRole('button',{name:question,exact:true})
  const box=page.getByRole('textbox')
  await expect(chip).toBeVisible()
  await expect(chip).toBeDisabled() // restrictive local scope applies to separate public help dispatch
  await page.getByRole('radio',{name:'External AI when permitted',exact:true}).check()
  await expect(chip).toBeEnabled()
  await settings(page,false)
  await box.fill('Keep my own unsent draft')
  await settings(page)
  await expect(chip).toBeDisabled()
  await settings(page,false)
  await expect(box).toHaveValue('Keep my own unsent draft')
  await box.fill('')
  await settings(page)
  await chip.click()
  await expect(box).toHaveValue(question)
  expect(requests).toHaveLength(1)
  expect(calls.legacy).toHaveLength(0)
  expect(calls.assistant).toHaveLength(0)
  // A later explicit Local choice cancels the pending public-help route,
  // not the user's draft text, even when Auto feature is not built.
  await chooseOrdinary(page)
  await expect(box).toHaveValue(question)
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect.poll(()=>calls.legacy.length).toBe(1)
  expect(calls.legacy[0]).toMatchObject({question,locale:'en',local_only:true})
  expect(calls.assistant).toHaveLength(0)
})


for (const terminal of ['assistant_delivery_uncertain','assistant_invalid_output',
  'assistant_timeout','assistant_provider_limit','assistant_personal_budget_limit','assistant_provider_minute_limit','assistant_unavailable']) {
  test('terminal '+terminal+' automatically uses one authorized same-key local answer',async({page})=>{
    const calls=await setup(page,{accepted:true,terminal,loseLocal:true})
    const field=page.getByRole('textbox')
    const text='What is the final exam weight?'
    await field.fill(text)
    const send=page.getByRole('button',{name:'Send',exact:true})
    await expect(send).toBeEnabled()
    await send.click()
    await expect(page.getByText('From the selected syllabus (local search, no new AI request). The final exam is worth 40%.',{exact:true})).toBeVisible()
    await expect(page.locator('.sc-chat-transcript').getByText(text,{exact:true})).toHaveCount(1)
    await expect(field).toHaveValue('')
    await expect(page.getByText('AI explanation',{exact:true})).toHaveCount(0)
    expect(calls.local).toEqual([calls.assistant[0]])
    expect(calls.assistant).toHaveLength(1)
    expect(calls.legacy).toHaveLength(0)
  })
}

test('fair-share meter refreshes at the actual 05:00 Almaty reset, not only the legacy request reset',async({page})=>{
  await page.clock.install({time:new Date('2026-12-22T23:59:55Z')})
  let next=false
  const calls=await setup(page,{accepted:true,budgetFixture:()=>({
    server_time:next?'2026-12-23T00:00:02Z':'2026-12-22T23:59:55Z',
    resets_at:'2026-12-23T19:00:00Z',
    recipients:[{provider:'cloudflare',model:'@cf/zai-org/glm-4.7-flash',operator:'Cloudflare',
      privacy_summary:'Synthetic Cloudflare provider status fixture.'}],
    budget:{version:1,provider:'cloudflare',resource:'neurons',state:'available',
      remaining_percent:next?100:73,entitlement_units:100,accounted_units:next?0:12,held_units:next?0:15,
      shared_burst_available:true,resets_at:next?'2026-12-24T00:00:00Z':'2026-12-23T00:00:00Z'},
  })})
  const status=page.locator('.sc-v3-quota-strip')
  await expect(status).toContainText('73%')
  const before=calls.reads
  next=true
  await page.clock.fastForward(7000)
  await expect(status).toContainText('100%')
  expect(calls.reads).toBeGreaterThan(before)
  expect(calls.assistant).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('personal budget denial without approved local recovery is terminal, not an ambiguous send',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'assistant_personal_budget_limit',readyLocal:false})
  const field=page.getByRole('textbox')
  await field.fill('What is the final exam weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  const turn=page.locator('.sc-chat-transcript > li[data-turn-state="rejected"]')
  await expect(turn.getByRole('alert')).toContainText('Your daily AI budget is used up.')
  await expect(turn.getByRole('button',{name:'Check status',exact:true})).toHaveCount(0)
  await expect(field).toBeEditable()
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
  expect(calls.excerpts).toHaveLength(0)
})

test('a swept or unproven terminal failure never tries either external or local POST again',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'assistant_delivery_uncertain',readyLocal:false,provisional:'shown'})
  const field=page.getByRole('textbox')
  await field.fill('What is the final exam weight?')
  const send=page.getByRole('button',{name:'Send',exact:true})
  await expect(send).toBeEnabled()
  await send.click()
  await expect(page.getByRole('alert')).toContainText('may still be processing')
  await page.getByRole('button',{name:'Check status',exact:true}).click()
  await expect(page.getByRole('alert')).toContainText('may still be processing')
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.excerpts).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
  await page.getByRole('button',{name:'Start a different question'}).click()
  await expect(field).toHaveValue('')
})

test('a ready receipt followed by a deliberate local close never repeats either POST',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'assistant_delivery_uncertain',localClosed:true})
  await page.getByRole('textbox').fill('What is the final exam weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByRole('alert')).toContainText('Local recovery is not available for this request.')
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(1)
  expect(calls.legacy).toHaveLength(0)
})


test('opaque 504 temporarily shows an excerpt, then replaces it with canonical history on the same key',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'assistant_timeout',readyLocal:false,provisional:'shown'})
  const field=page.getByRole('textbox')
  await field.fill('What is the final exam weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  const excerpt=page.getByRole('status',{name:'Temporary excerpt from the syllabus'})
  await expect(excerpt).toContainText(citation.quote)
  await expect(excerpt).toContainText('Not saved.')
  await expect(page.locator('.sc-chat-transcript > li[data-role="assistant"]')).toHaveCount(0)
  await expect(page.locator('.sc-chat-transcript > li[data-role="user"][data-turn-state]')).toHaveCount(1)
  expect(calls.excerpts).toEqual([[{...calls.assistant[0][0],notice_version:'assistant-v1'},calls.assistant[0][1]]])
  expect(calls.local).toHaveLength(0)
  calls.complete()
  await expect(page.getByText(result.text,{exact:true})).toBeVisible()
  await expect(excerpt).toHaveCount(0)
  await expect(page.locator('.sc-chat-transcript li[data-role="assistant"]')).toHaveCount(1)
  await expect(field).toHaveValue('')
  expect(calls.assistant).toHaveLength(1)
  expect(calls.excerpts).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('opaque 503 with withheld provisional consent keeps the failed original pending',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'assistant_unavailable',readyLocal:false,provisional:'denied'})
  const field=page.getByRole('textbox')
  await field.fill('What is the final exam weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect.poll(()=>calls.excerpts.length).toBe(1)
  await expect(page.getByRole('alert')).toContainText('may still be processing')
  await expect(page.getByRole('status',{name:'Temporary excerpt from the syllabus'})).toHaveCount(0)
  expect(calls.assistant).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('a matching excerpt can honestly be absent without adding assistant history',async({page})=>{
  const calls=await setup(page,{accepted:true,terminal:'assistant_timeout',readyLocal:false,provisional:'empty'})
  await page.getByRole('textbox').fill('What is the final exam weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByRole('status',{name:'Temporary excerpt from the syllabus'})).toContainText('No matching excerpt was found.')
  await expect(page.locator('.sc-chat-transcript > li[data-role="assistant"]')).toHaveCount(0)
  await expect(page.locator('.sc-chat-transcript > li[data-role="user"][data-turn-state]')).toHaveCount(1)
  expect(calls.assistant).toHaveLength(1)
  expect(calls.excerpts).toHaveLength(1)
  expect(calls.local).toHaveLength(0)
})

for (const opaqueFailure of ['http','network']) {
  test('opaque '+opaqueFailure+' only shows an unsaved same-key excerpt, not an AI retry',async({page})=>{
    const calls=await setup(page,{accepted:true,opaqueFailure,readyLocal:false,provisional:'shown'})
    await page.getByRole('textbox').fill('What is the final exam weight?')
    await page.getByRole('button',{name:'Send',exact:true}).click()
    const provisional=page.getByRole('status',{name:'Temporary excerpt from the syllabus'})
    await expect(provisional).toContainText(citation.quote)
    await expect(provisional).toContainText('Not saved.')
    await expect(page.locator('.sc-chat-transcript > li[data-role="assistant"]')).toHaveCount(0)
  await expect(page.locator('.sc-chat-transcript > li[data-role="user"][data-turn-state]')).toHaveCount(1)
    expect(calls.assistant).toHaveLength(1)
    expect(calls.excerpts.map(([,key])=>key)).toEqual([calls.assistant[0][1]])
    expect(calls.checks.every(key=>key===calls.assistant[0][1])).toBe(true)
    expect(calls.local).toHaveLength(0)
    expect(calls.legacy).toHaveLength(0)
  })
}


const drillKeys={
  rate:'11111111-2222-4333-8444-555555555555',
  unavailable:'11111111-2222-4333-8444-555555555556',
  opaque:'11111111-2222-4333-8444-555555555557',
}
const drillPlan={course_id:course,thread_id:thread,document_id:document,question:'What is the final exam weight?',
  operations:drillKeys}

test('signed-in rehearsal arms only a fixed same-thread key via the ordinary Send button',async({page})=>{
  const calls=await setup(page,{terminal:'assistant_provider_minute_limit',qaProbe:drillPlan})
  const box=page.getByRole('textbox')
  const send=page.getByRole('button',{name:'Send',exact:true})
  await expect(page.getByRole('region',{name:'Protected no-transport rehearsal'})).toBeVisible()
  await expect(page.getByRole('button',{name:'Agree to external processing'})).toHaveCount(0)
  await settings(page)
  await expect(page.getByRole('button',{name:'Prepare 429 limit test',exact:true})).toHaveCount(0)
  await page.getByRole('button',{name:'Allow this synthetic rehearsal',exact:true}).click()
  await expect(page.getByRole('button',{name:'Withdraw rehearsal consent',exact:true})).toBeVisible()
  await settings(page,false)
  await box.fill(drillPlan.question)
  await expect(send).toBeDisabled()
  await page.getByRole('button',{name:'Prepare 429 limit test',exact:true}).click()
  await expect(box).toHaveValue(drillPlan.question)
  expect(calls.assistant).toHaveLength(0)
  await box.fill('Another question about the syllabus')
  await expect(send).toBeDisabled()
  await box.fill(drillPlan.question)
  await expect(send).toBeEnabled()
  await send.click()
  await expect(page.getByText('From the selected syllabus (local search, no new AI request). The final exam is worth 40%.')).toBeVisible()
  expect(calls.assistant.map(([,key])=>key)).toEqual([drillKeys.rate])
  expect(calls.local.map(([,key])=>key)).toEqual([drillKeys.rate])
  expect(calls.legacy).toHaveLength(0)
  await expect(page.getByRole('button',{name:'Prepare 429 limit test',exact:true})).toBeDisabled()
})

test('rehearsal plan for a different thread cannot arm or send',async({page})=>{
  const calls=await setup(page,{accepted:true,qaProbe:{...drillPlan,thread_id:otherDoc}})
  await expect(page.getByRole('region',{name:'Protected no-transport rehearsal'})).toBeVisible()
  await page.getByRole('textbox').fill(drillPlan.question)
  await expect(page.getByRole('button',{name:'Prepare 429 limit test',exact:true})).toHaveCount(0)
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
  await page.getByRole('textbox').evaluate(el=>el.form.requestSubmit())
  expect(calls.assistant).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})

test('first-party rehearsal opaque case uses its own key only for one temporary excerpt',async({page})=>{
  const calls=await setup(page,{accepted:true,opaqueFailure:'http',provisional:'shown',qaProbe:drillPlan})
  await page.getByRole('button',{name:'Prepare opaque 503 test',exact:true}).click()
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByRole('status',{name:'Temporary excerpt from the syllabus'})).toContainText('Not saved.')
  await expect(page.locator('.sc-chat-transcript > li[data-role="assistant"]')).toHaveCount(0)
  await expect(page.locator('.sc-chat-transcript > li[data-role="user"][data-turn-state]')).toHaveCount(1)
  expect(calls.assistant.map(([,key])=>key)).toEqual([drillKeys.opaque])
  expect(calls.excerpts.map(([,key])=>key)).toEqual([drillKeys.opaque])
  expect(calls.local).toHaveLength(0)
  expect(calls.legacy).toHaveLength(0)
})


for (const accepted of [false,true]) {
  test('changed document version blocks assistant admission but never blocks withdrawal: '+accepted,async({page})=>{
    const calls=await setup(page,{staleInventory:true,accepted})
    const status=page.locator('.sc-v3-status')
    await expect(status).toContainText('Material changed · check again')
    const box=page.getByRole('textbox')
    await box.fill('Read only the current version')
    await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
    await box.evaluate(el=>el.form.requestSubmit())
    await settings(page)
    if (accepted) {
      await page.getByRole('button',{name:'Revoke AI consent'}).click()
      await expect.poll(()=>calls.consent.length).toBe(1)
      expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:false})
    } else {
      await expect(page.getByRole('button',{name:'Agree to external processing'})).toBeDisabled()
      expect(calls.consent).toHaveLength(0)
    }
    expect(calls.assistant).toHaveLength(0)
    expect(calls.legacy).toHaveLength(0)
  })
}


test('D4-SAFE unavailable primary does not misrepresent a fresh live preference; explicit Local records veto',async({page})=>{
 const calls=await setup(page,{first:true,off:true})
 await settings(page)
 const external=page.getByRole('radio',{name:'External AI when permitted',exact:true})
 const local=page.getByRole('radio',{name:'Local search only',exact:true})
 await expect(external).toBeChecked();await expect(external).toBeDisabled()
 await local.check();await expect(local).toBeChecked()
 const key='sc-chat-local-mode-v1:'+JSON.stringify(['d1111111-1111-4111-8111-111111111111',course,null])
 expect(await page.evaluate(k=>localStorage.getItem(k),key)).toBe('local')
 await settings(page,false);await page.reload();await settings(page)
 await expect(local).toBeChecked()
 expect(calls.assistant).toHaveLength(0);expect(calls.consent).toHaveLength(0)
})
