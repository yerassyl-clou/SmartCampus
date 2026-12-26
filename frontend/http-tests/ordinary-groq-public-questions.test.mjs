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

test('public help installer sends only the edition through the exact authenticated path', async t => {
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
    const data=url.endsWith('/session')
      ? {verified:true,allowed_mode:'workspace',role:'student',consent_state:'accepted',
         current_notice_version:'v2',notice_version:'v2'}
      : {attachment_recorded:true}
    return new Response(JSON.stringify({data,request_id:'synthetic'}))
  }
  const transport=await openWorkspaceTransport({apiOrigin:''},{access_token:'test-local-only'})
  await createChatClient(transport).installOrdinaryGroqPublicHelp(course,{idempotencyKey})
  await assert.rejects(transport('POST','/courses/'+course+'/chat/groq-public-help?course=other'),
    {code:'invalid-input'})
  assert.deepEqual(calls,[['/api/v2/session',undefined],['/api/v2/courses/'+course+'/chat/groq-public-help','POST']])
})


const professionalNotice={
  configured:true,available:false,accepted:false,withdrawable:false,link_available:true,
  recipient:'groq-professional-inference-public-help-v2',
  notice_version:'ordinary-groq-professional-public-help-v2',
  notice_sha256:'3716afb2800d6b38e539031e0eb7864cd691de26b3a593f4714e0677c4d13301',
  disclosure:{en:'Synthetic fixture disclosure',ru:'Fixture',kk:'Fixture'},
}

test('professional link is separately server-authorized before positive consent',async()=>{
  const client=createChatClient(async()=>({data:professionalNotice}))
  assert.deepEqual(await client.ordinaryGroqPrivacy(),professionalNotice)
  const closed=createChatClient(async()=>({data:{...professionalNotice,link_available:false}}))
  assert.deepEqual(await closed.ordinaryGroqPrivacy(),{configured:false})
})

test('old recipient cannot expose the new link or positive consumer offer; withdrawal remains',async()=>{
  const legacy={...professionalNotice,recipient:'groq-personal-inference-short-v1',
    notice_version:'ordinary-groq-nonpersonal-v1',notice_sha256:'6'.repeat(64),link_available:false,
    available:true,accepted:true,withdrawable:true}
  const c=createChatClient(async()=>({data:legacy}))
  const r=await c.ordinaryGroqPrivacy()
  assert.equal(r.available,false)
  assert.equal(r.accepted,false)
  assert.equal(r.withdrawable,true)
  for (const value of [
    {...legacy,link_available:true},
    {...professionalNotice,notice_version:'ordinary-groq-nonpersonal-v1'},
    {...professionalNotice,notice_sha256:'6'.repeat(64)},
  ]) {
    await assert.rejects(createChatClient(async()=>({data:value})).ordinaryGroqPrivacy(),{code:'invalid-input'})
  }
})

test('R3 temporary local excerpt has no saved id/provider and cannot enter history',async()=>{
  const temporary={status:'ordinary_groq_provisional_excerpt',locale:'en',saved:false,delivery_unconfirmed:true,
    text:'Temporary local excerpt. This is not a saved answer.',
    citations:[{document_id:course,chunk_id:other,page_or_section:'paragraph:1',
      quote:'To withdraw Groq consent, open Groq privacy in ordinary course chat and choose Withdraw Groq consent.'}]}
  const key='33333333-3333-4333-8333-333333333333'
  const seen=[]
  const client=createChatClient(async (...args)=>{seen.push(args); return {data:temporary}})
  assert.deepEqual(await client.ordinaryGroqLocalExcerpt(other,{idempotencyKey:key}),temporary)
  assert.deepEqual(seen,[['GET','/threads/'+other+'/chat/groq-local-excerpt',{idempotencyKey:key,signal:undefined}]])
  assert.deepEqual((await client.sendMessage(other,{question:q.question,locale:'en'},{idempotencyKey:key})).data,temporary)
  await assert.rejects(client.sendMessage(other,{question:'private text',locale:'en'},{idempotencyKey:key}),{code:'invalid-input'})
  await assert.rejects(client.sendMessage(other,{question:q.question,locale:'en',local_only:true},{idempotencyKey:key}),{code:'invalid-input'})
  for (const value of [{...temporary,id:key},{...temporary,provider:'groq'},{...temporary,saved:true},
    {...temporary,citations:[{...temporary.citations[0],quote:'private'}]}]) {
    await assert.rejects(createChatClient(async()=>({data:value})).ordinaryGroqLocalExcerpt(other,{idempotencyKey:key}),{code:'invalid-input'})
  }
})


test('Groq ordered consent carries only the exact current revision and separate withdrawal',async()=>{
  const seen=[]
  const key='33333333-3333-4333-8333-333333333333'
  const c=createChatClient(async (...args)=>{seen.push(args);return {data:{updated:true}}})
  await c.ordinaryGroqConsent({accepted:true,notice_version:professionalNotice.notice_version,
    notice_sha256:professionalNotice.notice_sha256,expected_revision:3},{idempotencyKey:key})
  await c.ordinaryGroqConsent({accepted:false,notice_version:professionalNotice.notice_version,
    notice_sha256:professionalNotice.notice_sha256,expected_revision:4},{idempotencyKey:key})
  assert.deepEqual(seen[0][2].body,{accepted:true,notice_version:professionalNotice.notice_version,
    notice_sha256:professionalNotice.notice_sha256,expected_revision:3})
  assert.deepEqual(seen[1][2].body,{accepted:false,expected_revision:4})
  await assert.rejects(c.ordinaryGroqConsent({accepted:false,expected_revision:-1},{idempotencyKey:key}),{code:'invalid-input'})
  assert.equal(seen.length,2)
})
