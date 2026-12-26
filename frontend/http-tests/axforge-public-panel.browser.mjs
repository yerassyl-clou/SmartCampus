import assert from 'node:assert/strict'
import {createServer} from 'vite'
import {chromium} from '@playwright/test'


const bounded=process.argv.includes('--bounded')
const stale=process.argv.includes('--stale-consent')
const local=process.argv.includes('--local-invalid')?'known_invalid':
  process.argv.includes('--local-cancelled')?'known_cancelled_before_mark':null
const pageSource=`<!doctype html><html><body><p id="core">Normal course Cloudflare works independently.</p>
<div id="fixture"></div><script type="module" src="/__ax-fixture.jsx"></script></body></html>`
const entry=`import React,{useState} from 'react';
import {createRoot} from 'react-dom/client';
import {AxForgePublicPanel} from '/src/features/chat/AxForgePublicPanel.jsx';
import {createChatClient} from '/src/features/chat/chatClient.js';
const thread='1242d338-b9d1-446b-aafb-fe295729cc71';
const doc='11111111-1111-4111-8111-111111111111';
const requests=[]; window.observed=requests;
let accepted=false, sends=0, revision=0; const bounded=${bounded}, local=${JSON.stringify(local)}, stale=${stale};
const client=createChatClient(async(method,path,options={})=>{
 requests.push([method,path,options.body,options.idempotencyKey]);
 if(method==='GET') return {data:{available:true,accepted,withdrawable:accepted,consent_revision:revision,document_id:doc,capacity_mode:bounded?'bounded_nonrenewing':'single_use_no_rollover',
 notice:{version:'axforge-public-eea-pair-overnight-ram-v2',provider:'axforge',operator:'AxForge',model:'qwen3.8-27b-nvfp4',
 sha256:'1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94',disclosure:{en:'In-memory retention',ru:'Возможна остановка хранения после ночного перезапуска',kk:'Жедел жады'}}}};
 if(path.endsWith('/consent')) {
   const vote=options.body;
   if(stale && vote.accepted && revision===0) {revision=1;throw Object.assign(new Error('stale observed revision'),{code:'operation_conflict'});}
   if(vote.accepted && vote.expected_revision!==revision) throw new Error('stale vote');
   revision+=1;accepted=vote.accepted;return {data:{accepted}};
 }
 sends+=1;
 if(local && sends===1) return {data:{kind:'local_public_excerpt',reason:local,citations:[{
    document_id:doc,chunk_id:'33333333-3333-4333-8333-333333333333',page_or_section:'page:1',quote:'Exact local source fixture.'}]}};
 if(bounded && sends===1) return {data:{id:'22222222-2222-4222-8222-222222222222',role:'assistant',text:'Test exact quote.',locale:'ru',
    kind:'grounded',provider:'axforge',model:'qwen3.8-27b-nvfp4',outcome:'grounded',citations:[{
    document_id:'11111111-1111-4111-8111-111111111111',chunk_id:'33333333-3333-4333-8333-333333333333',
    page_or_section:'page:1',quote:'Test exact quote.'}]}};
 if(sends===(bounded?2:1)) throw Object.assign(new Error('lost ACK'),{code:'send_pending'});
 throw new Error('unexpected automatic second send');
});
function TestApp(){
 const [chosen,choose]=useState('55555555-5555-4555-8555-555555555555');
 return <><button onClick={()=>choose(doc)}>Choose reviewed document</button><AxForgePublicPanel client={client} thread={thread}
 selectedDocumentId={chosen} readyDocuments={[{id:doc,title:'Published course fixture',version:1}]} locale="ru" locked={false}
 renderSource={citation=><button onClick={()=>requests.push(['read',citation])}>Read local citation</button>}
onReceipt={async(key,msg)=>{if(!bounded) throw new Error('unexpected provider reply');requests.push(['history',key,msg])}}
onCheck={async(key)=>{requests.push(['check',key]);return !bounded}}/></>;
}
createRoot(document.getElementById('fixture')).render(<TestApp/>);`

const server=await createServer({root:process.cwd(),server:{host:'127.0.0.1',port:0},plugins:[{name:'public-ax-test-fixture',
 configureServer(vite){vite.middlewares.use((req,res,next)=>{if(req.url==='/__ax-fixture') {
 res.setHeader('Content-Type','text/html');res.end(pageSource);return;}next()})},
 resolveId(id){if(id==='/__ax-fixture.jsx')return '/__ax-fixture.jsx'},
 load(id){if(id==='/__ax-fixture.jsx')return entry},
}]})
await server.listen()
const addr=server.httpServer.address()
const base='http://127.0.0.1:'+addr.port
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined,
  headless:true,args:['--no-sandbox','--disable-dev-shm-usage']})
