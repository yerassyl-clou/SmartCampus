/** Run from the repository root with a fresh closed_stage instance. No network mocks. */
import { writeFileSync } from 'node:fs'
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { syllabusPdf } from './syllabus.mjs'

const base = 'http://127.0.0.1:5197'
const lab = task => execFileSync('.venv/bin/python', ['tools/closed_stage/scenario.py',task])
const browser = await chromium.launch()
const controls = (page,name) => page.getByRole('button',{name,exact:true})
let current
const failures=[]
async function account(role,width) {
  const page = await browser.newPage({viewport:{width,height:900},baseURL:base,acceptDownloads:true})
  current=page
  page.setDefaultTimeout(6500)
  page.on('pageerror', e=>failures.push(e.name))
  page.on('response',r=>{if(r.status()>=400)console.log('HTTP',r.status(),new URL(r.url()).pathname.replace(/[0-9a-f-]{36}/g,'…'))})
  page.on('request',r=>{if(r.url().startsWith('http')&&new URL(r.url()).origin!==base)failures.push('external request')})
  await page.goto('/signin')
  await controls(page,'Continue with Google').click()
  await controls(page,role).click()
  await accept(page)
  await page.reload()
  await controls(page,'New course').waitFor()
  await fits(page)
  console.log(role,'PKCE, consent and session reload',width)
  return page
}
async function fits(page) {
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'page overflow')
}
async function accept(page) {
  const ok = controls(page,'Accept and continue')
  await ok.or(controls(page,'New course')).first().waitFor()
  if(await ok.isVisible())await ok.click()
  await controls(page,'New course').waitFor()
}
async function course(page,title) {
  await controls(page,'New course').click()
  await page.getByRole('dialog').getByRole('textbox').fill(title)
  await controls(page,'Create without a file').click()
  await page.getByRole('heading',{name:title,exact:true}).waitFor()
  await controls(page,'Materials').waitFor()
  await fits(page)
  return new URL(page.url()).pathname
}
async function upload(page, file, syllabus, entry='materials') {
  if (entry==='new') {
    await controls(page,'New course').click()
  } else if (entry==='chat') {
    await controls(page,'Chat').click()
    await page.locator('textarea').fill('When is Orchid fieldwork due?')
    await controls(page,'Add a file to this course').click()
    await controls(page,'Upload material').click()
  } else await controls(page,'Materials').click()
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'),controls(page,'Choose a file').click()])
  await chooser.setFiles(file)
  if(entry==='new'){
    const name=page.getByRole('dialog').getByRole('textbox')
    assert.equal(await name.inputValue(),'Systems')
    await name.fill('Systems lab')
  }
  await page.getByRole('checkbox',{name:'This is a syllabus'}).setChecked(syllabus)
  const reserved=page.waitForResponse(r=>r.url().endsWith('/uploads'),{timeout:8000})
  await controls(page,entry==='new'?'Create course and upload file':'Upload file').click()
  const reservation=await reserved
  assert.equal(reservation.status(),201,'reservation')
  const {data}=await reservation.json()
  if(entry!=='materials'){
    await page.locator('.sc-availability button').filter({hasText:entry==='new'?file.name:'Materials (2)'}).waitFor({timeout:16000})
    if(entry==='chat')assert.equal(await page.locator('textarea').inputValue(),'When is Orchid fieldwork due?')
    await controls(page,'Materials').click()
  }
  const row=page.locator('#documents li').filter({hasText:file.name})
  await row.locator('.sc-document-state').filter({hasText:/^Ready for questions$/}).waitFor({timeout:14000})
  assert.equal(await page.locator('#documents').getByText(/download/i).count(),0)
  const headers=auth(reservation)
  assert.equal((await page.request.get(api+'/documents/'+data.document_id+'/download',{headers})).status(),404)
  const duplicate=await replayPost(page,reservation)
  assert.deepEqual(duplicate,data)
  console.log(file.name,'ready, reservation replayed, original unavailable')
  return data.document_id
}
const api='/api/v2'
const report=api+'/admin/metrics'
const auth=response=>({Authorization:response.request().headers().authorization})
async function replayPost(page,response){
  const request=response.request()
  const headers={...auth(response),'Idempotency-Key':request.headers()['idempotency-key']}
  const replay=await page.request.post(response.url(),{headers,data:request.postDataJSON()})
  assert.equal(replay.status(),response.status())
  return (await replay.json()).data
}
async function send(page,question,kind){
  const textarea=page.locator('textarea')
  await textarea.fill(question)
  const sent=page.waitForResponse(r=>r.url().endsWith('/messages')&&r.request().method()==='POST')
  await controls(page,'Send').click()
  const reply=await sent
  assert.equal(reply.status(),200)
  const answer=(await reply.json()).data
  assert.equal(answer.kind,kind)
  await page.locator('[data-role=assistant] p').filter({hasText:answer.text}).first().waitFor()
  return {answer,reply}
}
async function csvParity(page,button,expected){
  const csvDownload=page.waitForEvent('download')
  await controls(page,button).click()
  const file=await (await csvDownload).path()
  execFileSync('.venv/bin/python',['-c',`import csv,json,sys
with open(sys.argv[1]) as f: rows=list(csv.DictReader(f))
assert rows==[{k:'null' if v is None else str(v) for k,v in row.items()} for row in json.load(sys.stdin)]`,file],
    {input:JSON.stringify(expected)})
}
async function forbidden(page,headers,urls,status){
  for(const url of urls)assert.equal((await page.request.get(url,{headers})).status(),status)
}
async function logout(page) {
  const invalidated=page.waitForResponse(r=>r.request().method()==='DELETE'&&r.url().endsWith('/session'))
  await controls(page,'Sign out').first().click()
  assert.equal((await invalidated).status(),204)
  await controls(page,'Continue with Google').waitFor()
}
const label='Ecology lab'
try {
  lab('profile-fixtures')
  const student=await account('Student',1440)
  const path=await course(student,label)
  const pdf=await upload(student,{name:'Brief.pdf',mimeType:'application/pdf',buffer:syllabusPdf(10_000_000)},true)
  const doc=await upload(student,{name:'Fieldwork.docx',mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer:lab('docx')},false,'chat')
  if(process.env.STAGE_EVIDENCE) await student.screenshot({path:process.env.STAGE_EVIDENCE+'/uploads.png',fullPage:true})
  const candidate=student.locator('#documents .sc-work-result li').filter({hasText:'Orchid'})
  const inspect=student.waitForResponse(r=>r.url().includes('/'+doc+'/source?chunk_id='))
  await candidate.locator('button').first().click()
  const excerpt=(await (await inspect).json()).data
  assert.equal(excerpt.page_or_section,'paragraph:2')
  await student.getByRole('dialog').getByText(/Orchid/).waitFor()
  await student.keyboard.press('Escape')
  await controls(candidate,'Confirm').click()
  await student.getByRole('dialog').locator('button[type=submit]').click()
  await student.locator('button[aria-controls="work-deadlines"]').click()
  await student.locator('#work-deadlines').getByText(/Orchid/).waitFor()
  await student.locator('button[aria-controls="work-chat"]').click()
  const localSource=student.getByRole('combobox',{name:'Local source',exact:true})
  await localSource.waitFor()
  await localSource.selectOption('')
  const ambiguous=await send(student,'When is Orchid fieldwork due?','insufficient')
  assert.deepEqual(ambiguous.answer.citations,[])
  assert.match(ambiguous.answer.text,/cannot verify a single source/i)
  assert.deepEqual(ambiguous.reply.request().postDataJSON(),{
    question:'When is Orchid fieldwork due?',locale:'en',local_only:true,
  })
  await localSource.selectOption(doc)
  const {answer,reply}=await send(student,'When is Orchid fieldwork due?','grounded')
  assert.deepEqual(reply.request().postDataJSON(),{
    question:'When is Orchid fieldwork due?',locale:'en',local_only:true,local_document_id:doc,
  })
  assert.deepEqual(answer.citations,[excerpt])
  assert.equal(excerpt.quote,'Orchid fieldwork is due on 2027-02-18.')
  const threadPath=new URL(student.url()).pathname
  const headers=auth(reply)
  assert.deepEqual(await replayPost(student,reply),answer)
  await localSource.selectOption(pdf)
  const second=await send(student,'When is the project proposal due?','grounded')
  assert.deepEqual(second.reply.request().postDataJSON(),{
    question:'When is the project proposal due?',locale:'en',local_only:true,local_document_id:pdf,
  })
  assert.equal(second.answer.citations[0].document_id,pdf)
  assert.equal(second.answer.citations[0].quote,'Project proposal is due on 2026-11-28.')
  const missing=await send(student,'When is the asteroid expedition due?','insufficient')
  assert.deepEqual(missing.answer.citations,[])
  assert.equal(missing.answer.text,'I could not verify that in the course materials.')
  await student.reload()
  await student.locator('[data-role=assistant]').getByText(missing.answer.text,{exact:true}).waitFor()
  assert.equal(await student.locator('[data-role=user]').count(),4)
  await controls(student,'Open source').first().click()
  await student.getByRole('dialog').getByText(/Orchid/).waitFor()
  await student.keyboard.press('Escape')
  await fits(student)
  console.log('deadline, second chunk in both paths, replay and persisted chat passed')
  if(process.env.STAGE_EVIDENCE)await student.screenshot({path:process.env.STAGE_EVIDENCE+'/course.png'})
  const other=await account('Student B',375)
  const otherPdf=await upload(other,{name:'Systems.pdf',mimeType:'application/pdf',buffer:syllabusPdf(10_000_000)},false,'new')
  const otherPath=new URL(other.url()).pathname
  await other.locator('button[aria-controls="work-chat"]').click()
  const mobile=await send(other,'When is the project proposal due?','grounded')
  assert.equal(mobile.answer.citations[0].document_id,otherPdf)
  assert.equal(mobile.answer.citations[0].quote,'Project proposal is due on 2026-11-28.')
  const otherHeaders=auth(mobile.reply)
  await controls(other,'Open source').click()
  await other.getByRole('dialog').getByText(/Project proposal is due/).waitFor()
  assert.equal(await other.getByRole('dialog').locator('mark').innerText(),mobile.answer.citations[0].quote)
  assert.equal(await other.getByRole('dialog').locator('mark').evaluate(node=>getComputedStyle(node).clipPath),'none')
  await fits(other)
  if(process.env.STAGE_EVIDENCE)await other.screenshot({path:process.env.STAGE_EVIDENCE+'/mobile-source.png'})
  await other.keyboard.press('Escape')
  const source=api+'/documents/'+doc+'/source?chunk_id='+excerpt.chunk_id
  const firstPrivate=[path.replace('/app',api),source,reply.url()]
  const secondPrivate=[otherPath.replace('/app',api),api+'/documents/'+otherPdf+'/source',mobile.reply.url()]
  await forbidden(other,otherHeaders,firstPrivate,404)
  await forbidden(student,headers,secondPrivate,404)
  console.log('mobile PDF citation and mutual student isolation passed')
  const operator=await account('Operator',375)
  const reportResponse=operator.waitForResponse(r=>r.url().endsWith('/admin/metrics')&&r.request().method()==='POST')
  await operator.goto('/app/admin')
  const live=await reportResponse
  assert.equal(live.status(),200)
  const real=(await live.json()).data
  assert.ok(real.every(row=>row.classification==='registered'&&row.mode==='live'))
  for(const key of ['total_registered','active_accounts','rolling_30_day_mau','document_uploaded','user_messages'])
    assert.equal(real.find(row=>row.metric===key).value,0,key)
  await operator.getByText('No accounts in this group',{exact:true}).waitFor()
  const synthetic=operator.waitForResponse(r=>r.url().endsWith('/admin/metrics?synthetic=true')&&r.request().method()==='POST')
  await controls(operator,'Synthetic run').click()
  const result=await synthetic
  assert.equal(result.status(),200,'operator report')
  const rows=(await result.json()).data
  const operatorHeaders=auth(result)
  await forbidden(operator,operatorHeaders,[...firstPrivate,...secondPrivate],404)
  const sid=rows[0].snapshot_id
  assert.notEqual(sid,real[0].snapshot_id)
  const snapshot='?snapshot_id='+sid
  const protectedPaths=['','/export','/accounts','/accounts/export'].map(suffix=>report+suffix+snapshot)
  for(const [who,identity] of [[student,headers],[other,otherHeaders]]){
    await forbidden(who,identity,protectedPaths,403)
    assert.equal((await who.request.post(result.url(),{headers:{...identity,'Idempotency-Key':crypto.randomUUID()},data:{}})).status(),403)
  }
  const read=await operator.request.get(report+snapshot,{headers:operatorHeaders})
  assert.deepEqual((await read.json()).data,rows)
  await operator.locator('details:has(.report-scope) summary').click()
  await operator.getByText(sid,{exact:true}).waitFor()
  assert.equal(await operator.locator('.report-metrics > div').count(),rows.length)
  for(const [i,row] of rows.entries()){
    const metric=operator.locator('.report-metrics > div').nth(i)
    if(row.value===null)assert.ok(row.limitation && (await metric.innerText()).includes('Data unavailable'))
    else assert.equal(await metric.locator('strong').innerText(),String(row.value))
  }
  const values=Object.fromEntries(rows.map(r=>[r.metric,r.value]))
  assert.equal(rows.length,12)
  assert.ok(rows.every(row=>row.snapshot_id===sid && row.as_of===rows[0].as_of &&
    row.release_id==='closed-rc' && row.classification==='synthetic' && row.mode==='test' && row.timezone==='Asia/Almaty' &&
    row.workspace_id==='33333333-3333-4333-8333-333333333333'))
  console.log('report',sid,rows[0].as_of,values)
  for(const [key,count] of Object.entries({total_registered:2,active_accounts:2,rolling_30_day_mau:2,
    document_uploaded:3,document_ready:3,syllabus_uploaded:1,syllabus_ready:1,user_messages:5,
    assistant_messages:5,chat_users:2,daily_active_history:null}))assert.equal(values[key],count,key)
  const counters=[
    {account_id:'22222222-2222-4222-8222-222222222222',document_uploaded:2,user_messages:4},
    {account_id:'44444444-4444-4444-8444-444444444444',document_uploaded:1,user_messages:1},
  ]
  const expected=counters.map((row,i)=>({...row,display_name:i?'Student B':'Student A'}))
  async function roster(query=''){
    const res=await operator.request.get(report+'/accounts'+snapshot+query,{headers:operatorHeaders})
    assert.equal(res.status(),200)
    return (await res.json()).data
  }
  const {page,page_size,total,accounts,...scope}=await roster()
  assert.deepEqual([page,page_size,total],[1,25,2])
  assert.deepEqual(accounts,expected)
  const transfers=rows.find(row=>row.metric==='document_uploaded')
  for(const key of ['snapshot_id','workspace_id','release_id','classification','mode','window_from','window_until',
    'timezone','as_of','observed_from','effective_from','effective_until','coverage_status','limitation'])
    assert.equal(scope[key],transfers[key],key)
  assert.doesNotMatch(JSON.stringify([scope,accounts,rows]),/@|Orchid|fieldwork|proposal|Brief|Systems|asteroid|\.pdf|\.docx/i)
  for(const i of [1,2,3]){
    const part=await roster('&page_size=1&page='+i)
    assert.deepEqual(part,{...scope,page:i,page_size:1,total,accounts:expected.slice(i-1,i)})
  }
  const table=operator.locator('.report-accounts tbody tr')
  await table.nth(1).waitFor()
  assert.equal(await table.count(),2)
  for(const [i,row] of expected.entries())
    assert.deepEqual(await table.nth(i).locator('th,td').allTextContents(),
      [row.display_name+row.account_id.slice(0,8),String(row.document_uploaded),String(row.user_messages)])
  await csvParity(operator,'Download CSV',rows)
  await csvParity(operator,'Download accounts CSV',counters.map(row=>({...scope,...row})))
  await fits(operator)
  if(process.env.STAGE_EVIDENCE)await operator.screenshot({path:process.env.STAGE_EVIDENCE+'/report.png',fullPage:true})
  const retention=JSON.parse(lab('evidence').toString())
  assert.equal(retention.ready,3)
  console.log('Storage',retention)
  if(process.env.STAGE_EVIDENCE){
    writeFileSync(process.env.STAGE_EVIDENCE+'/slice.json',JSON.stringify({retention,scope,accounts:counters,rows,real},null,2))
    await operator.setViewportSize({width:1360,height:960})
    await operator.screenshot({path:process.env.STAGE_EVIDENCE+'/operator.png',fullPage:true})
    await operator.setViewportSize({width:375,height:900})
  }
  const before=lab('count').toString()
  assert.deepEqual(await replayPost(operator,result),rows)
  assert.equal(lab('count').toString(),before)
  lab('expire')
  try{
    lab('verify-expiry')
    await forbidden(operator,operatorHeaders,protectedPaths,403)
    assert.equal((await operator.request.post(report,{headers:{...operatorHeaders,'Idempotency-Key':crypto.randomUUID()},data:{}})).status(),403)
    assert.equal(lab('count').toString(),before)
  }finally{lab('renew')}
  console.log('operator ACL, expiry, UI/JSON/CSV, snapshot parity and isolation passed')
  current=student
  await student.goto('/app/admin')
  await student.getByText('Access denied').waitFor()
  await student.goto(path)
  const docSource=controls(student.locator('#documents li').filter({hasText:'Fieldwork.docx'}),'Source excerpt')
  await student.locator('button[aria-controls="work-documents"]').click()
  await docSource.waitFor()
  lab('rollover')
  for(const identity of [headers,otherHeaders,operatorHeaders])
    await forbidden(student,identity,[source],403)
  await docSource.click()
  await controls(student,'Accept and continue').click()
  await student.locator('button[aria-controls="work-documents"]').click()
  await docSource.waitFor()
  assert.equal((await student.request.get(source,{headers})).status(),200)
  await forbidden(operator,operatorHeaders,protectedPaths,403)
  for(const identity of [operator,other]){
    await identity.goto('/app/courses')
    await accept(identity)
  }
  console.log('consent rollover and independent reacceptance passed')
  console.log(execFileSync('.venv/bin/python',['tools/closed_stage/stage.py','verify'],{encoding:'utf8'}).trim())
  await student.goto(threadPath)
  await controls(student,'Open source').first().waitFor()
  await student.locator('button[aria-controls="work-deadlines"]').click()
  await student.locator('#work-deadlines').getByText(/Orchid/).waitFor()
  await student.locator('button[aria-controls="work-documents"]').click()
  const cited=student.locator('#documents li').filter({hasText:'Fieldwork.docx'})
  await cited.getByRole('button',{name:/File actions/}).click()
  await controls(cited,'Delete document').click()
  await student.getByRole('dialog').locator('button[type=submit]').click()
  await student.locator('button[aria-controls="work-chat"]').click()
  await student.locator('[data-role=assistant]').getByText('[Source removed]',{exact:true}).waitFor()
  assert.equal(await controls(student,'Open source').count(),1)
  await student.locator('button[aria-controls="work-deadlines"]').click()
  await student.locator('#work-deadlines #deadlines').waitFor()
  assert.equal(await student.locator('#deadlines').getByText(/Orchid/).count(),0)
  assert.equal((await student.request.get(api+'/documents/'+doc+'/source?chunk_id='+excerpt.chunk_id,{headers})).status(),404)
  console.log('deleting cited DOCX removes its quote and deadline from the open thread')
  await student.locator('button[aria-controls="work-documents"]').click()
  const item=student.locator('#documents li').filter({hasText:'Brief.pdf'})
  await item.getByRole('button',{name:/File actions/}).click()
  await controls(item,'Delete document').click()
  await student.getByRole('dialog').locator('button[type=submit]').click()
  await item.waitFor({state:'detached'})
  assert.equal((await student.request.get(api+'/documents/'+pdf+'/download',{headers})).status(),404)
  assert.deepEqual((await roster()).accounts,expected)
  assert.deepEqual((await (await operator.request.get(report+snapshot,{headers:operatorHeaders})).json()).data,rows)
  const fresh=await operator.request.post(result.url(),{headers:{...operatorHeaders,'Idempotency-Key':crypto.randomUUID()},data:{}})
  const latest=(await fresh.json()).data
  assert.notEqual(latest[0].snapshot_id,sid)
  for(const key of ['document_uploaded','document_ready','user_messages'])
    assert.equal(latest.find(row=>row.metric===key).value,values[key])
  // Same snapshot, including after two independent users select the same name.
  await operator.goto('/app/admin')
  await operator.getByText('No accounts in this group',{exact:true}).waitFor()
  await controls(operator,'Synthetic run').click()
  await table.nth(1).waitFor()
  const shown=await operator.locator('.report-scope dd').allTextContents()
  const metrics=await operator.locator('.report-metrics').innerText()
  const twin="Әлия-Нұр О'Коннор"
  for(const [person,i] of [[student,0],[other,1]]){
    await person.getByRole('link',{name:'Profile',exact:true}).click()
    const field=person.getByRole('textbox',{name:'Display name'})
    assert.equal(await field.inputValue(),expected[i].display_name)
    await field.fill('discard')
    await controls(person,'Cancel').click()
    assert.equal(await field.inputValue(),expected[i].display_name)
    await field.fill('  '+twin+'  ')
    await controls(person,'Save').click()
    await person.getByText('Name saved',{exact:true}).waitFor()
    assert.equal(await person.locator('.sc-identity strong').textContent(),twin)
    await fits(person)
    await person.reload()
    assert.equal(await field.inputValue(),twin)
  }
  for(const body of [{user_id:expected[1].account_id},{role:'admin'},{email:'x@example.test'},{accepted:true}]){
    const res=await student.request.patch(api+'/profile',{headers:{...headers,'Idempotency-Key':crypto.randomUUID()},
      data:{...body,display_name:'Forbidden'}})
    assert.equal(res.status(),422)
  }
  await controls(operator,'Refresh names').click()
  await table.nth(1).getByText(twin).waitFor()
  assert.deepEqual(await table.locator('bdi').allTextContents(),[twin,twin])
  assert.deepEqual(await table.locator('code').allTextContents(),['22222222','44444444'])
  assert.deepEqual(await operator.locator('.report-scope dd').allTextContents(),shown)
  assert.equal(await operator.locator('.report-metrics').innerText(),metrics)
  await operator.reload()
  await table.nth(1).getByText(twin).waitFor()
  assert.deepEqual(await operator.locator('.report-scope dd').allTextContents(),shown)
  assert.equal(await operator.locator('.report-metrics').innerText(),metrics)
  assert.deepEqual((await roster()).accounts,expected.map(row=>({...row,display_name:twin})))
  assert.deepEqual((await (await operator.request.get(report+snapshot,{headers:operatorHeaders})).json()).data,rows)
  const csv=await operator.request.get(report+'/accounts/export'+snapshot,{headers:operatorHeaders})
  assert.equal(csv.status(),200)
  assert.doesNotMatch(await csv.text(),/Әлия|display_name|@/)
  await student.goto('/app/settings')
  await logout(student)
  await controls(student,'Continue with Google').click()
  await controls(student,'Student').click()
  await student.getByRole('link',{name:'Profile',exact:true}).click()
  assert.equal(await student.getByRole('textbox').inputValue(),twin)
  for(const person of [student,other]){
    await controls(person,'Restore Google name').click()
    await person.getByText('Name reset',{exact:true}).waitFor()
  }
  assert.deepEqual((await roster()).accounts,expected)
  console.log('profile, twins, mobile, relogin, immutable snapshot, private CSV and reset passed')
  await student.goto('/app/settings')
  await logout(student)
  assert.equal((await student.request.get(api+'/session',{headers})).status(),401)
  await other.goto('/app/settings')
  await controls(other,'Withdraw consent').waitFor()
  assert.equal(await controls(other,'Delete account').count(),0)
  if(process.env.STAGE_EVIDENCE) await other.screenshot({path:process.env.STAGE_EVIDENCE+'/settings.png',fullPage:true})
  await controls(other,'Withdraw consent').click()
  await controls(other.getByRole('dialog'),'Close').click()
  assert.equal((await other.request.get(otherPath.replace('/app',api),{headers:otherHeaders})).status(),200)
  await controls(other,'Withdraw consent').click()
  await controls(other.getByRole('dialog'),'Confirm').click()
  await controls(other,'Accept and continue').waitFor()
  assert.equal((await other.request.get(otherPath.replace('/app',api),{headers:otherHeaders})).status(),403)
  await controls(other,'Accept and continue').click()
  await controls(other,'Withdraw consent').waitFor()
  assert.equal((await other.request.get(otherPath.replace('/app',api),{headers:otherHeaders})).status(),200)
  console.log('Settings: cancel, consent withdrawal, data blocked, reacceptance and access restored')
  await logout(other)
  await forbidden(other,otherHeaders,[api+'/session'],401)
  await operator.goto('/app/settings')
  await logout(operator)
  await forbidden(operator,operatorHeaders,protectedPaths,401)
  assert.deepEqual(failures,[])
  console.log('deleted file, logout, revoked session and no external connections passed')
} catch(error) {
  console.error(error.name,error.message.split('\n').slice(0,3).join(' ').slice(0,270),error.stack.split('\n').filter(l=>l.includes('closed-stage.mjs')).at(-1))
  console.error('UI route:',new URL(current.url()).pathname.replace(/[0-9a-f-]{36}/g,'…'))
  process.exitCode=1
} finally {await browser.close()}
