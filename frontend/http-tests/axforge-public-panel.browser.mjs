import assert from 'node:assert/strict'
import {createServer} from 'vite'
import {chromium} from '@playwright/test'


const pageSource=`<!doctype html><html><body><p id="core">Normal course Cloudflare works independently.</p>
<div id="fixture"></div><script type="module" src="/__ax-fixture.jsx"></script></body></html>`
const entry=`import React from 'react';
import {createRoot} from 'react-dom/client';
import {AxForgePublicPanel} from '/src/features/chat/AxForgePublicPanel.jsx';
import {createChatClient} from '/src/features/chat/chatClient.js';
const thread='1242d338-b9d1-446b-aafb-fe295729cc71';
const requests=[]; window.observed=requests;
let accepted=false, first=true;
const client=createChatClient(async(method,path,options={})=>{
 requests.push([method,path,options.body,options.idempotencyKey]);
 if(method==='GET') return {data:{available:true,accepted,withdrawable:accepted,
 notice:{version:'axforge-public-eea-overnight-ram-v1',provider:'axforge',operator:'AxForge',model:'qwen3.8-27b-nvfp4',
 sha256:'465d22c360fe0c85e4d99d5684c28a53cbe5a431f927ba1d48fca0f868e21b1e',disclosure:{en:'In-memory retention',ru:'Возможна остановка хранения после ночного перезапуска',kk:'Жедел жады'}}}};
 if(path.endsWith('/consent')) {accepted=options.body.accepted;return {data:{accepted}};}
 if(first) {first=false;throw Object.assign(new Error('lost ACK'),{code:'send_pending'});}
 throw new Error('unexpected automatic second send');
});
createRoot(document.getElementById('fixture')).render(<AxForgePublicPanel client={client} thread={thread} locale="ru" locked={false}
onReceipt={()=>{throw new Error('unexpected provider reply')}} onCheck={async(key)=>{requests.push(['history',key]);return true}}/>);`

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
  await page.getByText('Не удалось подтвердить ответ. Запрос не будет отправлен повторно автоматически.').waitFor()
  assert.equal(await send.isDisabled(),true)
  const check=page.getByRole('button',{name:'Проверить сохранённый ответ'})
  await check.click()
  await page.getByText('Ответ подтверждён в истории чата курса.').waitFor()
  assert.equal(await send.count(),0)
  const revoke=page.getByRole('button',{name:'Отозвать согласие на AxForge'})
  await revoke.click()
  await revoke.waitFor({state:'detached'})
  assert.ok(await page.locator('#core').isVisible())
  const observed=await page.evaluate(()=>window.observed)
  const sendRows=observed.filter(([m,p])=>m==='POST'&&!p.endsWith('/consent'))
  assert.equal(sendRows.length,1)
  assert.deepEqual(sendRows[0][2],{language:'ru',intent:'assessment'})
  assert.equal(observed.find(([m])=>m==='history')[1],sendRows[0][3])
  console.log('PASS Chromium real panel: digest opt-in; fixed public selector; ambiguous ACK does not resend; exact-key history hides consumed send control; revoke; existing chat stays visible')
} finally { await browser.close(); await server.close() }
