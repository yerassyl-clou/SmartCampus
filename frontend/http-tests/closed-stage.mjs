/** Run from the repository root with a fresh closed_stage instance. No network mocks. */
import { chromium } from 'playwright'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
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
  await controls(page,'Save').click()
  await page.getByRole('link',{name:title,exact:true}).click()
  await page.locator('input[type=file]').waitFor({state:'attached'})
  await fits(page)
  return new URL(page.url()).pathname
}
async function upload(page, file, syllabus) {
  if (await controls(page,'Documents').isVisible()) await controls(page,'Documents').click()
  await page.locator('input[type=file]').setInputFiles(file)
  await page.getByRole('checkbox',{name:'This is a syllabus'}).setChecked(syllabus)
  const reserved=page.waitForResponse(r=>r.url().endsWith('/uploads'),{timeout:8000})
  await controls(page,'Upload file').click()
  const reservation=await reserved
  assert.equal(reservation.status(),201,'reservation')
  const {data}=await reservation.json()
  const row=page.locator('#documents li').filter({hasText:file.name})
  await controls(row,'Download').waitFor({timeout:14000})
  const incoming=page.waitForEvent('download')
  await controls(row,'Download').click()
  const download=await incoming
  assert.equal(download.suggestedFilename(),file.name)
  const actual=readFileSync(await download.path())
  assert.ok(actual.equals(file.buffer),'download differs')
  console.log(file.name,actual.length,'ready and byte match')
  return data.document_id
}
async function logout(page) {
  const invalidated=page.waitForResponse(r=>r.request().method()==='DELETE'&&r.url().endsWith('/session'))
  await controls(page,'Sign out').first().click()
  assert.equal((await invalidated).status(),204)
  await controls(page,'Continue with Google').waitFor()
}
const label='Ecology lab'
try {
  const student=await account('Student',1440)
  const path=await course(student,label)
  const pdf=await upload(student,{name:'Brief.pdf',mimeType:'application/pdf',buffer:syllabusPdf(10_000_000)},true)
  const doc=await upload(student,{name:'Fieldwork.docx',mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',buffer:lab('docx')},false)
  const candidate=student.locator('#documents .sc-work-result li').filter({hasText:'Orchid'})
  const inspect=student.waitForResponse(r=>r.url().includes('/'+doc+'/source?chunk_id='))
  await candidate.locator('button').first().click()
  const excerpt=(await (await inspect).json()).data
  assert.equal(excerpt.page_or_section,'paragraph:2')
  await student.getByRole('dialog').getByText(/Orchid/).waitFor()
  await student.keyboard.press('Escape')
  await controls(candidate,'Confirm').click()
  await student.getByRole('dialog').locator('button[type=submit]').click()
  await student.locator('#work-deadlines').getByText(/Orchid/).waitFor()
  await controls(student,'New chat').click()
  await student.locator('textarea').fill('When is Orchid fieldwork due?')
  const sent=student.waitForResponse(r=>r.url().endsWith('/messages')&&r.request().method()==='POST')
  await controls(student,'Send').click()
  const reply=await sent
  assert.equal(reply.status(),200)
  const answer=(await reply.json()).data
  assert.equal(answer.citations[0].chunk_id,excerpt.chunk_id)
  const threadPath=new URL(student.url()).pathname
  const original=reply.request()
  const headers={Authorization:original.headers().authorization,'Idempotency-Key':original.headers()['idempotency-key']}
  const replay=await student.request.post(reply.url(),{headers,data:original.postDataJSON()})
  assert.equal((await replay.json()).data.id,answer.id)
  await student.reload()
  await controls(student,'Open source').click()
  await student.getByRole('dialog').getByText(/Orchid/).waitFor()
  await student.keyboard.press('Escape')
  await fits(student)
  console.log('deadline, second chunk in both paths, replay and persisted chat passed')
  if(process.env.STAGE_EVIDENCE)await student.screenshot({path:process.env.STAGE_EVIDENCE+'/course.png'})
  const operator=await account('Operator',375)
  await course(operator,'Systems lab')
  await upload(operator,{name:'Operator.pdf',mimeType:'application/pdf',buffer:syllabusPdf(10_000_000)},false)
  await operator.locator('button[aria-controls="work-chat"]').click()
  await controls(operator,'New chat').click()
  await operator.locator('textarea').fill('When is the project proposal due?')
  await controls(operator,'Send').click()
  await controls(operator,'Open source').click()
  await operator.getByRole('dialog').getByText(/Project proposal is due/).waitFor()
  await fits(operator)
  if(process.env.STAGE_EVIDENCE)await operator.screenshot({path:process.env.STAGE_EVIDENCE+'/mobile-source.png'})
  await operator.keyboard.press('Escape')
  console.log('mobile PDF citation passed')
  const reportResponse=operator.waitForResponse(r=>r.url().endsWith('/admin/metrics')&&r.request().method()==='POST')
  await operator.goto('/app/admin')
  const result=await reportResponse
  assert.equal(result.status(),200,'operator report')
  const rows=(await result.json()).data
  const operatorHeaders={Authorization:result.request().headers().authorization}
  const api='/api/v2'
  for(const url of [path.replace('/app',api),api+'/documents/'+pdf+'/download',api+'/documents/'+doc+'/source?chunk_id='+excerpt.chunk_id])
    assert.equal((await operator.request.get(url,{headers:operatorHeaders})).status(),404)
  const sid=rows[0].snapshot_id
  const report=api+'/admin/metrics'
  const snapshot='?snapshot_id='+sid
  for(const url of [report+snapshot,report+'/export'+snapshot])
    assert.equal((await student.request.get(url,{headers})).status(),403)
  const read=await operator.request.get(report+snapshot,{headers:operatorHeaders})
  assert.deepEqual((await read.json()).data,rows)
  assert.equal(await operator.locator('.report-metrics > div').count(),rows.length)
  for(const [i,row] of rows.entries()){
    const metric=operator.locator('.report-metrics > div').nth(i)
    if(row.value===null)assert.ok(row.limitation && (await metric.innerText()).includes(row.limitation))
    else assert.equal(await metric.locator('strong').innerText(),String(row.value))
  }
  const values=Object.fromEntries(rows.map(r=>[r.metric,r.value]))
  assert.equal(rows.length,12)
  assert.ok(rows.every(row=>row.snapshot_id===sid && row.as_of===rows[0].as_of &&
    row.release_id==='closed-rc' && row.classification==='registered' &&
    row.workspace_id==='33333333-3333-4333-8333-333333333333'))
  console.log('report',sid,rows[0].as_of,values)
  for(const [key,count] of Object.entries({total_registered:1,active_accounts:1,rolling_30_day_mau:1,
    document_uploaded:2,document_ready:2,syllabus_uploaded:1,syllabus_ready:1,user_messages:1,
    assistant_messages:1,chat_users:1,daily_active_history:null}))assert.equal(values[key],count,key)
  await operator.getByText(sid,{exact:true}).waitFor()
  const csvDownload=operator.waitForEvent('download')
  await controls(operator,'Download CSV').click()
  const csvFile=await (await csvDownload).path()
  execFileSync('.venv/bin/python',['-c',`import csv,json,sys
with open(sys.argv[1]) as f: rows=list(csv.DictReader(f))
assert rows==[{k:'null' if v is None else str(v) for k,v in row.items()} for row in json.load(sys.stdin)]`,csvFile],{input:JSON.stringify(rows)})
  await fits(operator)
  if(process.env.STAGE_EVIDENCE)await operator.screenshot({path:process.env.STAGE_EVIDENCE+'/report.png',fullPage:true})
  const before=lab('count').toString()
  const same=await operator.request.post(report,{headers:{...operatorHeaders,'Idempotency-Key':result.request().headers()['idempotency-key']},data:{}})
  assert.deepEqual((await same.json()).data,rows)
  assert.equal(lab('count').toString(),before)
  lab('expire')
  try{
    lab('verify-expiry')
    assert.equal((await operator.request.get(report+'/export'+snapshot,{headers:operatorHeaders})).status(),403)
    assert.equal((await operator.request.post(report,{headers:{...operatorHeaders,'Idempotency-Key':crypto.randomUUID()},data:{}})).status(),403)
    assert.equal(lab('count').toString(),before)
  }finally{lab('renew')}
  console.log('operator ACL, expiry, UI/JSON/CSV, snapshot parity and isolation passed')
  current=student
  await student.goto('/app/admin')
  await student.getByText('Access denied').waitFor()
  await student.goto(path)
  await controls(student,'Download').first().waitFor()
  lab('rollover')
  for(const identity of [headers,operatorHeaders])
    assert.equal((await student.request.get(api+'/documents/'+pdf+'/download',{headers:identity})).status(),403)
  await controls(student,'Download').first().click()
  await controls(student,'Accept and continue').waitFor()
  await controls(student,'Accept and continue').click()
  await controls(student,'Download').first().waitFor()
  assert.equal((await student.request.get(api+'/documents/'+pdf+'/download',{headers})).status(),200)
  assert.equal((await operator.request.get(report+snapshot,{headers:operatorHeaders})).status(),403)
  await operator.goto('/app/courses')
  await accept(operator)
  console.log('consent rollover and independent reacceptance passed')
  console.log(execFileSync('.venv/bin/python',['tools/closed_stage/stage.py','verify'],{encoding:'utf8'}).trim())
  await student.goto(threadPath)
  await controls(student,'Open source').waitFor()
  await student.locator('#work-deadlines').getByText(/Orchid/).waitFor()
  const cited=student.locator('#documents li').filter({hasText:'Fieldwork.docx'})
  await controls(cited,'Delete document').click()
  await student.getByRole('dialog').locator('button[type=submit]').click()
  await student.locator('[data-role=assistant]').getByText('[Source removed]',{exact:true}).waitFor()
  assert.equal(await controls(student,'Open source').count(),0)
  assert.equal(await student.locator('#work-deadlines').getByText(/Orchid/).count(),0)
  assert.equal((await student.request.get(api+'/documents/'+doc+'/source?chunk_id='+excerpt.chunk_id,{headers})).status(),404)
  console.log('deleting cited DOCX removes its quote and deadline from the open thread')
  const item=student.locator('#documents li').filter({hasText:'Brief.pdf'})
  await controls(item,'Delete document').click()
  await student.getByRole('dialog').locator('button[type=submit]').click()
  await item.waitFor({state:'detached'})
  assert.equal((await student.request.get(api+'/documents/'+pdf+'/download',{headers})).status(),404)
  await logout(student)
  assert.equal((await student.request.get(api+'/session',{headers})).status(),401)
  await logout(operator)
  assert.deepEqual(failures,[])
  console.log('deleted file, logout, revoked session and no external connections passed')
} catch(error) {
  console.error(error.name,error.message.split('\n').slice(0,3).join(' ').slice(0,270),error.stack.split('\n').filter(l=>l.includes('closed-stage.mjs')).at(-1))
  console.error('UI route:',new URL(current.url()).pathname.replace(/[0-9a-f-]{36}/g,'…'))
  process.exitCode=1
} finally {await browser.close()}
