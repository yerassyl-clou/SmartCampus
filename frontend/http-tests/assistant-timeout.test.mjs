import assert from 'node:assert/strict'
import test from 'node:test'
import {openWorkspaceSession} from '../src/features/auth/verifiedWorkspace.js'

const id = '22222222-2222-4222-8222-222222222222'
const path = '/threads/'+id+'/assistant/messages'
const verified = {verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',
  current_notice_version:'test',notice_version:'test'}

test('70s is reserved only for the actual canonical full Assistant POST',async t=>{
  let origin='https://smartcampus.live'
  const old = Object.getOwnPropertyDescriptor(globalThis,'location')
  Object.defineProperty(globalThis,'location',{configurable:true,get:()=>({origin})})
  t.after(()=>{
    if(old) Object.defineProperty(globalThis,'location',old)
    else delete globalThis.location
  })
  const budgets=[]
  const calls=[]
  t.mock.method(AbortSignal,'timeout',ms=>{budgets.push(ms);return new AbortController().signal})
  t.mock.method(globalThis,'fetch',async (url, options)=>{
    calls.push([url,options.method])
    return new Response(JSON.stringify({request_id:'fixture',data:url.endsWith('/session')?verified:{}}))
  })
  const session=await openWorkspaceSession({apiOrigin:''},{access_token:'synthetic-test-token'})
  for(const [host,method,p,expected] of [
    ['https://smartcampus.live','POST',path,70000],
    ['https://smartcampus.live','POST','/threads/'+id+'/assistant/local-answer',15000],
    ['https://smartcampus.live','GET','/threads/'+id+'/assistant/local-answer',15000],
    ['https://smartcampus.live','POST','/threads/'+id+'/assistant/local-excerpt',15000],
    ['https://smartcampus.live','POST','/threads/'+id+'/messages',35000],
    ['https://smartcampus.live','POST','/documents/'+id+'/finalize',35000],
    ['https://smartcampus.live','GET','/assistant/status',15000],
    ['https://preview.example','POST',path,35000],
  ]){
    origin=host
    await session.call(method,p,{idempotencyKey:id})
    assert.equal(budgets.at(-1),expected)
  }
  const seen=calls.length
  await assert.rejects(session.call('POST',path+'?extra=1',{idempotencyKey:id}),{code:'invalid-input'})
  await assert.rejects(session.call('POST','/threads/'+id+'/assistant/local-answer?extra=1',{idempotencyKey:id}),{code:'invalid-input'})
  await assert.rejects(session.call('GET','/threads/'+id+'/assistant/local-answer?extra=1',{idempotencyKey:id}),{code:'invalid-input'})
  await assert.rejects(session.call('POST','/threads/'+id+'/assistant/local-excerpt?extra=1',{idempotencyKey:id}),{code:'invalid-input'})
  await assert.rejects(session.call('GET','/threads/'+id+'/assistant/local-excerpt',{idempotencyKey:id}),{code:'invalid-input'})
  assert.equal(calls.length,seen)
})
