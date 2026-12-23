import assert from 'node:assert/strict'
import {createServer} from 'vite'
import {chromium} from '@playwright/test'


const bounded=process.argv.includes('--bounded')
const pageSource=`<!doctype html><html><body><p id="core">Normal course Cloudflare works independently.</p>
<div id="fixture"></div><script type="module" src="/__ax-fixture.jsx"></script></body></html>`
const entry=`import React from 'react';
import {createRoot} from 'react-dom/client';
import {AxForgePublicPanel} from '/src/features/chat/AxForgePublicPanel.jsx';
import {createChatClient} from '/src/features/chat/chatClient.js';
const thread='1242d338-b9d1-446b-aafb-fe295729cc71';
const requests=[]; window.observed=requests;
let accepted=false, sends=0; const bounded=${bounded};
const client=createChatClient(async(method,path,options={})=>{
 requests.push([method,path,options.body,options.idempotencyKey]);
 if(method==='GET') return {data:{available:true,accepted,withdrawable:accepted,capacity_mode:bounded?'bounded_nonrenewing':'single_use_no_rollover',
 notice:{version:'axforge-public-eea-overnight-ram-v1',provider:'axforge',operator:'AxForge',model:'qwen3.8-27b-nvfp4',
 sha256:'465d22c360fe0c85e4d99d5684c28a53cbe5a431f927ba1d48fca0f868e21b1e',disclosure:{en:'In-memory retention',ru:'Возможна остановка хранения после ночного перезапуска',kk:'Жедел жады'}}}};
 if(path.endsWith('/consent')) {accepted=options.body.accepted;return {data:{accepted}};}
 sends+=1;
 if(bounded && sends===1) return {data:{id:'22222222-2222-4222-8222-222222222222',role:'assistant',text:'Test exact quote.',locale:'ru',
    kind:'grounded',provider:'axforge',model:'qwen3.8-27b-nvfp4',outcome:'grounded',citations:[{
    document_id:'11111111-1111-4111-8111-111111111111',chunk_id:'33333333-3333-4333-8333-333333333333',
    page_or_section:'page:1',quote:'Test exact quote.'}]}};
 if(sends===(bounded?2:1)) throw Object.assign(new Error('lost ACK'),{code:'send_pending'});
 throw new Error('unexpected automatic second send');
});
createRoot(document.getElementById('fixture')).render(<AxForgePublicPanel client={client} thread={thread} locale="ru" locked={false}
onReceipt={async(key,msg)=>{if(!bounded) throw new Error('unexpected provider reply');requests.push(['history',key,msg])}}
onCheck={async(key)=>{requests.push(['check',key]);return !bounded}}/>);`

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
  await page.getByRole('button',{name:'Разрешить AxForge для этого открытого силлабуса'}).click()
  const select=page.getByRole('combobox',{name:'Раздел силлабуса'})
  await select.selectOption('assessment')
  const send=page.getByRole('button',{name:'Найти выдержки'})
  await send.click()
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
  const revoke=page.getByRole('button',{name:'Отозвать согласие на AxForge'})
  await revoke.click()
  await revoke.waitFor({state:'detached'})
  assert.ok(await page.locator('#core').isVisible())
  const observed=await page.evaluate(()=>window.observed)
  const sendRows=observed.filter(([m,p])=>m==='POST'&&!p.endsWith('/consent'))
  assert.equal(sendRows.length,bounded?2:1)
  assert.deepEqual(sendRows[0][2],{language:'ru',intent:'assessment'})
  if (bounded) {
    assert.deepEqual(sendRows[1][2],{language:'ru',intent:'objective'})
    assert.notEqual(sendRows[1][3],sendRows[0][3])
    assert.equal(observed.find(([m])=>m==='history')[1],sendRows[0][3])
    assert.equal(observed.find(([m])=>m==='check')[1],sendRows[1][3])
    console.log('PASS Chromium bounded panel: verified known receipt + fresh readiness enables only a new user click, unknown disables retries, same-key check and revoke')
  } else {
    assert.equal(observed.find(([m])=>m==='check')[1],sendRows[0][3])
    console.log('PASS Chromium one-shot panel: no automatic resend; exact-key history hides consumed send; revoke')
  }
} finally { await browser.close(); await server.close() }
