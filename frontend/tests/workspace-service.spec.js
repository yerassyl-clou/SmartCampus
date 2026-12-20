import { test, expect } from '@playwright/test'
import { createChatClient } from '../src/features/chat/chatClient.js'
import { matchRoute } from '../src/app/v2Routes.js'

const course = '00000000-0000-4000-8000-000000000001'
const thread = '00000000-0000-4000-8000-000000000002'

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
      expires_at:Math.floor(Date.now()/1000)+3600, user:{id:'test'},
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
    page_or_section:'Section 3', quote:'Final assignment',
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
      id:'00000000-0000-4000-8000-000000000005',text:'Read section three.',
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
  await page.getByRole('button',{name:'Documents',exact:true}).click()
  await expect(page.locator('#work-documents')).toBeVisible()
  await page.getByRole('button',{name:'Chat',exact:true}).click()
  const open = page.getByRole('button',{name:'Open source'})
  await open.click()
  await expect(page.getByRole('dialog')).toContainText(citation.quote)
  await page.keyboard.press('Escape')
  await expect(open).toBeFocused()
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
      id:'00000000-0000-4000-8000-000000000006',text:'Practice [1]\nFinal exam [2]',
      kind:'grounded',role:'assistant',locale:'en',citations,
    })
    if (path.endsWith('/source')) {
      const id = url.searchParams.get('chunk_id')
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
    await expect(page.locator('.sc-document-state')).toHaveText('Распознаём')
    if (!i) await page.reload()
  }
  ready = true
  await expect(page.locator('.sc-document-state')).toHaveText('Готово', {timeout:7500})
  await page.locator('button[aria-controls="work-chat"]').click()
  const sources = page.locator('.sc-chat-sources > button')
  await expect(sources).toHaveCount(2)
  for (const [index, citation] of citations.entries()) {
    await expect(sources.nth(index)).toContainText('[' + (index + 1) + '] Стр. 8')
    await sources.nth(index).click()
    await expect(page.getByRole('dialog').locator('mark')).toHaveText(citation.quote)
    await page.keyboard.press('Escape')
    await expect(sources.nth(index)).toBeFocused()
  }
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
