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

const accountOrigin='http://127.0.0.1:5287'
const storageKey='sb-127-auth-token'
const actor='11111111-1111-4111-8111-111111111111'
const oldSession='22222222-2222-4222-8222-222222222222'
const newSession='33333333-3333-4333-8333-333333333333'
function authFixture(user=actor,id=oldSession,mark='old') {
  const part=value=>Buffer.from(JSON.stringify(value)).toString('base64url')
  return {access_token:part({alg:'HS256',typ:'JWT'})+'.'+part({sub:user,session_id:id,mark})+'.fixture',
    refresh_token:'fixture-refresh-'+mark,token_type:'bearer',expires_in:3600,
    expires_at:Math.floor(Date.now()/1000)+3600,user:{id:user,aud:'authenticated'}}
}

async function accountFixture(page,{stale=false,available=true,wrong=false,same=false,unknown=false,
  busy=false,reauthExpired=false}={}) {
  const initial=authFixture()
  const fresh=authFixture(wrong?'44444444-4444-4444-8444-444444444444':actor,
    same?oldSession:newSession,'fresh')
  const receipt=crypto.randomUUID()
  const keys=[],privacyReads=[],writes=[],oauth=[],logouts=[]
  let token=initial.access_token,accepted=false
  await page.setViewportSize({width:375,height:820})
  await page.addInitScript(({session,origin})=>{
    if (location.origin!==origin || sessionStorage.getItem('account-fixture-seeded')) return
    sessionStorage.setItem('account-fixture-seeded','1')
    localStorage.setItem('sb-127-auth-token',JSON.stringify(session))
  },{session:initial,origin:accountOrigin})
  await page.route('**/*',route=>new URL(route.request().url()).origin===accountOrigin
    ? route.continue() : route.abort())
  await page.route('**/auth/v1/authorize?**',route=>{
    const url=new URL(route.request().url())
    expect(url.searchParams.get('provider')).toBe('google')
    expect(url.searchParams.get('code_challenge_method')).toBe('s256')
    expect(url.searchParams.get('prompt')).toBe('select_account')
    oauth.push('authorize')
    return route.fulfill({status:302,headers:{location:accountOrigin+'/auth/callback?code=deletion-fixture'}})
  })
  await page.route('**/auth/v1/token?**',route=>{
    expect(route.request().postDataJSON().auth_code).toBe('deletion-fixture')
    expect(route.request().postDataJSON().code_verifier).toBeTruthy()
    oauth.push('exchange')
    token=fresh.access_token
    return route.fulfill({json:fresh})
  })
  await page.route('**/auth/v1/logout?**',route=>{
    logouts.push(route.request().headers().authorization)
    return route.fulfill({status:204})
  })
  await page.route('**/api/v2/**',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname
    expect(req.headers().authorization).toBe('Bearer '+token)
    const reply=data=>route.fulfill({json:{request_id:'test',data}})
    if(path==='/api/v2/session') {
      expect(req.method()).toBe('GET')
      if (accepted) return route.fulfill({status:401,json:{error:{code:'session_not_found'}}})
      return reply({verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'v1',
        notice_version:stale?'v0':'v1',consent_state:stale?'stale':'accepted',account_cleanup_available:available})
    }
    if(['/api/v2/assistant/status','/api/v2/chat/privacy/groq','/api/v2/courses'].includes(path)) {
      expect(stale).toBe(false)
      expect(req.method()).toBe('GET');expect(req.postData()).toBeNull()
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
    expect(req.headers().authorization).toBe('Bearer '+fresh.access_token)
    expect(wrong||same).toBe(false)
    expect(oauth).toEqual(['authorize','exchange'])
    keys.push(req.headers()['idempotency-key'])
    writes.push(path)
    if (unknown) return route.abort()
    if (reauthExpired) return route.fulfill({status:403,json:{error:{code:'reauthentication_required'}}})
    if (busy && keys.length===1) return route.fulfill({status:409,json:{error:{code:'account_cleanup_busy'}}})
    accepted=true
    return route.fulfill({status:202,json:{request_id:'test',data:{status:'pending',receipt_id:receipt}}})
  })
  await page.goto('/app/settings')
  return {keys,privacyReads,writes,oauth,receipt,logouts}
}
async function startReauth(page) {
  await page.getByRole('button',{name:'Delete account',exact:true}).click()
  const dialog=page.getByRole('dialog',{name:'Delete account'})
  await expect(dialog).toContainText('cannot be undone')
  await expect(dialog).toContainText('does not reset usage limits')
  await dialog.getByRole('button',{name:'Verify with Google'}).click()
}
async function readyFinal(page,result) {
  await expect(page).toHaveURL(accountOrigin+'/app/settings')
  await expect(page.getByText('The same account was verified in a new session.',{exact:false})).toBeVisible()
  expect(result.keys).toHaveLength(0)
  const confirm=page.getByRole('button',{name:'Request permanent deletion'})
  await expect(confirm).toBeDisabled()
  await page.getByRole('checkbox',{name:'I understand that deletion is irreversible.'}).check()
  return confirm
}
test('account removal: cancel, new same-owner OAuth, separate confirmation, known retry and pending receipt',async({page})=>{
  const result=await accountFixture(page,{busy:true})
  await expect(page.getByRole('heading',{name:'Privacy and AI',exact:true})).toBeVisible()
  await expect.poll(()=>new Set(result.privacyReads).size).toBe(3)
  const action=page.getByRole('button',{name:'Delete account',exact:true})
  await action.click()
  await page.getByRole('dialog',{name:'Delete account'}).getByRole('button',{name:'Cancel'}).click()
  expect(result.oauth).toHaveLength(0)
  expect(result.keys).toHaveLength(0)
  await startReauth(page)
  const final=await readyFinal(page,result)
  await final.click()
  await expect(page.getByRole('alert').filter({hasText:'operations or a usage-limit window'})).toBeVisible()
  expect(result.keys).toHaveLength(1)
  await final.click()
  const pending=page.getByRole('status').filter({hasText:result.receipt})
  await expect(pending).toContainText('pending')
  await expect(page.locator('#ai-privacy,.sc-rail')).toHaveCount(0)
  expect(result.keys).toHaveLength(2)
  expect(result.keys[0]).toMatch(/^[a-f0-9-]{36}$/)
  expect(result.keys[1]).toBe(result.keys[0])
  await expect.poll(()=>page.evaluate(key=>localStorage.getItem(key),storageKey)).toBeNull()
  await expect(page.getByRole('link',{name:'Sign in'})).toBeVisible()
  expect(result.logouts).toHaveLength(1)
})