try {
  const page=await browser.newPage()
  await page.route('**/*',route=>route.request().url().startsWith(base+'/')?route.continue():route.abort())
  await page.goto(base+'/__ax-fixture')
  await page.getByText('Выдержки из открытого силлабуса · AxForge').click({timeout:6000})
  const consent=page.getByRole('button',{name:'Разрешить AxForge для этого открытого силлабуса'})
  assert.equal(await consent.isDisabled(),true)
  assert.equal(await page.evaluate(()=>window.observed.filter(([m])=>m==='POST').length),0)
  await page.getByRole('button',{name:'Выбрать этот проверенный открытый силлабус'}).click()
  assert.equal(await page.evaluate(()=>window.observed.filter(([m])=>m==='POST').length),0)
  assert.ok(await page.getByText('Published course fixture',{exact:true}).isVisible())
  await consent.click()
  if (stale) {
    await page.getByText('Не удалось подтвердить ответ. Запрос не будет отправлен повторно автоматически.').waitFor()
    await page.waitForFunction(()=>window.observed.filter(([m])=>m==='GET').length>=2)
    assert.equal(await page.evaluate(()=>window.observed.filter(([m,p])=>m==='POST'&&p.endsWith('/consent')).length),1)
    await consent.click() // new explicit click after observing revision 1 only
    await page.getByRole('combobox',{name:'Раздел силлабуса'}).waitFor()
    const votes=await page.evaluate(()=>window.observed.filter(([m,p])=>m==='POST'&&p.endsWith('/consent')))
    assert.deepEqual(votes.map(x=>x[2].expected_revision),[0,1])
    assert.notEqual(votes[0][3],votes[1][3])
  }
  const select=page.getByRole('combobox',{name:'Раздел силлабуса'})
  await select.selectOption('assessment')
  const send=page.getByRole('button',{name:'Найти выдержки'})
  await send.click()
  if (local) {
    await page.getByText('Временные локальные выдержки (не ответ ИИ и не сохранённая история).').waitFor()
    assert.ok(await page.getByText('Exact local source fixture.',{exact:true}).isVisible())
    assert.equal(await send.count(),0)
    assert.equal(await page.getByRole('button',{name:'Проверить сохранённый ответ'}).count(),0)
    assert.ok(await page.getByText(local==='known_invalid'?
      'AxForge не вернул проверенный ответ; завершённый запрос может учитываться.':
      'Внешний запрос отменён до отправки.').isVisible())
    await page.getByRole('button',{name:'Read local citation'}).click()
    assert.equal(await page.evaluate(()=>window.observed.filter(([m])=>m==='history'||m==='check').length),0)
  } else {
  if (bounded) {
    await page.getByText('Ответ подтверждён в истории чата курса.').waitFor()
    // The second send control is unlocked only after the new native status
    // read, without another write; the user explicitly clicks again here.
    await send.waitFor()
    assert.equal(await page.evaluate(()=>window.observed.filter(([m,p])=>m==='POST'&&!p.endsWith('/consent')).length),1)
    await select.selectOption('objective')
    await send.click()
  }
  await page.getByText('Не удалось подтвердить ответ. Запрос не будет отправлен повторно автоматически.').waitFor()
  assert.equal(await send.isDisabled(),true)
  const check=page.getByRole('button',{name:'Проверить сохранённый ответ'})
  await check.click()
  if (bounded) {
    await page.getByText('Не удалось подтвердить ответ. Запрос не будет отправлен повторно автоматически.').waitFor()
    assert.equal(await send.isDisabled(),true)
  } else {
    await page.getByText('Ответ подтверждён в истории чата курса.').waitFor()
    assert.equal(await send.count(),0)
  }
  }
  const revoke=page.getByRole('button',{name:'Отозвать согласие на AxForge'})
  await revoke.click()
  await revoke.waitFor({state:'detached'})
  assert.ok(await page.locator('#core').isVisible())
  const observed=await page.evaluate(()=>window.observed)
  const sendRows=observed.filter(([m,p])=>m==='POST'&&!p.endsWith('/consent'))
  assert.equal(sendRows.length,bounded?2:1)
  assert.deepEqual(sendRows[0][2],{language:'ru',intent:'assessment',document_id:'11111111-1111-4111-8111-111111111111'})
  if (local) {
    assert.equal(await page.getByText('Временные локальные выдержки (не ответ ИИ и не сохранённая история).').count(),0)
    assert.deepEqual(observed.find(([m])=>m==='read')[1],{
      document_id:'11111111-1111-4111-8111-111111111111',chunk_id:'33333333-3333-4333-8333-333333333333',
      page_or_section:'page:1',quote:'Exact local source fixture.'})
    assert.equal(observed.filter(([m])=>m==='history'||m==='check').length,0)
    console.log('PASS Chromium known local excerpt: separate temporary citation, no canonical history or automatic resend, revoke clears')
  } else if (bounded) {
    assert.deepEqual(sendRows[1][2],{language:'ru',intent:'objective',document_id:'11111111-1111-4111-8111-111111111111'})
    assert.notEqual(sendRows[1][3],sendRows[0][3])
    assert.equal(observed.find(([m])=>m==='history')[1],sendRows[0][3])
    assert.equal(observed.find(([m])=>m==='check')[1],sendRows[1][3])
    console.log('PASS Chromium bounded panel: verified known receipt + fresh readiness enables only a new user click, unknown disables retries, same-key check and revoke')
  } else {
    assert.equal(observed.find(([m])=>m==='check')[1],sendRows[0][3])
    console.log('PASS Chromium one-shot panel: no automatic resend; exact-key history hides consumed send; revoke')
  }
} finally { await browser.close(); await server.close() }
