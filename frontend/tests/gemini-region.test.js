import test from 'node:test'
import assert from 'node:assert/strict'
import {createHmac} from 'node:crypto'
import {regionProof} from '../api/gemini-region.js'
const env={VERCEL:'1',VERCEL_ENV:'production',VERCEL_TARGET_ENV:'production',
  SMARTCAMPUS_GEMINI_REGION_ISSUER_GATE:'verified-direct-edge-v1',
  SMARTCAMPUS_GEMINI_REGION_SIGNING_KEY:'5'.repeat(64),
  VERCEL_DEPLOYMENT_ID:'dpl_frontendfixture123',VERCEL_GIT_COMMIT_SHA:'a'.repeat(40),
  WORKSPACE_API_ORIGIN:'https://smartcampus-backend-abcdefghi-yerassyl-clous-projects.vercel.app'}
const body={thread:'11111111-1111-4111-8111-111111111111',parent:'22222222-2222-4222-8222-222222222222'}
const headers=['Host','smartcampus.live','Origin','https://smartcampus.live','Content-Type','application/json',
  'x-vercel-ip-country','KZ','x-vercel-forwarded-for','203.0.113.5','x-real-ip','203.0.113.5','Authorization','Bearer AAA.BBB.CCC']
const req=()=>({method:'POST',rawHeaders:[...headers],body:{...body}})
test('signed direct region proof is bearer-bound and does not expose bearer/IP',()=>{
  const token=regionProof(req(),env,1798110000)
  assert.ok(token)
  const [raw,sig]=token.split('.'),claims=JSON.parse(Buffer.from(raw,'base64url').toString('ascii'))
  assert.equal(sig,createHmac('sha256',Buffer.from(env.SMARTCAMPUS_GEMINI_REGION_SIGNING_KEY,'hex')).update(raw,'ascii').digest('base64url'))
  assert.equal(claims.country,'KZ'); assert.equal(claims.parent,body.parent)
  assert.equal(claims.exp-claims.iat,90); assert.equal(claims.frontend,env.VERCEL_DEPLOYMENT_ID)
  assert.equal(claims.bearer_sha.length,64);assert.ok(!JSON.stringify(claims).includes('AAA.BBB.CCC'))
  assert.ok(!JSON.stringify(claims).includes('203.0.113.5'))
})
test('Preview/off/wrong origin/KZ spoof duplicate and malformed fail closed',()=>{
  for (const e of [{VERCEL_ENV:'preview'},{VERCEL_TARGET_ENV:'preview'},{SMARTCAMPUS_GEMINI_REGION_ISSUER_GATE:''},
    {SMARTCAMPUS_GEMINI_REGION_SIGNING_KEY:'0'.repeat(64)},{WORKSPACE_API_ORIGIN:'https://evil.example'}])
    assert.equal(regionProof(req(),{...env,...e},1798110000),null)
  for (const [name,bad] of [['Host','evil.example'],['Origin','https://evil.example'],['x-vercel-ip-country','US'],
    ['x-real-ip','10.0.0.1'],['Authorization','Bearer junk']]) {
    const r=req();r.rawHeaders[r.rawHeaders.indexOf(name)+1]=bad
    assert.equal(regionProof(r,env,1798110000),null)
  }
  const dup=req();dup.rawHeaders.push('x-vercel-ip-country','KZ');assert.equal(regionProof(dup,env,1798110000),null)
  const forged=req();forged.body.country='KZ';assert.equal(regionProof(forged,env,1798110000),null)
})
