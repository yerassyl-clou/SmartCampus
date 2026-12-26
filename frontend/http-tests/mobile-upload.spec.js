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
async function openCourse(page, file=pdf, start='materials',locale='en') {
  const engine=test.info().project.use
  const webkit=(engine.browserName??engine.defaultBrowserType)==='webkit'
  const initial=fixtureSession(1)
  const fixture = { courses:new Map(), courseKeys:[], reserveKeys:[], chats:[], nextLogin:null,active:initial.access_token,credentials:[],row:null, checks:0, gate:null, verify:accepted, writes:[], unexpected:[], offset:0 }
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
  await page.addInitScript(value=>localStorage.setItem('sc-v2-locale',value),locale)
  await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort('blockedbyclient'))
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
    if (path.endsWith('/courses') && method==='POST') {
      const key=req.headers()['idempotency-key']
      fixture.courseKeys.push(key)
      fixture.courses.set(key,{id:ids.course,name:req.postDataJSON().name})
      if(fixture.loseCourse && fixture.courseKeys.length===1) return route.abort()
      return reply(fixture.courses.get(key))
    }
    if (path.endsWith('/courses') && start==='new') return rows([...fixture.courses.values()])
    if (path.endsWith('/threads') && method==='POST') fixture.chats.push(req.postDataJSON())
    if (path.endsWith('/courses')) return rows([{id:ids.course,name:'QA picker course'},{id:ids.intent,name:'QA second course'}])
    if (path.endsWith('/courses/'+ids.intent)) return reply({id:ids.intent,name:'QA second course'})
    if (path.endsWith('/courses/'+ids.course)) return reply({id:ids.course,name:'QA picker course'})
    if (path.endsWith('/documents') && method==='GET') return rows(fixture.row?[fixture.row]:[])
    if (path.endsWith('/uploads') && method==='POST') {
      expect(path).toBe('/api/v2/courses/'+ids.course+'/uploads')
      fixture.reserveKeys.push(req.headers()['idempotency-key'])
      fixture.writes.push(['reserve',req.postDataJSON()])
      if(fixture.loseUpload && fixture.reserveKeys.length===1) return route.abort()
      if(fixture.refusal) return route.fulfill({status:409,json:{error:{code:fixture.refusal}}})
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
      fixture.row={id:ids.doc,title:file.name,version:1,status:fixture.nextStatus ?? 'ready'}
      return reply(fixture.row)
    }
    return rows([])
  })
  if(start==='new'){
    await page.goto('/app/courses')
    await label(page,'New course').click()
    return fixture
  }
  await page.goto('/app/courses/'+ids.course)
  await label(page,{en:'Materials',ru:'Материалы',kk:'Материалдар'}[locale]).click()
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
  await expect(label(page,'Materials')).not.toBeVisible()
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
  await expect(page.getByRole('button',{name:/File actions/})).toBeVisible()
  expect(f.writes.map(([event])=>event)).toEqual(['reserve','HEAD','PATCH','finalize'])
  expect(f.credentials).toEqual([true,true,true,true])
  expect(f.payloads).toEqual([[file.buffer.length,createHash('sha256').update(file.buffer).digest('hex')]])
  expect(f.writes[0][1]).toEqual({name:file.name,bytes:file.buffer.length,mime:file.mimeType,syllabus,
    sha256:createHash('sha256').update(file.buffer).digest('hex')})
  await page.reload()
  await label(page,'Materials').click()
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