test('withdrawn workspace consent does not require renewed consent to request account erasure',async({page})=>{
  const result=await accountFixture(page,{stale:true})
  await expect(page.getByRole('button',{name:'Accept and continue'})).toBeVisible()
  await expect(page.locator('#ai-privacy')).toHaveCount(0)
  await startReauth(page)
  const final=await readyFinal(page,result)
  await final.click()
  await expect(page.getByRole('status').filter({hasText:result.receipt})).toContainText('pending')
  expect(result.privacyReads).toEqual([])
  expect(result.writes).toEqual(['/api/v2/account'])
})

test('wrong account or unchanged OAuth session cannot authorize deletion',async({page})=>{
  const result=await accountFixture(page,{wrong:true})
  await startReauth(page)
  await expect(page).toHaveURL(accountOrigin+'/auth/callback')
  await expect(page.getByRole('status')).toContainText('same account and a new verified session')
  await expect(page.getByRole('button',{name:'Request permanent deletion'})).toHaveCount(0)
  expect(result.keys).toHaveLength(0)
  expect(result.logouts).toHaveLength(1)
  await expect.poll(()=>page.evaluate(key=>localStorage.getItem(key),storageKey)).toBeNull()
})
test('same old session cannot authorize deletion after an OAuth callback',async({page})=>{
  const result=await accountFixture(page,{same:true})
  await startReauth(page)
  await expect(page.getByRole('status')).toContainText('same account and a new verified session')
  expect(result.keys).toHaveLength(0)
})

