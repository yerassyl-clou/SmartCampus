import { test, expect } from '@playwright/test'
import { createHash } from 'node:crypto'
import { syllabusPdf } from './syllabus.mjs'
import { readFileSync } from 'node:fs'

// The network is entirely mocked; these are browser lifecycle tests, not a
// claim that an Android OS picker, an OAuth provider or production ran.
const ids = {
  course:'00000000-0000-4000-8000-000000000001', doc:'00000000-0000-4000-8000-000000000002',
  intent:'00000000-0000-4000-8000-000000000003', user:'00000000-0000-4000-8000-000000000004',
}
const pdf = {name:'QA-picker.pdf', mimeType:'application/pdf', buffer:syllabusPdf()}
const docx = {name:'QA-picker.docx', mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  buffer:Buffer.from(readFileSync(new URL('./picker-docx.base64',import.meta.url),'utf8'),'base64')}
const accepted = {verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'v1',notice_version:'v1',consent_state:'accepted'}
const label = (page,text) => page.getByRole('button',{name:text,exact:true})
const deferred = () => { let resolve; const promise=new Promise(r=>{resolve=r}); return {promise,resolve} }

// Tokens carry fixture metadata only. All session verification is answered by a
// local mock and no production credential is created or read.
function fixtureSession(serial, sub=ids.user, session_id='00000000-0000-4000-8000-000000000005') {
  const now=Math.floor(Date.now()/1000)
  const enc=x=>Buffer.from(JSON.stringify(x)).toString('base64url')
  return {access_token:[enc({typ:'JWT',alg:'HS256'}),enc({sub,session_id,exp:now+3600,iat:now,serial}),'test'].join('.'),
    refresh_token:'local-fixture-'+serial,token_type:'bearer',expires_in:3600,expires_at:now+3600,user:{id:sub}}
}
async function openCourse(page, file=pdf) {
  const engine=test.info().project.use
  const webkit=(engine.browserName??engine.defaultBrowserType)==='webkit'
  const initial=fixtureSession(1)
  const fixture = { nextLogin:null,active:initial.access_token,credentials:[],row:null, checks:0, gate:null, verify:accepted, writes:[], unexpected:[], offset:0 }
  const payloads=[]
  fixture.payloads=payloads
  await page.exposeFunction('qaObserveUpload', (size,digest)=>payloads.push([size,digest]))
  // Playwright WebKit can omit Blob request bodies from postDataBuffer(). Observe
  // the actual outgoing Blob without changing the Request, payload or response.
  await page.addInitScript(session => {
    const send=window.fetch.bind(window)
    window.fetch=async (url,options)=>{
      if(options?.method==='PATCH' && options.body instanceof Blob && new URL(url,location.href).pathname.startsWith('/api/v2/uploads/')){
        const digest=await crypto.subtle.digest('SHA-256',await options.body.arrayBuffer())
        await window.qaObserveUpload(options.body.size,Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join(''))
      }
      return send(url,options)
    }
    if (!sessionStorage.getItem('qa-initialized')) {
      localStorage.setItem('sb-127-auth-token', JSON.stringify(session))
      sessionStorage.setItem('qa-initialized','1')
    }
  },initial)
  await page.route('**/auth/v1/token?**', route=>{
    const auth=fixture.nextLogin ?? fixtureSession(2)
    fixture.active=auth.access_token
    return route.fulfill({json:auth})
  })
  await page.route('**/auth/v1/logout**', route=>route.fulfill({status:204}))
  await page.route('**/api/v2/**',async route=>{
    const req=route.request(), path=new URL(req.url()).pathname, method=req.method()
    const reply=data=>route.fulfill({json:{request_id:'local-qa',data}})
    const rows=items=>reply({items,next_cursor:null})
    if (path.endsWith('/session')) {
      fixture.checks++
      if (fixture.gate) await fixture.gate.promise
      if(fixture.verify===false) return route.fulfill({status:503,json:{error:{code:'unavailable'}}})
      if(fixture.verify===null) return route.fulfill({status:403,json:{error:{code:'not_authorized'}}})
      return reply(fixture.verify)
    }
    if (fixture.gate) fixture.unexpected.push(method+' '+path)
    if (path.includes('/uploads') || path.endsWith('/finalize')) fixture.credentials.push(req.headers().authorization==='Bearer '+fixture.active)
    if (path.endsWith('/courses')) return rows([{id:ids.course,name:'QA picker course'},{id:ids.intent,name:'QA second course'}])
    if (path.endsWith('/courses/'+ids.intent)) return reply({id:ids.intent,name:'QA second course'})
    if (path.endsWith('/courses/'+ids.course)) return reply({id:ids.course,name:'QA picker course'})
    if (path.endsWith('/documents') && method==='GET') return rows(fixture.row?[fixture.row]:[])
    if (path.endsWith('/uploads') && method==='POST') {
      fixture.writes.push(['reserve',req.postDataJSON()])
      return reply({document_id:ids.doc,intent_id:ids.intent,version:1,status:'reserved'})
    }
    if (path.endsWith('/uploads/'+ids.intent) && ['HEAD','PATCH'].includes(method)) {
      if (method==='PATCH') {
        const wire=req.postDataBuffer()
        if(!webkit || wire!==null) expect(wire).toEqual(file.buffer)
        fixture.offset=file.buffer.length
      }
      fixture.writes.push([method])
      return route.fulfill({status:method==='HEAD'?200:204,headers:{
        'Tus-Resumable':'1.0.0','Upload-Length':String(file.buffer.length),'Upload-Offset':String(fixture.offset)}})
    }
    if (path.endsWith('/'+ids.doc+'/finalize') && method==='POST') {
      fixture.writes.push(['finalize'])
      fixture.row={id:ids.doc,title:file.name,version:1,status:'ready'}
      return reply(fixture.row)
    }
    return rows([])
  })
  await page.goto('/app/courses/'+ids.course)
  await label(page,'Documents').click()
  await expect(page.locator('.sc-upload')).toBeVisible()
  return fixture
}

