import test from 'node:test'
import assert from 'node:assert/strict'
import {openChatMode,mayShareChatMode,setChatMode,promoteChatMode,closeChatMode} from '../src/features/chat/chatModePreference.js'
const u='d1111111-1111-4111-8111-111111111111',v='d2222222-2222-4222-8222-222222222222',c='d3333333-3333-4333-8333-333333333333',thread='d4444444-4444-4444-8444-444444444444'
const key=(owner,course,thread)=>'sc-chat-local-mode-v1:'+JSON.stringify([owner,course,thread])
function store(t,opts={}){
 const values=new Map()
 const prior=Object.getOwnPropertyDescriptor(globalThis,'localStorage')
 Object.defineProperty(globalThis,'localStorage',{configurable:true,value:{
  getItem(k){if(opts.read)throw Error('read');return values.get(k)??null},
  setItem(k,v){if(opts.write)throw Error('write');values.set(k,v)},
  removeItem(k){if(opts.remove)throw Error('remove');values.delete(k)},
 }})
 t.after(()=>{if(prior)Object.defineProperty(globalThis,'localStorage',prior);else delete globalThis.localStorage})
 return values
}
test('saved scope is local; fresh UUID scope only has memory grant; no positive storage',t=>{
 const values=store(t),fresh={},restored={}
 openChatMode(restored,u,c,thread,false);assert.equal(mayShareChatMode(restored,u,c,thread),false)
 openChatMode(fresh,u,c,null,true);assert.ok(mayShareChatMode(fresh,u,c,null));assert.equal(values.size,0)
 const grant=fresh.chatMode.grant
 promoteChatMode(fresh,u,c,thread);assert.ok(mayShareChatMode(fresh,u,c,thread,grant));assert.equal(values.size,0)
 closeChatMode(fresh);assert.equal(mayShareChatMode(fresh,u,c,thread,grant),false)
 setChatMode(fresh,true,u,c,thread);assert.ok(mayShareChatMode(fresh,u,c,thread));assert.equal(mayShareChatMode(fresh,u,c,thread,grant),false)
 assert.equal(values.size,0)
})
test('malformed/foreign scope cannot acquire or promote another grant',t=>{
 const values=store(t),entry={}
 openChatMode(entry,' ',c,null,true);assert.equal(mayShareChatMode(entry,' ',c,null),false)
 openChatMode(entry,u,c,null,true);assert.ok(mayShareChatMode(entry,u,c,null));assert.equal(mayShareChatMode(entry,v,c,null),false)
 promoteChatMode(entry,v,c,thread);assert.equal(mayShareChatMode(entry,v,c,thread),false);assert.equal(values.size,0)
 assert.equal(setChatMode(entry,true,u,c,thread),false)
})
test('local promotion never deletes another tab null-draft veto and cannot cross course',t=>{
 const values=store(t),entry={}
 openChatMode(entry,u,c,null,true);setChatMode(entry,false,u,c,null)
 promoteChatMode(entry,u,c,thread);assert.equal(values.get(key(u,c,null)),'local');assert.equal(values.get(key(u,c,thread)),'local')
 assert.equal(mayShareChatMode(entry,u,c,thread),false)
 const fresh={};openChatMode(fresh,u,c,null,true);assert.equal(mayShareChatMode(fresh,u,c,null),false)
})
for(const failure of ['read','write','remove']) test('storage '+failure+' failure never creates a grant',t=>{
 store(t,{[failure]:true});const e={};openChatMode(e,u,c,null,true);assert.equal(mayShareChatMode(e,u,c,null),false)
 assert.equal(setChatMode(e,true,u,c,null),false);assert.equal(mayShareChatMode(e,u,c,null),false)
})

test('restrictive epoch rejects a peer grant before its storage event is delivered, even after regrant clears hint',t=>{
 const values=store(t),a={},b={}
 for(const e of [a,b]){openChatMode(e,u,c,thread);assert.ok(setChatMode(e,true,u,c,thread))}
 const old=b.chatMode.grant
 assert.ok(mayShareChatMode(b,u,c,thread,old))
 setChatMode(a,false,u,c,thread);assert.ok(setChatMode(a,true,u,c,thread))
 assert.equal(values.has(key(u,c,thread)),false)
 assert.match(values.get(key(u,c,thread)+':veto'),/^local:[0-9a-f-]{36}$/)
 assert.equal(mayShareChatMode(b,u,c,thread,old),false)
 assert.ok(mayShareChatMode(a,u,c,thread))
})
