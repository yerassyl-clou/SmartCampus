import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {createChatClient} from '../src/features/chat/chatClient.js'
import {openWorkspaceSession as defaultSession} from '../src/features/auth/verifiedWorkspace.js'

const thread='33333333-3333-4333-8333-333333333333'
const key='22222222-2222-4222-8222-222222222222'
const doc='11111111-1111-4111-8111-111111111111'
const path='/threads/'+thread+'/assistant/public-material'
const digest='1074f446c6361287a021fb5c2c25b3ae6568c36c5f2fe990b8fef452fcfb6c94'
const verified={verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',
  current_notice_version:'test',notice_version:'test'}
const scope={available:true,accepted:false,withdrawable:false,consent_revision:3,document_id:doc,capacity_mode:'single_use_no_rollover',notice:{provider:'axforge',operator:'AxForge',
  model:'qwen3.8-27b-nvfp4',version:'axforge-public-eea-pair-overnight-ram-v2',sha256:digest,
  disclosure:{en:'Exact terms',ru:'Точные условия',kk:'Нақты шарттар'}}}
const saved={role:'assistant',id:key,provider:'axforge',model:'qwen3.8-27b-nvfp4',locale:'ru',kind:'grounded',outcome:'partial',
  text:'Only one fact is verifiable.',citations:[{document_id:doc,chunk_id:key,page_or_section:'page:1',quote:'A source line.'}]}

async function enabledSession() {
  const module=new URL('../src/features/auth/verifiedWorkspace.js',import.meta.url)
  const original=await readFile(module,'utf8')
  const updated=original.replace(/import \{ publicAxForgeEnabled \} from '[^']+'/, 'const publicAxForgeEnabled=true')
    .replace(/from '([.][^']+)'/g,(_,relative)=>'from '+JSON.stringify(new URL(relative,module).href))
  assert.notEqual(updated,original)
  return (await import('data:text/javascript;base64,'+Buffer.from(updated).toString('base64'))).openWorkspaceSession
}

test('real verified workspace only sends exact finite selectors + separate digest-bound opt-in',async t=>{
  const requests=[]
  t.mock.method(globalThis,'fetch',async(url,options)=>{
    requests.push([url,options.method,options.body,options.headers['Idempotency-Key']])
    const data=url.endsWith('/session')?verified : options.method==='GET'?scope : url.endsWith('/consent')?{accepted:true}:saved
    return new Response(JSON.stringify({request_id:'fixture',data}),{status:200})
  })
  const open=await enabledSession()
  const session=await open({apiOrigin:''},{access_token:'fixture-not-real'})
  const client=createChatClient(session.call)
  assert.deepEqual(await client.publicAxStatus(thread),scope)
  assert.equal((await client.publicAxConsent(thread,{accepted:true,notice_sha:digest,expected_revision:3,document_id:doc},{idempotencyKey:key})).accepted,true)
  assert.equal((await client.publicAxSend(thread,{intent:'assessment',language:'ru',document_id:doc},{idempotencyKey:key})).assistant.outcome,'partial')
  await assert.rejects(client.publicAxSend(thread,{intent:'Student free text',language:'ru',document_id:doc},{idempotencyKey:key}))
  await assert.rejects(session.call('GET',path+'?q=external'))
  await assert.rejects(session.call('GET',path+'/consent'))
  await assert.rejects(session.call('PUT',path,{idempotencyKey:key}))
  await assert.rejects(session.call('POST',path+'/extra',{idempotencyKey:key}))
  assert.deepEqual(requests,[
    ['/api/v2/session',undefined,undefined,undefined],
    ['/api/v2'+path,'GET',undefined,undefined],
    ['/api/v2'+path+'/consent','POST',JSON.stringify({accepted:true,notice:'axforge-public-eea-pair-overnight-ram-v2',notice_sha:digest,expected_revision:3,document_id:doc}),key],
    ['/api/v2'+path,'POST',JSON.stringify({intent:'assessment',language:'ru',document_id:doc}),key],
  ])
})