// Source-only recovery guidance. Exact invalid sizes/types remain local and
// never reserve; an ordinary filename cannot auto-mark the recovery copy.
for(const [locale,width,oldText,sizeText,uploadName,markerName,tip] of [
  ['en',1440,'.DOC is not supported','over 10 MB','Upload file','This is a syllabus','For a file part'],
  ['ru',375,'Формат .DOC не поддерживается','Файл больше 10 МБ','Загрузить файл','Это силлабус','Для части файла'],
  ['kk',320,'.DOC пішімі қолдау таппайды','Файл 10 МБ-тан үлкен','Файлды жүктеу','Бұл силлабус','Файлдың бөлігі үшін'],
])test('upload recovery '+locale+' invalid inputs stay local and explicit material reserve',async({page})=>{
  await page.setViewportSize({width,height:900})
  const valid={...pdf,name:'Local-syllabus-'+ 'x'.repeat(112)+'.pdf'}
  const f=await openCourse(page,valid,'materials',locale)
  const picker=page.locator('.sc-upload [data-document-picker]')
  const mark=page.getByRole('checkbox',{name:markerName,exact:true})
  await mark.check()
  const help=page.locator('.sc-upload-help')
  await expect(help.locator('summary')).toContainText('.DOC')
  await help.locator('summary').focus();await page.keyboard.press('Enter')
  await expect(help).toHaveAttribute('open','')
  await expect(help).toContainText({en:'No online converter needed.',ru:'Онлайн-конвертер не нужен.',kk:'Онлайн конвертер қажет емес.'}[locale])
  await help.locator('summary').press('Enter')
  expect(f.writes).toEqual([])
  const select=async file=>{
    await picker.focus()
    const [chooser]=await Promise.all([page.waitForEvent('filechooser'),picker.press('Enter')])
    await chooser.setFiles(file)
  }
  await select({name:'Local-syllabus.DOC',mimeType:'application/msword',buffer:Buffer.from('synthetic')})
  const alert=page.locator('.sc-upload [role=alert]')
  await expect(alert).toContainText(oldText)
  await expect(mark).not.toBeChecked()
  await expect(label(page,uploadName)).toHaveCount(0)
  expect(f.writes).toEqual([])
  const shots=process.env.SMARTCAMPUS_UPLOAD_RECOVERY_CAPTURE_DIR
  if(shots)await page.screenshot({path:shots+'/invalid-doc-'+locale+'.png'})
  await select({name:'Local-syllabus.pdf',mimeType:'application/pdf',buffer:Buffer.alloc(10_000_001)})
  await expect(alert).toContainText(sizeText)
  await expect(label(page,uploadName)).toHaveCount(0)
  expect(f.reserveKeys).toHaveLength(0)
  if(shots)await page.screenshot({path:shots+'/oversize-'+locale+'.png'})
  await select(valid)
  await expect(page.locator('.sc-upload')).toContainText(tip)
  await expect(mark).not.toBeChecked()
  await expect(label(page,uploadName)).toBeEnabled()
  expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  expect(f.writes).toEqual([])
  if(shots)await page.screenshot({path:shots+'/material-recovery-'+locale+'.png'})
  await label(page,uploadName).click()
  await expect.poll(()=>f.writes.map(row=>row[0])).toEqual(['reserve','HEAD','PATCH','finalize'])
  expect(f.reserveKeys).toHaveLength(1)
  expect(f.writes[0][1]).toEqual({name:valid.name,bytes:valid.buffer.length,mime:valid.mimeType,syllabus:false,
    sha256:createHash('sha256').update(valid.buffer).digest('hex')})
})
test('syllabus filename suggestion never overrides explicit draft intent or carries it to replacement',async({page})=>{
  const f=await openCourse(page)
  const mark=page.getByRole('checkbox',{name:'This is a syllabus'})
  const suggested={...pdf,name:'Course-syllabus.pdf'}
  const replace=async file=>{
    const [chooser]=await Promise.all([page.waitForEvent('filechooser'),label(page,'Replace').click()])
    await chooser.setFiles(file)
  }
  // An explicit negative prior to choosing must beat a filename suggestion.
  await mark.check(); await mark.uncheck()
  await (await openChooser(page)).setFiles(suggested)
  await expect(mark).not.toBeChecked()
  // The next file is a new choice, so its visible filename suggestion applies.
  await replace(suggested)
  await expect(mark).toBeChecked()
  await mark.uncheck()
  await backgroundCheck(page,f)
  finishCheck(f)
  await expect(page.locator('#work-documents')).toBeVisible()
  await expect(mark).not.toBeChecked()
  // A previous file's explicit affirmative is not inherited by generic bytes.
  await mark.check(); await replace(pdf)
  await expect(mark).not.toBeChecked()
  await expect(page.locator('.sc-upload')).toContainText(pdf.name)
  await replace({...suggested,name:'Course-syllabus-part-2.pdf'})
  await expect(mark).not.toBeChecked()
  await expect(page.locator('.sc-upload')).toContainText('For a file part')
  for(const name of ['Силлабус-часть-2.pdf','Силлабус-2-бет.pdf','Syllabus-part1of3.pdf','Syllabus-part-A.pdf','Syllabus-split.pdf','Силлабус-часть1из3.pdf','Силлабус-бөлік-А.pdf']){
    await label(page,'Cancel').click()
    await (await openChooser(page)).setFiles({...suggested,name})
    await expect(mark).not.toBeChecked()
    await expect(page.locator('.sc-upload')).toContainText('For a file part')
  }
  await label(page,'Cancel').click()
  await (await openChooser(page)).setFiles({...suggested,name:'Course-semester-2-syllabus.pdf'})
  await expect(mark).toBeChecked()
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
  await label(page,'Materials').click()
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
  await label(page,'Materials').click()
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
  await label(page,'Materials').click()
  expect(await original.element().evaluate(el=>el.isConnected)).toBe(false)
  await expect(page.locator('.sc-upload')).not.toContainText(docx.name)
  await expect(page.getByRole('checkbox',{name:'This is a syllabus'})).not.toBeChecked()
  await expect(label(page,'Upload file')).toHaveCount(0)
  expect(f.writes).toEqual([])
})

