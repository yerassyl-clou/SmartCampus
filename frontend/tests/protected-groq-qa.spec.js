import {test,expect} from '@playwright/test'

const noticeSha='593ba661c3909b7b779eca1e453f58c995c1922e7ad434712244198e51b49347'
const notice='Protected SmartCampus Preview only: Groq, Inc. receives exactly one SmartCampus-authored QA question '+
  'and one public help quote. No student data, files or history. This Free GPT-OSS 20B Inference test requires '+
  'ZDR; its automatic volatile prefix cache expires after two hours of inactivity. A confirmed attempt cannot be repeated.'

test('Phase2 authenticator and fixed consent sends one operation, never logs or retries',async({page})=>{
  const mutations=[]
  let state='ready'
  await page.addInitScript(()=>localStorage.setItem('sb-tuzspnktaesibhpecrzo-auth-token',JSON.stringify({
    access_token:'local-playwright-token',refresh_token:'local-refresh',token_type:'bearer',
    expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'local-preview-fixture'},
  })))
  await page.route('https://tuzspnktaesibhpecrzo.supabase.co/**',route=>route.abort())
  await page.route('**/api/v2/**',async route=>{
    const req=route.request()
    const url=new URL(req.url())
    expect(req.headers().authorization).toBe('Bearer local-playwright-token')
    if (url.pathname==='/api/v2/session') return route.fulfill({json:{request_id:'fixture',data:{
      verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'privacy-v2',
      notice_version:'privacy-v2',consent_state:'accepted'}}})
    expect(url.pathname).toBe('/api/v2/_ops/phase2/groq-canary')
    expect(url.search).toBe('')
    if (req.method()==='GET') return route.fulfill({json:{request_id:'fixture',data:{state,notice,notice_sha256:noticeSha}}})
    mutations.push([req.method(),req.postDataJSON(),req.headers()['idempotency-key']])
    if (req.method()==='POST') {
      state='settled'
      return route.fulfill({json:{request_id:'fixture',data:{
        state,model:'openai/gpt-oss-20b',grounded:true,tokens:91}}})
    }
    expect(req.method()).toBe('DELETE')
    state='paused'
    return route.fulfill({json:{request_id:'fixture',data:{state}}})
  })
  await page.goto('/app/ops/groq-preview')
  await expect(page.getByText(notice,{exact:true})).toBeVisible()
  expect(mutations).toHaveLength(0)
  await page.getByRole('button',{name:'Accept notice and run one test'}).click()
  await expect(page.getByText('GPT-OSS 20B: 91 actual tokens.',{exact:true})).toBeVisible()
  await expect(page.getByRole('button',{name:'Accept notice and run one test'})).toHaveCount(0)
  await page.getByRole('button',{name:'Check status'}).click()
  expect(mutations).toHaveLength(1)
  expect(mutations[0]).toEqual(['POST',{accepted:true,notice_sha256:noticeSha},expect.stringMatching(/^[0-9a-f-]{36}$/)])
  await page.getByRole('button',{name:'Pause QA lease'}).click()
  await expect(page.getByText('Groq QA is paused.',{exact:true})).toBeVisible()
  expect(mutations[1]).toEqual(['DELETE',null,expect.stringMatching(/^[0-9a-f-]{36}$/)])
})
