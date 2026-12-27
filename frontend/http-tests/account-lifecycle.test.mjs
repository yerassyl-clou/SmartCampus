import { test } from 'node:test'
import assert from 'node:assert/strict'
import { webcrypto } from 'node:crypto'
import {
  beginDeleteReauth,cancelDeleteReview,clearDeleteAttempt,finishDeleteReauth,
  logoutPending,logoutStorageKey,markDeleteAttempt,readDeleteAttempt,readDeleteReview,
  sameSessionScope,sessionScope,setLogoutPending,
} from '../src/features/auth/accountLifecycle.js'
import { readCallback,rememberSignIn } from '../src/features/auth/oauth.js'
import { authState } from '../src/features/auth/config.js'
import { openWorkspaceSession } from '../src/features/auth/verifiedWorkspace.js'
import { dictionaries } from '../src/i18n/locale.js'

globalThis.crypto ??= webcrypto
function storage() {
  const values={}
  return Object.defineProperties(values,{
    getItem:{value:key=>Object.hasOwn(values,key)?values[key]:null},
    setItem:{value:(key,value)=>{values[key]=String(value)}},
    removeItem:{value:key=>{delete values[key]}},
    clear:{value:()=>{for(const key of Object.keys(values)) delete values[key]}},
  })
}
const user='11111111-1111-4111-8111-111111111111'
const other='22222222-2222-4222-8222-222222222222'
function fixture(who=user,id='s1',mark='old') {
  const encode=value=>Buffer.from(JSON.stringify(value)).toString('base64url')
  return {access_token:encode({alg:'HS256'})+'.'+encode({sub:who,session_id:id,mark})+'.fixture',
    refresh_token:'fixture-refresh-'+mark,token_type:'bearer',expires_in:3600,
    expires_at:Math.floor(Date.now()/1000)+3600,user:{id:who,aud:'authenticated'}}
}

test('account reauth binding: same owner, new verified session, short deadline, no raw owner or token in storage',async()=>{
  globalThis.sessionStorage=storage()
  const old=sessionScope(fixture()), fresh=sessionScope(fixture(user,'s2','fresh'))
  const binding=await beginDeleteReauth(old)
  assert.equal(binding.owner.length,64)
  assert.ok(!JSON.stringify(binding).includes(user))
  assert.equal(await finishDeleteReauth(binding,sessionScope(fixture(other,'s2'))),null)
  assert.equal(await finishDeleteReauth(binding,sessionScope(fixture(user,'s1','refresh'))),null)
  assert.equal(await finishDeleteReauth(binding,fresh,binding.expires),null)
  const review=await finishDeleteReauth(binding,fresh)
  assert.ok(review)
  assert.deepEqual(await readDeleteReview(sessionScope(fixture(user,'s2','refresh'))),review)
  assert.equal(sameSessionScope(old,sessionScope(fixture(user,'s1','refresh'))),true)
  assert.equal(sameSessionScope(old,fresh),false)
  assert.equal(await readDeleteReview(fresh,binding.expires),null)
  assert.equal(await readDeleteReview(fresh),null)
  assert.equal(Object.keys(sessionStorage).length,0)
})

test('unknown-ACK attempt is per owner and survives renewed session; only a known refusal clears that key',async()=>{
  globalThis.sessionStorage=storage()
  const original=sessionScope(fixture())
  const fresh=sessionScope(fixture(user,'s2','fresh'))
  const review=await finishDeleteReauth(await beginDeleteReauth(original),fresh)
  assert.equal(await markDeleteAttempt(fresh,review),true)
  assert.equal(await markDeleteAttempt(fresh,review),false)
  cancelDeleteReview()
  assert.equal((await readDeleteAttempt(sessionScope(fixture(user,'s3')))).key,review.key)
  await assert.rejects(beginDeleteReauth(sessionScope(fixture(user,'s3'))))
  const otherScope=sessionScope(fixture(other,'a1'))
  const otherFresh=sessionScope(fixture(other,'a2'))
  const otherReview=await finishDeleteReauth(await beginDeleteReauth(otherScope),otherFresh)
  assert.equal(await markDeleteAttempt(otherFresh,otherReview),true)
  assert.equal((await readDeleteAttempt(fresh)).key,review.key)
  clearDeleteAttempt({...review,key:crypto.randomUUID()})
  assert.equal((await readDeleteAttempt(fresh)).key,review.key)
  clearDeleteAttempt(review)
  assert.equal(await readDeleteAttempt(fresh),null)
  assert.equal((await readDeleteAttempt(otherFresh)).key,otherReview.key)
})

