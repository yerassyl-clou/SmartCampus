import test from 'node:test'
import assert from 'node:assert/strict'
import {partialCoverage,validPartialQuestion,partialSearchBody,partialCitationBody,partialSearchResult,partialCitationResult} from '../src/features/documents/partialOcrContract.js'
import {workspaceClient} from '../src/features/courses/workspaceClient.js'
import {openWorkspaceSession} from '../src/features/auth/verifiedWorkspace.js'

const course='11111111-1111-4111-8111-111111111111',doc='22222222-2222-4222-8222-222222222222',other='33333333-3333-4333-8333-333333333333'
const receipt='a'.repeat(64),hash='b'.repeat(64),scope={id:doc,receipt,page_count:3,missing_pages:[2]}
const question=' What is the course objective? ',locale='ru',quote='Course objective: Learn to make maps of 😀 estuaries.'
const proof={chunk_index:0,locator:'page:1,row:1',page:1,quote_start:2,quote_end:54,quote,quote_sha256:hash}
const metadata={...scope,locale,status:'partial_excerpt',mode:'local_only',source_kind:'partial_pdf_ocr',complete:false,saved:false}
const valid={...metadata,citations:[proof]}
const search='/courses/'+course+'/documents/'+doc+'/partial-search',cite='/courses/'+course+'/documents/'+doc+'/partial-citation'
const uuid=/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i

test('optional lowercase receipt preserves legacy coverage and rejects malformed capability',()=>{
 assert.deepEqual(partialCoverage(scope),{page_count:3,missing_pages:[2],receipt})
 for(const r of [undefined,null,'A'.repeat(64),'a'.repeat(63),42])assert.deepEqual(partialCoverage({...scope,receipt:r}),{page_count:3,missing_pages:[2]})
 for(const value of [{page_count:3,missing_pages:[2,2]},{page_count:3,missing_pages:[3,1]},{page_count:3,missing_pages:[]},{page_count:3,missing_pages:[1,2,3]},{page_count:501,missing_pages:[2]},{page_count:3,missing_pages:['2']}])assert.throws(()=>partialCoverage(value))
})
test('Unicode character bound and exact submitted question/locale',()=>{
 assert.equal(validPartialQuestion('😀'.repeat(180)),true)
 for(const q of ['','   ','😀'.repeat(181),'\ud800',null])assert.equal(validPartialQuestion(q),false)
 assert.deepEqual(partialSearchBody({receipt,question,locale,history:['ignored']}),{receipt,question,locale})
 assert.throws(()=>partialSearchBody({receipt,question,locale:'de'}))
 assert.throws(()=>partialCitationBody({receipt,question,locale,chunk_index:500,quote_start:2,quote_end:54,quote_sha256:hash}))
 assert.throws(()=>partialCitationBody({receipt,question,locale,chunk_index:0,quote_start:54,quote_end:54,quote_sha256:hash}))
})
test('actual Python-codepoint proof stays opaque; no hash or offset reconstruction',()=>{
 assert.equal(quote.length,53);assert.equal([...quote].length,52)
 assert.deepEqual(partialSearchResult(valid,scope,locale),{status:'partial_excerpt',citations:[proof]})
 assert.deepEqual(partialCitationBody({receipt,question,locale,...proof}),{receipt,question,locale,chunk_index:0,quote_start:2,quote_end:54,quote_sha256:hash})
 assert.deepEqual(partialCitationResult({...metadata,citation:proof,excerpt:quote},scope,locale,proof),proof)
 for(const status of ['no_matching_excerpt','search_limited'])assert.deepEqual(partialSearchResult({...metadata,status,citations:[]},scope,locale),{status,citations:[]})
})
for(const [name,mutate] of [
 ['foreign document',x=>({...x,id:other})],['wrong receipt',x=>({...x,receipt:'c'.repeat(64)})],
 ['wrong locale',x=>({...x,locale:'en'})],['changed coverage',x=>({...x,missing_pages:[1]})],
 ['ordinary mode',x=>({...x,mode:'external'})],['ordinary source kind',x=>({...x,source_kind:'document'})],
 ['complete claim',x=>({...x,complete:true})],['durable history claim',x=>({...x,saved:true})],
 ['unknown extra field',x=>({...x,message_id:other})],['unknown status',x=>({...x,status:'answer'})],
 ['partial with zero citations',x=>({...x,citations:[]})],['no-match with citations',x=>({...x,status:'no_matching_excerpt'})],
 ['too many',x=>({...x,citations:[proof,proof,proof,proof]})],['duplicate quote/proof',x=>({...x,citations:[proof,proof]})],
 ['missing page',x=>({...x,citations:[{...proof,page:2,locator:'page:2'}]})],
 ['noncanonical locator',x=>({...x,citations:[{...proof,locator:'page:01'}]})],
 ['page mismatch',x=>({...x,citations:[{...proof,page:3}]})],
 ['bad digest',x=>({...x,citations:[{...proof,quote_sha256:'B'.repeat(64)}]})],
 ['chunk out of range',x=>({...x,citations:[{...proof,chunk_index:500}]})],
 ['offset string',x=>({...x,citations:[{...proof,quote_start:'2'}]})],
 ['UTF16-shifted quote length',x=>({...x,citations:[{...proof,quote_end:55}]})],
 ['ordinary chunk_id added',x=>({...x,citations:[{...proof,chunk_id:other}]})],
 ['multiline quote',x=>({...x,citations:[{...proof,quote:'\n'+quote,quote_end:55}]})],
 ...['\u202e','\u2066','\u200b','\ufeff'].map(mark=>['forbidden bidi/format mark '+mark.codePointAt(0).toString(16),x=>({...x,citations:[{...proof,quote:mark+quote,quote_end:55}]})]),
 ['overlapping same chunk',x=>({...x,citations:[proof,{...proof,quote:'ABC',quote_start:3,quote_end:6,quote_sha256:'c'.repeat(64)}]})],
 ['out-of-order chunk',x=>({...x,citations:[{...proof,chunk_index:2}, {...proof,chunk_index:1,quote:'ABC',quote_start:2,quote_end:5,quote_sha256:'c'.repeat(64)}]})],
 ['different locator in same chunk',x=>({...x,citations:[proof,{...proof,locator:'page:1,row:2',quote:'ABC',quote_start:60,quote_end:63,quote_sha256:'c'.repeat(64)}]})],
])test('reject malformed response: '+name,()=>assert.throws(()=>partialSearchResult(mutate(valid),scope,locale)))

