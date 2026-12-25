import { test, expect } from '@playwright/test'
import { createHash } from 'node:crypto'

test('a lost PATCH receipt resumes the original file, then verifies the exact candidate, removes binary access and deletes', async ({page}) => {
  const course = crypto.randomUUID()
  const documentId = crypto.randomUUID()
  const intent = crypto.randomUUID()
  const bytes = Buffer.from('%PDF-1.7\nlocal transport test')
  const source = {document_id:documentId,chunk_id:crypto.randomUUID(),quote:'Due on November 30',page_or_section:'Section 4'}
  const row = {id:documentId,title:'notes.pdf',status:'ready',version:1}
  const candidate = {id:crypto.randomUUID(),course_id:course,title:'Brief',literal:'November 30',date:'2026-11-30',source}
  let ready = false
  let offset = 0
  let deleteAttempts = 0
  const methods = []
  const proxyRequests = []
  await page.context().addCookies([{ name:'lab_access', value:'allowed', url:'http://127.0.0.1:5287', httpOnly:true }])
  await page.setViewportSize({width:375,height:820})
  await page.addInitScript(() => {
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      access_token:'test-access', refresh_token:'test-refresh', token_type:'bearer',
      expires_at:Math.floor(Date.now()/1000)+3600, user:{id:'test'},
    }))
  })
  await page.route('**/api/v2/**', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname
    expect(request.headers().authorization).toBe('Bearer test-access')
    const reply = data => route.fulfill({json:{request_id:'test',data}})
    const rows = items => reply({items,next_cursor:null})
    if (path.endsWith('/session')) return reply({
      verified:true, allowed_mode:'workspace', role:'student', current_notice_version:'v1',
      notice_version:'v1',consent_state:'accepted',
    })
    if (path.endsWith('/'+course)) return reply({id:course,name:'Writing'})
    if (path.endsWith('/documents')) return rows(ready?[row]:[])
    if (path.endsWith('/candidates')) return rows(ready?[candidate]:[])
    if (path.endsWith('/uploads')) {
      methods.push('reserve')
      expect(request.postDataJSON()).toEqual({
        name:row.title,bytes:bytes.length,mime:'application/pdf',syllabus:true,
        sha256:createHash('sha256').update(bytes).digest('hex'),
      })
      return reply({document_id:documentId,intent_id:intent,version:1,status:'reserved'})
    }
    if (path.endsWith('/uploads/'+intent)) {
      proxyRequests.push([request.method(), (await request.headerValue('cookie'))?.includes('lab_access=allowed')])
      methods.push(request.method())
      if (request.method()==='HEAD') return route.fulfill({status:200,headers:{
        'Tus-Resumable':'1.0.0','Upload-Length':String(bytes.length),'Upload-Offset':String(offset),
      }})
      expect(request.postDataBuffer()).toEqual(bytes)
      offset = bytes.length
      return route.abort()
    }
    if (path.endsWith('/'+documentId+'/finalize')) {
      methods.push('finalize')
      ready = true
      return reply(row)
    }
    if (path.endsWith('/'+documentId+'/source')) {
      expect(url.searchParams.get('chunk_id')).toBe(source.chunk_id)
      return reply(source)
    }
    expect(path.endsWith('/download')).toBe(false)
    if (path.endsWith('/'+documentId) && request.method()==='DELETE') {
      deleteAttempts += 1
      ready = false
      return reply({status:'deleted'})
    }
    return rows([])
  })
  await page.goto('/app/courses/'+course)
  const button = name => page.getByRole('button',{name,exact:true})
  await button('Materials').click()
  await page.locator('input[type=file]').setInputFiles({name:row.title,mimeType:'application/pdf',buffer:bytes})
  await page.getByRole('checkbox').check()
  await expect(page.getByText(/The original is removed/)).toBeVisible()
  await button('Upload file').click()
  await page.locator('.sc-file-form button.sc-primary:enabled').click()
  const actions = page.getByRole('button',{name:/File actions/})
  await expect(actions).toBeVisible()
  await expect(button('Download')).toHaveCount(0)
  await expect(page.locator('.sc-upload')).toHaveCount(0)
  expect(methods).toEqual(['reserve','HEAD','PATCH','HEAD','finalize'])
  expect(proxyRequests).toEqual([['HEAD',true],['PATCH',true],['HEAD',true]])
  await button('Source excerpt').last().click()
  await expect(page.getByRole('dialog')).toContainText(source.quote)
  await page.keyboard.press('Escape')
  await actions.click()
  await button('Delete document').click()
  const confirmDelete = page.getByRole('dialog', {name:'Delete document'})
  await expect(confirmDelete).toContainText('any confirmed deadlines created from it')
  await expect(confirmDelete).toContainText('Deadlines added manually are kept.')
  expect(deleteAttempts).toBe(0)
  await confirmDelete.getByRole('button', {name:'Cancel'}).click()
  await expect(confirmDelete).toHaveCount(0)
  await expect(page.locator('#documents').getByText(row.title)).toBeVisible()
  expect(deleteAttempts).toBe(0)
  await actions.click()
  await button('Delete document').click()
  await confirmDelete.getByRole('button', {name:'Delete document'}).click()
  await expect(page.getByText(row.title)).toHaveCount(0)
  await expect(page.getByText('Brief')).toHaveCount(0)
  expect(ready).toBe(false)
  expect(deleteAttempts).toBe(1)
})

