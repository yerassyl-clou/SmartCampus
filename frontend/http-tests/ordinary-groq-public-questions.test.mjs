import test from 'node:test'
import assert from 'node:assert/strict'
import { createChatClient } from '../src/features/chat/chatClient.js'
import { openWorkspaceTransport } from '../src/features/auth/verifiedWorkspace.js'

const course = '11111111-1111-4111-8111-111111111111'
const other = '22222222-2222-4222-8222-222222222222'
const q = {id:'withdraw-groq-consent',question:'How do I withdraw Groq consent?'}

test('verified transport only reads the exact public-question path, with no query or write', async t => {
  const calls = []
  const prev = globalThis.fetch
  t.after(() => {globalThis.fetch = prev})
  globalThis.fetch = async (url, init) => {
    calls.push([url,init.method])
    const body = url.endsWith('/session')
      ? {data:{verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'v2',
        notice_version:'v2',consent_state:'accepted'}}
      : {request_id:'verified',data:{locale:'en',questions:[q]}}
    return new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json'}})
  }
  const call = await openWorkspaceTransport({apiOrigin:''},{access_token:'test-local-only'})
  const client = createChatClient(call)
  assert.deepEqual(await client.ordinaryGroqQuestions(course),[q])
  assert.deepEqual(await client.ordinaryGroqQuestions(other),[q])
  const base = '/courses/'+course+'/chat/groq-questions'
  await assert.rejects(call('GET',base+'?question=unreviewed'),{code:'invalid-input'})
  await assert.rejects(call('POST',base),{code:'invalid-input'})
  assert.deepEqual(calls,[['/api/v2/session',undefined],['/api/v2'+base,'GET'],
    ['/api/v2/courses/'+other+'/chat/groq-questions','GET']])
})

test('an unrecognized, edited or repeated server prompt is never returned', async () => {
  for (const questions of [[{...q,question:'Arbitrary private text'}],[{id:'other',question:q.question}],[q,q]]) {
    const client = createChatClient(async()=>({data:{locale:'en',questions}}))
    await assert.rejects(client.ordinaryGroqQuestions(course),{code:'invalid-input'})
  }
})

test('public help installer sends only the edition and cannot run on default transport', async t => {
  const idempotencyKey='33333333-3333-4333-8333-333333333333'
  const proposed=[]
  const unit=createChatClient(async (...args)=>{
    proposed.push(args)
    return {data:{attachment_recorded:true}}
  })
  await unit.installOrdinaryGroqPublicHelp(course,{idempotencyKey})
  assert.deepEqual(proposed,[
    ['POST','/courses/'+course+'/chat/groq-public-help',{
      body:{edition:'smartcampus-public-groq-help-v1'},idempotencyKey,signal:undefined,
    }],
  ])
  const previous=globalThis.fetch
  const calls=[]
  t.after(()=>{globalThis.fetch=previous})
  globalThis.fetch=async (url,init)=>{
    calls.push([url,init.method])
    return new Response(JSON.stringify({data:{verified:true,allowed_mode:'workspace',role:'student',
      consent_state:'accepted',current_notice_version:'v2',notice_version:'v2'}}))
  }
  const transport=await openWorkspaceTransport({apiOrigin:''},{access_token:'test-local-only'})
  await assert.rejects(createChatClient(transport).installOrdinaryGroqPublicHelp(course,{idempotencyKey}),
    {code:'invalid-input'})
  await assert.rejects(transport('POST','/courses/'+course+'/chat/groq-public-help?course=other'),
    {code:'invalid-input'})
  assert.deepEqual(calls,[['/api/v2/session',undefined]])
})
