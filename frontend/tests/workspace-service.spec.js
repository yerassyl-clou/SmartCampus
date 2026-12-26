import { test, expect } from '@playwright/test'
import { createChatClient } from '../src/features/chat/chatClient.js'
import { matchRoute } from '../src/app/v2Routes.js'

const course = '00000000-0000-4000-8000-000000000001'
const thread = '00000000-0000-4000-8000-000000000002'
const readyPage = {items:[{id:crypto.randomUUID(),title:'Outline.pdf',version:1,status:'ready'}],next_cursor:null}
async function settings(page, open=true) {
  const sheet=page.locator('dialog.sc-v3-sheet')
  if(open && !await sheet.isVisible()) await page.locator('.sc-v3-status').click()
  if(!open && await sheet.isVisible()) await page.keyboard.press('Escape')
  if(open) {
    await expect(sheet).toBeVisible()
    const legacy=sheet.locator('.sc-ai-menu-providers > details').filter({has:page.locator('.sc-usage')})
    if(await legacy.count()&&!await legacy.evaluate(el=>el.open)) await legacy.locator(':scope > summary').click()
  } else await expect(sheet).toBeHidden()
}


test('thread identity and source chunk are preserved', async () => {
  expect(matchRoute('/app/courses/'+course+'/chats/'+thread).params).toEqual({courseId:course,threadId:thread})
  const client = createChatClient((_,path) => path)
  expect(await client.getSource(course,{chunkId:thread})).toBe('/documents/'+course+'/source?chunk_id='+thread)
  await expect(client.getSource(course)).rejects.toThrow()
})

test.beforeEach(async ({page}) => {
  await page.setViewportSize({width:360,height:740})
  await page.addInitScript(() => {
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      access_token:'test-access', refresh_token:'test-refresh', token_type:'bearer',
      expires_at:Math.floor(Date.now()/1000)+3600, user:{id:'d2222222-2222-4222-8222-222222222222'},
    }))
  })
})

test('stale notice blocks courses until server confirms acceptance', async ({page}) => {
  let accepted = false
  const requests = []
  await page.route('**/api/v2/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    requests.push(path)
    expect(request.headers().authorization).toBe('Bearer test-access')
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    if (path === '/api/v2/session') return reply({
      verified:true, allowed_mode:'workspace', role:'student', current_notice_version:'v2',
      notice_version:accepted?'v2':'v1', consent_state:accepted?'accepted':'stale',
    })
    if (path === '/api/v2/session/consent') {
      expect(request.postDataJSON()).toEqual({accepted:true,notice_version:'v2'})
      expect(request.headers()['idempotency-key']).toBeTruthy()
      accepted = true
      return reply({})
    }
    expect(accepted).toBe(true)
    return reply({items:[{id:course,name:'Design studio'}],next_cursor:null})
  })
  await page.goto('/app/courses')
  const accept = page.getByRole('button',{name:'Accept and continue'})
  await expect(accept).toBeVisible()
  expect(requests.every(path=>path==='/api/v2/session')).toBe(true)
  await accept.click()
  await expect(page.getByRole('link',{name:'Design studio'})).toBeVisible()
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
  await page.goto('/app/admin')
  await expect(page.getByText('Access denied')).toBeVisible()
  expect(requests.some(path=>path.includes('/admin'))).toBe(false)
})

test('course reader keeps the exact verified citation across pane and locale changes', async ({page}) => {
  const citation = {
    document_id:'00000000-0000-4000-8000-000000000003',
    chunk_id:'00000000-0000-4000-8000-000000000004',
    page_or_section:'Section 3', quote:'Final assignment [1]',
  }
  await page.route('**/api/v2/**', async route => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    const rows = (...items) => reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply({
      verified:true, allowed_mode:'workspace', role:'student',
      current_notice_version:'v1', notice_version:'v1', consent_state:'accepted',
    })
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Physics'})
    if (path.endsWith('/threads')) return rows({id:thread,course_id:course})
    if (path.endsWith('/messages')) return rows({
      id:'00000000-0000-4000-8000-000000000005',text:'Read section three. «Final assignment [1]»',
      kind:'grounded',role:'assistant',locale:'en',citations:[citation],
    })
    if (path.endsWith('/source')) {
      expect(url.searchParams.get('chunk_id')).toBe(citation.chunk_id)
      return reply(citation)
    }
    return rows()
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  await expect(page.getByRole('heading',{name:'Physics'})).toBeVisible()
  const answer = page.locator('.sc-chat-transcript p')
  await expect(answer).toContainText('Final assignment [1]')
  await expect(answer.locator('mark')).toHaveCount(0)
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  await expect(page.locator('#work-documents')).toBeVisible()
  const rechecked = page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/session'))
  await page.evaluate(()=>window.dispatchEvent(new Event('visibilitychange')))
  await rechecked
  await expect(page.locator('#work-documents')).toBeVisible()
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  const open = page.getByRole('button',{name:'Open source'})
  await open.click()
  await expect(page.getByRole('dialog')).toContainText(citation.quote)
  await page.keyboard.press('Escape')
  await expect(open).toBeFocused()
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true})))
  await expect(page.locator('.sc-rail')).toBeHidden()
  await page.reload()
  await expect(open).toBeVisible()
  for (const width of [320,375,841,1440]) {
    await page.setViewportSize({width,height:850})
    for (const locale of ['en','kk','ru']) {
      await page.locator('header select').selectOption(locale)
      await expect(page.getByText('Read section three.')).toBeVisible()
      expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width)
    }
  }
})

