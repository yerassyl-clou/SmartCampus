import { test, expect } from '@playwright/test'
import { readFile } from 'node:fs/promises'

test('a lost PATCH receipt resumes the original file, then verifies the exact candidate, downloads and deletes', async ({page}) => {
  const course = crypto.randomUUID()
  const documentId = crypto.randomUUID()
  const intent = crypto.randomUUID()
  const bytes = Buffer.from('%PDF-1.7\nlocal transport test')
  const source = {document_id:documentId,chunk_id:crypto.randomUUID(),quote:'Due on November 30',page_or_section:'Section 4'}
  const row = {id:documentId,title:'notes.pdf',status:'ready',version:1}
  const candidate = {id:crypto.randomUUID(),course_id:course,title:'Brief',literal:'November 30',date:'2026-11-30',source}
  let ready = false
  let offset = 0
  const methods = []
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
      expect(request.postDataJSON()).toEqual({name:row.title,bytes:bytes.length,mime:'application/pdf',syllabus:true})
      return reply({document_id:documentId,intent_id:intent,version:1,status:'reserved'})
    }
    if (path.endsWith('/uploads/'+intent)) {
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
    if (path.endsWith('/'+documentId+'/download')) return route.fulfill({body:bytes,contentType:'application/pdf'})
    if (path.endsWith('/'+documentId) && request.method()==='DELETE') {
      ready = false
      return reply({status:'deleted'})
    }
    return rows([])
  })
  await page.goto('/app/courses/'+course)
  const button = name => page.getByRole('button',{name,exact:true})
  await button('Documents').click()
  await page.locator('input[type=file]').setInputFiles({name:row.title,mimeType:'application/pdf',buffer:bytes})
  await page.getByRole('checkbox').check()
  await button('Upload file').click()
  await page.locator('.sc-upload button.sc-primary:enabled').click()
  await expect(button("Download")).toBeVisible()
  expect(methods).toEqual(['reserve','HEAD','PATCH','HEAD','finalize'])
  await button('Source excerpt').last().click()
  await expect(page.getByRole('dialog')).toContainText(source.quote)
  await page.keyboard.press('Escape')
  const waiting = page.waitForEvent('download')
  await button('Download').click()
  const download = await waiting
  expect(download.suggestedFilename()).toBe(row.title)
  expect(await readFile(await download.path())).toEqual(bytes)
  await button('Delete document').click()
  await page.getByRole('dialog').getByRole('button',{name:'Delete document'}).click()
  await expect(page.getByText(row.title)).toHaveCount(0)
  await expect(page.getByText('Brief')).toHaveCount(0)
  expect(ready).toBe(false)
})