test('deletion OAuth callback is one-use, scrubbed, and never contains a final confirmation',async()=>{
  globalThis.sessionStorage=storage()
  const original=sessionScope(fixture())
  const binding=await beginDeleteReauth(original)
  const flow='a'.repeat(32)
  rememberSignIn(flow,'/app/settings',binding)
  const location={pathname:'/auth/callback',search:'?code=fixture&sb_flow_id='+flow,hash:''}
  globalThis.location=location
  globalThis.history={replaceState(data,title,url){assert.equal(url,'/auth/callback');location.search='';location.hash=''}}
  const result=readCallback()
  assert.equal(result.deletionFlow,true);assert.equal(result.next,'/app/settings')
  assert.deepEqual(result.accountDeletion,binding)
  assert.equal(await readDeleteReview(original),null)
  assert.equal(location.search,'')
  assert.equal(readCallback().state,authState.expired)
  assert.throws(()=>rememberSignIn(flow,'/app/courses',binding))
  rememberSignIn(flow,'/app/settings',binding)
  location.search='?error=access_denied'
  const cancelled=readCallback()
  assert.equal(cancelled.state,authState.cancelled);assert.equal(cancelled.deletionFlow,true)
})

test('logout fence is host-specific, nonidentifying and preserves theme/locale',()=>{
  globalThis.localStorage=storage()
  const config={authOrigin:'https://example.supabase.co'}
  localStorage.setItem('sc-v2-locale','kk')
  setLogoutPending(config,true)
  assert.equal(logoutPending(config),true)
  assert.equal(localStorage.getItem(logoutStorageKey(config)),'1')
  assert.equal(logoutPending({authOrigin:'https://other.supabase.co'}),false)
  setLogoutPending(config,false)
  assert.equal(logoutPending(config),false)
  assert.equal(localStorage.getItem('sc-v2-locale'),'kk')
})

test('exact deletion path requires 202 and reauthentication refusal does not abort unrelated verified session',async()=>{
  globalThis.location={origin:'http://127.0.0.1:5000'}
  let status=403
  const denied=[]
  const requests=[]
  globalThis.fetch=async(url,options)=>{
    requests.push({url,method:options.method,body:options.body})
    if(url.endsWith('/session'))return Response.json({data:{verified:true,allowed_mode:'workspace',role:'student',
      consent_state:'stale',current_notice_version:'v1',notice_version:'v0',account_cleanup_available:true}})
    assert.equal(url,'/api/v2/account')
    if(status===403)return Response.json({error:{code:'reauthentication_required'}},{status})
    return Response.json({request_id:'fixture',data:{status:'pending',receipt_id:crypto.randomUUID()}},{status})
  }
  const {call,accountCleanup,consentGranted}=await openWorkspaceSession({apiOrigin:''},fixture(),
    {onAccessDenied:code=>denied.push(code)})
  assert.equal(accountCleanup,true);assert.equal(consentGranted,false)
  const key=crypto.randomUUID()
  await assert.rejects(call('DELETE','/account',{body:{confirm:true},idempotencyKey:key}),{code:'reauthentication_required'})
  assert.deepEqual(denied,[])
  status=200
  await assert.rejects(call('DELETE','/account',{body:{confirm:true},idempotencyKey:key}),{code:'protocol'})
  status=202
  assert.equal((await call('DELETE','/account',{body:{confirm:true},idempotencyKey:key})).data.status,'pending')
  assert.equal(requests.filter(r=>r.url==='/api/v2/account').length,3)
  assert.ok(requests.slice(1).every(r=>r.method==='DELETE'&&JSON.parse(r.body).confirm===true))
})

test('logout remote failure still clears scoped credentials and pending verifier; no automatic remote retry',async()=>{
  globalThis.localStorage=storage();globalThis.sessionStorage=storage()
  globalThis.location={origin:'http://127.0.0.1:5000'}
  const key='sb-127-auth-token'
  const original=fixture()
  localStorage.setItem(key,JSON.stringify(original))
  localStorage.setItem('sc-v2-theme','dark')
  sessionStorage.setItem(key+'-code-verifier','fixture-verifier')
  sessionStorage.setItem(key+'-flow-orphan-code-verifier','orphan')
  const calls=[]
  globalThis.fetch=async(url,options)=>{
    calls.push([String(url),options.method])
    if(String(url).endsWith('/api/v2/session'))return new Response(null,{status:503})
    if(String(url).includes('/auth/v1/logout'))return new Response(null,{status:204})
    throw new Error('Unexpected network request in stub')
  }
  const {revokeSession,authClient}=await import('../src/features/auth/client.js?logout-test')
  const config={authOrigin:location.origin,apiOrigin:'',key:'sb_publishable_test'}
  try {
    const result=await revokeSession(config,sessionScope(original))
    assert.equal(result.remoteConfirmed,false)
    assert.equal(localStorage.getItem(key),null)
    assert.equal(localStorage.getItem('sc-v2-theme'),'dark')
    assert.equal(Object.keys(sessionStorage).length,0)
    assert.equal(calls.filter(([url])=>url.endsWith('/api/v2/session')).length,1)
  } finally { await authClient(config).auth.dispose() }
})