test('account removal requires explicit confirmation and reports only a pending receipt', async ({page}) => {
  const receipt = crypto.randomUUID()
  const keys = []
  const privacyReads = []
  await page.setViewportSize({width:375,height:820})
  await page.addInitScript(() => localStorage.setItem('sb-127-auth-token', JSON.stringify({
    access_token:'test-access', refresh_token:'test-refresh', token_type:'bearer',
    expires_at:Math.floor(Date.now()/1000)+3600, user:{id:'test'},
  })))
  await page.route('**/api/v2/**', async route => {
    const req=route.request(),url=new URL(req.url()),path=url.pathname
    expect(req.headers().authorization).toBe('Bearer test-access')
    const reply=data=>route.fulfill({json:{request_id:'test',data}})
    if(path==='/api/v2/session') {
      expect(req.method()).toBe('GET')
      return reply({verified:true, allowed_mode:'workspace',role:'student',current_notice_version:'v1',notice_version:'v1',
        consent_state:'accepted',account_cleanup_available:true})
    }
    // Settings now reads the independent consent center on mount. Only
    // these exact authenticated read-only endpoints are legitimate here;
    // a consent write, inference, or premature account DELETE still fails.
    if(['/api/v2/assistant/status','/api/v2/chat/privacy/groq','/api/v2/courses'].includes(path)) {
      expect(req.method()).toBe('GET')
      expect(req.postData()).toBeNull()
      privacyReads.push(path)
      if(path==='/api/v2/assistant/status') return reply({available:false,notice_version:null,
        used:null,daily_limit:15,resets_at:'2026-12-26T00:00:00Z',server_time:'2026-12-25T12:00:00Z',
        recipients:[],consent:{accepted:false}})
      if(path==='/api/v2/chat/privacy/groq') return reply({configured:false})
      expect(url.searchParams.get('limit')).toBe('50')
      return reply({items:[],next_cursor:null})
    }
    expect(path).toBe('/api/v2/account')
    expect(req.method()).toBe('DELETE')
    expect(req.postDataJSON()).toEqual({confirm:true})
    expect(req.headers().authorization).toBe('Bearer test-access')
    keys.push(req.headers()['idempotency-key'])
    if(keys.length===1)return route.abort()
    return route.fulfill({status:202,json:{request_id:'test',data:{status:'pending',receipt_id:receipt}}})
  })
  await page.goto('/app/settings')
  await expect(page.getByRole('heading',{name:'Privacy and AI',exact:true})).toBeVisible()
  await expect.poll(()=>new Set(privacyReads).size).toBe(3)
  expect(keys).toHaveLength(0)
  const action=name=>page.getByRole('button',{name,exact:true})
  await action('Delete account').click()
  await action('Close').click()
  expect(keys).toHaveLength(0)
  await action('Delete account').click()
  await action('Confirm').click()
  await expect(page.getByRole('dialog').getByRole('alert')).toBeVisible()
  await action('Confirm').click()
  const pendingReceipt=page.getByRole('status').filter({hasText:receipt})
  await expect(pendingReceipt).toHaveCount(1)
  await expect(pendingReceipt).toContainText('pending')
  await expect(page.locator('#ai-privacy')).toHaveCount(0)
  expect(keys).toHaveLength(2)
  expect(keys[0]).toMatch(/^[a-f0-9-]{36}$/)
  expect(keys[1]).toBe(keys[0])
  await expect(action('Delete account')).toHaveCount(0)
})
