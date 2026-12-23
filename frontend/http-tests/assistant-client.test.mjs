import test from 'node:test'
import assert from 'node:assert/strict'
import {assistantStatusRow,createChatClient,assistantFailure,messageRow} from '../src/features/chat/chatClient.js'
import {assistantLabel} from '../src/features/chat/assistantCopy.js'
import {openWorkspaceTransport} from '../src/features/auth/verifiedWorkspace.js'

const id='11111111-1111-4111-8111-111111111111'
const other='22222222-2222-4222-8222-222222222222'
const usage={used:0,daily_limit:15,resets_at:'2026-12-23T00:00:00+05:00',server_time:'2026-12-22T19:00:00+05:00'}
const recipient={provider:'openrouter',operator:'Approved operator',model:'z-ai/glm-5.3:free',privacy_summary:'Test policy statement.'}
const snapshot={...usage,available:true,notice_version:'assistant-v1',consent:{accepted:false},recipients:[recipient]}

test('assistant status is fail-closed, while prior consent is revocable when off',()=>{
  const state=assistantStatusRow(snapshot)
  assert.equal(state.available,true)
  assert.equal(state.consent.current,false)
  assert.equal(state.recipients[0].handling,'Test policy statement.')
  const disabled=assistantStatusRow({...snapshot, available:false,notice_version:null,used:null,recipients:[],
    consent:{accepted:true,notice_version:'assistant-v1'}})
  assert.equal(disabled.consent.accepted,true)
  assert.equal(disabled.available,false)
  assert.equal(disabled.noticeVersion,'assistant-v1')
  assert.throws(()=>assistantStatusRow({...snapshot,recipients:[{...recipient,operator:''}]}))
  assert.throws(()=>assistantStatusRow({...snapshot,recipients:[{...recipient,privacy_summary:''}]}))
  assert.throws(()=>assistantStatusRow({...snapshot,recipients:[{...recipient,model:'openrouter/free'}]}))
  assert.throws(()=>assistantStatusRow({...snapshot,recipients:[{...recipient,provider:'unknown'}]}))
  assert.throws(()=>assistantStatusRow({...snapshot,used:null}))
})

test('assistant requests serialize only owned fields and one UUID idempotency key',async()=>{
  const calls=[]
  const reply={id,role:'assistant',text:'Verified',locale:'ru',kind:'insufficient',citations:[]}
  const client=createChatClient(async(...args)=>{
    calls.push(args)
    return {data:reply}
  })
  await client.sendAssistantMessage(id,{question:'  Привет  ',locale:'ru',document_id:other,
    include_recent_context:false,model:'not-permitted',provider:'not-permitted',syllabus_text:'not-permitted'},
    {idempotencyKey:id})
  assert.deepEqual(calls[0].slice(0,2),['POST','/threads/'+id+'/assistant/messages'])
  assert.deepEqual(calls[0][2].body,{question:'Привет',locale:'ru',document_id:other,include_recent_context:false})
  assert.equal(calls[0][2].idempotencyKey,id)
  await client.assistantConsent({notice_version:'assistant-v1',accepted:false,include_recent_context:true,include_tasks:true},
    {idempotencyKey:other})
  assert.deepEqual(calls[1][2].body,{notice_version:'assistant-v1',accepted:false})
  await assert.rejects(client.sendAssistantMessage(id,{question:'\u202equestion',locale:'ru',document_id:other},{idempotencyKey:id}))
  await assert.rejects(client.sendAssistantMessage(id,{question:'What?',locale:'ru',document_id:'unknown'},{idempotencyKey:id}))
  assert.equal(calls.length,2)
})

test('exact assistant routes allow no query, sibling path, or method broadening',async t=>{
  const paths=[]
  t.mock.method(globalThis,'fetch',async (url,options)=>{
    paths.push([url,options.method])
    const data=url.endsWith('/session')?{verified:true,allowed_mode:'workspace',role:'student'}:null
    return new Response(JSON.stringify({request_id:'mock',data}),{status:200})
  })
  const call=await openWorkspaceTransport({apiOrigin:''},{access_token:'mock'})
  await call('GET','/assistant/status')
  await call('POST','/assistant/consent',{idempotencyKey:id,body:{}})
  await call('POST','/threads/'+id+'/assistant/messages',{idempotencyKey:id,body:{}})
  for (const [method,path] of [['POST','/assistant/status'],['GET','/assistant/status?unexpected=1'],
    ['GET','/assistant/other'],['GET','/assistant/consent'],['POST','/threads/'+id+'/assistant/messages?other=1'],
    ['POST','/threads/'+id+'/assistant/messages/extra']]) {
    await assert.rejects(call(method,path,{idempotencyKey:id,body:{}}))
  }
  assert.equal(paths.length,4)
})