test('logout 401 refreshes only the same verified session; then revokes and clears local state',async()=>{
  globalThis.localStorage=storage();globalThis.sessionStorage=storage()
  globalThis.location={origin:'http://127.0.0.1:5001'}
  const key='sb-127-auth-token',old=fixture(),refresh=fixture(user,'s1','refresh')
  localStorage.setItem(key,JSON.stringify(old))
  const app=[]
  globalThis.fetch=async(url,options)=>{
    const target=String(url)
    if(target.endsWith('/api/v2/session')) {
      app.push(options.headers.Authorization)
      return new Response(null,{status:app.length===1?401:204})
    }
    if(target.includes('/auth/v1/token'))return Response.json(refresh)
    if(target.includes('/auth/v1/logout'))return new Response(null,{status:204})
    throw new Error('Unexpected network request in stub')
  }
  const {revokeSession,authClient}=await import('../src/features/auth/client.js?logout-refresh-test')
  const config={authOrigin:location.origin,apiOrigin:'',key:'sb_publishable_test'}
  try {
    assert.equal((await revokeSession(config,sessionScope(old))).remoteConfirmed,true)
    assert.deepEqual(app,['Bearer '+old.access_token,'Bearer '+refresh.access_token])
    assert.equal(localStorage.getItem(key),null)
  } finally { await authClient(config).auth.dispose() }
})

test('new account-lifecycle copy is complete in RU/EN/KK',()=>{
  const keys=Object.keys(dictionaries.en).filter(key=>key.startsWith('delete')||key.startsWith('logout'))
  for(const lang of ['en','ru','kk'])for(const key of keys)
    assert.ok(dictionaries[lang][key]?.trim(),lang+' '+key)
})

test('logout refuses to revoke a different login returned during refresh',async()=>{
  globalThis.localStorage=storage();globalThis.sessionStorage=storage()
  globalThis.location={origin:'http://127.0.0.1:5002'}
  const key='sb-127-auth-token',old=fixture(),switched=fixture(other,'s9','switch')
  localStorage.setItem(key,JSON.stringify(old))
  const requests=[]
  globalThis.fetch=async(url,options)=>{
    const target=String(url)
    requests.push(target)
    if(target.endsWith('/api/v2/session'))return new Response(null,{status:401})
    if(target.includes('/auth/v1/token'))return Response.json(switched)
    throw new Error('Unexpected network request in stub')
  }
  const {revokeSession,authClient}=await import('../src/features/auth/client.js?logout-switched-test')
  const config={authOrigin:location.origin,apiOrigin:'',key:'sb_publishable_test'}
  try {
    await assert.rejects(revokeSession(config,sessionScope(old)),/Session changed/)
    assert.equal(requests.filter(url=>url.endsWith('/api/v2/session')).length,1)
    assert.equal(requests.filter(url=>url.includes('/auth/v1/logout')).length,0)
    assert.equal(JSON.parse(localStorage.getItem(key)).user.id,other)
  } finally { await authClient(config).auth.dispose() }
})

test('confirmed server logout does not revoke twice and clears the scoped verifier',async()=>{
  globalThis.localStorage=storage();globalThis.sessionStorage=storage()
  globalThis.location={origin:'http://127.0.0.1:5003'}
  const key='sb-127-auth-token',old=fixture()
  localStorage.setItem(key,JSON.stringify(old))
  const calls=[]
  globalThis.fetch=async(url,options)=>{
    calls.push([String(url),options.method])
    if(String(url).endsWith('/api/v2/session'))return new Response(null,{status:204})
    if(String(url).includes('/auth/v1/logout'))return Response.json({message:'unavailable'},{status:503})
    throw new Error('Unexpected network request in stub')
  }
  const {revokeSession,authClient}=await import('../src/features/auth/client.js?logout-sdk-error-test')
  const config={authOrigin:location.origin,apiOrigin:'',key:'sb_publishable_test'}
  try {
    sessionStorage.setItem(key+'-code-verifier','pending')
    assert.equal((await revokeSession(config,sessionScope(old))).remoteConfirmed,true)
    assert.deepEqual(calls,[[location.origin+'/api/v2/session','DELETE']])
    assert.equal(sessionStorage.getItem(key+'-code-verifier'),null)
    assert.equal(localStorage.getItem(key),null)
  } finally { await authClient(config).auth.dispose() }
})

test('confirmed logout never sends or clears a replacement session during local cleanup',async()=>{
  const key='sb-127-auth-token',old=fixture()
  const replacement=JSON.stringify({...old,user:{id:crypto.randomUUID()},access_token:'replacement'})
  const backing=storage()
  backing.setItem(key,JSON.stringify(old))
  globalThis.sessionStorage=storage()
  globalThis.localStorage={
    getItem:backing.getItem,setItem:backing.setItem,
    removeItem(name){
      backing.removeItem(name)
      if (name===key) backing.setItem(key,replacement)
    },
  }
  globalThis.location={origin:'http://127.0.0.1:5003'}
  const calls=[]
  globalThis.fetch=async(url,options)=>{
    calls.push([String(url),options.method])
    return new Response(null,{status:204})
  }
  const {revokeSession,authClient}=await import('../src/features/auth/client.js?logout-owner-race')
  const config={authOrigin:location.origin,apiOrigin:'',key:'sb_publishable_test'}
  try {
    await assert.rejects(revokeSession(config,sessionScope(old)),/removal not confirmed/)
    assert.deepEqual(calls,[[location.origin+'/api/v2/session','DELETE']])
    assert.equal(localStorage.getItem(key),replacement)
  } finally { await authClient(config).auth.dispose() }
})
