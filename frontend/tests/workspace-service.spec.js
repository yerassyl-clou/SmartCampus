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

test('stale notice blocks courses until server confirms acceptance', async ({page}) => {
  await page.setViewportSize({width:360,height:740})
  await page.addInitScript(() => {
    localStorage.setItem('sb-127-auth-token', JSON.stringify({
      access_token:'test-access', refresh_token:'test-refresh', token_type:'bearer',
      expires_at:Math.floor(Date.now()/1000)+3600, user:{id:'test'},
    }))
  })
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