test('default transport closed and no reply with substitute model can enter canonical UI',async t=>{
  const calls=[]
  t.mock.method(globalThis,'fetch',async(url)=>{
    calls.push(url);return new Response(JSON.stringify({request_id:'fixture',data:verified}),{status:200})
  })
  const closed=await defaultSession({apiOrigin:''},{access_token:'fixture-not-real'})
  await assert.rejects(closed.call('GET',path))
  assert.deepEqual(calls,['/api/v2/session'])
  for (const patch of [{model:'qwen3.8-27b'},{provider:'cloudflare'},{outcome:'conflict'}]) {
    const client=createChatClient(async()=>({data:{...saved,...patch}}))
    await assert.rejects(client.publicAxSend(thread,{intent:'summary',language:'en',document_id:doc},{idempotencyKey:key}))
  }
})


test('public capacity status admits exact recurring mode but no guessed aliases or closed-positive result',async()=>{
  const client=mode=>createChatClient(async()=>({data:{...scope,capacity_mode:mode}}))
  assert.equal((await client('bounded_nonrenewing').publicAxStatus(thread)).capacity_mode,'bounded_nonrenewing')
  for (const mode of [undefined,true,'bounded_nonrenewing_v1','closed','monthly','single_use_no_rollover ']) {
    await assert.rejects(client(mode).publicAxStatus(thread))
  }
})


test('selected public source must be bound in consent, FAQ and returned citations',async()=>{
  const calls=[]
  const other='44444444-4444-4444-8444-444444444444'
  const client=createChatClient(async(...args)=>{calls.push(args);return {data:saved}})
  await assert.rejects(client.publicAxConsent(thread,{accepted:true,notice_sha:digest,expected_revision:3},{idempotencyKey:key}))
  await assert.rejects(client.publicAxSend(thread,{intent:'assessment',language:'ru'},{idempotencyKey:key}))
  await assert.rejects(client.publicAxSend(thread,{intent:'evaluate_student',language:'ru',document_id:doc},{idempotencyKey:key}))
  assert.equal(calls.length,0)
  await assert.rejects(client.publicAxSend(thread,{intent:'assessment',language:'ru',document_id:other},{idempotencyKey:key}))
  assert.equal(calls.length,1)
  const missing=createChatClient(async()=>({data:{...scope,document_id:null}}))
  await assert.rejects(missing.publicAxStatus(thread))
  const closed=createChatClient(async()=>({data:{...scope,available:false,withdrawable:true,document_id:null,capacity_mode:'closed'}}))
  assert.equal((await closed.publicAxStatus(thread)).withdrawable,true)
})

test('known local public excerpt is distinct from provider history and strict source-bound',async()=>{
  const local={kind:'local_public_excerpt',reason:'known_invalid',citations:saved.citations}
  const requested={intent:'assessment',language:'ru',document_id:doc}
  const client=createChatClient(async()=>({data:local}))
  const out=await client.publicAxSend(thread,requested,{idempotencyKey:key})
  assert.deepEqual(out,local)
  assert.equal(out.id,undefined);assert.equal(out.assistant,undefined)
  const other='44444444-4444-4444-8444-444444444444'
  for (const wrong of [
    {...local,reason:'uncertain'}, {...local,id:key}, {...local,provider:'axforge'},
    {...local,citations:[{...saved.citations[0],document_id:other}]},
    {...local,citations:[{...saved.citations[0],provider:'axforge'}]},
    {...local,citations:[saved.citations[0],saved.citations[0]]},
    {...local,citations:[]},
  ]) {
    await assert.rejects(createChatClient(async()=>({data:wrong})).publicAxSend(thread,requested,{idempotencyKey:key}))
  }
})


test('V1 or unrecognized public disclosure cannot be positively accepted',async()=>{
  const old='465d22c360fe0c85e4d99d5684c28a53cbe5a431f927ba1d48fca0f868e21b1e'
  const calls=[]
  const client=createChatClient(async(...args)=>{calls.push(args);return {data:{...scope,notice:{...scope.notice,sha256:old}}}})
  await assert.rejects(client.publicAxStatus(thread))
  await assert.rejects(client.publicAxConsent(thread,{accepted:true,notice_sha:old,expected_revision:3,document_id:doc},{idempotencyKey:key}))
  assert.equal(calls.length,1)
})

