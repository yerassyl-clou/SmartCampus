import {test} from 'node:test'
import assert from 'node:assert/strict'
import {statusFor,syllabusChoice,localChoice} from '../src/features/chat/chatV3State.js'

const one={id:'doc-1',version:2,status:'ready'}, two={id:'doc-2',version:1,status:'ready'}
const old={id:'doc-1',version:1,status:'ready'}, loading={id:'doc-3',version:1,status:'processing'}
const readyStatus={status:{available:true,used:3,limit:15,consent:{current:true}},checking:false,
  localOnly:false,active:true,docs:{items:[one]},selectedDoc:one,write:{}}
const summary=(diff={},state={})=>statusFor({...readyStatus,...diff},{readyCount:1,...state})

test('a single verified Ready document is the default; ambiguous and stale selections are never implicitly chosen',()=>{
  assert.equal(syllabusChoice([one,loading],{}),one.id)
  assert.equal(syllabusChoice([one,two],{}),'')
  assert.equal(syllabusChoice([one,two],{selected:old.id,selectedVersion:old.version}),'')
  assert.equal(syllabusChoice([one,two],{selected:one.id,selectedVersion:one.version}),one.id)
  assert.equal(syllabusChoice([],{}),'')
  assert.equal(localChoice([one],undefined),one.id)
  assert.equal(localChoice([one,two],old),'')
  assert.equal(localChoice([one,two],undefined,two),two.id)
  assert.equal(localChoice([one,two],null,two),'')
})

test('pending document ID wins even when it disappeared or a different single source is Ready',()=>{
  assert.equal(syllabusChoice([two],{selected:two.id,selectedVersion:two.version},one.id),one.id)
  assert.equal(syllabusChoice([],{selected:two.id,selectedVersion:two.version},one.id),one.id)
})

test('local, unknown, consent, processing, quota and pending do not masquerade as external AI availability',()=>{
  assert.equal(summary(),'active')
  assert.equal(summary({status:null}),'unknown')
  assert.equal(summary({status:null,checking:true}),'checking')
  assert.equal(summary({localOnly:true,active:false,status:{available:false,used:0,limit:15,consent:{current:false}}}),'local')
  assert.equal(summary({status:{...readyStatus.status,consent:{current:false}}}),'consent')
  assert.equal(summary({status:{...readyStatus.status,used:15}}),'quota')
  assert.equal(summary({docs:{items:[loading]},selectedDoc:null}),'needReady')
  assert.equal(summary({docs:{error:true}}),'fileError')
  assert.equal(summary({docs:{items:[one,two]},selectedDoc:null}),'choose')
  assert.equal(summary({active:false}),'ordinary')
  assert.equal(summary({}, {pending:{key:'previous'}}),'retry')
  assert.equal(summary({}, {sending:true}),'wait')
})

test('mismatched course and assistant versions do not certify source, quota or AI; a pending source is pinned, not replaced',()=>{
  const current=[one], eligible=row=>row?.status==='ready' && current.some(doc=>doc.id===row.id && doc.version===row.version)
  assert.equal(syllabusChoice([old],{selected:old.id,selectedVersion:old.version},undefined,eligible),'')
  assert.equal(syllabusChoice([old,two],{},undefined,eligible),'')
  assert.equal(syllabusChoice([old,one],{},undefined,eligible),one.id)
  assert.equal(syllabusChoice([old,two],{},old.id,eligible),old.id)
  assert.equal(summary({selectedDoc:old,eligible,readySyllabuses:[],staleInventory:true}),'changed')
  assert.equal(summary({selectedDoc:old,eligible,readySyllabuses:[two],staleInventory:true}),'changed')
})