test('ambiguous sends retry the existing intent; terminal errors remain separate from absent evidence',()=>{
  assert.deepEqual(assistantFailure({status:409,code:'send_pending'}),{key:'pending',retry:true})
  assert.deepEqual(assistantFailure({status:504,code:'assistant_timeout'}),{key:'pending',retry:true})
  assert.deepEqual(assistantFailure({status:409,code:'assistant_consent_required'}),{key:'needConsent',retry:false})
  assert.deepEqual(assistantFailure({status:409,code:'text_incomplete'}),{key:'incomplete',retry:false})
  assert.deepEqual(assistantFailure({status:503,code:'assistant_validation_failed'}),{key:'unverified',retry:false})
  assert.deepEqual(assistantFailure({status:422,code:'context_too_large'}),{key:'oversize',retry:false})
  assert.deepEqual(assistantFailure({status:429,code:'assistant_provider_limit'}),{key:'globalLimit',retry:false})
  assert.deepEqual(assistantFailure({status:429,code:'assistant_provider_minute_limit'}),{key:'providerMinuteLimit',retry:false})
  assert.deepEqual(assistantFailure({status:429,code:'assistant_provider_daily_limit'}),{key:'providerDailyLimit',retry:false})
})


test('canonical history recognizes only matched outcome and model while preserving ordinary rows',()=>{
  const ordinary={id,role:'assistant',text:'No matching source',locale:'en',kind:'insufficient',citations:[]}
  const provider={provider:recipient.provider,model:recipient.model}
  const parsed=messageRow(ordinary)
  assert.ok(!Object.hasOwn(parsed,'assistant'))
  assert.deepEqual(messageRow({...ordinary,...provider,outcome:'clarify'}).assistant,{...provider,outcome:'clarify'})
  for (const metadata of [{...provider,outcome:'grounded'}, {...provider,outcome:'unsupported'},
    {...provider,model:'invalid',outcome:'clarify'}, {assistant:{...provider,outcome:'missing'}}]) {
    assert.deepEqual(messageRow({...ordinary,...metadata}),parsed)
  }
})


test('terminal verification failure offers a specific example, not retry or substitute data',()=>{
  const example = {en:'When is the project due?',ru:'Когда сдавать проект?',kk:'Жобаны қашан тапсыру керек?'}
  const result = assistantFailure({status:502,code:'assistant_invalid_output'})
  assert.deepEqual(result,{key:'unverified',retry:false})
  for (const [locale,question] of Object.entries(example)) {
    assert.ok(assistantLabel(locale,result.key).includes(question))
    assert.notEqual(assistantLabel(locale,result.key),assistantLabel(locale,'pending'))
  }
})

test('explicit local-only ordinary request is frozen, strict and preserves legacy fields',async()=>{
  const calls=[]
  const client=createChatClient(async(...args)=>{calls.push(args);return {data:{id}}})
  const body={question:'Salinity?',locale:'en'}
  await client.sendMessage(id,{...body,local_only:true},{idempotencyKey:other})
  await client.sendMessage(id,{...body,local_only:true},{idempotencyKey:other})
  await client.sendMessage(id,{...body,local_only:false},{idempotencyKey:id})
  await client.sendMessage(id,body,{idempotencyKey:id})
  assert.deepEqual(calls[0],calls[1])
  assert.deepEqual(calls[2],calls[3])
  assert.deepEqual(calls[0].slice(0,2),['POST','/threads/'+id+'/messages'])
  assert.deepEqual(calls[0][2].body,{...body,local_only:true})
  assert.deepEqual(calls[2][2].body,body)
  await assert.rejects(client.sendMessage(id,{...body,local_only:'true'},{idempotencyKey:id}))
  assert.equal(calls.length,4)
})

test('fresh unavailable status selects local mode without rewriting pending operations',async()=>{
  const {assistantMode}=await import('../src/features/chat/assistantMode.js')
  const base={status:{available:false},checking:false,preferred:true,primaryOffered:true}
  assert.deepEqual(assistantMode(base),{active:false,localOnly:true})
  assert.deepEqual(assistantMode({...base,preferred:undefined}),{active:false,localOnly:true})
  assert.deepEqual(assistantMode({...base,preferred:false}),{active:false,localOnly:true})
  assert.deepEqual(assistantMode({...base,pendingSourceId:id}),{active:true,localOnly:true})
  assert.deepEqual(assistantMode({...base,preferred:undefined,pendingOrdinary:true}),{active:false,localOnly:true})
  assert.deepEqual(assistantMode({...base,status:{available:true}}),{active:true,localOnly:false})
  assert.deepEqual(assistantMode({...base,checking:true}),{active:true,localOnly:false})
  assert.deepEqual(assistantMode({...base,status:{available:false,qaOnly:true}}),{active:true,localOnly:false})
  assert.deepEqual(assistantMode({...base,status:null}),{active:true,localOnly:false})
  for(const locale of ['en','ru','kk']) assert.ok(assistantLabel(locale,'offlineLocalMode'))
})


test('local source UUID is frozen in the ordinary payload and never sent with legacy/provider mode',async()=>{
  const calls=[];const client=createChatClient(async(...args)=>{calls.push(args);return {data:{id}}})
  const body={question:'What is the final exam weight?',locale:'en',local_only:true,local_document_id:other}
  await client.sendMessage(id,body,{idempotencyKey:id})
  await client.sendMessage(id,body,{idempotencyKey:id})
  assert.deepEqual(calls[0],calls[1]);assert.deepEqual(calls[0][2].body,body)
  for(const input of [{...body,local_only:false},{...body,local_document_id:''},{...body,local_document_id:null},{...body,local_document_id:'unknown'}])
    await assert.rejects(client.sendMessage(id,input,{idempotencyKey:id}))
  assert.equal(calls.length,2)
})
