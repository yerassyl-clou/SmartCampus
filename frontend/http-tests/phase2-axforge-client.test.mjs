import test from 'node:test'
import assert from 'node:assert/strict'
import {axForgeCanaryPath,createAxForgeCanarySource} from '../src/features/qa/axForgeCanaryClient.js'
import {readFile} from 'node:fs/promises'
import {openWorkspaceSession as closedSession} from '../src/features/auth/verifiedWorkspace.js'

async function previewTransport() {
  // Node has no Vite env. Bind only the build-time gate in a data module;
  // the actual request, role and allowlist implementation is unchanged.
  const url=new URL('../src/features/auth/verifiedWorkspace.js',import.meta.url)
  const original=await readFile(url,'utf8')
  const source=original.replace(
    /import \{ phase2AxForgePreview, phase2GroqPreview \} from '[^']+'/,
    'const phase2AxForgePreview=true; const phase2GroqPreview=false',
  ).replace(/from '([.][^']+)'/g,(_,relative)=>'from '+JSON.stringify(new URL(relative,url).href))
  assert.notEqual(source,original)
  return (await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'))).openWorkspaceSession
}

const fixtureId='22222222-2222-4222-8222-222222222222'
const verified={verified:true,allowed_mode:'workspace',role:'admin',consent_state:'accepted',
  current_notice_version:'test',notice_version:'test'}
const result={status:'accepted',model:'qwen3.8-27b-nvfp4',wire_model:'qwen3.8-27b',billed_input:80,billed_output:22,
  latency_ms:355,grounded_exact_quote:true}

test('real verified transport uses just the code-owned AxForge endpoint and synthetic literal',async t=>{
  const calls=[]
  t.mock.method(globalThis,'fetch',async(url,options)=>{
    calls.push({url,method:options.method,authorization:options.headers.Authorization,body:options.body,op:options.headers['Idempotency-Key']})
    const data=url.endsWith('/session')?verified : options.method==='GET'?{status:'reviewed'}:result
    return new Response(JSON.stringify({request_id:'mock',data}),{status:200})
  })
  const openWorkspaceSession=await previewTransport()
  const session=await openWorkspaceSession({apiOrigin:''},{access_token:'synthetic-test-token'})
  assert.equal(session.role,'admin')
  const source=createAxForgeCanarySource(session.call)
  await source.review()
  assert.deepEqual(await source.run(fixtureId),result)
  await assert.rejects(session.call('GET',axForgeCanaryPath+'?override=1'))
  await assert.rejects(session.call('POST',axForgeCanaryPath+'?actor=spoof',{idempotencyKey:fixtureId}))
  await assert.rejects(session.call('PUT',axForgeCanaryPath,{idempotencyKey:fixtureId}))
  await assert.rejects(session.call('GET',axForgeCanaryPath+'/other'))
  await assert.rejects(source.run('aaaaaaaa-AAAA-aaaa-aaaa-aaaaaaaaaaaa'))
  assert.deepEqual(calls.map(({url,method,body,op})=>[url,method,body,op]),[
    ['/api/v2/session',undefined,undefined,undefined],
    ['/api/v2'+axForgeCanaryPath,'GET',undefined,undefined],
    ['/api/v2'+axForgeCanaryPath,'POST','{"confirmation":"synthetic-only"}',fixtureId],
  ])
  assert.ok(calls.every(c=>c.authorization==='Bearer synthetic-test-token'))
})

test('unlisted registered actor may only check the server ACL; off-build still cannot reach the path',async t=>{
  const calls=[]
  t.mock.method(globalThis,'fetch',async(url,options)=>{
    calls.push([url,options.method])
    const session=url.endsWith('/session')
    return new Response(JSON.stringify(session ? {request_id:'mock',data:{...verified,role:'student'}} :
      {request_id:'scope',error:{code:'phase2_axforge_disabled'}}),{status:session?200:404})
  })
  const open=await previewTransport()
  const student=await open({apiOrigin:''},{access_token:'student-fixture'})
  await assert.rejects(createAxForgeCanarySource(student.call).review(),{code:'phase2_axforge_disabled'})
  const closed=await closedSession({apiOrigin:''},{access_token:'closed-fixture'})
  await assert.rejects(closed.call('GET',axForgeCanaryPath))
  assert.deepEqual(calls,[['/api/v2/session',undefined],['/api/v2'+axForgeCanaryPath,'GET'],['/api/v2/session',undefined]])
})

test('mismatched provider identity, unknown meters and returned content do not render',async()=>{
  for (const data of [
    {...result,model:'qwen3.8-27b'}, {...result,wire_model:'qwen3.8-27b-future'},
    {...result,answer:'external content'}, {...result,billed_input:1201},
    {...result,status:'uncertain',grounded_exact_quote:false},
  ]) await assert.rejects(createAxForgeCanarySource(async()=>({data})).run(fixtureId))
  assert.equal((await createAxForgeCanarySource(async()=>({data:{status:'send_pending'}})).run(fixtureId)).status,'send_pending')
})
