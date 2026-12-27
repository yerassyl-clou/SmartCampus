import test from 'node:test'
import assert from 'node:assert/strict'
import {gradeOperations,gradePathAllowed,gradesEnabled} from '../src/features/grades/gradeRoutes.js'
import {gradeSignature} from '../src/features/grades/gradeState.js'
import {workspaceClient} from '../src/features/courses/workspaceClient.js'
import {requireWorkspaceUuid as uuid} from '../src/features/auth/verifiedWorkspace.js'
const pattern='[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}'
const c='00000000-0000-4000-8000-000000000001',d='00000000-0000-4000-8000-000000000002',base='/courses/'+c+'/grades'
test('only exact grade resource and bounded read-only document lookup qualify',()=>{
  const query='/suggestions?document_id='+d+'&locale=kk'
  assert.equal(gradePathAllowed('GET',base,pattern),true);assert.equal(gradePathAllowed('PUT',base,pattern),true)
  assert.equal(gradePathAllowed('GET',base+query,pattern),true)
  for(const [method,path] of [['PUT',base+query],['POST',base],['DELETE',base],['GET',base+'?cursor=0'],['GET',base+query+'&extra=1'],
    ['GET',base+'/suggestions'],['GET',base+'/suggestions?document_id=abc&locale=kk'],['GET',base.replace(c,'..')],['GET','/admin/metrics'],
    ['GET','/assistant/status'],['GET','/courses'],['POST','/session/consent'],['GET',base+'/suggestions?document_id='+d+'&locale=fr']]){
    assert.equal(gradePathAllowed(method,path,pattern),false,path)
  }
})
test('feature absent by default; client bindings preserve course and session transport',async()=>{
  assert.equal(gradesEnabled,false)
  const existing=workspaceClient((m,p)=>[m,p]);assert.equal(existing.getGrades,undefined)
  assert.deepEqual(await existing.getCourse(c),['GET','/courses/'+c])
  const calls=[],client=gradeOperations({call:(...args)=>calls.push(args),uuid})
  client.getGrades(c);client.suggestGrades(c,d,'ru');client.saveGrades(c,9,null,{idempotencyKey:d})
  assert.deepEqual(calls.map(x=>x.slice(0,2)),[['GET',base],['GET',base+'/suggestions?document_id='+d+'&locale=ru'],['PUT',base]])
  assert.deepEqual(calls[2][2],{body:{expectedRevision:9,draft:null},signal:undefined,idempotencyKey:d})
  assert.throws(()=>client.getGrades('../grades'));assert.throws(()=>client.suggestGrades(c,d,'foo'))
})

test('equivalent API decimals, nullable defaults and trimmed labels produce no false dirty writes',()=>{
  const saved={label:'Group',score:'0',weight:'30.00',bonus:null,items:[]}
  assert.equal(gradeSignature(saved),gradeSignature({score:0,weight:30,label:' Group '}))
  assert.notEqual(gradeSignature(saved),gradeSignature({...saved,score:null}))
  assert.notEqual(gradeSignature(saved),gradeSignature({...saved,label:'Another group'}))
})