test('explicit positive requires observed safe revision; stale result never replays',async()=>{
  const requests=[]
  const client=createChatClient(async(method,url,options)=>{
    requests.push([method,url,options])
    throw new Error('fixture conflict')
  })
  const vote={accepted:true,notice_sha:digest,document_id:doc}
  for (const rev of [undefined,-1,1.2,true,'3',Number.MAX_SAFE_INTEGER+1])
    await assert.rejects(client.publicAxConsent(thread,{...vote,expected_revision:rev},{idempotencyKey:key}))
  assert.equal(requests.length,0)
  await assert.rejects(client.publicAxConsent(thread,{...vote,expected_revision:2},{idempotencyKey:key}))
  assert.equal(requests.length,1)
  assert.equal(requests[0][2].body.expected_revision,2)
})


test('canonical privacy-only transport with wire OFF exposes only withdrawal, no eager source call',async t=>{
  const requests=[]
  t.mock.method(globalThis,'fetch',async(url,options)=>{
    requests.push([url,options.method,options.body,options.headers?.['Idempotency-Key']])
    const data=url.endsWith('/session')?verified : options.method==='GET'?{withdrawable:true,consent_revision:3}:{withdrawn:true}
    return new Response(JSON.stringify({request_id:'fixture',data}),{status:200})
  })
  const module=new URL('../src/features/auth/verifiedWorkspace.js',import.meta.url)
  const raw=await readFile(module,'utf8')
  const code=raw.replace(/import \{ publicAxForgeEnabled \} from '[^']+'/, 'const publicAxForgeEnabled=false')
    .replace(/import \{ publicAxForgePrivacyEnabled \} from '[^']+'/, 'const publicAxForgePrivacyEnabled=true')
    .replace(/from '([.][^']+)'/g,(_,relative)=>'from '+JSON.stringify(new URL(relative,module).href))
  const {openWorkspaceSession}=await import('data:text/javascript;base64,'+Buffer.from(code).toString('base64'))
  const session=await openWorkspaceSession({apiOrigin:''},{access_token:'fixture-not-real'})
  const client=createChatClient(session.call)
  assert.deepEqual(requests.map(x=>x[0]),['/api/v2/session'])
  await assert.rejects(client.publicAxStatus(thread))
  await assert.rejects(client.publicAxSend(thread,{intent:'objective',language:'en',document_id:doc},{idempotencyKey:key}))
  await assert.rejects(client.publicAxConsent(thread,{accepted:true,notice_sha:digest,document_id:doc,expected_revision:3},{idempotencyKey:key}))
  assert.deepEqual(await client.publicAxPrivacyStatus(thread),{withdrawable:true,consent_revision:3})
  assert.deepEqual(await client.publicAxWithdraw(thread,3,{idempotencyKey:key}),{withdrawn:true})
  assert.deepEqual(requests.slice(1),[
    ['/api/v2'+path+'/privacy','GET',undefined,undefined],
    ['/api/v2'+path+'/privacy','POST',JSON.stringify({expected_revision:3}),key]
  ])
  await assert.rejects(createChatClient(async()=>({data:{withdrawable:true,consent_revision:3,document_id:doc}})).publicAxPrivacyStatus(thread))
})


test('known accounted invalid saved local receipt is independent, strict, and never provider history',async()=>{
  const receipt='55555555-5555-4555-8555-555555555555'
  const other='44444444-4444-4444-8444-444444444444'
  const {provider,model,outcome,...message}=saved
  const body={kind:'local_public_saved',reason:'known_invalid',receipt_key:receipt,message}
  const requested={intent:'assessment',language:message.locale,document_id:doc}
  const read=payload=>createChatClient(async()=>({data:payload})).publicAxSend(thread,requested,{idempotencyKey:key})
  const result=await read(body)
  assert.equal(result.kind,'local_public_saved')
  assert.equal(result.receiptKey,receipt)
  assert.equal(result.message.assistant,undefined)
  assert.equal(result.message.id,message.id)
  for(const wrong of [
    {...body,reason:'uncertain'}, {...body,receipt_key:key}, {...body,provider:'axforge'},
    {...body,message:saved}, {...body,message:{...message,locale:'kk'}},
    {...body,message:{...message,citations:[{...message.citations[0],document_id:other}]}},
    {...body,message:{...message,citations:[{...message.citations[0],provider:'axforge'}]}},
    {...body,message:{...message,citations:[message.citations[0],message.citations[0]]}},
  ]) await assert.rejects(read(wrong))
})
