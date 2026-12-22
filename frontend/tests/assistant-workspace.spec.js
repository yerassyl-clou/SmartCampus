import {test,expect} from '@playwright/test'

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

async function setup(page,{off=false,legacy=false,accepted=false,stale=false,hiddenSource=false,followUp=true}={}) {
  await page.addInitScript(()=>localStorage.setItem('sb-127-auth-token',JSON.stringify({
    access_token:'test-access',refresh_token:'test-refresh',token_type:'bearer',
    expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'fake'},
  })))
  const calls={assistant:[],legacy:[],consent:[],reads:0,source:0}
  let current=accepted, rows=[], recentPermission=false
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
      if (legacy) return error(404,'not_found')
      return reply({available:!off,follow_up_references:!off&&followUp,notice_version:off?null:'assistant-v1',used:off?null:rows.length,
        daily_limit:15,resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00',
        consent:{accepted:current&&!stale,has_unrevoked:current,
          notice_version:current?(stale?'assistant-old':'assistant-v1'):null,
          include_recent_context:recentPermission,include_tasks:false},
        recipients:off?[]:[operatingFixture],
      })
    }
    if (url.pathname.endsWith('/assistant/consent')) {
      calls.consent.push([req.postDataJSON(),req.headers()['idempotency-key']])
      current=req.postDataJSON().accepted
      recentPermission=current && req.postDataJSON().include_recent_context === true
      return reply({contentfree:true})
    }
    if (url.pathname.endsWith('/assistant/messages')) {
      calls.assistant.push([req.postDataJSON(),req.headers()['idempotency-key']])
      if (calls.assistant.length===1) return error(409,'send_pending')
      rows=[hiddenSource ? {id:message,role:'assistant',text:'[Source removed]',locale:'en',
        kind:'insufficient',citations:[]} : result]
      return reply(result)
    }
    if (url.pathname.endsWith('/messages')) {
      if (req.method()==='POST') {
        calls.legacy.push(req.postDataJSON())
        const ordinary={id:'77777777-7777-4777-8777-777777777777',role:'assistant',locale:'en',
          text:'Ordinary response',citations:[],kind:'insufficient'}
        rows=[...rows,ordinary]
        return reply(ordinary)
      }
      return reply({items:rows,next_cursor:null})
    }
    if (url.pathname.endsWith('/threads')) return reply({items:[{id:thread,course_id:course}],next_cursor:null})
    if (url.pathname.endsWith('/documents')) return reply({items:[
      {id:document,title:'Syllabus for one course '+ 'long-name '.repeat(20),version:1,status:'ready'},
      {id:otherDoc,title:'Second syllabus',version:1,status:'processing'},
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
  await page.goto(path)
  await expect(page.getByRole('heading',{name:'Fixture Classroom'})).toBeVisible()
  await expect(page.getByRole('textbox')).toBeVisible()
  return calls
}

test('explicit consent, specific document, exact request retry and canonical source history',async({page})=>{
  const calls=await setup(page)
  await page.getByRole('checkbox',{name:'AI for syllabus',exact:true}).check()
  await expect(page.getByText('Approved operator',{exact:true})).toBeVisible()
  await expect(page.getByText('Fixture data policy.')).toBeVisible()
  const choice=page.getByRole('combobox',{name:'Syllabus',exact:true})
  await expect(choice).toBeEnabled()
  await page.getByRole('textbox').fill('What is the final grade weight?')
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
  await choice.selectOption(otherDoc)
  await expect(page.getByRole('button',{name:'Agree to external processing'})).toBeDisabled()
  await choice.selectOption(document)
  await expect(page.getByRole('checkbox',{name:/Allow numbered references/})).not.toBeChecked()
  await expect(page.getByRole('checkbox',{name:/Allow sending titles/})).toHaveCount(0)
  expect(calls.assistant).toHaveLength(0)
  await page.getByRole('button',{name:'Agree to external processing'}).click()
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeEnabled()
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:true,include_recent_context:false,include_tasks:false})
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByRole('textbox')).toHaveValue('What is the final grade weight?')
  await page.getByRole('button',{name:'Retry',exact:true}).click()
  await expect(page.getByText(result.text)).toBeVisible()
  await expect(page.getByText('AI today · 1 of 15')).toBeVisible()
  expect(calls.assistant).toHaveLength(2)
  expect(calls.assistant[0]).toEqual(calls.assistant[1])
  expect(calls.assistant[0][0]).toEqual({question:'What is the final grade weight?',locale:'en',document_id:document,include_recent_context:false})
  expect(calls.legacy).toHaveLength(0)
  await page.getByRole('button',{name:'Open source'}).click()
  await expect(page.getByRole('dialog')).toContainText(citation.quote)
  await page.keyboard.press('Escape')
  await page.reload()
  await expect(page.getByText(result.text)).toBeVisible()
  await expect(page.getByRole('checkbox',{name:'AI for syllabus',exact:true})).not.toBeChecked()
  const details=page.getByText('AI service and model',{exact:true})
  await details.click()
  await expect(page.locator('.sc-assistant-receipt')).toContainText(result.model)
  await expect(page.getByText('Supported by the syllabus',{exact:true})).toBeVisible()
  await page.getByRole('textbox').fill('Use the ordinary chat again')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText('Ordinary response')).toBeVisible()
  await expect(details).toHaveCount(1)
  await expect(page.locator('.sc-assistant-receipt')).toContainText(result.model)
  expect(calls.assistant).toHaveLength(2)
})

