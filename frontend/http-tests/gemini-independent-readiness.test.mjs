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
 let onAuto=()=>{},autoReceipt
 t.mock.method(globalThis,'fetch',async(url,opts)=>{
  calls.push({url,method:opts.method,body:opts.body?JSON.parse(opts.body):undefined,key:opts.headers?.['Idempotency-Key'],region:opts.headers?.['X-SmartCampus-Gemini-Region']})
  if(url==='/api/v2/session')return response({verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',current_notice_version:'fixture',notice_version:'fixture'})
  if(url===consentPath)return opts.method==='GET'?onRead():onWrite()
  if(url===regionPath)return onRegion()
  if(url===path){
    if(opts.method==='GET')return response(autoReceipt,202)
    const body=JSON.parse(opts.body)
    autoReceipt={turn_id:turn,state:'generating',route:body.local_only?'local':'external',error_code:null,next_action:'check_status',question:body.question,locale:body.locale,document_id:body.document_id??null,user_message_id:null,assistant_message_id:null,budget:'unknown'}
    const override=await onAuto(body)
    return override||response(autoReceipt,202)
  }
  throw Error('Blocked unmocked URL '+url)
 })
 const session=await openWorkspaceSession({apiOrigin:''},{access_token:'synthetic'})
 const client=createChatClient(session.call)
 return {client,calls,read:()=>client.geminiPrivacy(),readWith:f=>onRead=f,regionWith:f=>onRegion=f,writeWith:f=>onWrite=f,autoWith:f=>onAuto=f,
  send:(body=input,opts={})=>client.sendAutoTurn(thread,body,{idempotencyKey:parent,...opts}),revoke:()=>client.geminiConsent(false,{idempotencyKey:parent,expectedRevision:3}),regrant:()=>client.geminiConsent(true,{idempotencyKey:parent,expectedRevision:3})}
}
const proofCalls=f=>f.calls.filter(c=>c.url===regionPath)
const posts=f=>f.calls.filter(c=>c.url===path&&c.method==='POST')
function exactProof(f) {assert.equal(proofCalls(f).length,1);assert.equal(posts(f).length,1);assert.deepEqual(proofCalls(f)[0].body,{thread,parent});assert.equal(posts(f)[0].key,parent);assert.equal(posts(f)[0].region,'fixture.'+'x'.repeat(43));assert.deepEqual(posts(f)[0].body,input)}
const reads=f=>f.calls.filter(c=>c.url===consentPath&&c.method==='GET')
const required={geminiRequired:true}
test('ordinary Auto without opened notice, fresh exact GET and one matching proof before one parent wire',async t=>{
 const f=await environment(t);await f.send(input,required);exactProof(f);assert.equal(reads(f).length,1)
 assert.ok(f.calls.findIndex(c=>c.url===consentPath)<f.calls.findIndex(c=>c.url===regionPath))
 assert.ok(f.calls.findIndex(c=>c.url===regionPath)<f.calls.findIndex(c=>c.url===path))
})
for(const [name,state] of [['paused accepted',{...notice,ready:false}],['ready withdrawn',{...notice,accepted:false,revision:4}],
 ['malformed exact notice',{...notice,revision:-1,text:{}}]])test('fresh '+name+' without scoped fallback guards denies Gemini-only; CF route carries no proof',async t=>{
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
test('malformed proof without prior scoped readiness/guards denies Gemini-only; no silent retry',async t=>{
 const f=await environment(t);f.regionWith(()=>new Response(JSON.stringify({proof:'invalid'})))
 await assert.rejects(f.send(input,required),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(proofCalls(f).length,1);assert.equal(posts(f).length,0)
})
for(const status of [401,403])test('authoritative consent read '+status+' denies any Auto question even without callback',async t=>{
 const f=await environment(t);await f.read();f.readWith(()=>response(null,status))
 await assert.rejects(f.send(),e=>e.status===status)
 assert.equal(posts(f).length,0);assert.equal(proofCalls(f).length,0)
})

const markers=[]
const scoped=(beforePreflight=()=>{},beforeDispatch=marker=>markers.push(marker))=>({geminiRequired:true,beforePreflight,beforeDispatch})
const exactLocal=(f,body=input)=>{
 assert.equal(posts(f).length,1)
 const wire=posts(f)[0]
 assert.equal(wire.key,parent);assert.equal(wire.region,undefined)
 assert.deepEqual(wire.body,{...body,local_only:true,include_recent_context:false})
}
const raw=(body,status=200)=>new Response(body,{status,headers:{'Content-Type':'application/json'}})
for(const [phase,mode,reply] of [
 ['GET','503',()=>response(null,503)],
 ['GET','invalid notice',()=>response({...notice,revision:-1,text:{}})],
 ['GET','invalid envelope',()=>raw(JSON.stringify({data:notice}))],
 ['GET','bad JSON',()=>raw('not json')],
 ['region','503',()=>response(null,503)],
 ['region','invalid proof',()=>raw(JSON.stringify({proof:'invalid'}))],
 ['region','bad JSON',()=>raw('not json')],
])test('classified '+phase+' '+mode+' yields exactly one scoped local-only POST on original parent',async t=>{
 const f=await environment(t);await f.read();markers.length=0
 if(phase==='GET')f.readWith(reply);else f.regionWith(reply)
 const result=await f.send(input,scoped())
 assert.equal(result.route,'local');exactLocal(f)
 assert.deepEqual(markers,[{geminiLocalFallback:true}])
 assert.equal(proofCalls(f).length,phase==='GET'?0:1)
 if(phase==='region')assert.deepEqual(proofCalls(f)[0].body,{thread,parent})
})
test('fallback preserves original selected source, locale and exact trimmed question',async t=>{
 const f=await environment(t);await f.read();f.regionWith(()=>response(null,503))
 const q={...input,question:'Какая тут разбалловка?',locale:'ru',document_id:doc}
 await f.send(q,scoped());exactLocal(f,q)
})
test('no prior verified readiness or scoped dispatch guard: definite 503 still held',async t=>{
 const f=await environment(t);f.readWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
for(const [phase,reply] of [
 ['GET',()=>{throw Error('network')}],['GET',()=>response(null,429)],
 ['GET',()=>response(null,504)],['region',()=>{throw Error('network')}],
 ['region',()=>response(null,429)],['region',()=>response(null,504)],
 ['GET',()=>new Response(new ReadableStream({start(c){c.error(new TypeError('body reset'))}}),{status:200})],
 ['region',()=>new Response(new ReadableStream({start(c){c.error(new TypeError('body reset'))}}),{status:200})],
])test('unclassified '+phase+' outage cannot become local fallback ('+(reply.toString().slice(0,70))+')',async t=>{
 const f=await environment(t);await f.read()
 if(phase==='GET')f.readWith(reply);else f.regionWith(reply)
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
for(const status of [401,403])for(const phase of ['GET','region'])test('scope-guarded '+phase+' '+status+' is propagated, never local fallback',async t=>{
 const f=await environment(t);await f.read()
 if(phase==='GET')f.readWith(()=>response(null,status));else f.regionWith(()=>response(null,status))
 await assert.rejects(f.send(input,scoped()),e=>e.status===status)
 assert.equal(posts(f).length,0)
})
for(const [label,reply] of [
 ['withdrawn',()=>response({...notice,accepted:false,revision:4})],
 ['paused',()=>response({...notice,ready:false})],
 ['malformed explicit negative',()=>response({...notice,accepted:false,text:{}})],
 ['malformed envelope explicit negative',()=>raw(JSON.stringify({data:{...notice,accepted:false}}))],
 ['malformed new revision',()=>response({...notice,revision:4,text:{}})],
 ['new notice version',()=>response({...notice,notice:'workspace-gemini-free-v2',text:{}})],
 ['valid new positive revision then region 503',()=>response({...notice,revision:4})],
 ['valid old revision',()=>response({...notice,revision:2})],
])test(label+' consent drift holds instead of local fallback',async t=>{
 const f=await environment(t);await f.read();f.readWith(reply);f.regionWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
for(const phase of ['GET','region'])test('late classified '+phase+' 503 after withdrawal/current epoch change cannot fallback',async t=>{
 const f=await environment(t);await f.read();const started=defer(),late=defer()
 if(phase==='GET')f.readWith(()=>{started.resolve();return late.promise})
 else f.regionWith(()=>{started.resolve();return late.promise})
 const sending=f.send(input,scoped()),rejected=assert.rejects(sending,e=>e.code==='gemini_preflight_unavailable')
 await started.promise;await f.revoke();late.resolve(response(null,503));await rejected
 assert.equal(posts(f).length,0)
})
test('late classified GET 503 after a newer valid read cannot fallback',async t=>{
 const f=await environment(t);await f.read();const started=defer(),late=defer()
 f.readWith(()=>{started.resolve();return late.promise})
 const sending=f.send(input,scoped()),rejected=assert.rejects(sending,e=>e.code==='gemini_preflight_unavailable')
 await started.promise;f.readWith(()=>response(notice));await f.read();late.resolve(response(null,503));await rejected
 assert.equal(posts(f).length,0)
})
test('failed withdrawal fence + fresh 503 cannot fallback even if prior accepted',async t=>{
 const f=await environment(t);await f.read();f.writeWith(()=>{throw Error('unknown withdrawal')});await assert.rejects(f.revoke())
 f.readWith(()=>response(null,503));await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
for(const phase of ['GET','region'])test('scope veto after classified '+phase+' 503 blocks fallback before wire',async t=>{
 const f=await environment(t);await f.read();const started=defer(),late=defer();let veto=false
 const guard=()=>{if(veto)throw Object.assign(Error('scoped veto'),{code:'mode_local_hold'})}
 if(phase==='GET')f.readWith(()=>{started.resolve();return late.promise})
 else f.regionWith(()=>{started.resolve();return late.promise})
 const sending=f.send(input,scoped(guard,guard)),rejected=assert.rejects(sending,e=>e.code==='mode_local_hold')
 await started.promise;veto=true;late.resolve(response(null,503));await rejected
 assert.equal(posts(f).length,0)
})
test('source/entry guard at final fallback boundary blocks wire',async t=>{
 const f=await environment(t);await f.read();f.regionWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped(()=>{},marker=>{
   assert.deepEqual(marker,{geminiLocalFallback:true})
   throw Object.assign(Error('source changed'),{code:'mode_source_hold'})
 })),e=>e.code==='mode_source_hold')
 assert.equal(posts(f).length,0)
})
test('CF independently permitted still posts original nonlocal body with no proof on classified region 503',async t=>{
 const f=await environment(t);await f.read();f.regionWith(()=>response(null,503))
 await f.send(input,{...scoped(),geminiRequired:false})
 assert.equal(posts(f).length,1);assert.deepEqual(posts(f)[0].body,input);assert.equal(posts(f)[0].region,undefined)
})
test('unknown ACK after fallback first local POST is read by original parent and never resent',async t=>{
 const f=await environment(t);await f.read();f.regionWith(()=>response(null,503));f.autoWith(()=>{throw Error('lost ACK')})
 await assert.rejects(f.send(input,scoped()),e=>e.code==='network')
 exactLocal(f)
 const found=await f.client.readAutoTurn(thread,{idempotencyKey:parent})
 assert.equal(found.route,'local');assert.equal(found.id,turn)
 assert.equal(posts(f).length,1);assert.deepEqual(f.calls.filter(r=>r.url===path&&r.method==='GET').map(r=>r.key),[parent])
})
test('question POST 503 after valid proof cannot invoke local fallback',async t=>{
 const f=await environment(t);await f.read();f.autoWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped()),e=>e.status===503)
 exactProof(f);assert.equal(posts(f).length,1)
})

test('uncertain affirmative consent mutation prevents fallback after GET 503',async t=>{
 const f=await environment(t);await f.read();f.writeWith(()=>{throw Error('unknown affirmative mutation')})
 await assert.rejects(f.regrant());f.readWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
test('uncertain affirmative mutation cannot fallback region 503 on the resolving fresh read; only a new intent may proceed',async t=>{
 const f=await environment(t);await f.read();f.writeWith(()=>{throw Error('unknown affirmative mutation')})
 await assert.rejects(f.regrant());f.regionWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
 const nextParent='d9999999-9999-4999-8999-999999999999'
 await f.send(input,{...scoped(),idempotencyKey:nextParent})
 assert.equal(posts(f).length,1);assert.equal(posts(f)[0].key,nextParent)
 assert.deepEqual(posts(f)[0].body,{...input,local_only:true,include_recent_context:false})
 assert.equal(posts(f)[0].region,undefined)
})
test('any previous possible Auto POST on same lifetime parent blocks later body transformation',async t=>{
 const f=await environment(t);await f.read();f.autoWith(()=>{throw Error('old external wire outcome unknown')})
 await assert.rejects(f.send(input,scoped()),e=>e.code==='network');exactProof(f)
 f.regionWith(()=>response(null,503))
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,1);assert.equal(posts(f)[0].body.local_only,false)
 await f.client.readAutoTurn(thread,{idempotencyKey:parent})
 assert.equal(posts(f).length,1);assert.equal(f.calls.filter(r=>r.url===path&&r.method==='GET')[0].key,parent)
})

for(const [phase,status,body] of [
 ['GET',503,{data:{accepted:false,revision:4}}],
 ['GET',503,{error:{code:'consent_version_changed'}}],
 ['GET',503,{ready:false}],
 ['GET',503,{error:{code:'unavailable',revision:4}}],
 ['GET',200,{data:{accepted:false,revision:4}}],
 ['GET',200,{request_id:'synthetic',data:notice,ready:false}],
 ['GET',200,{request_id:'synthetic',data:notice,error:{code:'consent_version_changed'}}],
 ['region',503,{ready:false}],
 ['region',503,{request_id:'synthetic',error:{code:'consent_version_changed'}}],
 ['region',503,{data:{accepted:false,revision:4}}],
 ['region',200,{proof:'invalid',data:{revision:4}}],
 ['region',200,{proof:'fixture.'+'x'.repeat(43),accepted:false}],
])test('contradictory '+phase+' '+status+' '+JSON.stringify(body)+' holds',async t=>{
 const f=await environment(t);await f.read()
 const reply=()=>raw(JSON.stringify(body),status)
 if(phase==='GET')f.readWith(reply);else f.regionWith(reply)
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
for(const phase of ['GET','region'])test('503 headers followed by interrupted body in '+phase+' cannot fallback',async t=>{
 const f=await environment(t);await f.read()
 const reply=()=>new Response(new ReadableStream({start(c){c.error(new TypeError('body reset'))}}),{status:503})
 if(phase==='GET')f.readWith(reply);else f.regionWith(reply)
 await assert.rejects(f.send(input,scoped()),e=>e.code==='gemini_preflight_unavailable')
 assert.equal(posts(f).length,0)
})