test('empty chat gives keyboard access to the visible picker button', async ({page})=>{
  const f=await openCourse(page,docx)
  await label(page,'Chat').click()
  await expect(page.getByText('Add your first material')).toBeVisible()
  const choose=label(page,'Choose a file')
  await expect(choose).toBeVisible()
  await expect(choose).toBeFocused()
  expect(f.writes).toEqual([])
})

for(const [order,file] of [['before',docx],['during',pdf],['after',docx]]) {
  test('new course keeps the native input '+order+' revalidation and transfers one file',async({page})=>{
    const f=await openCourse(page,file,'new')
    const chooser=await openChooser(page)
    if(order==='before') await chooser.setFiles(file)
    await backgroundCheck(page,f)
    try {
      expect(await chooser.element().evaluate(el=>el.isConnected)).toBe(true)
      if(order==='during') await chooser.setFiles(file)
      expect(f.writes).toEqual([])
      expect(f.courseKeys).toEqual([])
    } finally {finishCheck(f)}
    await expect(page.getByRole('dialog')).toBeVisible()
    if(order==='after') await chooser.setFiles(file)
    await expect(page.getByRole('textbox')).toHaveValue('QA-picker')
    await page.getByRole('checkbox').check()
    await label(page,'Create course and upload file').click()
    await expect(page).toHaveURL('/app/courses/'+ids.course)
    await expect(page.locator('.sc-prompts')).toBeVisible()
    expect(f.courses.size).toBe(1)
    expect(f.courseKeys).toHaveLength(1)
    expect(f.writes.map(w=>w[0])).toEqual(['reserve','HEAD','PATCH','finalize'])
    expect(f.writes[0][1]).toMatchObject({name:file.name,syllabus:true})
    expect(f.payloads).toEqual([[file.buffer.length,createHash('sha256').update(file.buffer).digest('hex')]])
    await page.reload()
    await expect(page.locator('.sc-prompts')).toBeVisible()
    expect(f.writes).toHaveLength(4)
    expect(f.chats).toEqual([])
  })
}

test('new course validates before creation, keeps edits and separates uncertain retries', async({page})=>{
  const file={...pdf,name:'04-Statistics.PDF'}
  const f=await openCourse(page,file,'new')
  const submit=label(page,'Create course and upload file')
  const input=page.locator('input[type=file]')
  const name=page.getByRole('textbox')
  for(const invalid of [{...pdf,buffer:Buffer.alloc(0)},{...pdf,name:'bad.exe'},{...pdf,buffer:Buffer.alloc(10_000_001)}]){
    await input.setInputFiles(invalid)
    await expect(submit).toBeDisabled()
    await expect(page.getByRole('alert')).toBeVisible()
  }
  await page.locator('.sc-drop').evaluate(node=>{
    const dataTransfer=new DataTransfer()
    for (const name of ['one.pdf','two.pdf']) dataTransfer.items.add(new File(['x'],name))
    node.dispatchEvent(new DragEvent('drop',{dataTransfer,bubbles:true,cancelable:true}))
  })
  await expect(page.getByRole('alert')).toContainText('one file')
  await expect(submit).toBeDisabled()
  for(const title of ['3D Design','2026 History','Қазақ әдебиеті']){
    await input.setInputFiles({...pdf,name:title+'.pdf'})
    await expect(name).toHaveValue(title)
  }
  await input.setInputFiles(file)
  await expect(name).toHaveValue('Statistics')
  await name.fill('Applied statistics')
  await input.setInputFiles(docx)
  await expect(name).toHaveValue('Applied statistics')
  await label(page,'Remove').click()
  await input.setInputFiles(file)
  expect(f.writes).toEqual([])
  expect(f.courseKeys).toEqual([])
  f.loseCourse=true
  f.loseUpload=true
  await submit.click()
  await expect(page.getByRole('alert')).toBeVisible()
  await submit.click()
  await expect(page.locator('.sc-upload [role=alert]')).toContainText('Course created')
  await page.locator('.sc-file-form button.sc-primary').click()
  await expect(page.locator('.sc-prompts')).toBeVisible()
  expect(f.courses.size).toBe(1)
  expect(f.courseKeys).toEqual([f.courseKeys[0],f.courseKeys[0]])
  expect(f.reserveKeys).toEqual([f.reserveKeys[0],f.reserveKeys[0]])
  expect(f.courseKeys[0]).not.toBe(f.reserveKeys[0])
  expect(f.payloads).toHaveLength(1)
  expect(f.chats).toEqual([])
})