test('citation response must match original complete proof and literal excerpt',()=>{
 const base={...metadata,citation:proof,excerpt:quote}
 for(const value of [{...base,excerpt:'other'},{...base,citation:{...proof,quote_start:3,quote_end:55}},{...base,citation:{...proof,quote_sha256:'c'.repeat(64)}},{...base,locale:'kk'},{...base,citations:[proof]}])assert.throws(()=>partialCitationResult(value,scope,locale,proof))
})

test('actual verified transport admits only two precise partial POST paths; per-read transient UUIDs, no extra data',async t=>{
 const requests=[]
 t.mock.method(globalThis,'fetch',async(url,opts)=>{
   requests.push({url,method:opts.method,body:opts.body?JSON.parse(opts.body):undefined,key:opts.headers['Idempotency-Key']})
   const data=url.endsWith('/session')?{verified:true,allowed_mode:'workspace',role:'student',current_notice_version:'base-v1',notice_version:'base-v1',consent_state:'accepted'}:
     url.endsWith('/partial-search')?valid:{...metadata,citation:proof,excerpt:quote}
   return new Response(JSON.stringify({data,request_id:'local-test'}),{status:200})
 })
 const session=await openWorkspaceSession({apiOrigin:''},{access_token:'synthetic-not-real'})
 const client=workspaceClient(session.call)
 const input={receipt,question,locale}
 await client.searchPartialDocument(course,doc,input)
 await client.openPartialCitation(course,doc,{...input,...proof})
 await client.searchPartialDocument(course,doc,input)
 assert.deepEqual(requests.slice(1).map(x=>x.url),['/api/v2'+search,'/api/v2'+cite,'/api/v2'+search])
 assert.deepEqual(requests[1].body,input)
 assert.deepEqual(requests[2].body,{...input,chunk_index:0,quote_start:2,quote_end:54,quote_sha256:hash})
 assert.ok(requests.slice(1).every(x=>x.method==='POST'&&uuid.test(x.key)));assert.equal(new Set(requests.slice(1).map(x=>x.key)).size,3)
 const before=requests.length
 for(const [method,path] of [['GET',search],['DELETE',cite],['POST',search+'?'],['POST',cite+'?foo=1'],['POST',search+'/'],['POST',cite+'/extra'],['POST',search.replace(course,'invalid')],['POST',search.replace('/partial-search','/partial-source')]])
   await assert.rejects(session.call(method,path,{idempotencyKey:other,body:input}),error=>error.code==='invalid-input')
 await assert.rejects(client.searchPartialDocument(course,doc,{...input,receipt:'BAD'}))
 await assert.rejects(client.searchPartialDocument(course,doc,{...input,question:'😀'.repeat(181)}))
 await assert.rejects(client.openPartialCitation(course,doc,{...input,...proof,quote_end:1201}))
 assert.equal(requests.length,before)
})