test('processing survives reload, reads status only, and every cited row opens separately', async ({page}) => {
  const document_id = '00000000-0000-4000-8000-000000000003'
  const citations = ['Practice | 25%', 'Final exam | 75%'].map((quote,index) => ({
    document_id, quote, chunk_id:'00000000-0000-4000-8000-00000000000' + (index + 4),
    page_or_section:'page:8,row:' + (index + 1),
  }))
  const writes = []
  const opened = []
  let releaseSource
  const answer = [
    'Practice [2] — «Practice | 25%» [1]',
    '«Grade «F (Fail)». «Literal [1]\nException» [1][2]',
    'Quiz «Ch. [1]\ncontinued» — 25% [1]',
    'Rule and qualification in the source — «Grade «F (Fail)». «However, see «Extensions» [1]\nfor exceptions.» [1][2]',
    'Rule and qualification in the source — «SIS assessment: «Essay». «Submit online.» [1]\nLate submissions are not accepted». «However, see policy [1]\nfor approved extensions.» [2]',
    'Rule and qualification in the source — «miss more than 25% of classes [1]\nreceive «F (Fail)». «However, medical absences are exempt.» [1]',
    'Rule and qualification in the source — «SIS assessment» late submissions are not accepted». «However, extensions are possible.» [2]',
    'Final exam [2]',
  ].join('\n')
  const holdSource = new Promise(resolve=>{ releaseSource=resolve })
  let ready = false
  await page.route('**/api/v2/**', async route => {
    const req = route.request()
    const url = new URL(req.url())
    const path = url.pathname
    if (req.method() !== 'GET') writes.push(path)
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    const rows = (...items) => reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply({
      verified:true, allowed_mode:'workspace', role:'student',
      current_notice_version:'v1', notice_version:'v1', consent_state:'accepted',
    })
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Art workshop'})
    if (path.endsWith('/documents')) return rows({
      id:document_id,title:'outline.pdf',version:1,status:ready?'ready':'processing',
    })
    if (path.endsWith('/threads')) return rows({id:thread,course_id:course})
    if (path.endsWith('/messages')) return rows({
      id:'00000000-0000-4000-8000-000000000006',text:answer,
      kind:'grounded',role:'assistant',locale:'en',citations,
    })
    if (path.endsWith('/source')) {
      const id = url.searchParams.get('chunk_id')
      if (!id) {
        await holdSource
        return reply(citations[0])
      }
      opened.push(id)
      return reply(citations.find(c => c.chunk_id === id))
    }
    return rows()
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  for (let i=0; i<2; i++) {
    const documents = page.locator('button[aria-controls="work-documents"]')
    await documents.click()
    await page.locator('header select').selectOption('ru')
    await expect(page.locator('.sc-document-state')).toHaveText('Обрабатываем документ')
    if (!i) await page.reload()
  }
  ready = true
  await expect(page.locator('.sc-document-state')).toHaveText('Готов к вопросам', {timeout:7500})
  const request = page.waitForRequest(req=>new URL(req.url()).pathname.endsWith('/source'))
  const sourceAction = page.locator('#documents .sc-work-list li .sc-actions button').first()
  await sourceAction.click()
  await request
  await page.locator('button[aria-controls="work-chat"]').click()
  const sources = page.locator('.sc-chat-sources > button')
  await expect(sources).toHaveCount(2)
  const reply = page.locator('.sc-chat-transcript p')
  await expect(reply).toHaveText(answer)
  expect(await reply.textContent()).toBe(answer)
  await expect(reply.locator('mark')).toHaveCount(0)
  await expect(sources.locator('mark')).toHaveText(['[1]', '[2]'])
  const composer = page.locator('#sc-chat-question')
  await composer.fill('Question about page eight')
  releaseSource()
  await expect(sourceAction).toBeEnabled()
  await expect(page.locator('dialog[open]')).toHaveCount(0)
  for (const [index, citation] of citations.entries()) {
    await expect(sources.nth(index)).toContainText('[' + (index + 1) + '] outline.pdf · Стр. 8')
    await sources.nth(index).click()
    await expect(page.getByRole('dialog').locator('mark')).toHaveText(citation.quote)
    await page.keyboard.press('Escape')
    await expect(sources.nth(index)).toBeFocused()
    await expect(composer).toHaveValue('Question about page eight')
  }
  // Returning to a visible tab rechecks access and remounts the workspace.
  const refreshed = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/messages'))
  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')))
  await refreshed
  await expect(composer).toHaveValue('Question about page eight')
  const replaced = page.waitForResponse(r => new URL(r.url()).pathname.endsWith('/messages'))
  await page.evaluate(() => {
    const key = 'sb-127-auth-token'
    const session = JSON.parse(localStorage.getItem(key))
    session.access_token = 'different-test-access'
    localStorage.setItem(key, JSON.stringify(session))
    window.dispatchEvent(new Event('visibilitychange'))
  })
  await replaced
  await expect(composer).toHaveValue('')
  expect(opened).toEqual(citations.map(c => c.chunk_id))
  expect(writes).toEqual([])
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(360)
})

test('mobile profile keeps edits on failure and translates the fallback', async ({page}) => {
  let first = true
  await page.route('**/api/v2/**', async route => {
    const req = route.request()
    if (req.url().endsWith('/session')) return route.fulfill({json:{data:{
      verified:true, allowed_mode:'workspace', role:'student', current_notice_version:'v2',
      notice_version:'v2', consent_state:'accepted', email:'owner@example.test',
      display_name:'Студент', name_source:'default',
    }}})
    expect(req.method()).toBe('PATCH')
    expect(req.url()).toMatch(/\/api\/v2\/profile$/)
    expect(req.postDataJSON()).toEqual({display_name:'Қайрат'})
    if (first) {
      first = false
      return route.fulfill({status:503,json:{error:{code:'storage_unavailable'}}})
    }
    return route.fulfill({json:{request_id:'ok',data:{display_name:'Қайрат',name_source:'manual'}}})
  })
  await page.goto('/app/profile')
  const field = page.getByRole('textbox')
  await expect(field).toHaveValue('Student')
  await expect(page.getByText('owner@example.test')).toBeVisible()
  await page.getByRole('combobox').selectOption('ru')
  await expect(field).toHaveValue('Студент')
  await field.fill('А'.repeat(81))
  await page.getByRole('button',{name:'Сохранить'}).click()
  await expect(page.getByRole('alert')).toContainText('80')
  await field.fill('Қайрат')
  await page.getByRole('button',{name:'Сохранить'}).click()
  await expect(page.getByRole('alert')).toContainText('Не удалось')
  await expect(field).toHaveValue('Қайрат')
  await page.getByRole('combobox').selectOption('kk')
  await page.getByRole('button',{name:'Сақтау'}).click()
  await expect(page.getByRole('status')).toHaveText('Есім сақталды')
  await expect(page.locator('.sc-identity strong')).toHaveText('Қайрат')
  await expect(page.locator('.sc-profile-summary span')).toHaveText('Қ')
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(360)
})

const acceptedSession = {
  verified:true, allowed_mode:'workspace', role:'student',
  current_notice_version:'v2', notice_version:'v2', consent_state:'accepted',
}

test('a same-day neighbor is never mutated, and course management returns focus', async ({page}) => {
  const rows = ['Interviews','Fieldwork'].map((title,i)=>({
    id:'00000000-0000-4000-8000-00000000000'+(i+6), course_id:course,
    date:'2027-01-15', state:'upcoming', completed:false, title, origin:'manual',
  }))
  const writes = []
  await page.route('**/api/v2/**', route=>{
    const req = route.request()
    const path = new URL(req.url()).pathname
    const reply = data=>route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Research'})
    if (req.method()==='PATCH') {
      writes.push([path,req.postDataJSON()])
      return reply({...rows[1],completed:true,state:'completed'})
    }
    return reply({items:path.endsWith('/deadlines')?rows:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course)
  const actions = page.getByRole('button',{name:'Course actions'})
  await expect(page.getByRole('button',{name:'Delete course'})).toHaveCount(0)
  await actions.focus()
  await page.keyboard.press('Enter')
  await page.getByRole('button',{name:'Rename course'}).click()
  await expect(page.getByRole('dialog').getByRole('textbox')).toHaveValue('Research')
  await page.keyboard.press('Escape')
  await expect(actions).toBeFocused()
  await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
  await page.getByRole('button',{name:/Mark complete.*Fieldwork/}).click()
  await expect(page.getByRole('button',{name:/Reopen deadline.*Fieldwork/})).toBeFocused()
  await expect(page.getByRole('button',{name:/Mark complete.*Interviews/})).toBeVisible()
  expect(writes).toEqual([['/api/v2/deadlines/'+rows[1].id,{completed:true}]])
})

async function gatedDeadlineFixture(page) {
  let rows = ['Interviews','Fieldwork'].map((title,i)=>({
    id:'00000000-0000-4000-8000-00000000000'+(i+6), course_id:course,
    date:'2027-01-15', state:'upcoming', completed:false, title, origin:'manual',
  }))
  const target=rows[1].id, pathForTarget='/api/v2/deadlines/'+target
  const writes=[],releases=[]
  await page.route('**/api/v2/**',async route=>{
    const req=route.request(), path=new URL(req.url()).pathname
    const reply=data=>route.fulfill({json:{request_id:'test',data}})
    if(path.endsWith('/session')) return reply(acceptedSession)
    if(path.endsWith('/courses/'+course)) return reply({id:course,name:'Research'})
    if(req.method()==='PATCH') {
      const payload=req.postDataJSON()
      expect(path).toBe(pathForTarget)
      writes.push([path,payload])
      await new Promise(resolve=>releases.push(resolve))
      const saved={...rows[1],completed:payload.completed,state:payload.completed?'completed':'upcoming'}
      rows=[rows[0],saved]
      return reply(saved)
    }
    return reply({items:path.endsWith('/deadlines')?rows:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course)
  await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
  return {writes,releases,pathForTarget}
}

test('keyboard completion and reopening restore the exact moved row after a gated receipt',async({page})=>{
  const {writes,releases,pathForTarget}=await gatedDeadlineFixture(page)
  const complete=page.getByRole('button',{name:/Mark complete.*Fieldwork/})
  const reopen=page.getByRole('button',{name:/Reopen deadline.*Fieldwork/})
  try {
    await complete.focus()
    await page.keyboard.press('Enter')
    await expect(complete).toBeDisabled()
    await expect.poll(()=>writes.length).toBe(1)
    releases[0]()
    await expect(reopen).toBeFocused()
    await expect(reopen).toBeEnabled()
    await page.keyboard.press('Enter')
    await expect(reopen).toBeDisabled()
    await expect.poll(()=>writes.length).toBe(2)
    releases[1]()
    await expect(complete).toBeFocused()
    await expect(complete).toBeEnabled()
    await expect(page.getByRole('button',{name:/Mark complete.*Interviews/})).toBeVisible()
    expect(writes).toEqual([[pathForTarget,{completed:true}],[pathForTarget,{completed:false}]])
  } finally {releases.forEach(release=>release())}
})

for(const move of ['focus-then-blur','outside-pointer','window-blur','pane-navigation']) {
  test(`gated deadline receipt respects deliberate ${move} instead of restoring stale focus`,async({page})=>{
    const {writes,releases,pathForTarget}=await gatedDeadlineFixture(page)
    const complete=page.getByRole('button',{name:/Mark complete.*Fieldwork/})
    const reopen=page.getByRole('button',{name:/Reopen deadline.*Fieldwork/})
    try {
      await complete.click()
      await expect(complete).toBeDisabled()
      await expect.poll(()=>writes.length).toBe(1)
      if(move==='focus-then-blur') {
        const other=page.getByRole('button',{name:'Course actions',exact:true})
        await other.focus()
        await expect(other).toBeFocused()
        await other.evaluate(el=>el.blur())
        await expect.poll(()=>page.evaluate(()=>document.activeElement?.tagName)).toBe('BODY')
      } else if(move==='outside-pointer') {
        await page.getByText('Interviews',{exact:true}).click()
        // Chromium may focus the enclosing tabindex=-1 main after the
        // pointer gesture. Blur it to exercise a genuine lost-focus BODY.
        await page.evaluate(()=>document.activeElement?.blur())
        await expect.poll(()=>page.evaluate(()=>document.activeElement?.tagName)).toBe('BODY')
      } else if(move==='window-blur') {
        await page.evaluate(()=>window.dispatchEvent(new Event('blur')))
        await expect.poll(()=>page.evaluate(()=>document.activeElement?.tagName)).toBe('BODY')
      } else {
        await page.getByRole('button',{name:'Chat',exact:true}).click()
        await expect(page.locator('#work-chat')).toHaveAttribute('data-active','true')
      }
      releases[0]()
      if(move==='pane-navigation') {
        await expect(page.locator('.sc-notice')).toBeVisible()
        await expect(page.locator('#work-chat')).toHaveAttribute('data-active','true')
        await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
      }
      await expect(reopen).toBeVisible()
      await expect(reopen).toBeEnabled()
      await expect(reopen).not.toBeFocused()
      if(move!=='pane-navigation') await expect.poll(()=>page.evaluate(()=>document.activeElement?.tagName)).toBe('BODY')
      await expect(page.getByRole('button',{name:/Mark complete.*Interviews/})).toBeVisible()
      expect(writes).toEqual([[pathForTarget,{completed:true}]])
    } finally {releases.forEach(release=>release())}
  })
}

test('wide passage rejects mismatches, retries and restores the transcript and draft', async ({page})=>{
  await page.setViewportSize({width:1440,height:900})
  const citation = {document_id:course,chunk_id:thread,quote:'Check section four.',page_or_section:'page:4'}
  let requests = 0
  await page.route('**/api/v2/**', route=>{
    const url = new URL(route.request().url())
    const path = url.pathname
    const reply = data=>route.fulfill({json:{request_id:'test',data}})
    const rows = items=>reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Physics '.repeat(10).trim()})
    if (path.endsWith('/threads')) return rows([{id:thread,course_id:course}])
    if (path.endsWith('/messages')) return rows(Array.from({length:12},(_,i)=>({
      id:crypto.randomUUID(),text:'Answer '+i+' [1]',role:'assistant',locale:'en',kind:'grounded',citations:[citation],
    })))
    if (path.endsWith('/source')) {
      expect(url.searchParams.get('chunk_id')).toBe(thread)
      return reply(++requests===1 ? {...citation,chunk_id:course,quote:'Wrong passage'} :
        {...citation, quote:'Context. '.repeat(125)+citation.quote})
    }
    return rows([])
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  const field = page.getByRole('textbox',{name:'Question'})
  await field.fill('Keep my draft')
  const list = page.locator('.sc-conversation-scroll')
  const source = page.getByRole('button',{name:'Open source'}).nth(4)
  await source.scrollIntoViewIfNeeded()
  const scroll = await list.evaluate(el=>el.scrollTop)
  expect(scroll).toBeGreaterThan(0)
  await source.click()
  const reader = page.getByRole('dialog')
  await expect(reader.getByRole('alert')).toBeVisible()
  await expect(reader).not.toContainText('Wrong passage')
  await reader.getByRole('button',{name:'Retry'}).click()
  await expect(reader.getByRole('button',{name:'Close'})).toBeFocused()
  await expect(reader.locator('blockquote mark')).toHaveText(citation.quote)
  expect(await reader.evaluate(el=>el.matches(':modal'))).toBe(false)
  await page.keyboard.press('Escape')
  await expect(source).toBeFocused()
  await expect.poll(()=>list.evaluate(el=>el.scrollTop)).toBe(scroll)
  await expect(field).toHaveValue('Keep my draft')
  await expect(field).toBeInViewport({ratio:1})
  expect(requests).toBe(2)
  await source.click()
  const mark = reader.locator('blockquote mark')
  await expect(mark).toHaveText(citation.quote)
  await mark.scrollIntoViewIfNeeded()
  await expect(mark).toBeInViewport()
  const next = page.getByRole('button',{name:'Open source'}).nth(10)
  await next.scrollIntoViewIfNeeded()
  await next.click()
  await expect(next).toHaveAttribute('aria-expanded','true')
  await expect(mark).toHaveText(citation.quote)
  await expect(next).toBeInViewport()
  await page.keyboard.press('Escape')
  await expect(next).toBeFocused()
  await next.click()
  await expect(reader).toBeVisible()
  const other = page.locator('button[aria-controls="work-chat"]')
  await other.click()
  await expect(reader).toHaveCount(0)
  await expect(other).toBeFocused()
  await expect(next).toBeInViewport()
  await page.setViewportSize({width:320,height:500})
  await page.locator('.sc-long-title').click()
  await expect.poll(()=>list.evaluate(el=>el.clientHeight)).toBeGreaterThanOrEqual(110)
  await field.scrollIntoViewIfNeeded()
  await expect(field).toBeInViewport({ratio:1})
})

for (const width of [375,1440]) {
  for (const failure of ['truncated HTTP 201','lost transport']) {
    test(`new chat recovers after ${failure} without duplication at ${width}px`, async ({page})=>{
      await page.setViewportSize({width,height:850})
      const coursePath = '/app/courses/'+course
      const threadPath = coursePath+'/chats/'+thread
      const attempts = []
      const persisted = new Map()
      const navigations = []
      page.on('framenavigated', frame=>{
        if (frame === page.mainFrame() && new URL(frame.url()).pathname.startsWith(coursePath+'/chats/')) {
          navigations.push(new URL(frame.url()).pathname)
        }
      })
      await page.route('**/api/v2/**', async route=>{
        const req = route.request()
        const path = new URL(req.url()).pathname
        const reply = (data,status=200)=>route.fulfill({status,json:{request_id:'test',data}})
        const threadsPath = '/api/v2/courses/'+course+'/threads'
        if (path.endsWith('/documents')) return reply(readyPage)
        if (path.endsWith('/messages')) {
          const answer = {id:course,role:'assistant',text:'Received',locale:'en',kind:'insufficient',citations:[]}
          if (req.method()==='POST') {
            expect(req.postDataJSON()).toEqual({question:'First question',locale:'en'})
            return reply(answer)
          }
          return reply({items:[answer],next_cursor:null})
        }
        if (req.method()==='POST') {
          expect(path).toBe(threadsPath)
          expect(req.postDataJSON()).toEqual({})
          const key = req.headers()['idempotency-key']
          expect(key).toMatch(/^[0-9a-f-]{36}$/i)
          attempts.push(key)
          if (!persisted.has(key)) persisted.set(key,{id:persisted.size?crypto.randomUUID():thread,course_id:course})
          // A server write happened before the first response was interrupted.
          if (attempts.length===1) {
            if (failure==='lost transport') return route.abort('failed')
            return route.fulfill({status:201,contentType:'application/json',body:'{"data":'})
          }
          return reply(persisted.get(key),201)
        }
        if (path.endsWith('/session')) return reply(acceptedSession)
        if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Literature'})
        return reply({items:path===threadsPath?[...persisted.values()]:[],next_cursor:null})
      })
      await page.goto(coursePath)
      await page.getByRole('textbox').fill('First question')
      expect(attempts).toEqual([])
      await page.getByRole('button',{name:'Send',exact:true}).click()
      await expect(page.getByText('The chat could not be created.',{exact:true})).toBeVisible()
      expect(new URL(page.url()).pathname).toBe(coursePath)
      expect(attempts).toHaveLength(1)
      expect(persisted.size).toBe(1)
      expect(navigations).toEqual([])

      const editor=page.getByRole('textbox')
      await expect(editor).toHaveValue('')
      await editor.fill('A separate draft after thread creation failed')
      await page.getByRole('button',{name:'Retry',exact:true}).click()
      await expect(page).toHaveURL(url=>url.pathname===threadPath)
      await expect(page.getByText('Received',{exact:true})).toBeVisible()
      await expect(editor).toHaveValue('A separate draft after thread creation failed')
      await expect(editor).toBeEditable()
      expect(attempts).toEqual([attempts[0],attempts[0]])
      expect([...persisted.values()]).toEqual([{id:thread,course_id:course}])
      expect(navigations).toEqual([threadPath])
    })
  }
}

test('exhausted AI allows chat; ambiguous delivery uses readback without another POST', async ({page})=>{
  await page.clock.install({time:new Date('2026-12-18T04:00:00Z')})
  const keys = []
  const messages = []
  const reads = []
  let settled=false
  const answer={id:crypto.randomUUID(),role:'assistant',text:'Local response',kind:'insufficient',citations:[],locale:'en'}
  await page.route('**/api/v2/**', async route=>{
    const req = route.request()
    const path = new URL(req.url()).pathname
    const reply = data=>route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/documents')) return reply(readyPage)
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Literature'})
    if (path.endsWith('/usage')) return reply({daily_limit:15,used:15,server_time:'2026-12-18T04:00:00Z',resets_at:'2026-12-18T19:00:00Z'})
    if (req.method()==='POST') {
      keys.push(req.headers()['idempotency-key'])
      if (keys.length===1) return route.abort()
      return route.fulfill({status:429,json:{error:{code:'chat_rate_limit'}}})
    }
    if (path.endsWith('/messages')) {
      const key=req.headers()['idempotency-key']
      if (key) reads.push(key)
      return reply({items:settled?messages:[],next_cursor:null,...(settled&&key===keys[0]?{acknowledged_id:answer.id}:{})})
    }
    return reply({items:path.endsWith('/threads')?[{id:thread,course_id:course}]:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  await settings(page)
  await expect(page.getByText(/Local answers still work/)).toBeVisible()
  const usage = page.locator('.sc-usage details')
  await expect(usage.locator('summary')).toContainText('15/15')
  await usage.locator('summary').click()
  for (const [locale, expected] of [
    ['ru','Остаток личного лимита — 0. Общая квота'],
    ['kk','Жеке шегіңізден қалғаны — 0. Ортақ квота'],
    ['en','Your remaining allowance is 0. The shared quota'],
  ]) {
    await settings(page,false)
    await page.locator('header select').selectOption(locale)
    await settings(page)
    await expect(usage.locator('small')).toBeVisible()
    await expect(usage.locator('small')).toContainText(expected)
  }
  await usage.locator('summary').click()
  const field = page.getByRole('textbox')
  await settings(page,false)
  await field.fill('When is the exam?')
  await field.dispatchEvent('keydown',{key:'Enter', keyCode:229, bubbles:true, cancelable:true})
  await field.dispatchEvent('keydown',{key:'Enter', repeat:true, bubbles:true, cancelable:true})
  await expect(field).toBeEditable()
  expect(keys).toHaveLength(0)
  await page.getByRole('button',{name:'Send'}).click()
  const pending=page.locator('.sc-chat-transcript > li[data-turn-state="pending"]')
  await expect(pending).toContainText('When is the exam?')
  await expect(pending.getByRole('alert')).toContainText('will not be sent again')
  await expect(field).toHaveValue('')
  await field.fill('Rejected draft')
  const status=pending.getByRole('button',{name:'Check status'})
  await status.click()
  await expect(status).toBeEnabled()
  expect(keys).toHaveLength(1)
  expect(reads.every(key=>key===keys[0])).toBe(true)
  messages.push({id:crypto.randomUUID(),role:'user',text:'When is the exam?'},answer)
  settled=true
  await status.click()
  await expect(page.getByText('Local response')).toBeVisible()
  await expect(page.locator('.sc-chat-transcript').getByText('When is the exam?',{exact:true})).toHaveCount(1)
  await expect(field).toHaveValue('Rejected draft')
  expect(keys).toHaveLength(1)
  await page.getByRole('button',{name:'Send'}).click()
  const rejected=page.locator('.sc-chat-transcript > li[data-turn-state="rejected"]')
  await expect(rejected.getByRole('alert')).toBeVisible()
  await expect(rejected).toContainText('Rejected draft')
  await expect(field).toBeEditable()
  await expect(field).toHaveValue('')
  await field.fill('Preserve the next draft')
  const refreshed = page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/messages'))
  await page.evaluate(()=>window.dispatchEvent(new Event('visibilitychange')))
  await refreshed
  await expect(field).toHaveValue('Preserve the next draft')
  expect(keys).toHaveLength(2)
  expect(keys[0]).not.toBe(keys[1])
})

test('operator can recover a failed report and distinguish no test run from empty', async ({page})=>{
  let reads=0
  await page.route('**/api/v2/**', route=>{
    const url=new URL(route.request().url())
    if (url.pathname.endsWith('/session')) return route.fulfill({json:{data:{...acceptedSession,role:'admin'}}})
    if (url.searchParams.has('synthetic')) return route.fulfill({status:404,json:{error:{code:'not_found'}}})
    if (++reads===1) return route.fulfill({status:503,json:{error:{code:'storage_unavailable'}}})
    return route.fulfill({json:{request_id:'test',data:[]}})
  })
  await page.goto('/app/admin')
  await expect(page.getByRole('alert')).toContainText('Could not load')
  await page.getByRole('button',{name:'Retry'}).click()
  await expect(page.getByText('No data for this report.')).toBeVisible()
  await page.getByRole('button',{name:'Synthetic run'}).click()
  await expect(page.getByText('No test run configured')).toBeVisible()
  await expect(page.getByRole('button',{name:'Registered accounts'})).not.toHaveAttribute('aria-pressed',/.+/)
  await expect(page.getByRole('table')).toHaveCount(0)
})

test('a deadline outage cannot hide the chat and retry leaves the draft intact', async ({page})=>{
  let attempts=0
  await page.route('**/api/v2/**',route=>{
    const path=new URL(route.request().url()).pathname
    const reply=data=>route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'History'})
    if (path.endsWith('/deadlines') && ++attempts===1) return route.fulfill({status:503,json:{error:{code:'unavailable'}}})
    return reply({items:path.endsWith('/threads')?[{id:thread,course_id:course}]:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  const field = page.getByRole('textbox')
  await field.fill('Keep this question')
  await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
  await expect(page.getByRole('alert')).toContainText('Could not load deadlines')
  await page.getByRole('button',{name:'Retry'}).click()
  await expect(page.getByText('No confirmed deadlines for this course yet.')).toBeVisible()
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  await expect(field).toHaveValue('Keep this question')
  expect(attempts).toBe(2)
})

test('a failed deadline toggle rolls back, then retries only the intended assignment', async ({page}) => {
  const task = { id:thread, course_id:course, title:'Field notes', date:'2027-01-15',
    state:'upcoming', completed:false, origin:'manual' }
  const attempts = []
  let release
  const wait = new Promise(resolve => { release = resolve })
  await page.route('**/api/v2/**', async route => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Research'})
    if (req.method()==='PATCH') {
      expect(path).toBe('/api/v2/deadlines/'+thread)
      attempts.push(req.headers()['idempotency-key'])
      if (attempts.length===1) {
        await wait
        return route.fulfill({status:503,json:{error:{code:'unavailable'}}})
      }
      if (attempts.length===2) return reply(task)
      return reply({...task,completed:true,state:'completed'})
    }
    return reply({items:path.endsWith('/deadlines')?[task]:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course)
  await expect(page.getByRole('link',{name:'All deadlines'})).toBeVisible()
  await page.getByRole('button',{name:'Course deadlines'}).click()
  const toggle = page.locator('#service-deadline-'+thread)
  await toggle.click()
  await expect(toggle).toBeDisabled()
  await expect(toggle.locator('span')).toHaveAttribute('data-checked','true')
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  release()
  await expect(page.getByRole('alert')).toContainText('Field notes')
  await page.getByRole('button',{name:'Course deadlines'}).click()
  await expect(page.getByRole('alert')).toContainText('could not be confirmed')
  await expect(toggle.locator('span')).toHaveAttribute('data-checked','false')
  await page.getByRole('button',{name:'Retry'}).click()
  await expect(page.getByRole('alert')).toContainText('changed')
  await expect(toggle).toBeFocused()
  await toggle.click()
  await expect(toggle).toHaveAttribute('aria-label', /Reopen deadline/)
  await expect(toggle).toBeFocused()
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(attempts).toHaveLength(3)
  expect(attempts[2]).not.toBe(attempts[1])
  expect(attempts[0]).toBeTruthy()
  expect(attempts[1]).toBe(attempts[0])
})

test('usage has distinct unavailable and near-limit states without blocking the draft', async ({page}) => {
  await page.clock.install({time:new Date('2026-12-20T04:00:00Z')})
  let available = false
  await page.route('**/api/v2/**', route => {
    const path = new URL(route.request().url()).pathname
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/documents')) return reply(readyPage)
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Statistics'})
    if (path.endsWith('/usage')) return available
      ? reply({daily_limit:17,used:15,server_time:'2026-12-20T04:00:00Z',resets_at:'2026-12-20T19:00:00Z'})
      : route.fulfill({status:503,json:{error:{code:'unavailable'}}})
    return reply({items:path.endsWith('/threads')?[{id:thread,course_id:course}]:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  await settings(page)
  const usage = page.locator('.sc-usage')
  await expect(usage).toContainText('AI usage unavailable')
  await expect(usage).not.toContainText('0/')
  await settings(page,false)
  await page.getByRole('textbox').fill('Keep this question')
  available = true
  await settings(page)
  await usage.getByRole('button').click()
  await expect(usage).toContainText('15/17')
  await expect(usage).toContainText('Nearly at the limit')
  await expect(usage.locator('small')).toBeHidden()
  await usage.locator('summary').press('Enter')
  await expect(usage.locator('small')).toContainText('Your remaining allowance is 2.')
  await expect(usage.locator('small')).toContainText('midnight in Almaty')
  await settings(page,false)
  await expect(page.getByRole('textbox')).toHaveValue('Keep this question')
  await expect(page.getByRole('button',{name:'Send'})).toBeEnabled()
})

test('a delayed answer respects the current reading position and a single submit', async ({page}) => {
  await page.clock.install({time:new Date('2026-12-20T04:00:00Z')})
  await page.setViewportSize({width:1280,height:720})
  const messages = Array.from({length:40}, (_,i) => ({id:crypto.randomUUID(),role:'user',text:'Question '+i}))
  let writes = 0
  let release
  const wait = new Promise(resolve => { release = resolve })
  await page.route('**/api/v2/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/documents')) return reply(readyPage)
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Physics'})
    if (request.method()==='POST') {
      writes++
      await wait
      messages.push({id:crypto.randomUUID(),role:'assistant',text:'A new answer',kind:'insufficient',citations:[],locale:'en'})
      return reply(messages.at(-1))
    }
    if (path.endsWith('/usage')) return reply({daily_limit:10,used:writes,server_time:'2026-12-20T04:00:00Z',resets_at:'2026-12-20T19:00:00Z'})
    return reply({items:path.endsWith('/threads')?[{id:thread,course_id:course}]:path.endsWith('/messages')?messages:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  const list = page.locator('.sc-conversation-scroll')
  await expect(list.locator('li').last()).toBeInViewport()
  await page.getByRole('textbox').fill('Next question')
  await page.getByRole('textbox').press('Enter')
  await page.getByRole('textbox').press('Enter')
  const sending=page.locator('.sc-chat-transcript > li[data-turn-state="sending"]').getByRole('status')
  await expect(sending).toHaveText('Sending…')
  await expect(sending).toBeVisible()
  await list.focus()
  await page.keyboard.press('Home')
  await expect.poll(()=>list.evaluate(node=>node.scrollTop)).toBe(0)
  release()
  await expect(list).toContainText('A new answer')
  await settings(page)
  await expect(page.locator('.sc-usage')).toContainText('1/10')
  await settings(page,false)
  await expect.poll(()=>list.evaluate(node=>node.scrollTop)).toBe(0)
  expect(writes).toBe(1)
})

test('retry reads the original report until an operator explicitly replaces it', async ({page}) => {
  const calls = []
  await page.addInitScript(id => {
    history.replaceState({scReport:{id, synthetic:false}}, '')
  },thread)
  await page.route('**/api/v2/**', route=>{
    const req = route.request()
    const url = new URL(req.url())
    if (url.pathname.endsWith('/session')) return route.fulfill({json:{data:{...acceptedSession, role:'admin'}}})
    calls.push([req.method(),url.searchParams.get('snapshot_id')])
    return route.fulfill({status:503,json:{error:{code:'storage_unavailable'}}})
  })
  await page.goto('/app/admin')
  await page.getByRole('button',{name:'Retry'}).click()
  await expect.poll(()=>calls).toEqual([['GET',thread],['GET',thread]])
  await page.getByRole('button',{name:'New snapshot'}).click()
  await expect.poll(()=>calls.at(-1)).toEqual(['POST',null])
})

test('editing a deadline confirms a lost completion receipt without reversing it', async ({page})=>{
  const task = { id:thread, course_id:course, title:'Field notes', date:'2027-01-15',
    state:'upcoming', completed:false, origin:'manual' }
  const writes = []
  await page.route('**/api/v2/**',route=>{
    const req = route.request()
    const path = new URL(req.url()).pathname
    const reply = data=>route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Research'})
    if (req.method()==='PATCH') {
      writes.push(req.postDataJSON())
      if (writes.length===1) return route.abort()
      return reply({...task, ...req.postDataJSON(), completed:true, state:'completed'})
    }
    return reply({items:path.endsWith('/deadlines')?[task]:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course)
  await page.getByRole('button',{name:'Course deadlines'}).click()
  const toggle = page.locator('#service-deadline-'+thread)
  await toggle.click()
  await expect(page.getByRole('button',{name:'Retry'})).toBeVisible()
  await page.getByRole('button',{name:/Deadline actions.*Field notes/}).click()
  await page.getByRole('button',{name:'Edit deadline'}).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('textbox',{name:'Title'}).fill('Revised notes')
  await dialog.getByRole('button',{name:'Save'}).click()
  await expect(toggle).toHaveAttribute('aria-label',/Reopen deadline.*Revised notes/)
  await expect(page.getByRole('button',{name:'Retry'})).toHaveCount(0)
  expect(writes).toEqual([{completed:true},{title:'Revised notes',date:task.date}])
})

for (const fault of ['lost send receipt','failed history read']) {
  test('first question survives '+fault+' and navigation without a second logical write',async({page})=>{
    await page.setViewportSize({width:1280,height:820})
    const path='/app/courses/'+course
    const posts=[]
    const turns=[]
    const threads=[]
    const answer={id:crypto.randomUUID(),role:'assistant',kind:'insufficient',locale:'en',citations:[],text:'A verified response'}
    let failed=false
    let reads=0
    await page.route('**/api/v2/**',async route=>{
      const req=route.request()
      const url=new URL(req.url())
      const key=req.headers()['idempotency-key']
      const reply=data=>route.fulfill({json:{request_id:'test',data}})
      const rows=items=>reply({items,next_cursor:null})
      if(url.pathname.endsWith('/session'))return reply(acceptedSession)
      if(url.pathname.endsWith('/'+course))return reply({id:course,name:'Statistics'})
      if(url.pathname.endsWith('/documents')){
        if(!url.searchParams.has('cursor'))return reply({items:[],next_cursor:'second'})
        return rows([...readyPage.items,{id:thread,title:'New lecture.pdf',version:1,status:'processing'}])
      }
      if(req.method()==='POST'){
        posts.push({key,body:req.postDataJSON()})
        if(url.pathname.endsWith('/threads')){
          threads.push({id:thread,course_id:course})
          return reply(threads[0])
        }
        expect(url.pathname).toBe('/api/v2/threads/'+thread+'/messages')
        threads[0].preview=req.postDataJSON().question
        turns.push({id:crypto.randomUUID(),role:'user',text:req.postDataJSON().question},answer)
        if(fault==='lost send receipt')return route.abort()
        return reply(answer)
      }
      if(url.pathname.endsWith('/threads'))return rows(threads)
      if(url.pathname.endsWith('/messages')){
        reads++
        if(fault==='failed history read' && !failed){
          failed=true
          return route.fulfill({status:503,json:{error:{code:'unavailable'}}})
        }
        const acknowledged_id=key && key===posts[1].key ? answer.id : undefined
        return reply({items:turns,next_cursor:null,acknowledged_id})
      }
      if(url.pathname.endsWith('/usage'))return reply({used:turns.length/2,daily_limit:50,server_time:'2026-12-20T04:00:00Z',resets_at:'2026-12-20T19:00:00Z'})
      return rows([])
    })
    await page.goto(path)
    await expect(page.locator('.sc-availability:visible')).toContainText('New lecture.pdf')
    await page.getByText('What topics are covered?').click()
    const field=page.getByRole('textbox')
    await expect(field).toHaveValue('What topics are covered?')
    await expect(field).toBeFocused()
    await field.fill('How   is my grade calculated?')
    expect(posts).toEqual([])
    const node=await field.elementHandle()
    await field.evaluate(el=>{el.form.requestSubmit();el.form.requestSubmit()})
    await expect(page).toHaveURL(path+'/chats/'+thread)
    if(fault==='failed history read')await page.getByRole('button',{name:'Retry',exact:true}).click()
    await expect(page.locator('.sc-chat-transcript')).toContainText(answer.text)
    await expect(field).toHaveValue('')
    expect(await node.evaluate(el=>el.isConnected)).toBe(true)
    expect(reads).toBe(failed?2:1)
    expect(posts.map(p=>p.body)).toEqual([{},{question:'How   is my grade calculated?',locale:'en'}])
    expect(new Set(posts.map(p=>p.key)).size).toBe(2)
    await field.fill('Existing draft')
    await page.getByRole('button',{name:'New conversation'}).click()
    await expect(field).toHaveValue('')
    await field.fill('New draft')
    await page.goBack()
    await expect(field).toHaveValue('Existing draft')
    await page.goForward()
    await expect(field).toHaveValue('New draft')
    await page.locator('.sc-v3-history').click()
    await page.getByRole('link',{name:'How is my grade calculated?'}).click()
    await expect(field).toHaveValue('Existing draft')
    await page.reload()
    await expect(page.locator('.sc-chat-transcript')).toContainText(answer.text)
    await expect(field).toHaveValue('')
    expect(posts).toHaveLength(2)
    expect(threads).toHaveLength(1)
  })
}

test('latest activity, direct link, upload menu, last deletion and failed status are independent',async({page})=>{
  const newer=crypto.randomUUID()
  const threads=[{id:thread,course_id:course,title:'Personal title',activity_rank:2},
    {id:newer,course_id:course,preview:'Latest topic',activity_rank:1}]
  let removed=false
  let fail=true
  const writes=[]
  await page.route('**/api/v2/**',route=>{
    const req=route.request()
    const path=new URL(req.url()).pathname
    const reply=data=>route.fulfill({json:{request_id:'test',data}})
    const rows=items=>reply({items,next_cursor:null})
    if(path.endsWith('/session'))return reply(acceptedSession)
    if(path.endsWith('/'+course))return reply({id:course,name:'Physics'})
    if(path.endsWith('/assistant/status'))return reply({available:false,notice_version:null,used:null,daily_limit:15,
      resets_at:'2026-12-25T00:00:00+05:00',server_time:'2026-12-24T15:00:00+05:00',recipients:[]})
    if(req.method()!=='GET')writes.push(req.method())
    if(req.method()==='DELETE'){removed=true;return reply({status:'deleted'})}
    if(path.endsWith('/threads'))return rows(threads)
    if(path.endsWith('/messages'))return rows([{id:crypto.randomUUID(),role:'user',text:path.includes(newer)?'Latest topic':'Original topic'}])
    if(path.endsWith('/documents')){
      if(fail)return route.fulfill({status:503,json:{error:{code:'unavailable'}}})
      return removed?rows([]):reply(readyPage)
    }
    return rows([])
  })
  await page.goto('/app/courses/'+course)
  await expect(page).toHaveURL('/app/courses/'+course+'/chats/'+newer)
  await expect(page.locator('#work-chat [role=alert]')).toBeVisible()
  await expect(page.getByText('Add your first material')).toHaveCount(0)
  fail=false
  await page.locator('#work-chat [role=alert] button').click()
  await expect(page.locator('.sc-v3-document:visible')).toContainText('Outline.pdf')
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  await expect(page.locator('.sc-chat-transcript')).toContainText('Original topic')
  await page.locator('.sc-v3-history').click()
  await expect(page.getByRole('link',{name:'Personal title'})).toBeVisible()
  await page.keyboard.press('Escape')
  const field=page.getByRole('textbox')
  await field.fill('Keep me')
  const plus=page.getByRole('button',{name:'Add a file to this course'})
  await plus.click()
  await page.keyboard.press('Escape')
  await expect(plus).toBeFocused()
  await plus.click()
  await page.getByRole('button',{name:'Upload material'}).click()
  await expect(page.getByRole('button',{name:'Choose a file'})).toBeFocused()
  await page.getByRole('button',{name:'Cancel'}).click()
  await expect(field).toHaveValue('Keep me')
  await plus.click()
  await page.getByRole('button',{name:'Course materials'}).click()
  await page.getByRole('button',{name:/File actions/}).click()
  await page.getByRole('button',{name:'Delete document'}).click()
  await page.locator('dialog button[type=submit]').click()
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  await expect(field).toHaveValue('Keep me')
  await expect(page.getByRole('button',{name:'Send',exact:true})).toBeDisabled()
  await expect(page.locator('.sc-chat-transcript')).toContainText('Original topic')
  expect(writes).toEqual(['DELETE'])
})

for (const fault of ['saved','not saved','ack on wrong page']) {
  test('first question with malformed successful response · '+fault, async ({page})=>{
    await page.setViewportSize(fault==='saved'?{width:1440,height:900}:{width:390,height:844})
    const path='/app/courses/'+course
    const creates=[],sends=[],reads=[]
    let settled=fault==='saved'
    const answer={id:crypto.randomUUID(),role:'assistant',kind:'insufficient',locale:'en',citations:[],text:'Canonical answer'}
    const row={id:thread,course_id:course}
    const question='What is the final deadline?'
    await page.route('**/api/v2/**',async route=>{
      const req=route.request()
      const url=new URL(req.url())
      const key=req.headers()['idempotency-key']
      const reply=data=>route.fulfill({json:{request_id:'test',data}})
      const rows=items=>reply({items,next_cursor:null})
      if(url.pathname.endsWith('/session'))return reply(acceptedSession)
      if(url.pathname.endsWith('/'+course))return reply({id:course,name:'Statistics'})
      if(url.pathname.endsWith('/documents'))return reply(readyPage)
      if(url.pathname.endsWith('/threads')){
        if(req.method()==='GET')return rows(creates.length?[row]:[])
        creates.push(key)
        return reply(row)
      }
      if(url.pathname.endsWith('/messages')){
        expect(url.pathname).toBe('/api/v2/threads/'+thread+'/messages')
        if(req.method()==='POST'){
          sends.push({key,body:req.postDataJSON()})
          return reply({id:answer.id,role:'assistant',text:null})
        }
        reads.push(key)
        if(!settled && fault==='not saved')return rows([])
        if(!settled && fault==='ack on wrong page'){
          if(!url.searchParams.has('cursor'))return reply({items:[],next_cursor:'2',acknowledged_id:answer.id})
          return rows([answer])
        }
        return reply({items:[answer],next_cursor:null,acknowledged_id:key===sends[0].key?answer.id:undefined})
      }
      return rows([])
    })
    await page.goto(path)
    const field=page.getByRole('textbox')
    await field.fill(question)
    await field.evaluate(el=>{el.form.requestSubmit();el.form.requestSubmit()})
    await expect(page).toHaveURL(path+'/chats/'+thread)
    await expect.poll(()=>reads.length).toBeGreaterThan(0)
    if(fault!=='saved'){
      const pending = page.locator('.sc-chat-transcript > li[data-turn-state="pending"]')
      await expect(pending).toContainText(question)
      await expect(field).toHaveValue('')
      await expect(field).toBeEditable()
      await page.getByRole('button',{name:'New conversation'}).click()
      await expect(field).toHaveValue('')
      await page.goBack()
      await expect(field).toHaveValue('')
      await expect(pending).toContainText(question)
      expect(sends).toHaveLength(1)
      settled=true
      await pending.getByRole('button',{name:'Check status',exact:true}).click()
      await expect(pending).toHaveCount(0)
    }
    await expect(page.locator('.sc-chat-transcript')).toContainText(answer.text)
    await expect(field).toHaveValue('')
    expect(creates).toHaveLength(1)
    expect(sends).toHaveLength(1)
    expect(sends[0].key).toBeTruthy()
    expect(creates[0]).not.toBe(sends[0].key)
    for(const send of sends)expect(send).toEqual({key:sends[0].key,body:{question,locale:'en'}})
    expect(new Set(reads)).toEqual(new Set([sends[0].key]))
  })
}

test('private route code loads during the session check without prefetching private data', async ({page}) => {
  let releaseSession
  const pending = new Promise(resolve => { releaseSession = resolve })
  const seen = []
  await page.route('**/api/v2/**', async route => {
    const path = new URL(route.request().url()).pathname
    seen.push(path)
    if (path === '/api/v2/session') {
      await pending
      return route.fulfill({status:403, json:{error:{code:'workspace_access_denied'}}})
    }
    return route.fulfill({json:{request_id:'performance-test',data:{items:[],next_cursor:null}}})
  })
  const session = page.waitForRequest(r => new URL(r.url()).pathname === '/api/v2/session')
  const staticBundle = page.waitForResponse(r => /\/ServicePage(?:\.jsx|-[-\w]+\.js)$/.test(new URL(r.url()).pathname))
  try {
    await page.goto('/app/courses', {waitUntil:'domcontentloaded'})
    await Promise.all([session, staticBundle])
    expect(seen.length).toBeGreaterThan(0)
    expect(seen.every(path => path === '/api/v2/session')).toBe(true)
    await expect(page.getByRole('navigation',{name:'Workspace'})).toHaveCount(0)
  } finally {
    releaseSession()
  }
  await expect(page.getByText('Access denied')).toBeVisible()
  expect(seen.every(path => path === '/api/v2/session')).toBe(true)
})

test('global deadlines reads the course labels and deadline page in parallel', async ({page}) => {
  let releaseCourses
  const heldCourses = new Promise(resolve => { releaseCourses = resolve })
  const seen = []
  await page.route('**/api/v2/**', async route => {
    const path = new URL(route.request().url()).pathname
    seen.push(path)
    const reply = data => route.fulfill({json:{request_id:'performance-test',data}})
    if (path === '/api/v2/session') return reply({
      verified:true, allowed_mode:'workspace', role:'student', current_notice_version:'v1',
      notice_version:'v1', consent_state:'accepted',
    })
    if (path === '/api/v2/courses') {
      await heldCourses
      return reply({items:[{id:course,name:'Parallel test course'}],next_cursor:null})
    }
    if (path === '/api/v2/deadlines') return reply({items:[{
      id:thread,course_id:course,title:'Parallel test deadline',date:'2027-01-31',
      completed:false,state:'upcoming',origin:'manual',
    }],next_cursor:null})
    throw new Error('Unexpected workspace request')
  })
  const courseRead = page.waitForRequest(r => new URL(r.url()).pathname === '/api/v2/courses')
  const deadlineRead = page.waitForRequest(r => new URL(r.url()).pathname === '/api/v2/deadlines')
  try {
    await page.goto('/app/deadlines', {waitUntil:'domcontentloaded'})
    await Promise.all([courseRead, deadlineRead])
    expect(seen[0]).toBe('/api/v2/session')
  } finally {
    releaseCourses()
  }
  await expect(page.getByText('Parallel test deadline',{exact:true})).toBeVisible()
  await expect(page.getByRole('link',{name:'Parallel test course',exact:true})).toBeVisible()
  expect(seen.filter(path => path !== '/api/v2/session').sort()).toEqual(['/api/v2/courses','/api/v2/deadlines'])
})

test('chat reads required document status but lazily opens deadline and candidate tabs', async ({page})=>{
  const doc=crypto.randomUUID()
  const suggestion={
    id:crypto.randomUUID(),course_id:course,literal:'January 30',title:'Review this suggested date',
    date:'2027-01-30',source:{document_id:doc,chunk_id:crypto.randomUUID(),page_or_section:'paragraph:1',quote:'Due on January 30'},
  }
  const durable={id:crypto.randomUUID(),course_id:course,title:'Confirmed by receipt',date:suggestion.date,
    completed:false,state:'upcoming',origin:'document'}
  const calls={docs:0,candidates:0,dates:0,writes:[]}
  let materialsOpen=false, datesOpen=false
  const earlyReads=[]
  await page.route('**/api/v2/**',async route=>{
    const req=route.request()
    const path=new URL(req.url()).pathname
    const reply=data=>route.fulfill({json:{request_id:'lazy-fixture',data}})
    const rows=(...items)=>reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Lazy tab course'})
    if (path.endsWith('/documents')) {
      calls.docs++
      return rows({id:doc,title:'Local fixture.docx',status:'ready',version:1})
    }
    if (path.endsWith('/candidates')) {
      calls.candidates++
      if (!materialsOpen) earlyReads.push('candidates')
      // The mock deliberately repeats the just-reviewed candidate on revisit.
      return rows(suggestion)
    }
    if (path.endsWith('/deadlines')) {
      calls.dates++
      if (!datesOpen) earlyReads.push('deadlines')
      return rows(durable)
    }
    if (path.endsWith('/candidates/'+suggestion.id+'/confirm')) {
      expect(req.method()).toBe('POST')
      calls.writes.push(req.headers()['idempotency-key'])
      return reply(durable)
    }
    return rows()
  })
  await page.goto('/app/courses/'+course)
  const editor=page.locator('#sc-chat-question')
  await editor.fill('Keep the same unsent question')
  await expect(page.locator('#work-chat').getByText('Local fixture.docx',{exact:true})).toBeVisible()
  expect(calls.docs).toBeGreaterThan(0)
  expect(calls.dates).toBe(0)
  expect(calls.candidates).toBe(0)

  materialsOpen=true
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  const row=page.locator('#work-documents').getByText(suggestion.title,{exact:true})
  await expect(row).toBeVisible()
  expect(calls.candidates).toBe(1)
  expect(calls.dates).toBe(0)

  await page.locator('#work-documents').getByRole('button',{name:'Confirm',exact:true}).click()
  await page.getByRole('dialog').getByRole('button',{name:'Confirm',exact:true}).click()
  await expect(row).toHaveCount(0)
  expect(calls.writes).toHaveLength(1)
  expect(calls.writes[0]).toMatch(/^[a-f0-9-]{36}$/)
  materialsOpen=false
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  await expect(editor).toHaveValue('Keep the same unsent question')

  datesOpen=true
  await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
  await expect(page.locator('#work-deadlines').getByText(durable.title,{exact:true})).toBeVisible()
  expect(calls.dates).toBe(1)
  datesOpen=false

  const refreshed=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/candidates'))
  materialsOpen=true
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  await refreshed
  await expect(page.locator('#work-documents .sc-work-result')).toHaveCount(0)
  expect(calls.candidates).toBe(2)
  expect(earlyReads).toEqual([])
  expect(calls.writes).toHaveLength(1)
})

test('candidate errors are deferred, retry only that read and never wipe the chat draft', async({page})=>{
  const doc=crypto.randomUUID()
  let docs=0,candidates=0,deadlineReads=0
  await page.route('**/api/v2/**',route=>{
    const path=new URL(route.request().url()).pathname
    const reply=data=>route.fulfill({json:{request_id:'lazy-fixture',data}})
    const rows=(...items)=>reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Lazy retry course'})
    if (path.endsWith('/documents')) {
      docs++
      return rows({id:doc,title:'Ready.docx',status:'ready',version:1})
    }
    if (path.endsWith('/candidates') && ++candidates===1) return route.fulfill({status:503,json:{error:{code:'unavailable'}}})
    if (path.endsWith('/deadlines')) deadlineReads++
    return rows()
  })
  await page.goto('/app/courses/'+course)
  const editor=page.locator('#sc-chat-question')
  await editor.fill('Keep me after retry')
  expect(candidates).toBe(0)
  expect(deadlineReads).toBe(0)
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  const materials=page.locator('#work-documents')
  await expect(materials.getByText('Deadline suggestions could not be loaded.')).toBeVisible()
  const before=docs
  const retry=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/candidates'))
  await materials.getByRole('button',{name:'Retry',exact:true}).click()
  await retry
  await expect(materials.getByRole('alert')).toHaveCount(0)
  expect(candidates).toBe(2)
  expect(docs).toBe(before)
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  await expect(editor).toHaveValue('Keep me after retry')
  expect(deadlineReads).toBe(0)
})

test('switching away aborts old deadline pagination before new tab readback', async({page})=>{
  const doc=crypto.randomUUID()
  const date='2027-01-31'
  const row=title=>({id:crypto.randomUUID(),course_id:course,title,date,completed:false,state:'upcoming',origin:'manual'})
  const first=row('First deadline page'),current=row('Current first deadline'),old=row('Stale second page')
  let listReads=0,moreReads=0,release,lateSettled
  const held=new Promise(resolve=>{release=resolve})
  const late=new Promise(resolve=>{lateSettled=resolve})
  await page.route('**/api/v2/**',async route=>{
    const url=new URL(route.request().url())
    const path=url.pathname
    const reply=data=>route.fulfill({json:{request_id:'lazy-fixture',data}})
    const rows=(...items)=>reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Deadline pagination'})
    if (path.endsWith('/documents')) return rows({id:doc,title:'Ready.docx',status:'ready',version:1})
    if (path.endsWith('/deadlines')) {
      if (url.searchParams.has('cursor')){
        moreReads++
        await held
        try { await rows(old).catch(()=>{}) } // The tab-scoped fetch may already be cancelled.
        finally { lateSettled() }
        return
      }
      return ++listReads===1 ? reply({items:[first],next_cursor:first.id}) : rows(current)
    }
    return rows()
  })
  try {
    await page.goto('/app/courses/'+course)
    const editor=page.locator('#sc-chat-question')
    await editor.fill('Unchanged draft')
    expect(listReads).toBe(0)
    await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
    await expect(page.getByText(first.title,{exact:true})).toBeVisible()
    const more=page.waitForRequest(r=>new URL(r.url()).pathname.endsWith('/deadlines') && new URL(r.url()).searchParams.has('cursor'))
    await page.locator('#work-deadlines').getByRole('button',{name:'Load more'}).click()
    await more
    await page.getByRole('button',{name:'Chat',exact:true}).click()
    await expect(editor).toHaveValue('Unchanged draft')
    await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
    await expect(page.getByText(current.title,{exact:true})).toBeVisible()
    release()
    await late
    await expect(page.getByText(old.title,{exact:true})).toHaveCount(0)
    await expect(page.locator('#work-deadlines').getByRole('button',{name:'Load more'})).toHaveCount(0)
    expect(listReads).toBe(2)
    expect(moreReads).toBe(1)
  } finally {
    release()
  }
})

test('history distinguishes loading, failure, confirmed data, and a later denied source', async ({page})=>{
  let readCount=0, releaseRead
  const inFlight=new Promise(resolve=>{releaseRead=resolve})
  const topic='Synthetic private conversation'
  const source={document_id:readyPage.items[0].id,chunk_id:'98765432-0000-4000-8000-000000000000',
    page_or_section:'page:2',quote:'Publicly invented course quotation.'}
  await page.route('**/api/v2/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname
    expect(req.method()).toBe('GET')
    const ok=data=>route.fulfill({json:{request_id:'qa',data}})
    const rows=items=>ok({items,next_cursor:null})
    if(path.endsWith('/session'))return ok(acceptedSession)
    if(path.endsWith('/courses/'+course))return ok({id:course,name:'Private QA course'})
    if(path.endsWith('/documents'))return ok(readyPage)
    if(path.endsWith('/threads')){
      readCount++
      if(readCount===1){await inFlight;return route.fulfill({status:503,json:{error:{code:'unavailable'}}})}
      return rows([{id:thread,course_id:course,title:topic}])
    }
    if(path.endsWith('/messages'))return rows([{id:'98765432-0000-4000-8000-000000000001',
      role:'assistant',kind:'grounded',locale:'en',text:source.quote,citations:[source]}])
    if(path.endsWith('/source'))return route.fulfill({status:403,json:{error:{code:'access_denied'}}})
    return rows([])
  })
  await page.goto('/app/courses/'+course+'/chats/'+thread)
  const trigger=page.locator('.sc-v3-history')
  await trigger.click()
  const pane=page.getByRole('dialog'), status=pane.locator('.sc-v3-history-state')
  await expect(status).toHaveAttribute('data-state','loading')
  await expect(status.getByRole('status')).toBeVisible()
  await expect(pane.getByRole('link')).toHaveCount(0)
  releaseRead()
  await expect(status).toHaveAttribute('data-state','error')
  await expect(status.getByRole('alert')).toHaveText('Saved chats are currently unavailable.')
  await status.getByRole('button',{name:'Retry'}).click()
  await expect(pane.getByRole('link',{name:topic})).toBeVisible()
  await page.keyboard.press('Escape')
  await page.locator('.sc-v3-source').click()
  // The verified transport treats HTTP 403 as scope loss: it closes the whole
  // private workspace, not just the reader. Cached titles must disappear too.
  await expect(page.getByRole('main').getByRole('status')).toHaveText('Access denied')
  await expect(trigger).toHaveCount(0)
  await expect(page.getByText(topic,{exact:true})).toHaveCount(0)
  // After a new verified session, a URL for a thread outside its course
  // inventory must likewise expose no cached history inside the sheet.
  await page.goto('/app/courses/'+course+'/chats/98765432-0000-4000-8000-000000000009')
  await trigger.click()
  await expect(status).toHaveAttribute('data-state','denied')
  await expect(status.getByRole('alert')).toHaveText('This chat is unavailable in this course.')
  await expect(pane.getByRole('link')).toHaveCount(0)
  await expect(pane).not.toContainText(topic)
})

for (const readingEarlier of [false,true]) {
  test('keyboard resize preserves ' + (readingEarlier?'the manual reading position':'follow mode and visibility of the new reply'),async ({page})=>{
    await page.setViewportSize({width:375,height:812})
    const sent='Synthetic reply after resize'
    const quote='Use the syllabus for the terminology.'
    const citation={document_id:readyPage.items[0].id,chunk_id:thread,page_or_section:'page:2',quote}
    const message=text=>({id:crypto.randomUUID(),text,role:'assistant',kind:'grounded',locale:'en',citations:[citation]})
    const messages=Array.from({length:10},(_,i)=>message('Synthetic prior reply '+i+'. '+quote.repeat(2)))
    let writes=0, releaseReply, dispatch
    const held=new Promise(r=>{releaseReply=r}), dispatched=new Promise(r=>{dispatch=r})
    await page.route('**/api/v2/**',async r=>{
      const req=r.request(),p=new URL(req.url()).pathname
      const reply=data=>r.fulfill({json:{request_id:'synthetic',data}})
      const list=items=>reply({items,next_cursor:null})
      if(p.endsWith('/session'))return reply(acceptedSession)
      if(p.endsWith('/courses/'+course))return reply({id:course,name:'Synthetic keyboard course'})
      if(p.endsWith('/threads'))return list([{id:thread,course_id:course,title:'Saved test chat'}])
      if(p.endsWith('/documents'))return reply(readyPage)
      if(p.endsWith('/assistant/status'))return reply({available:false,used:null,daily_limit:15,recipients:[],
        resets_at:'2026-12-25T00:00:00+05:00',server_time:'2026-12-24T15:00:00+05:00',
        notice_version:null,consent:{accepted:false,has_unrevoked:false,include_recent_context:false,include_tasks:false}})
      if(p.endsWith('/messages')&&req.method()==='POST'){
        expect(p).toBe('/api/v2/threads/'+thread+'/messages')
        expect(req.postDataJSON().local_only).toBe(true)
        writes++;dispatch();await held
        const answer=message(sent)
        messages.push({id:crypto.randomUUID(),role:'user',text:req.postDataJSON().question},answer)
        return reply(answer)
      }
      if(p.endsWith('/messages'))return list(messages)
      expect(req.method()).toBe('GET')
      return list([])
    })
    try{
      await page.goto('/app/courses/'+course+'/chats/'+thread)
      const area=page.locator('.sc-conversation-scroll')
      const editor=page.getByRole('textbox',{name:'Question'})
      await expect(area.locator('.sc-chat-transcript > li')).toHaveCount(10)
      await expect(page.locator('.sc-v3-status')).toHaveText(/Local search/)
      const remaining=()=>area.evaluate(e=>e.scrollHeight-e.clientHeight-e.scrollTop)
      await expect.poll(remaining).toBeLessThan(2)
      await editor.fill('Synthetic multi-line question.\nSecond line.')
      await expect.poll(remaining).toBeLessThan(2)
      await page.setViewportSize({width:375,height:497})
      const send=page.getByRole('button',{name:'Send',exact:true})
      await expect(editor).toBeInViewport({ratio:1})
      await expect(send).toBeInViewport({ratio:1})
      await send.click()
      await dispatched
      if(readingEarlier){
        await area.hover()
        await page.mouse.wheel(0,-2200)
        await expect.poll(()=>area.evaluate(e=>e.scrollTop)).toBeLessThan(2)
      }
      releaseReply()
      const answer=area.getByText(sent,{exact:true})
      await expect(answer).toBeVisible()
      if(readingEarlier){
        // A delayed reply should not pull a student out of a passage they scrolled up to read.
        await expect.poll(()=>area.evaluate(e=>e.scrollTop)).toBeLessThan(2)
        await expect(answer).not.toBeInViewport()
      }else{
        await expect(answer).toBeInViewport({ratio:1})
      }
      expect(writes).toBe(1)
    }finally{releaseReply()}
  })
}



test('adult attestation is separately affirmative and no private requests happen before native acknowledgement', async ({page}) => {
  let accepted=false, writes=0
  const paths=[]
  await page.route('**/api/v2/**', async route=>{
    const request=route.request()
    const path=new URL(request.url()).pathname
    paths.push(path)
    expect(request.headers().authorization).toBe('Bearer test-access')
    if(path==='/api/v2/session') return route.fulfill({json:{data:accepted ? {
      verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'v1',
      notice_version:'v1',consent_state:'accepted'
    }:{verified:true,allowed_mode:'adult_attestation',notice_version:'workspace-adult-v1'}}})
    if(path==='/api/v2/session/adult-attestation') {
      expect(request.postDataJSON()).toEqual({notice_version:'workspace-adult-v1',
        attested_adult:true,terms_accepted:true})
      writes++
      accepted=true
      return route.fulfill({json:{data:{accepted:true}}})
    }
    expect(accepted).toBe(true)
    return route.fulfill({json:{request_id:'test',data:{items:[{id:course,name:'Verified course'}],next_cursor:null}}})
  })
  await page.goto('/app/courses')
  await expect(page.getByRole('heading',{name:'Confirm adult access'})).toBeVisible()
  let affirm=page.getByRole('button',{name:'Accept and continue'})
  await expect(affirm).toBeDisabled()
  await expect(page.getByRole('link',{name:'Verified course'})).toHaveCount(0)
  await page.getByRole('checkbox',{name:'I am 18 years old or older.'}).check()
  await expect(affirm).toBeDisabled()
  expect(paths.every(p=>p==='/api/v2/session')).toBe(true)
  await page.getByRole('checkbox',{name:'I accept the adult workspace terms and understand the privacy notice.'}).check()
  await expect(affirm).toBeEnabled()
  await affirm.click()
  await expect(page.getByRole('link',{name:'Verified course'})).toBeVisible()
  expect(writes).toBe(1)
  await page.reload()
  await expect(page.getByRole('link',{name:'Verified course'})).toBeVisible()
  expect(writes).toBe(1)
})



test('pending adult user can request verified privacy action without course access or acceptance', async({page})=>{
  const paths=[]
  const id='4b6a9d78-b0ba-45bf-8676-07ea8251cda6'
  await page.route('**/api/v2/**',async route=>{
    const request=route.request(), path=new URL(request.url()).pathname
    paths.push(path)
    expect(request.headers().authorization).toBe('Bearer test-access')
    if(path==='/api/v2/session') return route.fulfill({json:{data:{
      verified:true,allowed_mode:'adult_attestation',notice_version:'workspace-adult-v1'}}})
    expect(path).toBe('/api/v2/session/adult-privacy')
    expect(request.postDataJSON()).toEqual({action:'request_delete',confirm:true})
    return route.fulfill({json:{data:{status:'pending',receipt_id:id}}})
  })
  await page.goto('/app/courses')
  await expect(page.getByRole('heading',{name:'Confirm adult access'})).toBeVisible()
  await page.getByRole('button',{name:'Request account removal'}).click()
  expect(paths.every(p=>p==='/api/v2/session')).toBe(true)
  await page.getByRole('button',{name:'Confirm',exact:true}).click()
  await expect(page.getByText('Request recorded for operator review (not completed). Receipt:',{exact:false})).toBeVisible()
  await expect(page.getByText(id)).toBeVisible()
  await expect(page.getByRole('heading',{name:'Confirm adult access'})).toBeVisible()
  expect(paths.filter(p=>p==='/api/v2/session/adult-privacy').length).toBe(1)
})

test('partial PDF shows only owner-read OCR excerpts and missing original pages', async ({page}) => {
  const id = crypto.randomUUID()
  const coverage = {page_count:3,missing_pages:[2]}
  const writes = [], reads = []
  const first = Array.from({length:12},(_,i)=>({locator:'page:1,row:'+(i+1),excerpt:i===0?
    'A literal <script> line, not markup.':'Literal row '+(i+1)}))
  await page.route('**/api/v2/**', async route => {
    const req = route.request()
    const url = new URL(req.url()), path = url.pathname
    if (req.method()!=='GET') writes.push(path)
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    if (path.endsWith('/session')) return reply({
      verified:true, allowed_mode:'workspace',role:'student',current_notice_version:'v1',
      notice_version:'v1',consent_state:'accepted',
    })
    if(path.endsWith('/courses/'+course)) return reply({id:course,name:'Synthetic'})
    if(path.endsWith('/documents')) return reply({
      items:[{id,title:'Partial.pdf',status:'failed',is_syllabus:true,version:1,partial_ocr:coverage}],
      next_cursor:null,
    })
    if(path.endsWith('/'+id+'/partial-source')) {
      const offset=Number(url.searchParams.get('offset'))
      reads.push(offset)
      expect(req.method()).toBe('GET')
      expect(req.headers().authorization).toBe('Bearer test-access')
      return reply({id,...coverage,items:offset===0?first:[{locator:'page:3',excerpt:'Last recovered page.'}],
        next_offset:offset===0?12:null})
    }
    if(path.endsWith('/candidates') || path.endsWith('/source')) throw new Error('Partial file has no complete source access')
    return reply({items:[],next_cursor:null})
  })
  await page.goto('/app/courses/'+course)
  const availability=page.locator('.sc-availability')
  for (const fixture of [
    {locale:'en', status:'Partly recognized', action:'Course materials', send:'Send',
      note:'Open Course materials to read recovered excerpts and, if available, search those pages locally. This incomplete PDF is not used for ordinary course answers.'},
    {locale:'ru', status:'Распознано частично', action:'Материалы курса', send:'Отправить',
      note:'В материалах курса можно прочитать распознанные фрагменты и, если доступно, найти информацию локальным поиском по этим страницам. Неполный PDF не используется для обычных ответов по курсу.'},
    {locale:'kk', status:'Ішінара танылды', action:'Курс материалдары', send:'Жіберу',
      note:'Курс материалдарында танылған үзінділерді оқып, қолжетімді болса, сол беттерден жергілікті іздеумен ақпарат табуға болады. Толық емес PDF курс бойынша әдеттегі жауаптарға қолданылмайды.'},
  ]) {
    await page.locator('header select').selectOption(fixture.locale)
    await expect(availability).toContainText(fixture.status)
    await expect(availability).toContainText(fixture.note)
    await expect(availability.getByRole('button',{name:fixture.action,exact:true})).toBeVisible()
    await expect(page.locator('.sc-first-material')).toHaveCount(0)
    await expect(page.locator('.sc-chat-composer textarea')).toBeEnabled()
    await page.locator('.sc-chat-composer textarea').fill('Test question')
    await expect(page.getByRole('button',{name:fixture.send,exact:true})).toBeDisabled()
    await page.locator('.sc-chat-composer textarea').evaluate(el=>el.form.requestSubmit())
  }
  expect(writes).toEqual([])
  expect(reads).toEqual([])
  await page.locator('header select').selectOption('en')
  await availability.getByRole('button',{name:'Course materials',exact:true}).click()
  await expect(page.getByText('Partly recognized',{exact:true})).toBeVisible()
  await expect(page.getByText(/Pages with recovered text: 2\/3/)).toBeVisible()
  await expect(page.getByText(/Unreadable PDF pages: 2/)).toBeVisible()
  await expect(page.getByText(/not used for ordinary AI answers or deadline suggestions/)).toBeVisible()
  expect(reads).toEqual([])
  await page.getByText('View recovered excerpts',{exact:true}).click()
  await expect(page.locator('.sc-partial-excerpts blockquote').first()).toHaveText(first[0].excerpt)
  await expect(page.locator('.sc-partial-excerpts script')).toHaveCount(0)
  await page.getByRole('button',{name:'Next excerpts'}).click()
  await expect(page.locator('.sc-partial-excerpts blockquote')).toHaveText('Last recovered page.')
  await expect(page.getByText('PDF page 3',{exact:true})).toBeVisible()
  await page.getByRole('button',{name:'Previous excerpts'}).click()
  await expect(page.locator('.sc-partial-excerpts blockquote').first()).toHaveText(first[0].excerpt)
  expect(reads).toEqual([0,12,0])
  expect(writes).toEqual([])
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
})

// D4-DUE-05: the API calendar contract is a calendar date, not an instant.
// All document/time values and network replies in these cases are synthetic.
async function deadlineCalendarFixture(page,{candidateDate='2027-03-18',savedDate,conflict=false}={}) {
  const document=crypto.randomUUID()
  const timed={
    id:crypto.randomUUID(),course_id:course,title:'Submit the prototype',
    date:candidateDate,literal:'18 March 2027',
    source:{document_id:document,chunk_id:crypto.randomUUID(),page_or_section:'paragraph:3',
      quote:'Submit the prototype by 18 March 2027, 17:00 Almaty (UTC+5).'},
  }
  const relative={
    id:crypto.randomUUID(),course_id:course,title:'Discuss the draft',date:null,literal:'Week 8',
    source:{document_id:document,chunk_id:crypto.randomUUID(),page_or_section:'paragraph:6',
      quote:'Discuss the draft in Week 8; no calendar date is specified.'},
  }
  const row={id:crypto.randomUUID(),course_id:course,title:timed.title,date:candidateDate,
    origin:'document',completed:false,state:'upcoming'}
  const state={timed,relative,conflict,candidates:[timed,relative],rows:savedDate?[{...row,date:savedDate}]:[],
    writes:[],sourceReads:[]}
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    return url.hostname==='127.0.0.1' ? route.continue() : route.abort()
  })
  await page.route('**/api/v2/**',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname
    const reply=(data,status=200)=>route.fulfill({status,json:{request_id:'deadline-calendar-fixture',data}})
    const rows=items=>reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply(acceptedSession)
    if (path.endsWith('/courses/'+course)) return reply({id:course,name:'Calendar fixture'})
    if (path.endsWith('/courses') && req.method()==='GET') return rows([{id:course,name:'Calendar fixture'}])
    if (path.endsWith('/documents')) return rows([{id:document,title:'Schedule.docx',status:'ready',version:1,is_syllabus:true}])
    if (path.endsWith('/candidates')) return rows(state.candidates)
    if (path.endsWith('/source')) {
      expect(req.method()).toBe('GET')
      expect(path).toBe('/api/v2/documents/'+document+'/source')
      const chunkId=url.searchParams.get('chunk_id')
      const source=[timed,relative].find(candidate=>candidate.source.chunk_id===chunkId)?.source
      expect(source).toBeTruthy()
      state.sourceReads.push(chunkId)
      return reply(state.conflict?{...source,quote:'Replacement fragment with a different time.'}:source)
    }
    if (path.endsWith('/candidates/'+timed.id+'/confirm')) {
      expect(req.method()).toBe('POST')
      expect(req.postDataJSON()).toEqual({})
      expect(req.headers()['idempotency-key']).toMatch(/^[a-f0-9-]{36}$/)
      state.writes.push('confirm')
      if (state.conflict) return route.fulfill({status:404,json:{error:{code:'resource_missing'}}})
      state.candidates=[relative]
      state.rows=[...state.rows,{...row,date:timed.date}]
      return reply({...row,date:timed.date},201)
    }
    if(path.endsWith('/courses/'+course+'/deadlines') && req.method()==='POST') {
      const body=req.postDataJSON()
      expect(body).toEqual({title:'Independent manual date',date:'2027-04-08'})
      state.writes.push('manual')
      const manual={id:crypto.randomUUID(),course_id:course,title:body.title,date:body.date,
        origin:'manual',completed:false,state:'upcoming'}
      state.rows=[...state.rows,manual]
      return reply(manual,201)
    }
    if (path.endsWith('/deadlines')) {
      expect(req.method()).toBe('GET')
      return rows(state.rows)
    }
    expect(req.method()).toBe('GET')
    return rows([])
  })
  return state
}

async function assertCalendarDay(page,locator,day,locale) {
  await expect(locator).toHaveAttribute('datetime',day)
  // The comparison uses the day in a fixed UTC calendar formatter rather
  // than the formatter under test or the browser's local time zone.
  const expected=await page.evaluate(({day,locale})=>
    new Intl.DateTimeFormat(locale,{dateStyle:'medium',timeZone:'UTC'})
      .format(new Date(day+'T00:00:00Z')),{day,locale})
  await expect(locator).toHaveText(expected)
}

for (const timezoneId of ['America/Los_Angeles','Pacific/Honolulu','Pacific/Kiritimati']) {
  test.describe('calendar date across '+timezoneId,()=>{
    test.use({timezoneId})
    test('D4-DUE-05 exact time remains in source and confirmation saves the Almaty day only',async({page})=>{
      const fixture=await deadlineCalendarFixture(page)
      await page.goto('/app/courses/'+course)
      await page.getByRole('button',{name:'Materials',exact:true}).click()
      const candidates=page.locator('#work-documents .sc-work-result')
      const timed=candidates.locator('li').filter({hasText:fixture.timed.title})
      const relative=candidates.locator('li').filter({hasText:fixture.relative.title})
      await expect(timed).toBeVisible()
      await assertCalendarDay(page,timed.locator('time'),fixture.timed.date,'en')
      await expect(relative.locator('time')).toHaveCount(0)
      await expect(relative.getByRole('button',{name:'Confirm',exact:true})).toBeDisabled()
      await expect(relative).toContainText('Relative date · confirmation unavailable')
      await expect(candidates).toContainText('Only the calendar date is saved (Almaty)')
      expect(fixture.writes).toEqual([])
      // Start the source read from the exact candidate, never the generic document reader.
      await timed.getByRole('button',{name:'Source excerpt',exact:true}).click()
      const reader=page.getByRole('dialog',{name:'Source excerpt',exact:true})
      await expect(reader.locator('blockquote')).toHaveText(fixture.timed.source.quote)
      await expect(reader).toContainText('17:00 Almaty (UTC+5)')
      expect(fixture.sourceReads).toEqual([fixture.timed.source.chunk_id])
      await page.keyboard.press('Escape')
      expect(fixture.writes).toEqual([])
      await timed.getByRole('button',{name:'Confirm',exact:true}).click()
      const confirm=page.getByRole('dialog',{name:'Confirm',exact:true})
      await expect(confirm).toContainText('Only the calendar date is saved (Almaty)')
      await expect(confirm).toContainText('Mar 18, 2027')
      expect(fixture.writes).toEqual([])
      await confirm.getByRole('button',{name:'Cancel',exact:true}).click()
      expect(fixture.writes).toEqual([])
      await timed.getByRole('button',{name:'Confirm',exact:true}).click()
      await confirm.getByRole('button',{name:'Confirm',exact:true}).click()
      await expect(timed).toHaveCount(0)
      expect(fixture.writes).toEqual(['confirm'])
      await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
      const panel=page.locator('#work-deadlines')
      const task=panel.locator('li').filter({hasText:fixture.timed.title})
      await assertCalendarDay(page,task.locator('time'),fixture.timed.date,'en')
      await expect(task).toContainText('Confirmed extraction')
      await expect(panel).toContainText('The calendar records dates in Almaty, not times')
      await expect(task).not.toContainText('17:00')
      // A manually entered date also has a date-only request body and explicit submit.
      await panel.getByRole('button',{name:'New deadline',exact:true}).click()
      const manualDialog=page.getByRole('dialog',{name:'New deadline',exact:true})
      await manualDialog.getByLabel('Title').fill('Independent manual date')
      await manualDialog.getByLabel('Due date (Almaty)').fill('2027-04-08')
      expect(fixture.writes).toEqual(['confirm'])
      await manualDialog.getByRole('button',{name:'Save',exact:true}).click()
      const manual=panel.locator('li').filter({hasText:'Independent manual date'})
      await assertCalendarDay(page,manual.locator('time'),'2027-04-08','en')
      await expect(manual).toContainText('Manual')
      expect(fixture.writes).toEqual(['confirm','manual'])

      // The all-courses index reads the date-only receipt after a fresh navigation/reload.
      await page.goto('/app/deadlines')
      await page.reload()
      for (const [locale,note] of [
        ['en','The calendar records dates in Almaty, not times'],
        ['ru','Календарь сохраняет даты по Алматы, а не время'],
        ['kk','Күнтізбе Алматы бойынша күнді сақтайды, уақытты емес'],
      ]) {
        await page.locator('header select').selectOption(locale)
        await assertCalendarDay(page,task.locator('time'),fixture.timed.date,locale)
        await assertCalendarDay(page,manual.locator('time'),'2027-04-08',locale)
        await expect(panel).toContainText(note)
        expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(360)
      }
      expect(await page.evaluate(()=>Intl.DateTimeFormat().resolvedOptions().timeZone)).toBe(timezoneId)
      expect(fixture.writes).toEqual(['confirm','manual'])
    })
  })
}

test('D4-DUE-05 conflicting quote cannot replace candidate source, and stale confirm refusal adds no deadline',async({page})=>{
  const fixture=await deadlineCalendarFixture(page,{conflict:true})
  await page.goto('/app/courses/'+course)
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  const candidate=page.locator('#work-documents .sc-work-result li').filter({hasText:fixture.timed.title})
  await candidate.getByRole('button',{name:'Source excerpt',exact:true}).click()
  await expect(page.locator('#work-documents').getByRole('alert')).toHaveText('Source unavailable')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByText('Replacement fragment with a different time.')).toHaveCount(0)
  expect(fixture.writes).toEqual([])
  // The explicit confirmation is revalidated by the server. A simulated
  // stale receipt must never create or optimistically show a deadline.
  await candidate.getByRole('button',{name:'Confirm',exact:true}).click()
  const confirm=page.getByRole('dialog',{name:'Confirm',exact:true})
  expect(fixture.writes).toEqual([])
  await confirm.getByRole('button',{name:'Confirm',exact:true}).click()
  await expect(confirm.getByRole('alert')).toContainText('The changes could not be confirmed')
  await expect(candidate).toBeVisible()
  await confirm.getByRole('button',{name:'Cancel',exact:true}).click()
  await page.getByRole('button',{name:'Course deadlines',exact:true}).click()
  await expect(page.locator('#work-deadlines')).toContainText('No confirmed deadlines for this course yet.')
  expect(fixture.writes).toEqual(['confirm'])
  expect(fixture.rows).toEqual([])
  expect(fixture.sourceReads).toEqual([fixture.timed.source.chunk_id])
})

test('D4-DUE-05 impossible candidate calendar date is not normalized or confirmable',async({page})=>{
  const fixture=await deadlineCalendarFixture(page,{candidateDate:'2027-02-30'})
  await page.goto('/app/courses/'+course)
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  const panel=page.locator('#work-documents')
  await expect(panel.getByRole('alert')).toHaveText('Deadline suggestions could not be loaded.')
  await expect(panel.locator('time')).toHaveCount(0)
  await expect(panel.getByRole('button',{name:'Confirm',exact:true})).toHaveCount(0)
  expect(fixture.writes).toEqual([])
  fixture.timed.date='2028-02-29'
  fixture.timed.source={...fixture.timed.source,quote:'Submit 29 February 2028.'}
  fixture.timed.literal='29 February 2028'
  await panel.getByRole('button',{name:'Retry',exact:true}).click()
  await assertCalendarDay(page,panel.locator('time'),'2028-02-29','en')
})

test('D4-DUE-05 malformed confirmed date cannot render a different calendar day',async({page})=>{
  const fixture=await deadlineCalendarFixture(page,{savedDate:'2027-02-30'})
  await page.goto('/app/deadlines')
  await expect(page.getByRole('alert')).toHaveText('The workspace could not be loaded.')
  await expect(page.locator('time')).toHaveCount(0)
  fixture.rows[0].date='2028-02-29'
  await page.getByRole('button',{name:'Retry',exact:true}).click()
  await assertCalendarDay(page,page.locator('time'),'2028-02-29','en')
  expect(fixture.writes).toEqual([])
})

test('D4-DUE-05 rejects empty or non-verbatim candidate literal, then preserves exact multiline evidence',async({page})=>{
  const fixture=await deadlineCalendarFixture(page)
  fixture.timed.literal='19 March 2027'
  await page.goto('/app/courses/'+course)
  await page.getByRole('button',{name:'Materials',exact:true}).click()
  const panel=page.locator('#work-documents')
  async function expectCandidateError() {
    await expect(panel.getByRole('alert')).toHaveText('Deadline suggestions could not be loaded.')
    await expect(panel.locator('time')).toHaveCount(0)
    await expect(panel.getByRole('button',{name:'Confirm',exact:true})).toHaveCount(0)
    expect(fixture.writes).toEqual([])
    expect(fixture.sourceReads).toEqual([])
  }
  await expectCandidateError()
  for (const literal of ['', ' \n\t ', '18 March\n2027']) {
    fixture.timed.literal=literal
    const response=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith('/candidates'))
    await panel.getByRole('button',{name:'Retry',exact:true}).click()
    await response
    await expectCandidateError()
  }
  // Matching line breaks must be retained, not rejected by or repaired
  // through whitespace normalization.
  fixture.timed.source={...fixture.timed.source,quote:'Submit the prototype by 18 March\n2027, 17:00 Almaty (UTC+5).'}
  await panel.getByRole('button',{name:'Retry',exact:true}).click()
  const candidate=panel.locator('.sc-work-result li').filter({hasText:fixture.timed.title})
  await assertCalendarDay(page,candidate.locator('time'),fixture.timed.date,'en')
  await candidate.getByRole('button',{name:'Source excerpt',exact:true}).click()
  const reader=page.getByRole('dialog',{name:'Source excerpt',exact:true})
  await expect(reader.locator('blockquote')).toBeVisible()
  expect(await reader.locator('blockquote').textContent()).toBe(fixture.timed.source.quote)
  await page.keyboard.press('Escape')
  await expect(candidate.getByRole('button',{name:'Confirm',exact:true})).toBeEnabled()
  expect(fixture.writes).toEqual([])
  expect(fixture.sourceReads).toEqual([fixture.timed.source.chunk_id])
})
