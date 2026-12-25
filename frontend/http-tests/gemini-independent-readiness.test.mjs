import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {createChatClient} from '../src/features/chat/chatClient.js'
const mod=new URL('../src/features/auth/verifiedWorkspace.js',import.meta.url)
const original=await readFile(mod,'utf8')
const code=original.replace(/import \{ autoTurnsEnabled, geminiMainEnabled, geminiPrivacyEnabled \} from '[^']+'/,'const autoTurnsEnabled=true,geminiMainEnabled=true,geminiPrivacyEnabled=true')
  .replace(/from '([.][^']+)'/g,(_,relative)=>'from '+JSON.stringify(new URL(relative,mod).href))
assert.notEqual(code,original)
const {openWorkspaceSession}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
const parent='d5555555-5555-4555-8555-555555555555',thread='d3333333-3333-4333-8333-333333333333',doc='d4444444-4444-4444-8444-444444444444',turn='d6666666-6666-4666-8666-666666666666'
const input={question:'What is the grade breakdown?',locale:'en',document_id:doc,local_only:false,include_recent_context:false}
const path='/api/v2/threads/'+thread+'/turns',consentPath='/api/v2/assistant/gemini-consent',regionPath='/api/gemini-region'
const text={en:'Synthetic privacy notice: this local fixture does not submit real documents or any provider requests.',ru:'Синтетическое уведомление, только локальная проверка контрактов; реальные документы и провайдеры не используются.',kk:'Синтетикалық хабарлама, тек жергілікті келісім сынағы; шынайы құжаттар жіберілмейді және сыртқы қызметтер пайдаланылмайды.'}
const notice={notice:'workspace-gemini-free-v1',ready:true,accepted:true,revision:3,text}
const response=(data,status=200)=>new Response(JSON.stringify({request_id:'mock',data}),{status})
const defer=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
async function environment(t) {
 const saved=Object.getOwnPropertyDescriptor(globalThis,'location')
 Object.defineProperty(globalThis,'location',{configurable:true,value:{origin:'https://smartcampus.live'}})
 t.after(()=>saved?Object.defineProperty(globalThis,'location',saved):delete globalThis.location)
 const calls=[]
 let onRead=()=>response(notice),onWrite=()=>response({...notice,accepted:false,revision:4}),onRegion=()=>new Response(JSON.stringify({proof:'fixture.'+'x'.repeat(43)}),{status:200})
 t.mock.method(globalThis,'fetch',async(url,opts)=>{
  calls.push({url,method:opts.method,body:opts.body?JSON.parse(opts.body):undefined,key:opts.headers?.['Idempotency-Key'],region:opts.headers?.['X-SmartCampus-Gemini-Region']})
  if(url==='/api/v2/session')return response({verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',current_notice_version:'fixture',notice_version:'fixture'})
  if(url===consentPath)return opts.method==='GET'?onRead():onWrite()
  if(url===regionPath)return onRegion()
  if(url===path)return response({turn_id:turn,state:'generating',route:'external',error_code:null,next_action:'check_status',question:input.question,locale:'en',document_id:doc,user_message_id:null,assistant_message_id:null,budget:'unknown'},202)
  throw Error('Blocked unmocked URL '+url)
 })
 const session=await openWorkspaceSession({apiOrigin:''},{access_token:'synthetic'})
 const client=createChatClient(session.call)
 return {client,calls,read:()=>client.geminiPrivacy(),readWith:f=>onRead=f,regionWith:f=>onRegion=f,writeWith:f=>onWrite=f,
  send:(body=input,opts={})=>client.sendAutoTurn(thread,body,{idempotencyKey:parent,...opts}),revoke:()=>client.geminiConsent(false,{idempotencyKey:parent,expectedRevision:3})}
}
const proofCalls=f=>f.calls.filter(c=>c.url===regionPath)
const posts=f=>f.calls.filter(c=>c.url===path)
function exactProof(f) {assert.equal(proofCalls(f).length,1);assert.equal(posts(f).length,1);assert.deepEqual(proofCalls(f)[0].body,{thread,parent});assert.equal(posts(f)[0].key,parent);assert.equal(posts(f)[0].region,'fixture.'+'x'.repeat(43));assert.deepEqual(posts(f)[0].body,input)}
const reads=f=>f.calls.filter(c=>c.url===consentPath&&c.method==='GET')
const required={geminiRequired:true}
test('ordinary Auto without opened notice, fresh exact GET and one matching proof before one parent wire',async t=>{
 const f=await environment(t);await f.send(input,required);exactProof(f);assert.equal(reads(f).length,1)
 assert.ok(f.calls.findIndex(c=>c.url===consentPath)<f.calls.findIndex(c=>c.url===regionPath))
 assert.ok(f.calls.findIndex(c=>c.url===regionPath)<f.calls.findIndex(c=>c.url===path))
})
for(const [name,state] of [['paused accepted',{...notice,ready:false}],['ready withdrawn',{...notice,accepted:false,revision:4}],
 ['malformed exact notice',{...notice,revision:-1,text:{}}]])test('fresh '+name+' denies Gemini-only, CF-permitted route carries no proof',async t=>{
 const f=await environment(t);await f.read();f.readWith(()=>response(state))
 await assert.rejects(f.send(input,required),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0);assert.equal(proofCalls(f).length,0)
 await f.send();assert.equal(posts(f).length,1);assert.equal(posts(f)[0].region,undefined)
})
test('failed freshness read cannot reuse earlier valid positive response',async t=>{
 const f=await environment(t);await f.read();f.readWith(()=>{throw Error('synthetic read failed')})
 await assert.rejects(f.read());await assert.rejects(f.send(input,required),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(proofCalls(f).length,0);assert.equal(posts(f).length,0)
})
test('late pre-withdrawal GET discarded; post-withdrawal fresh read no proof',async t=>{
 const f=await environment(t);const late=defer(),started=defer()
 f.readWith(()=>{started.resolve();return late.promise})
 const old=f.read();const rejected=assert.rejects(old,e=>e.code==='gemini_notice_stale')
 await started.promise;const revoked=await f.revoke();assert.equal(revoked.accepted,false)
 late.resolve(response(notice));await rejected
 f.readWith(()=>response({...notice,accepted:false,revision:4}))
 await assert.rejects(f.send(input,required),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(proofCalls(f).length,0);assert.equal(posts(f).length,0)
})
test('failed withdrawal fences positive reads until authoritative denial or explicit grant',async t=>{
 const f=await environment(t);await f.read();f.writeWith(()=>{throw Error('lost withdrawal acknowledgment')})
 await assert.rejects(f.revoke())
 const state=await f.read();assert.equal(state.withdrawalUnconfirmed,true)
 await assert.rejects(f.send(input,required),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(proofCalls(f).length,0);assert.equal(posts(f).length,0)
})
for(const [name,body] of [['local veto',{...input,local_only:true}],['recent context',{...input,include_recent_context:true}]])test(name+' never asks consent/proof, even previously accepted',async t=>{
 const f=await environment(t);await f.read();await f.send(body)
 assert.equal(reads(f).length,1);assert.equal(proofCalls(f).length,0);assert.equal(posts(f).length,1);assert.deepEqual(posts(f)[0].body,body)
})
for(const phase of ['read','region'])test('scoped veto during '+phase+' is definitely unsent',async t=>{
 const f=await environment(t),started=defer(),late=defer();let local=false
 const guard=()=>{if(local)throw Object.assign(Error('definitely unsent'),{code:'mode_local_hold'})}
 if(phase==='read')f.readWith(()=>{started.resolve();return late.promise})
 else f.regionWith(()=>{started.resolve();return late.promise})
 const sending=f.send(input,{...required,beforePreflight:guard,beforeDispatch:guard});const blocked=assert.rejects(sending,e=>e.code==='mode_local_hold')
 await started.promise;local=true;late.resolve(phase==='read'?response(notice):new Response(JSON.stringify({proof:'fixture.'+'x'.repeat(43)})))
 await blocked;assert.equal(proofCalls(f).length,phase==='read'?0:1);assert.equal(posts(f).length,0)
})
for(const cf of [true,false])test('withdrawal after proof initiation cannot attach stale proof (CF permitted '+cf+')',async t=>{
 const f=await environment(t),started=defer(),late=defer()
 f.regionWith(()=>{started.resolve();return late.promise})
 const sending=f.send(input,{geminiRequired:!cf}),rejected=cf?null:assert.rejects(sending,e=>e.code==='gemini_preflight_unavailable')
 await started.promise;await f.revoke();late.resolve(new Response(JSON.stringify({proof:'fixture.'+'x'.repeat(43)})))
 if(cf){await sending;assert.equal(posts(f).length,1);assert.equal(posts(f)[0].region,undefined)}
 else {await rejected;assert.equal(posts(f).length,0)}
 assert.equal(proofCalls(f).length,1)
})
test('malformed proof denies Gemini-only; no silent retry',async t=>{
 const f=await environment(t);f.regionWith(()=>new Response(JSON.stringify({proof:'invalid'})))
 await assert.rejects(f.send(input,required),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(proofCalls(f).length,1);assert.equal(posts(f).length,0)
})
for(const status of [401,403])test('authoritative consent read '+status+' denies any Auto question even without callback',async t=>{
 const f=await environment(t);await f.read();f.readWith(()=>response(null,status))
 await assert.rejects(f.send(),e=>e.status===status)
 assert.equal(posts(f).length,0);assert.equal(proofCalls(f).length,0)
})
