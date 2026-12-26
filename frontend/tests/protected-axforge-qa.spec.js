import {test,expect} from '@playwright/test'

async function wire(page,role,mutations,hasQaAcl) {
  await page.addInitScript(()=>{
    localStorage.setItem('sc-v2-locale','en')
    localStorage.setItem('sb-tuzspnktaesibhpecrzo-auth-token',JSON.stringify({
      access_token:'local-playwright-ax-fixture',refresh_token:'local-refresh',token_type:'bearer',
      expires_at:Math.floor(Date.now()/1000)+3600,user:{id:'local-preview-fixture'},
    }))
  })
  await page.route('**/*',async route=>{
    const req=route.request()
    const url=new URL(req.url())
    if (url.origin!=='http://127.0.0.1:5298') return route.abort()
    if (!url.pathname.startsWith('/api/v2/')) return route.continue()
    expect(req.headers().authorization).toBe('Bearer local-playwright-ax-fixture')
    expect(url.search).toBe('')
    if (url.pathname==='/api/v2/session') return route.fulfill({json:{request_id:'fixture',data:{
      verified:true,allowed_mode:'workspace',role,current_notice_version:'privacy-v2',
      notice_version:'privacy-v2',consent_state:'accepted'}}})
    expect(url.pathname).toBe('/api/v2/_ops/phase2/axforge-canary')
    if (req.method()==='GET') {
      mutations.push(['GET',null,req.headers()['idempotency-key']])
      return hasQaAcl ? route.fulfill({json:{request_id:'review',data:{status:'reviewed'}}}) :
        route.fulfill({status:404,json:{request_id:'gate',error:{code:'phase2_axforge_disabled'}}})
    }
    expect(hasQaAcl).toBe(true)
    expect(req.method()).toBe('POST')
    mutations.push(['POST',req.postDataJSON(),req.headers()['idempotency-key']])
    return route.fulfill({json:{request_id:'result',data:{
      status:'accepted',model:'qwen3.8-27b-nvfp4',wire_model:'qwen3.8-27b',
      billed_input:80,billed_output:22,latency_ms:355,grounded_exact_quote:true}}})
  })
}

test('the scoped S8 registered actor sees the synthetic notice without needing admin permissions',async({page})=>{
  const calls=[]
  const consoleTexts=[]
  page.on('console',entry=>consoleTexts.push(entry.text()))
  await wire(page,'student',calls,true)
  await page.goto('/app/ops/axforge-preview')
  await expect(page.getByRole('heading',{name:'AxForge · protected Preview only'})).toBeVisible()
  await expect(page.getByText(/No student files or chat history/)).toBeVisible()
  const run=page.getByRole('button',{name:'Run one canary'})
  await expect(run).toBeDisabled()
  expect(calls).toEqual([['GET',null,undefined]])
  await page.getByRole('checkbox',{name:'I confirm this is a synthetic test.'}).check()
  await run.click()
  await expect(page.getByText('Verified exact quote.')).toBeVisible()
  await expect(page.getByText('qwen3.8-27b-nvfp4',{exact:true})).toBeVisible()
  await expect(page.getByText('qwen3.8-27b',{exact:true})).toBeVisible()
  await expect(page.getByText('80 / 22')).toBeVisible()
  await expect(run).toHaveCount(0)
  expect(calls).toEqual([['GET',null,undefined],
    ['POST',{confirmation:'synthetic-only'},expect.stringMatching(/^[0-9a-f-]{36}$/)]])
  expect(consoleTexts.join(' ')).not.toContain('local-playwright-ax-fixture')
})

for (const role of ['student','admin']) {
  test(role+' without the dedicated QA ACL cannot send, even with a verified session',async({page})=>{
    const calls=[]
    await wire(page,role,calls,false)
    await page.goto('/app/ops/axforge-preview')
    await expect(page.getByText('AxForge canary is not armed.')).toBeVisible()
    await expect(page.getByRole('checkbox')).toHaveCount(0)
    await expect(page.getByRole('button',{name:'Run one canary'})).toHaveCount(0)
    await expect(page.getByText(/No student files or chat history/)).toHaveCount(0)
    expect(calls).toEqual([['GET',null,undefined]])
  })
}