test('unknown deletion receipt blocks retry on reload rather than creating another request',async({page})=>{
  const result=await accountFixture(page,{unknown:true})
  await startReauth(page)
  const final=await readyFinal(page,result)
  await final.click()
  await expect(page.getByRole('alert').filter({hasText:'Do not send another request'})).toBeVisible()
  expect(result.keys).toHaveLength(1)
  await page.reload()
  await expect(page.getByRole('alert').filter({hasText:'Do not send another request'})).toBeVisible()
  await expect(page.getByRole('button',{name:'Delete account',exact:true})).toHaveCount(0)
  expect(result.keys).toHaveLength(1)
})

test('server stale-reauth refusal is explicit and does not kick the account out or replay',async({page})=>{
  const result=await accountFixture(page,{reauthExpired:true})
  await startReauth(page)
  const final=await readyFinal(page,result)
  await final.click()
  await expect(page.getByRole('alert').filter({hasText:'verification expired'})).toBeVisible()
  await expect(page.getByRole('button',{name:'Delete account',exact:true})).toBeEnabled()
  expect(result.keys).toHaveLength(1)
  await expect(page).toHaveURL(accountOrigin+'/app/settings')
})

test('held deletion capability offers an operator privacy route and no write control',async({page})=>{
  const result=await accountFixture(page,{available:false,stale:true})
  await expect(page.getByText('Account deletion is unavailable in this environment.')).toBeVisible()
  await expect(page.getByText('contact the SmartCampus operator',{exact:false})).toBeVisible()
  await expect(page.getByRole('button',{name:'Delete account',exact:true})).toHaveCount(0)
  expect(result.oauth).toHaveLength(0);expect(result.keys).toHaveLength(0)
})

test('mobile/desktop logout fences a second tab and a late protected response before server acknowledgement',async({page,context})=>{
  const initial=authFixture()
  let releaseLogout,releaseCourses
  const logoutGate=new Promise(resolve=>{releaseLogout=resolve})
  const courseGate=new Promise(resolve=>{releaseCourses=resolve})
  let logoutCalls=0,delayedCourses=0,second
  const course='55555555-5555-4555-8555-555555555555'
  await page.addInitScript(({session,origin})=>{
    if(location.origin!==origin || sessionStorage.getItem('logout-fixture-seeded'))return
    sessionStorage.setItem('logout-fixture-seeded','1')
    localStorage.setItem('sb-127-auth-token',JSON.stringify(session))
  },{session:initial,origin:accountOrigin})
  await context.route('**/*',route=>new URL(route.request().url()).origin===accountOrigin?route.continue():route.abort())
  await context.route('**/auth/v1/logout?**',route=>route.fulfill({status:204}))
  await context.route('**/api/v2/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname
    expect(req.headers().authorization).toBe('Bearer '+initial.access_token)
    if(path==='/api/v2/session') {
      if(req.method()==='DELETE') {
        logoutCalls++
        await logoutGate
        return route.fulfill({status:204})
      }
      return route.fulfill({json:{request_id:'fixture',data:{verified:true,allowed_mode:'workspace',
        role:'student',consent_state:'accepted',notice_version:'v1',current_notice_version:'v1'}}})
    }
    expect(path).toBe('/api/v2/courses')
    if (second && req.frame().page()===second) {delayedCourses++;await courseGate}
    await route.fulfill({json:{request_id:'fixture',data:{items:[{id:course,name:'Private synthetic course'}],next_cursor:null}}}).catch(()=>{})
  })
  await page.setViewportSize({width:320,height:700})
  await page.goto('/app/courses')
  await expect(page.getByRole('link',{name:'Private synthetic course'})).toBeVisible()
  const logout=page.getByRole('button',{name:'Sign out'})
  for(const width of [320,1440]) {
    await page.setViewportSize({width,height:800})
    await expect(logout).toBeVisible()
    expect(await logout.evaluate(node=>node.getBoundingClientRect().height)).toBeGreaterThanOrEqual(44)
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(width)
  }
  await page.setViewportSize({width:320,height:700})
  second=await context.newPage()
  try {
    await second.goto(accountOrigin+'/app/courses')
    await expect.poll(()=>delayedCourses).toBeGreaterThanOrEqual(1)
    await logout.click()
    await expect(page.getByRole('status')).toHaveText('Signing out')
    await expect(page.getByRole('link',{name:'Private synthetic course'})).toHaveCount(0)
    await expect(second.getByRole('status')).toContainText('Private workspace is closed')
    await expect.poll(()=>logoutCalls).toBe(1)
    releaseCourses()
    await expect(second.getByRole('link',{name:'Private synthetic course'})).toHaveCount(0)
    releaseLogout()
    await expect(page).toHaveURL(accountOrigin+'/signin')
    await expect.poll(()=>page.evaluate(key=>localStorage.getItem(key),storageKey)).toBeNull()
    await second.goto(accountOrigin+'/app/courses')
    await expect(second.getByRole('status')).toContainText('Sign in')
    expect(logoutCalls).toBe(1)
  } finally {
    releaseCourses();releaseLogout()
    await second.close()
  }
})