test('canonical source removal is not overridden by metadata in POST',async({page})=>{
  await setup(page,{accepted:true,hiddenSource:true})
  await page.getByRole('checkbox',{name:'AI for syllabus',exact:true}).check()
  await page.getByRole('combobox',{name:'Syllabus',exact:true}).selectOption(document)
  await page.getByRole('textbox').fill('What is the final grade weight?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await page.getByRole('button',{name:'Retry',exact:true}).click()
  await expect(page.getByText('[Source removed]',{exact:true})).toBeVisible()
  await expect(page.getByText('AI service and model',{exact:true})).toHaveCount(0)
  await expect(page.getByRole('button',{name:'Open source'})).toHaveCount(0)
})

test('old 404 backend remains ordinary, with no assistant writes',async({page})=>{
  const calls=await setup(page,{legacy:true})
  await expect.poll(()=>calls.reads).toBeGreaterThan(0)
  await expect(page.getByRole('checkbox',{name:'AI for syllabus',exact:true})).toHaveCount(0)
  await page.getByRole('textbox').fill('Use the old chat')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect(page.getByText('Ordinary response')).toBeVisible()
  expect(calls.legacy).toEqual([{question:'Use the old chat',locale:'en'}])
  expect(calls.assistant).toHaveLength(0)
})

test('existing consent can be revoked with feature off',async({page})=>{
  const calls=await setup(page,{off:true,accepted:true})
  const revoke=page.getByRole('button',{name:'Revoke AI consent'})
  await expect(revoke).toBeVisible()
  await revoke.click()
  await expect(revoke).toHaveCount(0)
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:false})
  expect(calls.assistant).toHaveLength(0)
})

test('stale separate consent stays revocable even when the feature is off',async({page})=>{
  const calls=await setup(page,{off:true,accepted:true,stale:true})
  const revoke=page.getByRole('button',{name:'Revoke AI consent'})
  await expect(revoke).toBeVisible()
  await revoke.click()
  await expect(revoke).toHaveCount(0)
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-old',accepted:false})
  expect(calls.assistant).toHaveLength(0)
})

test('long syllabus names and localized assistant fit supported viewport widths',async({page})=>{
  await setup(page)
  const names={en:'AI for syllabus',ru:'ИИ по силлабусу',kk:'Силлабусқа арналған ЖИ'}
  for (const [locale,name] of Object.entries(names)) {
    await page.locator('header select').selectOption(locale)
    const toggle=page.getByRole('checkbox',{name,exact:true})
    if (!await toggle.isChecked()) await toggle.check()
    for (const width of [360,390,768,1440]) {
      await page.setViewportSize({width,height:740})
      await expect(toggle).toBeVisible()
      expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    }
  }
})


test('follow-ups add just one opt-in flag and accurately disclose source lines',async({page})=>{
  const calls=await setup(page)
  await page.getByRole('checkbox',{name:'AI for syllabus',exact:true}).check()
  await page.getByRole('combobox',{name:'Syllabus',exact:true}).selectOption(document)
  await expect(page.getByText(/Previous questions, answers and tasks are never sent/)).toBeVisible()
  await page.getByRole('checkbox',{name:/Allow numbered references/}).check()
  await page.getByRole('button',{name:'Agree to external processing'}).click()
  const thisQuestion=page.getByRole('checkbox',{name:/Use previously cited syllabus lines/})
  await expect(thisQuestion).not.toBeChecked()
  await thisQuestion.check()
  await page.getByRole('textbox').fill('And how long does it last?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect.poll(()=>calls.assistant.length).toBe(1)
  expect(calls.assistant[0][0]).toEqual({question:'And how long does it last?',locale:'en',
    document_id:document,include_recent_context:true})
  expect(calls.consent[0][0]).toEqual({notice_version:'assistant-v1',accepted:true,
    include_recent_context:true,include_tasks:false})
  await page.getByRole('button',{name:'Retry',exact:true}).click()
  await expect.poll(()=>calls.assistant.length).toBe(2)
  expect(calls.assistant[1]).toEqual(calls.assistant[0])
  await expect(thisQuestion).not.toBeChecked()
  await page.getByRole('textbox').fill('What about attendance?')
  await page.getByRole('button',{name:'Send',exact:true}).click()
  await expect.poll(()=>calls.assistant.length).toBe(3)
  expect(calls.assistant[2][0].include_recent_context).toBe(false)
})

test('mixed-version backend does not promise or offer continuity',async({page})=>{
  await setup(page,{followUp:false})
  await page.getByRole('checkbox',{name:'AI for syllabus',exact:true}).check()
  await expect(page.getByText(/This mode does not send earlier chat messages/)).toBeVisible()
  await expect(page.getByRole('checkbox',{name:/Allow numbered references/})).toHaveCount(0)
})
