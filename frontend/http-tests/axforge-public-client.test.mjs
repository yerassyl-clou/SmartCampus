import test from 'node:test'
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {createChatClient} from '../src/features/chat/chatClient.js'
import {openWorkspaceSession as defaultSession} from '../src/features/auth/verifiedWorkspace.js'

const thread='33333333-3333-4333-8333-333333333333'
const key='22222222-2222-4222-8222-222222222222'
const doc='11111111-1111-4111-8111-111111111111'
const path='/threads/'+thread+'/assistant/public-material'
const digest='465d22c360fe0c85e4d99d5684c28a53cbe5a431f927ba1d48fca0f868e21b1e'
const verified={verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',
  current_notice_version:'test',notice_version:'test'}
const scope={available:true,accepted:false,withdrawable:false,capacity_mode:'single_use_no_rollover',notice:{provider:'axforge',operator:'AxForge',
  model:'qwen3.8-27b-nvfp4',version:'axforge-public-eea-overnight-ram-v1',sha256:digest,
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
  assert.equal((await client.publicAxConsent(thread,{accepted:true,notice_sha:digest},{idempotencyKey:key})).accepted,true)
  assert.equal((await client.publicAxSend(thread,{intent:'assessment',language:'ru'},{idempotencyKey:key})).assistant.outcome,'partial')
  await assert.rejects(client.publicAxSend(thread,{intent:'Student free text',language:'ru'},{idempotencyKey:key}))
  await assert.rejects(session.call('GET',path+'?q=external'))
  await assert.rejects(session.call('GET',path+'/consent'))
  await assert.rejects(session.call('PUT',path,{idempotencyKey:key}))
  await assert.rejects(session.call('POST',path+'/extra',{idempotencyKey:key}))
  assert.deepEqual(requests,[
    ['/api/v2/session',undefined,undefined,undefined],
    ['/api/v2'+path,'GET',undefined,undefined],
    ['/api/v2'+path+'/consent','POST',JSON.stringify({accepted:true,notice:'axforge-public-eea-overnight-ram-v1',notice_sha:digest}),key],
    ['/api/v2'+path,'POST',JSON.stringify({intent:'assessment',language:'ru'}),key],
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
    await assert.rejects(client.publicAxSend(thread,{intent:'summary',language:'en'},{idempotencyKey:key}))
  }
})


test('public capacity status admits exact recurring mode but no guessed aliases or closed-positive result',async()=>{
  const client=mode=>createChatClient(async()=>({data:{...scope,capacity_mode:mode}}))
  assert.equal((await client('bounded_nonrenewing').publicAxStatus(thread)).capacity_mode,'bounded_nonrenewing')
  for (const mode of [undefined,true,'bounded_nonrenewing_v1','closed','monthly','single_use_no_rollover ']) {
    await assert.rejects(client(mode).publicAxStatus(thread))
  }
})