async function openChooser(page) {
  const [chooser]=await Promise.all([page.waitForEvent('filechooser'), page.getByText('Choose a file',{exact:true}).click()])
  return chooser
}
async function backgroundCheck(page, fixture, event='foreground') {
  const old=fixture.checks
  fixture.gate=deferred()
  if(event==='refresh') {
    await page.evaluate(async()=>{
      const {authClient}=await import('/src/features/auth/client.js')
      const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx')
      const {error}=await authClient(authConfig).auth.refreshSession()
      if(error)throw Error('local fixture refresh failed')
    })
  } else await page.evaluate(()=>{
    window.dispatchEvent(new Event('blur'))
    window.dispatchEvent(new Event('focus'))
    // Supabase listens on window; foreground recovery emits SIGNED_IN for the current session.
    window.dispatchEvent(new Event('visibilitychange'))
  })
  await expect.poll(()=>fixture.checks).toBeGreaterThan(old)
  await expect(page.getByRole('heading',{name:'QA picker course'})).not.toBeVisible()
  await expect(label(page,'Documents')).not.toBeVisible()
  await expect(label(page,'Upload file')).not.toBeVisible()
}
function finishCheck(fixture) {
  const g=fixture.gate
  fixture.gate=null
  g.resolve()
}

for (const [order,file,syllabus,event] of [
  ['before verification',docx,true],['during verification',pdf,false],['during token refresh',docx,true,'refresh'],['after verification',docx,true],
]) test('native choice '+order+' survives foreground recheck and submits exactly once', async ({page})=>{
  const f=await openCourse(page,file)
  const mark=page.getByRole('checkbox',{name:'This is a syllabus'})
  if(syllabus) await mark.check()
  const chooser=await openChooser(page)
  const original=chooser.element()
  if(order==='before verification') await chooser.setFiles(file)
  await backgroundCheck(page,f,event)
  try {
    expect(await original.evaluate(el=>el.isConnected),'the original picker input must remain mounted during verification').toBe(true)
    if(order.startsWith('during')) await chooser.setFiles(file)
    expect(f.writes).toEqual([])
    expect(f.unexpected).toEqual([])
  } finally { finishCheck(f) }
  await expect(page.locator('#work-documents')).toBeVisible()
  if(order==='after verification') await chooser.setFiles(file)
  await expect(page.locator('.sc-upload')).toContainText(file.name)
  if(syllabus) await expect(mark).toBeChecked(); else await expect(mark).not.toBeChecked()
  expect(await original.evaluate(el=>el===document.querySelector('input[type=file]'))).toBe(true)
  if(order==='after verification') {
    await backgroundCheck(page,f)
    finishCheck(f)
    await expect(page.locator('#work-documents')).toBeVisible()
    await expect(page.locator('.sc-upload')).toContainText(file.name)
    await expect(mark).toBeChecked()
  }
  expect(f.writes).toEqual([])
  await label(page,'Upload file').click()
  await expect(page.getByRole('button',{name:'Delete document'})).toBeVisible()
  expect(f.writes.map(([event])=>event)).toEqual(['reserve','HEAD','PATCH','finalize'])
  expect(f.credentials).toEqual([true,true,true,true])
  expect(f.payloads).toEqual([[file.buffer.length,createHash('sha256').update(file.buffer).digest('hex')]])
  expect(f.writes[0][1]).toEqual({name:file.name,bytes:file.buffer.length,mime:file.mimeType,syllabus,
    sha256:createHash('sha256').update(file.buffer).digest('hex')})
  await page.reload()
  await label(page,'Documents').click()
  await expect(page.locator('#work-documents')).toContainText(file.name)
  expect(f.writes).toHaveLength(4)
})

