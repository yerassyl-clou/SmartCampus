import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {createChatClient} from '../src/features/chat/chatClient.js'
import {openChatMode,setChatMode,mayShareChatMode} from '../src/features/chat/chatModePreference.js'
const owner='d1111111-1111-4111-8111-111111111111',course='d2222222-2222-4222-8222-222222222222',thread='d3333333-3333-4333-8333-333333333333',doc='d4444444-4444-4444-8444-444444444444',key='d5555555-5555-4555-8555-555555555555',turn='d6666666-6666-4666-8666-666666666666'
const input={question:'Synthetic scope question',locale:'en',document_id:doc,local_only:false,include_recent_context:false}
const turnPath='/api/v2/threads/'+thread+'/turns'
const verified={verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',current_notice_version:'fixture',notice_version:'fixture'}
const accepted={turn_id:turn,state:'generating',route:'external',error_code:null,next_action:'check_status',question:input.question,locale:'en',document_id:doc,user_message_id:null,assistant_message_id:null,budget:'unknown'}
const notice={notice:'workspace-gemini-free-v1',ready:true,accepted:true,revision:1,text:{en:'This is an exact synthetic versioned recipient disclosure. No actual processing or provider calls.',ru:'Это точное синтетическое версионное уведомление получателя. Реальной обработки и вызовов нет.',kk:'Бұл нақты нұсқалы синтетикалық алушы хабарламасы. Нақты өңдеу және қызмет шақырулары жүргізілмейді.'}}
const reply=data=>new Response(JSON.stringify({request_id:'synthetic',data}),{status:200})
const deferred=()=>{let resolve;const promise=new Promise(r=>{resolve=r});return {promise,resolve}}
async function enabledTransport(){
 const module=new URL('../src/features/auth/verifiedWorkspace.js',import.meta.url)
 const original=await readFile(module,'utf8')
 // Only substitute build flags to exercise the canonical branch with a
 // fake location and fully mocked fetch. Never open the real origin.
 const source=original.replace(/import \{ autoTurnsEnabled, geminiMainEnabled, geminiPrivacyEnabled \} from '[^']+'/,'const autoTurnsEnabled=true,geminiMainEnabled=true,geminiPrivacyEnabled=true')
   .replace(/from '([.][^']+)'/g,(_,relative)=>'from '+JSON.stringify(new URL(relative,module).href))
 assert.ok(source.includes('const autoTurnsEnabled=true'))
 return (await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))).openWorkspaceSession
}
function env(t){
 const savedLoc=Object.getOwnPropertyDescriptor(globalThis,'location'),savedStore=Object.getOwnPropertyDescriptor(globalThis,'localStorage'),m=new Map()
 Object.defineProperty(globalThis,'location',{configurable:true,value:{origin:'https://smartcampus.live'}})
 Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,v),removeItem:k=>m.delete(k)}})
 t.after(()=>{for(const [name,desc] of [['location',savedLoc],['localStorage',savedStore]])if(desc)Object.defineProperty(globalThis,name,desc);else delete globalThis[name]})
}
async function setup(t,{proofHold,postHold,failPost=false}={}){
 env(t)
 const requests=[],proofStarted=deferred(),postStarted=deferred()
 t.mock.method(globalThis,'fetch',async(url,opts)=>{
  requests.push([url,opts.method,opts.body,opts.headers?.['Idempotency-Key']])
  if(url==='/api/v2/session')return reply(verified)
  if(url==='/api/v2/assistant/gemini-consent')return reply(notice)
  if(url==='/api/gemini-region'){
    proofStarted.resolve();if(proofHold)await proofHold.promise
    return new Response(JSON.stringify({proof:'a.'+'x'.repeat(43)}),{status:200})
  }
  if(url===turnPath){postStarted.resolve();if(postHold)await postHold.promise;if(failPost)throw Error('Synthetic lost ACK');return reply(accepted)}
  throw Error('Unexpected fetch: '+url)
 })
 const open=await enabledTransport(),session=await open({apiOrigin:''},{access_token:'fixture-no-real-token'})
 const client=createChatClient(session.call)
 await client.geminiPrivacy()
 const entry={};openChatMode(entry,owner,course,thread);setChatMode(entry,true,owner,course,thread)
 assert.ok(mayShareChatMode(entry,owner,course,thread))
 const grant=entry.chatMode.grant;let attempted=false
 const beforeDispatch=()=>{
   if(!mayShareChatMode(entry,owner,course,thread,grant))throw Object.assign(Error('Definitely not sent'),{code:'mode_local_hold'})
   attempted=true
 }
 return {client,requests,entry,beforeDispatch,attempted:()=>attempted,proofStarted,postStarted}
}

test('delayed region proof + veto + new explicit grant cannot send an old frozen Auto request',async t=>{
 const hold=deferred(),f=await setup(t,{proofHold:hold})
 const pending=f.client.sendAutoTurn(thread,input,{idempotencyKey:key,beforeDispatch:f.beforeDispatch})
 await f.proofStarted.promise
 assert.equal(f.attempted(),false)
 // A separate live peer revokes and explicitly re-enables; no storage event
 // is delivered to this entry. The restrictive epoch alone must deny it.
 const peer={};openChatMode(peer,owner,course,thread);setChatMode(peer,true,owner,course,thread)
 setChatMode(peer,false,owner,course,thread);setChatMode(peer,true,owner,course,thread)
 assert.equal(f.entry.chatMode.allow,true)
 hold.resolve()
 await assert.rejects(pending,e=>e.code==='mode_local_hold')
 assert.equal(f.attempted(),false)
 assert.equal(f.requests.filter(r=>r[0]===turnPath).length,0)
 assert.deepEqual(JSON.parse(f.requests.find(r=>r[0]==='/api/gemini-region')[2]),{thread,parent:key})
})
for(const failPost of [false,true])test('once actual Auto POST may have happened, later veto preserves exact body/key and '+(failPost?'unknown ACK':'accepted result'),async t=>{
 const hold=deferred(),f=await setup(t,{postHold:hold,failPost})
 const pending=f.client.sendAutoTurn(thread,input,{idempotencyKey:key,beforeDispatch:f.beforeDispatch})
 await f.postStarted.promise
 assert.ok(f.attempted())
 setChatMode(f.entry,false,owner,course,thread);hold.resolve()
 if(failPost)await assert.rejects(pending,e=>e.code==='network')
 else assert.equal((await pending).id,turn)
 const sends=f.requests.filter(r=>r[0]===turnPath)
 assert.equal(sends.length,1);assert.equal(sends[0][3],key);assert.deepEqual(JSON.parse(sends[0][2]),input)
})
test('Full and legacy question prewire guard is invoked before fetch; privacy GETs unaffected',async t=>{
 const f=await setup(t)
 setChatMode(f.entry,false,owner,course,thread)
 const full={question:input.question,locale:'en',document_id:doc}
 await assert.rejects(f.client.sendAssistantMessage(thread,full,{idempotencyKey:key,beforeDispatch:f.beforeDispatch}),e=>e.code==='mode_local_hold')
 await assert.rejects(f.client.sendMessage(thread,{question:input.question,locale:'en'},{idempotencyKey:key,beforeDispatch:f.beforeDispatch}),e=>e.code==='mode_local_hold')
 assert.equal(f.requests.filter(r=>r[1]==='POST').length,0);assert.equal(f.attempted(),false)
 await f.client.geminiPrivacy();assert.equal(f.requests.filter(r=>r[0]==='/api/v2/assistant/gemini-consent').length,2)
})
