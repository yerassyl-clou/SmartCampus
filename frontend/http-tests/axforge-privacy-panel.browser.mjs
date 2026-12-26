import assert from 'node:assert/strict'
import {createServer} from 'vite'
import {chromium} from '@playwright/test'

// Wire gate is OFF in this fixture, only the lazy privacy component exists.
const lost=process.argv.includes('--lost-ack')
const pageSource=`<!doctype html><html><body><p id="core">Normal course chat remains available.</p>
<div id="fixture"></div><script type="module" src="/__ax-privacy.jsx"></script></body></html>`
const entry=`import React from 'react';import {createRoot} from 'react-dom/client';
import {AxForgePrivacyPanel} from '/src/features/chat/AxForgePrivacyPanel.jsx';
import {createChatClient} from '/src/features/chat/chatClient.js';
const thread='1242d338-b9d1-446b-aafb-fe295729cc71';
const calls=[];window.observed=calls;let withdrawable=true,revision=2;
const client=createChatClient(async(method,path,options={})=>{
  if(path!=='/threads/'+thread+'/assistant/public-material/privacy') throw new Error('positive path forbidden');
  calls.push([method,path,options.body,options.idempotencyKey]);
  if(method==='GET') return {data:{withdrawable,consent_revision:revision}};
  if(Object.keys(options.body).join(',')!=='expected_revision' || options.body.expected_revision!==2) throw new Error('bad withdrawal');
  withdrawable=false;revision=3;
  if(${lost}) throw new Error('lost ACK after committed withdrawal');
  return {data:{withdrawn:true}};
});
createRoot(document.getElementById('fixture')).render(<AxForgePrivacyPanel client={client} thread={thread} locale="ru"/>);`
const server=await createServer({root:process.cwd(),server:{host:'127.0.0.1',port:0},plugins:[{name:'public-ax-privacy-fixture',
 configureServer(vite){vite.middlewares.use((req,res,next)=>{if(req.url==='/__ax-privacy'){
 res.setHeader('Content-Type','text/html');res.end(pageSource);return;}next()})},
 resolveId(id){if(id==='/__ax-privacy.jsx')return '/__ax-privacy.jsx'},
 load(id){if(id==='/__ax-privacy.jsx')return entry}
}]})
await server.listen()
const base='http://127.0.0.1:'+server.httpServer.address().port
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE || undefined,
 headless:true,args:['--no-sandbox','--disable-dev-shm-usage']})
try {
  const page=await browser.newPage()
  await page.route('**/*',route=>route.request().url().startsWith(base+'/')?route.continue():route.abort())
  await page.goto(base+'/__ax-privacy')
  const summary=page.getByText('Конфиденциальность AxForge',{exact:true})
  await summary.waitFor()
  assert.deepEqual(await page.evaluate(()=>window.observed),[])
  await summary.click()
  await page.getByText('Для этого чата зарегистрировано согласие на AxForge.').waitFor()
  await page.getByRole('button',{name:'Отозвать согласие на AxForge'}).click()
  if(lost){
    await page.getByText('Не удалось подтвердить согласие. Можно повторно отозвать его.').waitFor()
    assert.equal(await page.evaluate(()=>window.observed.filter(([method])=>method==='POST').length),1)
    await page.getByRole('button',{name:'Проверить согласие'}).click()
  }
  await page.getByText('Активного согласия на AxForge для этого чата нет.').waitFor()
  assert.ok(await page.locator('#core').isVisible())
  assert.equal(await page.getByRole('button',{name:'Разрешить AxForge для этого открытого силлабуса'}).count(),0)
  const calls=await page.evaluate(()=>window.observed)
  assert.deepEqual(calls.map(x=>x[0]),['GET','POST','GET'])
  assert.deepEqual(calls[1][2],{expected_revision:2})
  assert.ok(calls[1][3])
  console.log('PASS Chromium Ax privacy-only OFF: lazy status, one withdrawal, no positive calls'+(lost?', lost ACK readback':''))
} finally {await browser.close();await server.close()}