test('cancel, invalid selection, and reselect start no transfer',async({page})=>{
  const f=await openCourse(page)
  await (await openChooser(page)).setFiles([])
  await expect(label(page,'Upload file')).toHaveCount(0)
  await (await openChooser(page)).setFiles({name:'invalid.txt',mimeType:'text/plain',buffer:Buffer.from('Synthetic')})
  await expect(page.locator('.sc-upload [role=alert]')).toBeVisible()
  await expect(label(page,'Upload file')).toHaveCount(0)
  await (await openChooser(page)).setFiles({...pdf,buffer:Buffer.alloc(0)})
  await expect(page.locator('.sc-upload [role=alert]')).toBeVisible()
  await expect(label(page,'Upload file')).toHaveCount(0)
  await (await openChooser(page)).setFiles(pdf)
  await expect(label(page,'Upload file')).toBeVisible()
  await label(page,'Cancel').click()
  await (await openChooser(page)).setFiles(pdf)
  await expect(page.locator('.sc-upload')).toContainText(pdf.name)
  expect(f.writes).toEqual([])
})

test('updated notice discards selected file, flag and old picker, and does not upload',async({page})=>{
  const f=await openCourse(page)
  await page.getByRole('checkbox',{name:'This is a syllabus'}).check()
  const chooser=await openChooser(page)
  await chooser.setFiles(docx)
  await backgroundCheck(page,f)
  f.verify={...accepted, current_notice_version:'v2',consent_state:'stale'}
  finishCheck(f)
  await expect(label(page,'Accept and continue')).toBeVisible()
  expect(await chooser.element().evaluate(el=>el.isConnected)).toBe(false)
  await expect(page.getByText(docx.name)).toHaveCount(0)
  expect(f.writes).toEqual([])
})

test('server denial clears the selection instead of restoring the previous form',async({page})=>{
  const f=await openCourse(page)
  const chooser=await openChooser(page)
  await chooser.setFiles(pdf)
  await backgroundCheck(page,f)
  f.verify=null
  finishCheck(f)
  await expect(page.getByText('Access denied',{exact:true})).toBeVisible()
  expect(await chooser.element().evaluate(el=>el.isConnected)).toBe(false)
  await expect(page.getByText(pdf.name)).toHaveCount(0)
  expect(f.writes).toEqual([])
})