test('empty course, rejected uploads and processing preserve a draft without starting a chat', async({page})=>{
  const f=await openCourse(page,pdf,'new')
  await page.getByRole('textbox').fill('Algebra')
  await label(page,'Create without a file').click()
  await expect(page.getByText('Add your first material')).toBeVisible()
  expect(f.writes).toEqual([])
  for(const code of ['duplicate_document','upload_daily_limit','processing_daily_limit']){
    f.refusal=code
    await (await openChooser(page)).setFiles(pdf)
    await label(page,'Upload file').click()
    await expect(page.locator('.sc-upload [role=alert]')).toBeVisible()
    await expect(page.locator('.sc-file-form button.sc-primary')).toHaveCount(0)
    await label(page,'Cancel').click()
  }
  f.refusal=null
  f.nextStatus='processing'
  await (await openChooser(page)).setFiles(pdf)
  await label(page,'Upload file').click()
  await expect(page.locator('.sc-availability')).toContainText('Processing document')
  const field=page.getByRole('textbox')
  await field.fill('Keep this draft')
  await expect(label(page,'Send')).toBeDisabled()
  f.row.status='ready'
  await expect(label(page,'Send')).toBeEnabled({timeout:8000})
  await expect(field).toHaveValue('Keep this draft')
  expect(f.chats).toEqual([])
  expect(f.courseKeys).toHaveLength(1)
})

test('dropping one file into the new course does not transmit it after consent changes',async({page})=>{
  const f=await openCourse(page,pdf,'new')
  await page.locator('.sc-drop').evaluate(node=>{
    const dataTransfer=new DataTransfer()
    dataTransfer.items.add(new File(['synthetic'],'04-Statistics.pdf',{type:'application/pdf'}))
    node.dispatchEvent(new DragEvent('drop',{dataTransfer,bubbles:true,cancelable:true}))
  })
  await expect(page.getByRole('textbox')).toHaveValue('Statistics')
  await backgroundCheck(page,f)
  f.verify={...accepted,current_notice_version:'v2',consent_state:'stale'}
  finishCheck(f)
  await expect(label(page,'Accept and continue')).toBeVisible()
  await expect(page.locator('input[type=file]')).toHaveCount(0)
  expect(f.courseKeys).toEqual([])
  expect(f.writes).toEqual([])
})

test('unreadable scan stays blocked across reload without another upload',async({page})=>{
  const f=await openCourse(page,pdf,'new')
  f.nextStatus='failed'
  await (await openChooser(page)).setFiles(pdf)
  await label(page,'Create course and upload file').click()
  for(let i=0;i<2;i++){
    if(i)await page.reload()
    await expect(page.locator('.sc-availability')).toContainText('Could not read this file')
    await expect(label(page,'Send')).toBeDisabled()
    await expect(page.locator('.sc-availability')).toContainText('No reliable extracted text is available for course answers.')
    await expect(page.locator('.sc-availability').getByRole('button',{name:'Course materials'})).toBeVisible()
    await expect(label(page,'Choose a file')).toHaveCount(0)
    await expect(page.locator('.sc-first-material')).toHaveCount(0)
  }
  expect(f.writes.map(w=>w[0])).toEqual(['reserve','HEAD','PATCH','finalize'])
  expect(f.chats).toEqual([])
})