for (const denied of [false,true]) {
  test('workspace PKCE verifies once before '+(denied?'clearing a denied session':'courses and again on reload'),async({page})=>{
    const session=authFixture()
    const calls=[]
    await page.route('**/auth/v1/authorize?**',route=>route.fulfill({
      status:302,headers:{location:accountOrigin+'/auth/callback?code=login-fixture'},
    }))
    await page.route('**/auth/v1/token?**',route=>{
      expect(route.request().postDataJSON().code_verifier).toBeTruthy()
      calls.push('exchange')
      return route.fulfill({json:session})
    })
    await page.route('**/auth/v1/logout?**',route=>{
      calls.push('logout')
      return route.fulfill({status:204})
    })
    await page.route('**/api/v2/**',async route=>{
      const request=route.request()
      expect(request.headers().authorization).toBe('Bearer '+session.access_token)
      const path=new URL(request.url()).pathname
      if(path==='/api/v2/session'){
        calls.push('session')
        if(denied) return route.fulfill({status:403,json:{error:{code:'denied'}}})
        return route.fulfill({json:{request_id:'test',data:{verified:true,allowed_mode:'workspace',
          role:'student',current_notice_version:'v1',notice_version:'v1',consent_state:'accepted'}}})
      }
      expect(path).toBe('/api/v2/courses')
      calls.push('courses')
      return route.fulfill({json:{request_id:'test',data:{items:[{id:actor,name:'Studio'}],next_cursor:null}}})
    })
    await page.goto('/signin')
    await page.getByRole('button',{name:/Google/}).click()
    await expect(page).toHaveURL(accountOrigin+'/app/courses')
    if(denied){
      await expect(page.getByRole('status')).toContainText('Access denied')
      await expect.poll(()=>calls).toEqual(['exchange','session','logout'])
      expect(await page.evaluate(key=>localStorage.getItem(key),storageKey)).toBeNull()
      return
    }
    const item=page.getByRole('link',{name:'Studio'})
    await expect(item).toBeVisible()
    expect(calls).toEqual(['exchange','session','courses'])
    await page.reload()
    await expect(item).toBeVisible()
    expect(calls).toEqual(['exchange','session','courses','session','courses'])
  })
}