test('SDK logout during a slow check never restores the draft on late completion',async({page})=>{
  const f=await openCourse(page)
  const chooser=await openChooser(page)
  await chooser.setFiles(pdf)
  await backgroundCheck(page,f)
  try {
    await page.evaluate(async()=>{
      const {authClient}=await import('/src/features/auth/client.js')
      const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx')
      const {error}=await authClient(authConfig).auth.signOut({scope:'local'})
      if(error)throw Error('local fixture sign out failed')
    })
    await expect(page.getByRole('link',{name:'Sign in',exact:true}).first()).toBeVisible()
    expect(await chooser.element().evaluate(el=>el.isConnected)).toBe(false)
  } finally { finishCheck(f) }
  await expect(page.locator('#work-documents')).toHaveCount(0)
  expect(f.writes).toEqual([])
})

test('navigating to another own course does not carry the file or checkbox',async({page})=>{
  const f=await openCourse(page)
  await page.getByRole('checkbox',{name:'This is a syllabus'}).check()
  await (await openChooser(page)).setFiles(docx)
  await page.getByRole('link',{name:'Courses',exact:true}).click()
  await page.getByRole('link',{name:'QA second course',exact:true}).click()
  await label(page,'Documents').click()
  await expect(page.locator('.sc-upload')).not.toContainText(docx.name)
  await expect(page.getByRole('checkbox',{name:'This is a syllabus'})).not.toBeChecked()
  await expect(label(page,'Upload file')).toHaveCount(0)
  expect(f.writes).toEqual([])
})

test('failed verification drops the draft; retry starts a clean verified form',async({page})=>{
  const f=await openCourse(page)
  await page.getByRole('checkbox',{name:'This is a syllabus'}).check()
  const chooser=await openChooser(page)
  await chooser.setFiles(docx)
  await backgroundCheck(page,f)
  f.verify=false
  finishCheck(f)
  await expect(label(page,'Retry')).toBeVisible()
  expect(await chooser.element().evaluate(el=>el.isConnected)).toBe(false)
  f.verify=accepted
  await label(page,'Retry').click()
  await label(page,'Documents').click()
  await expect(label(page,'Upload file')).toHaveCount(0)
  await expect(page.getByRole('checkbox',{name:'This is a syllabus'})).not.toBeChecked()
  expect(f.writes).toEqual([])
})

for(const differentUser of [false,true]) test('draft resets on '+(differentUser?'new local user':'new login session for the same user'),async({page})=>{
  const f=await openCourse(page)
  const original=await openChooser(page)
  await original.setFiles(docx)
  await page.getByRole('checkbox',{name:'This is a syllabus'}).check()
  await expect(page.locator('.sc-upload')).toContainText(docx.name)
  f.nextLogin=fixtureSession(3,differentUser?ids.doc:ids.user,ids.intent)
  const checked=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/v2/session')
  await page.evaluate(async()=>{
    const {authClient}=await import('/src/features/auth/client.js')
    const {authConfig}=await import('/src/features/auth/WorkspaceAuth.jsx')
    // Ordinary SDK login; the local mock, not Google/Supabase, answers this request.
    const {error}=await authClient(authConfig).auth.signInWithIdToken({provider:'google',token:'local-synthetic-id'})
    if(error)throw Error('local fixture login failed')
  })
  await checked
  await label(page,'Documents').click()
  expect(await original.element().evaluate(el=>el.isConnected)).toBe(false)
  await expect(page.locator('.sc-upload')).not.toContainText(docx.name)
  await expect(page.getByRole('checkbox',{name:'This is a syllabus'})).not.toBeChecked()
  await expect(label(page,'Upload file')).toHaveCount(0)
  expect(f.writes).toEqual([])
})

test('add a document brings keyboard focus to the visible picker button', async ({page})=>{
  const f=await openCourse(page,docx)
  await label(page,'Chat').click()
  await label(page,'Add a document').click()
  const choose=label(page,'Choose a file')
  await expect(choose).toBeVisible()
  await expect(choose).toBeFocused()
  expect(f.writes).toEqual([])
})
