import assert from 'node:assert/strict'
import { test } from 'node:test'
import { openWorkspaceSession } from '../src/features/auth/verifiedWorkspace.js'
import { createWorkspaceClient } from '../src/features/courses/workspaceClient.js'

test('document controls send bounded metadata and preserve source and candidate receipts', async t => {
  const id = crypto.randomUUID()
  const options = { idempotencyKey: crypto.randomUUID() }
  const source = { document_id: id, chunk_id: crypto.randomUUID(), page_or_section: 'section 3', quote: 'November 30.' }
  const receipt = data => ({ data, request_id: crypto.randomUUID() })
  const calls = []
  t.mock.method(globalThis, 'fetch', async (target, init) => {
    const path = new URL(target).pathname.replace('/api/v2', '')
    if (path === '/session') return Response.json(receipt({ verified: true, role: 'student', allowed_mode: 'workspace' }))
    if (path.endsWith('/source')) assert.equal(new URL(target).searchParams.get('chunk_id'), source.chunk_id)
    const body = init.body === undefined ? null : JSON.parse(init.body)
    const key = new Headers(init.headers).get('Idempotency-Key')
    assert.equal(key, init.method === 'GET' ? null : options.idempotencyKey)
    calls.push([init.method, path, body])
    return Response.json(receipt(path.endsWith('/source') ? source : null))
  })
  const client = await createWorkspaceClient({ apiOrigin: 'https://api.example.test' }, { access_token: 'synthetic' })
  await client.listDocuments(id)
  await client.reserveUpload(id, new File(['%PDF'], 'brief.pdf'), options)
  await client.finalizeDocument(id, 1, options)
  await client.retryDocument(id, 2, options)
  await client.declareSyllabus(id, options)
  await client.deleteDocument(id, options)
  assert.deepEqual((await client.getDocumentSource(id, { chunkId:source.chunk_id })).data, source)
  await client.listCandidates(id)
  await client.confirmCandidate(id, options)
  await client.rejectCandidate(id, options)
  const course = '/courses/' + id
  const doc = '/documents/' + id
  const candidate = '/candidates/' + id
  assert.deepEqual(calls, [
    ['GET', course + '/documents', null],
    ['POST', course + '/uploads', { name: 'brief.pdf', mime: 'application/pdf', bytes: 4, syllabus: false }],
    ['POST', doc + '/finalize', { version: 1 }],
    ['POST', doc + '/retry', { version: 2 }],
    ['PATCH', doc + '/syllabus', { syllabus: true }],
    ['DELETE', doc, null], ['GET', doc + '/source', null],
    ['GET', course + '/candidates', null],
    ['POST', candidate + '/confirm', {}], ['POST', candidate + '/reject', {}],
  ])
  const invalid = { code: 'invalid-input' }
  await assert.rejects(client.reserveUpload(id, { name: 'big.pdf', size: 10_000_001 }, options), invalid)
  await assert.rejects(client.reserveUpload(id, new File(['x'], 'file.txt'), options), invalid)
  await assert.rejects(client.reserveUpload(id, new File(['x'], 'file.pdf', { type: 'text/plain' }), options), invalid)
  await assert.rejects(client.finalizeDocument(id, null, options), invalid)
  await assert.rejects(client.getDocumentSource(id, {chunkId:'../other'}), invalid)
  await assert.rejects(client.reserveUpload(id, new File(['x'], 'brief.pdf'), {...options, syllabus:'yes'}), invalid)
  assert.equal(calls.length, 10)
})

test('requires a usable document reservation before opening storage', async () => {
  const { createReservedUpload } = await import('../src/features/documents/reservedUpload.js')
  assert.throws(() => createReservedUpload({ reservation: { document_id: 'invalid', version: 1 } }), /Invalid document reservation/)
})


test('syllabus declaration transport permits only exact UUID PATCH without query', async t => {
  const id=crypto.randomUUID(), key=crypto.randomUUID(), calls=[]
  t.mock.method(globalThis,'fetch',async (target,init)=>{
    const path=new URL(target).pathname.replace('/api/v2','')
    if (path==='/session') return Response.json({request_id:'test-session',data:{verified:true,role:'student',allowed_mode:'workspace'}})
    calls.push({path,method:init.method,query:new URL(target).search})
    return Response.json({request_id:'test-declaration',data:{}})
  })
  const {call}=await openWorkspaceSession({apiOrigin:'https://api.example.test'},{access_token:'synthetic'})
  const exact='/documents/'+id+'/syllabus'
  await call('PATCH',exact,{body:{syllabus:true},idempotencyKey:key})
  for (const [method,path] of [['GET',exact],['POST',exact],['DELETE',exact],
    ['PATCH',exact+'?syllabus=false'],['PATCH',exact+'?'],['PATCH',exact+'/'],
    ['PATCH','/documents/../syllabus'],['PATCH','/documents/not-a-uuid/syllabus']]) {
    await assert.rejects(call(method,path,{body:{syllabus:true},idempotencyKey:key}),{code:'invalid-input'})
  }
  assert.deepEqual(calls,[{path:exact,method:'PATCH',query:''}])
})

test('partial OCR uses its own owner-authenticated read route and bounded cursor', async t => {
  const id = crypto.randomUUID(), paths=[]
  t.mock.method(globalThis,'fetch',async (target,init)=>{
    const url=new URL(target)
    if(url.pathname.endsWith('/session')) return Response.json({request_id:'s',data:{
      verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'v1',
      notice_version:'v1',consent_state:'accepted',
    }})
    paths.push({path:url.pathname,query:url.search,method:init.method})
    return Response.json({request_id:'p',data:{id,items:[],next_offset:null}})
  })
  const client=await createWorkspaceClient({apiOrigin:'https://example.test'},{access_token:'fixture'})
  await assert.rejects(()=>client.getPartialDocumentSource(id,{offset:500}))
  await assert.rejects(()=>client.getPartialDocumentSource(id,{offset:'12'}))
  await client.getPartialDocumentSource(id,{offset:12})
  assert.deepEqual(paths,[{path:'/api/v2/documents/'+id+'/partial-source',query:'?offset=12',method:'GET'}])
})
